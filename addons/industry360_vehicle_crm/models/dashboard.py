from collections import defaultdict
from datetime import timedelta

from dateutil.relativedelta import relativedelta

from odoo import _, api, fields, models
from odoo.exceptions import AccessError, UserError
from odoo.tools.misc import format_date

from odoo.addons.industry360_vehicle_deals.models.res_company import MANAGER_GROUP

PIPELINE_AGES = ((0, 7), (8, 30), (31, 60), (61, None))


class VehicleDashboard(models.AbstractModel):
    """T-314: Overview, Sales, Leads and Stock dashboards with a branch and period filter.

    One call returns tiles, tables and charts. Every figure is read with the user's own rights (no sudo) and carries the
    domain of the records behind it, so a click opens exactly what was counted.
    """
    _name = 'industry360.vehicle.dashboard'
    _description = 'Vehicle Management Dashboards'

    # -- filters --------------------------------------------------------------------------
    @api.model
    def _i360_period(self, period, date_from=None, date_to=None):
        today = fields.Date.context_today(self)
        month = today.replace(day=1)
        if period == 'last_month':
            start = month - relativedelta(months=1)
            return start, month - timedelta(days=1)
        if period == 'quarter':
            start = month - relativedelta(months=(month.month - 1) % 3)
            return start, start + relativedelta(months=3, days=-1)
        if period == 'year':
            return today.replace(month=1, day=1), today.replace(month=12, day=31)
        if period == 'custom':
            start, end = fields.Date.to_date(date_from), fields.Date.to_date(date_to)
            if not start or not end or start > end:
                raise UserError(_('Choose a start date and an end date after it.'))
            return start, end
        return month, month + relativedelta(months=1, days=-1)

    @api.model
    def _i360_sections(self):
        """[(key, label)]; each key has its ``_i360_section_<key>`` method."""
        labels = {}
        vehicle_user = self.env['industry360.sales.target'].has_access('read')
        if vehicle_user or self.env['stock.lot'].has_access('read'):
            labels['overview'] = _('Overview')
        # An accountant or a yard keeper opens the app too: each sees the sections their rights allow.
        if vehicle_user:
            if self.env['sale.order'].has_access('read'):
                labels['sales'] = _('Sales')
            if self.env['crm.lead'].has_access('read'):
                labels['crm'] = _('Leads')
            labels['stock'] = _('Stock')
        return list(labels.items())

    @api.model
    def get_dashboard(self, section=None, period='month', company_id=False, date_from=None, date_to=None):
        sections = self._i360_sections()
        if not sections:
            raise AccessError(_('You have no access to the dashboards.'))
        section = section or sections[0][0]
        if section not in dict(sections):
            if section and hasattr(self, '_i360_section_%s' % section):
                raise AccessError(_('You have no access to this dashboard.'))
            raise UserError(_('Unknown dashboard.'))
        companies = self.env.companies
        chosen = companies.filtered(lambda c: c.id == company_id) or companies
        start, end = self._i360_period(period, date_from, date_to)
        ctx = self._i360_range({'companies': chosen, 'all': chosen == companies,
                                'manager': self.env.user.has_group(MANAGER_GROUP)}, start, end)
        data = getattr(self, '_i360_section_%s' % section)(ctx)
        if not any(tile['kind'] == 'kpi' for tile in data['tiles']):
            for tile in [tile for tile in data['tiles'] if tile['kind'] == 'info'][:4]:
                tile['kind'] = 'kpi'
        data.setdefault('charts', [])
        before = self._i360_before(ctx)
        data.update({
            'section': section,
            'previous': _('From %(start)s to %(end)s', start=format_date(self.env, before['from']),
                          end=format_date(self.env, before['to'])),
            'period_label': _('From %(start)s to %(end)s', start=format_date(self.env, start),
                              end=format_date(self.env, end)),
            'sections': [{'key': key, 'label': label} for key, label in sections],
            'branches': [{'id': c.id, 'name': c.name} for c in companies],
            'date_from': fields.Date.to_string(start), 'date_to': fields.Date.to_string(end),
            'is_manager': ctx['manager'],
        })
        return data

    @api.model
    def _i360_range(self, ctx, start, end):
        utc = self.env['industry360.vehicle.overview']._i360_utc
        return dict(ctx, **{'from': start, 'to': end, 'utc_from': fields.Datetime.to_string(utc(start)),
                            'utc_to': fields.Datetime.to_string(utc(end + timedelta(days=1)))})

    @api.model
    def _i360_before(self, ctx):
        """The previous period. While the period is still running, only its same elapsed days: a month that is half
        way is not compared with a full one."""
        start, end = ctx['from'], ctx['to']
        next_day = end + timedelta(days=1)
        months = (next_day.year - start.year) * 12 + next_day.month - start.month
        if start.day == 1 and next_day.day == 1 and months:
            first = start - relativedelta(months=months)
        else:
            first = start - (next_day - start)
        last = start - timedelta(days=1)
        today = fields.Date.context_today(self)
        if start <= today < end:
            last = min(last, first + (today - start))
        return self._i360_range(ctx, first, last)

    # -- building blocks ---------------------------------------------------------------------
    @api.model
    def _i360_tile(self, key, label, value, model=None, domain=None, note=None, icon='fa-car', alert=None, kind=None,
                   now=None, before=None, goal=None, lower_is_better=False):
        """kind: 'kpi' (headline, with the change since the previous period and the way to its target), 'todo'
        (something waits for a decision; the default when ``alert`` is given) or 'info'."""
        unit = self._i360_unit()
        text = str(value)
        tile = {'key': key, 'label': label, 'value': value, 'model': model, 'domain': domain, 'note': note or '',
                'icon': icon, 'alert': bool(alert), 'kind': kind or ('info' if alert is None else 'todo'),
                'number': text[:-len(unit) - 1] if text.endswith(' ' + unit) else text,
                'unit': unit if text.endswith(' ' + unit) else '', 'change': False, 'goal': False}
        if now is not None and before is not None:
            tile['change'] = {'pct': round(100.0 * (now - before) / abs(before)) if before else None,
                              'up': now > before, 'same': now == before,
                              'good': now == before or (now > before) != lower_is_better}
        if goal:
            tile['goal'] = round(100.0 * (now or 0.0) / goal)
        return tile

    @api.model
    def _i360_table(self, key, title, columns, rows, model, view='bars', main=0):
        """rows: [(label, [values], measure, domain)]; the measure draws the row, and the value of the column
        ``main`` is written beside it. view: 'bars' (ranked), 'steps' (in their own order),
        'funnel', 'share' (parts of one whole) or 'table'."""
        top = max([abs(row[2] or 0) for row in rows] or [0])
        return {'key': key, 'title': title, 'columns': columns, 'model': model, 'view': view, 'main': main, 'rows': [
            {'label': label or _('Not set'), 'values': [str(v) for v in values], 'domain': domain,
             'measure': measure or 0, 'color': index,
             'bar': round(100.0 * abs(measure or 0) / top) if top else 0}
            for index, (label, values, measure, domain) in enumerate(rows)]}

    @api.model
    def _i360_axis(self, ctx):
        """The twelve months up to the period (never beyond today)."""
        last = min(ctx['to'], max(ctx['from'], fields.Date.context_today(self))).replace(day=1)
        return [last - relativedelta(months=11 - i) for i in range(12)]

    @api.model
    def _i360_monthly(self, axis, model, domain, field, measure='__count'):
        """One figure for each month of the axis."""
        Model = self.env[model]
        first, last = axis[0], axis[-1] + relativedelta(months=1)
        if Model._fields[field].type == 'datetime':
            utc = self.env['industry360.vehicle.overview']._i360_utc
            first, last = utc(first), utc(last)
        rows = Model._read_group(domain + [(field, '>=', first), (field, '<', last)], [field + ':month'], [measure])
        found = {(month.year, month.month): value or 0 for month, value in rows if month}
        return [found.get((month.year, month.month), 0) for month in axis]

    @api.model
    def _i360_chart(self, key, title, axis, series, model, domain, field, money=False, kind='columns'):
        """series: [(label, values, role)]; role 'target' and 'before' are references, not data of the period.
        A click on a month opens the records of the domain in that month."""
        utc = self.env['industry360.vehicle.overview']._i360_utc
        dated = self.env[model]._fields[field].type == 'datetime'

        def text(day):
            return fields.Datetime.to_string(utc(day)) if dated else fields.Date.to_string(day)

        return {'key': key, 'title': title, 'kind': kind, 'model': model, 'unit': self._i360_unit() if money else '',
                'labels': [format_date(self.env, month, date_format='MMM yyyy') for month in axis],
                'short': [format_date(self.env, month, date_format='MMM') for month in axis],
                'series': [{'label': label, 'values': values, 'role': role} for label, values, role in series],
                'domains': [domain + [(field, '>=', text(month)), (field, '<', text(month + relativedelta(months=1)))]
                            for month in axis]}

    @api.model
    def _i360_unit(self):
        currency = self.env.company.currency_id
        if currency.name == 'SAR' and (self.env.lang or '').startswith('ar'):
            return 'ر.س'
        return currency.symbol or currency.name

    @api.model
    def _i360_money(self, amount):
        # Whole riyals: the exact amounts are on the records behind the figure.
        return '%s %s' % ('{:,.0f}'.format(amount or 0.0), self._i360_unit())

    @api.model
    def _i360_pct(self, part, whole):
        return '%s%%' % round(100.0 * part / whole) if whole else '-'

    @api.model
    def _i360_handed(self, ctx):
        return [('state', '=', 'done'), ('company_id', 'in', ctx['companies'].ids),
                ('handover_datetime', '>=', ctx['utc_from']), ('handover_datetime', '<', ctx['utc_to'])]

    @api.model
    def _i360_handed_tile(self, ctx):
        Handover, domain = self.env['industry360.vehicle.handover'], self._i360_handed(ctx)
        count = Handover.search_count(domain)
        return self._i360_tile('handed', _('Handed over in the period'), count, Handover._name, domain, icon='fa-key',
                               kind='kpi', now=count,
                               before=Handover.search_count(self._i360_handed(self._i360_before(ctx))))

    # -- overview -----------------------------------------------------------------------------
    @api.model
    def _i360_section_overview(self, ctx):
        """The home screen: the headlines of the period, what waits for someone, and where the deals and the stock
        stand today. The same calculation as the other sections, so a figure is the same wherever it is shown."""
        sections = dict(self._i360_sections())
        sales = self._i360_section_sales(ctx) if 'sales' in sections else {'tiles': [], 'tables': [], 'charts': []}
        stock = self._i360_section_stock(ctx) if 'stock' in sections else {'tiles': [], 'tables': [], 'charts': []}
        now = self.env['industry360.vehicle.overview'].with_company(ctx['companies'][:1]).with_context(
            allowed_company_ids=ctx['companies'].ids).get_overview()['tiles']
        now = {tile['key']: tile for tile in now}

        def current(key, kind='todo', group=False):
            tile = now[key]
            number = self._i360_money(tile['amount']) if tile.get('amount') is not None else tile['count']
            return self._i360_tile(key, tile['label'], number, tile['model'], tile['domain'], icon=tile['icon'],
                                   kind=kind, alert=kind == 'todo' and tile['count'])

        tiles = [tile for tile in sales['tiles'] if tile['key'] in ('units', 'amount', 'handed', 'profit')]
        if 'available' in now:
            tiles.append(current('available', 'kpi'))
        waiting = ('disc_pending', 'cancel_pending', 'decision_deposits', 'to_inspect', 'ready', 'aged')
        tiles += [current(key) for key in waiting if key in now]
        tiles += [tile for tile in sales['tiles'] if tile['key'] in ('expiring', 'to_invoice', 'unpaid')]
        tiles += [current(key, 'info') for key in ('reserved', 'drives_today', 'open_deposits', 'cost', 'tradeins')
                  if key in now]
        tables = []
        if 'deals' in now:
            deals = now['deals']
            tables.append(self._i360_table('deals', deals['label'], [_('Deals')], [
                (row['label'], [row['count']], row['count'], row['domain']) for row in deals['group']],
                deals['model'], 'steps'))
        tables += [table for table in stock['tables'] if table['key'] == 'stage']
        if 'available' in now:
            tables.append(self._i360_table('available', _('Available for sale by model'), [_('Vehicles')], [
                (row['label'], [row['count']], row['count'], row['domain'])
                for row in sorted(now['available']['group'], key=lambda row: -row['count'])], now['available']['model']))
        tables += [table for table in sales['tables'] if table['key'] in ('branch', 'user')]
        return {'tiles': tiles, 'tables': tables, 'charts': sales['charts'] or stock['charts']}

    # -- sales --------------------------------------------------------------------------------
    @api.model
    def _i360_section_sales(self, ctx):
        Order, Line = self.env['sale.order'], self.env['sale.order.line']
        companies = ctx['companies']
        base = [('i360_has_vehicle', '=', True), ('i360_internal_transfer', '=', False),
                ('company_id', 'in', companies.ids)]
        # D-13 (proposed): a sale counts at its posted invoice; confirmed deals and handovers are shown on their own.
        sold = base + [('i360_sold_date', '>=', fields.Date.to_string(ctx['from'])),
                       ('i360_sold_date', '<=', fields.Date.to_string(ctx['to']))]
        cars_domain = ('product_id.product_tmpl_id.is_vehicle', '=', True)
        cars = [cars_domain, ('order_id', 'any', sold)]
        amount, deals, discount = Order._read_group(sold, [], ['amount_untaxed:sum', '__count', 'i360_disc_amount:sum'])[0]
        old = self._i360_before(ctx)
        old_sold = base + [('i360_sold_date', '>=', fields.Date.to_string(old['from'])),
                           ('i360_sold_date', '<=', fields.Date.to_string(old['to']))]
        old_amount = Order._read_group(old_sold, [], ['amount_untaxed:sum'])[0][0] or 0.0
        old_units = Line._read_group([cars_domain, ('order_id', 'any', old_sold)], [], ['product_uom_qty:sum'])[0][0] or 0
        units = Line._read_group(cars, [], ['product_uom_qty:sum'])[0][0] or 0
        targets, people = self.env['industry360.sales.target']._i360_totals(companies, ctx['from'], ctx['to'])
        t_units, t_amount = sum(t[0] for t in targets.values()), sum(t[1] for t in targets.values())

        tiles = [
            self._i360_tile('units', _('Vehicles sold'), '%d' % units, 'sale.order', sold,
                            _('%(pct)s of the target %(target)s', pct=self._i360_pct(units, t_units), target=t_units)
                            if t_units else _('No target for this period'), kind='kpi', now=units, before=old_units,
                            goal=t_units),
            self._i360_tile('amount', _('Sales before VAT'), self._i360_money(amount), 'sale.order', sold,
                            _('%(pct)s of the target %(target)s', pct=self._i360_pct(amount or 0, t_amount),
                              target=self._i360_money(t_amount)) if t_amount else _('%s deals', deals), 'fa-money',
                            kind='kpi', now=amount or 0.0, before=old_amount, goal=t_amount),
            self._i360_tile('discount', _('Discounts given'), self._i360_money(discount), 'sale.order',
                            sold + [('i360_disc_amount', '>', 0)], icon='fa-percent'),
        ]
        confirmed = base + [('state', '=', 'sale'), ('date_order', '>=', ctx['utc_from']),
                            ('date_order', '<', ctx['utc_to'])]
        old_confirmed = base + [('state', '=', 'sale'), ('date_order', '>=', old['utc_from']),
                                ('date_order', '<', old['utc_to'])]
        confirmed_count = Order.search_count(confirmed)
        tiles.append(self._i360_tile('confirmed', _('Deals confirmed'), confirmed_count, 'sale.order', confirmed,
                                     icon='fa-check-circle', kind='kpi', now=confirmed_count,
                                     before=Order.search_count(old_confirmed)))
        tiles.append(self._i360_handed_tile(ctx))
        to_invoice = base + [('state', '=', 'sale'), ('invoice_status', '=', 'to invoice')]
        tiles.append(self._i360_tile('to_invoice', _('Deals to invoice'), Order.search_count(to_invoice), 'sale.order',
                                     to_invoice, _('All periods'), 'fa-file-text-o'))
        if self.env['account.move'].has_access('read'):
            unpaid = [('move_type', '=', 'out_invoice'), ('state', '=', 'posted'),
                      ('payment_state', 'in', ('not_paid', 'partial')), ('company_id', 'in', companies.ids),
                      ('invoice_line_ids.sale_line_ids.order_id.i360_has_vehicle', '=', True),
                      ('invoice_line_ids.sale_line_ids.order_id.i360_internal_transfer', '=', False)]
            residual, count = self.env['account.move']._read_group(unpaid, [], ['amount_residual:sum', '__count'])[0]
            tiles.append(self._i360_tile('unpaid', _('Still to collect'), self._i360_money(residual), 'account.move',
                                         unpaid, _('%s invoices, all periods', count), 'fa-hourglass-half'))
        expiring = [('sale_order_id.company_id', 'in', companies.ids), ('state', '=', 'active'),
                    ('sale_order_id.state', 'in', ('draft', 'sent')),
                    ('date_expiry', '<=', fields.Datetime.to_string(fields.Datetime.now() + timedelta(days=1)))]
        expiring_count = self.env['industry360.vehicle.reservation'].search_count(expiring)
        tiles.append(self._i360_tile('expiring', _('Reservations ending within 24 hours'), expiring_count,
                                     'industry360.vehicle.reservation', expiring, icon='fa-clock-o',
                                     alert=expiring_count))

        approvals = base + [('state', 'in', ('draft', 'sent')), ('i360_disc_state', '=', 'requested')]
        approval_count = Order.search_count(approvals)
        tiles.append(self._i360_tile('approvals', _('Discounts waiting for approval'), approval_count, 'sale.order',
                                     approvals, icon='fa-gavel', alert=approval_count))
        Financing = self.env['industry360.vehicle.financing']
        if Financing.has_access('read'):
            waiting = [('sale_order_id.company_id', 'in', companies.ids), ('state', '=', 'submitted'),
                       ('sale_order_id.state', '!=', 'cancel')]
            tiles.append(self._i360_tile('financing', _('Financing waiting for the bank'),
                                         Financing.search_count(waiting), Financing._name, waiting, icon='fa-bank'))

        def by(order_field, line_field, goals):
            quantities = dict(Line._read_group(cars, [line_field], ['product_uom_qty:sum']))
            values = dict(Order._read_group(sold, [order_field], ['amount_untaxed:sum']))
            # Who has a target and sold nothing is on the list too.
            for record, goal in goals.items():
                if any(goal):
                    values.setdefault(record, 0.0)
            rows = []
            for record, value in values.items():
                quantity = quantities.get(record, 0)
                goal_units, goal_amount = goals.get(record, (0, 0.0))
                rows.append((record.display_name, [
                    '%d' % quantity, goal_units or '-', self._i360_money(value),
                    self._i360_money(goal_amount) if goal_amount else '-',
                    self._i360_pct(value, goal_amount) if goal_amount else self._i360_pct(quantity, goal_units)],
                    value, sold + [(order_field, '=', record.id)]))
            return sorted(rows, key=lambda r: -(r[2] or 0))

        target_cols = [_('Vehicles'), _('Target'), _('Sales'), _('Sales target'), _('Achieved')]
        tables = [
            self._i360_table('branch', _('By branch'), target_cols,
                             by('company_id', 'company_id', targets), 'sale.order', main=2),
            self._i360_table('user', _('By salesperson'), target_cols,
                             by('user_id', 'salesman_id', people), 'sale.order', main=2),
        ]
        models_sold = defaultdict(lambda: [0, 0.0])
        for product, quantity, value in Line._read_group(cars, ['product_id'],
                                                         ['product_uom_qty:sum', 'price_subtotal:sum']):
            models_sold[product.product_tmpl_id][0] += quantity
            models_sold[product.product_tmpl_id][1] += value
        tables.append(self._i360_table('model', _('By model'), [_('Vehicles'), _('Sales')], [
            (tmpl.display_name, ['%d' % quantity, self._i360_money(value)], quantity,
             sold + [('order_line.product_id.product_tmpl_id', '=', tmpl.id)])
            for tmpl, (quantity, value) in sorted(models_sold.items(), key=lambda i: -i[1][0])], 'sale.order'))
        period_deals = base + [('state', '!=', 'cancel'), ('date_order', '>=', ctx['utc_from']),
                               ('date_order', '<', ctx['utc_to'])]
        stages = {key: (count, value) for key, count, value in Order._read_group(
            period_deals, ['i360_deal_stage'], ['__count', 'amount_untaxed:sum'])}
        tables.append(self._i360_table('stage', _('Deals of the period by stage'), [_('Deals'), _('Value')], [
            (label, [stages[key][0], self._i360_money(stages[key][1])], stages[key][0],
             period_deals + [('i360_deal_stage', '=', key)])
            for key, label in Order._fields['i360_deal_stage']._description_selection(self.env) if key in stages],
            'sale.order', 'steps'))
        if ctx['manager']:
            Margin = self.env['industry360.vin.margin.report']
            domain, old_domain = (
                [('company_id', 'in', companies.ids), ('invoice_date', '>=', fields.Date.to_string(c['from'])),
                 ('invoice_date', '<=', fields.Date.to_string(c['to']))] for c in (ctx, old))
            groups = Margin._read_group(domain, ['product_tmpl_id'], ['deal_profit:sum', 'revenue:sum', '__count'])
            # A vehicle without a supplier receipt (such as opening stock) has no cost yet: its profit is overstated.
            no_cost = Margin.search_count(domain + [('cost', '=', 0), ('revenue', '!=', 0)])
            profit_sum = sum(g[1] or 0 for g in groups)
            tiles.append(self._i360_tile('profit', _('Profit of invoiced vehicles'),
                                         self._i360_money(profit_sum), Margin._name, domain,
                                         _('%s vehicles have no recorded cost', no_cost) if no_cost
                                         else _('Invoiced in the period'), 'fa-line-chart', alert=no_cost, kind='kpi',
                                         now=profit_sum, before=Margin._read_group(
                                             old_domain, [], ['deal_profit:sum'])[0][0] or 0.0))
            tables.append(self._i360_table(
                'profit', _('Profit by model'), [_('Vehicles'), _('Revenue'), _('Profit')],
                [(tmpl.display_name, [count, self._i360_money(revenue), self._i360_money(profit)], profit,
                  domain + [('product_tmpl_id', '=', tmpl.id)])
                 for tmpl, profit, revenue, count in sorted(groups, key=lambda g: -(g[1] or 0))], Margin._name, main=2))
        axis = self._i360_axis(ctx)
        ever = base + [('i360_sold_date', '!=', False)]
        goals = [self.env['industry360.sales.target']._i360_totals(
            companies, month, month + relativedelta(months=1, days=-1))[0].values() for month in axis]
        goals = [sum(goal[1] for goal in goal_list) for goal_list in goals]
        series = [(_('Sales before VAT'), self._i360_monthly(axis, 'sale.order', ever, 'i360_sold_date',
                                                             'amount_untaxed:sum'), 'main')]
        if any(goals):
            series.append((_('Target'), goals, 'target'))
        charts = [self._i360_chart('sales', _('Sales by month'), axis, series, 'sale.order', ever, 'i360_sold_date',
                                   money=True)]
        return {'tiles': tiles, 'tables': tables, 'charts': charts}

    # -- leads ----------------------------------------------------------------------------------
    @api.model
    def _i360_section_crm(self, ctx):
        Lead = self.env['crm.lead']
        ids = ctx['companies'].ids
        no_branch = ids + [False] if ctx['all'] else ids
        branch = ['|', ('i360_branch_id', 'in', ids), '&', ('i360_branch_id', '=', False), ('company_id', 'in', no_branch)]
        # Lost leads are archived: they belong to the figures of the period.
        created = branch + [('active', 'in', (True, False)), ('create_date', '>=', ctx['utc_from']),
                            ('create_date', '<', ctx['utc_to'])]
        pending = branch + [('active', '=', True), ('won_status', '=', 'pending')]
        today = fields.Date.to_string(fields.Date.context_today(self))
        overdue = pending + [('activity_ids.date_deadline', '<', today)]
        no_follow = pending + [('activity_ids', '=', False)]
        waiting = pending + [('i360_first_response', '=', False)]
        answered = created + [('i360_first_response', '!=', False)]
        total = Lead.search_count(created)
        old = self._i360_before(ctx)
        old_created = branch + [('active', 'in', (True, False)), ('create_date', '>=', old['utc_from']),
                                ('create_date', '<', old['utc_to'])]
        old_hours, old_answered = Lead._read_group(old_created + [('i360_first_response', '!=', False)], [],
                                                   ['i360_response_hours:avg', '__count'])[0]
        value, count = Lead._read_group(pending, [], ['expected_revenue:sum', '__count'])[0]
        hours, answered_count = Lead._read_group(answered, [], ['i360_response_hours:avg', '__count'])[0]
        overdue_count, no_follow_count = Lead.search_count(overdue), Lead.search_count(no_follow)
        waiting_count = Lead.search_count(waiting)
        tiles = [
            self._i360_tile('created', _('New leads'), total, 'crm.lead', created, icon='fa-user-plus', kind='kpi',
                            now=total, before=Lead.search_count(old_created)),
            self._i360_tile('pipeline', _('Open leads'), count, 'crm.lead', pending,
                            _('Expected value %s', self._i360_money(value)), 'fa-filter', kind='kpi'),
            self._i360_tile('response', _('Average first response'),
                            _('%s hours', round(hours or 0.0, 1)) if answered_count else '-', 'crm.lead', answered,
                            _('%(done)s of %(all)s leads answered', done=answered_count, all=total), 'fa-reply', kind='kpi',
                            now=hours if answered_count else None, before=old_hours if old_answered else None,
                            lower_is_better=True),
            self._i360_tile('waiting', _('Waiting for a first response'), waiting_count, 'crm.lead', waiting,
                            icon='fa-clock-o', alert=waiting_count),
            self._i360_tile('overdue', _('Overdue follow-ups'), overdue_count, 'crm.lead', overdue,
                            icon='fa-exclamation-triangle', alert=overdue_count),
            self._i360_tile('no_follow', _('Open leads without a follow-up'), no_follow_count, 'crm.lead', no_follow,
                            icon='fa-calendar-times-o', alert=no_follow_count),
        ]
        driven = created + [('i360_test_drive_ids.state', '=', 'returned')]
        quoted = created + [('order_ids', '!=', False)]
        won = created + [('order_ids.state', '=', 'sale')]
        steps = [(_('Leads'), created), (_('Test drive done'), driven), (_('Quotation'), quoted), (_('Sale'), won)]
        rows = []
        for label, domain in steps:
            step = Lead.search_count(domain)
            rows.append((label, [step, self._i360_pct(step, total)], step, domain))
        tables = [self._i360_table('funnel', _('Conversion of the leads of the period'),
                                   [_('Leads'), _('Share')], rows, 'crm.lead', 'funnel')]
        sale_count = rows[-1][2]
        tiles.insert(1, self._i360_tile('won', _('Leads that bought'), sale_count, 'crm.lead', won,
                                        self._i360_pct(sale_count, total), 'fa-trophy', kind='kpi', now=sale_count,
                                        before=Lead.search_count(old_created + [('order_ids.state', '=', 'sale')])))
        # Of the customers who drove or got a quotation, how many bought.
        both = []
        for label, domain in ((_('From test drive to sale'), driven), (_('From quotation to sale'), quoted)):
            base, done = Lead.search_count(domain), Lead.search_count(domain + [('order_ids.state', '=', 'sale')])
            both.append((label, [base, done, self._i360_pct(done, base)], done, domain))
        tables.append(self._i360_table('rates', _('Conversion to sale'), [_('Leads'), _('Sales'), _('Rate')], both,
                                       'crm.lead', 'table'))

        def by(field, title, key):
            counts = {k: c for k, c in Lead._read_group(created, [field], ['__count'])}
            sales = {k: c for k, c in Lead._read_group(won, [field], ['__count'])}
            lost = {k: c for k, c in Lead._read_group(created + [('won_status', '=', 'lost')], [field], ['__count'])}
            return self._i360_table(key, title, [_('Leads'), _('Sales'), _('Rate'), _('Lost')], [
                (record.display_name, [number, sales.get(record, 0), self._i360_pct(sales.get(record, 0), number),
                                       lost.get(record, 0)], number, created + [(field, '=', record.id)])
                for record, number in sorted(counts.items(), key=lambda i: -i[1])], 'crm.lead')

        tables += [by('source_id', _('By source'), 'source'), by('user_id', _('By salesperson'), 'user')]
        late = [(user.display_name, [number], number, overdue + [('user_id', '=', user.id)])
                for user, number in Lead._read_group(overdue, ['user_id'], ['__count'])]
        tables.append(self._i360_table('late', _('Overdue follow-ups by salesperson'), [_('Leads')],
                                       sorted(late, key=lambda r: -r[2]), 'crm.lead'))
        lost = created + [('won_status', '=', 'lost')]
        tables.append(self._i360_table('lost', _('Lost reasons'), [_('Leads')], [
            (reason.display_name, [number], number, lost + [('lost_reason_id', '=', reason.id)])
            for reason, number in sorted(Lead._read_group(lost, ['lost_reason_id'], ['__count']),
                                         key=lambda i: -i[1])], 'crm.lead'))
        utc = self.env['industry360.vehicle.overview']._i360_utc
        day = fields.Date.context_today(self)
        ages = []
        for low, high in PIPELINE_AGES:
            domain = pending + [('create_date', '<', fields.Datetime.to_string(utc(day - timedelta(days=low - 1))))]
            if high is not None:
                domain.append(('create_date', '>=', fields.Datetime.to_string(utc(day - timedelta(days=high)))))
            value, number = Lead._read_group(domain, [], ['expected_revenue:sum', '__count'])[0]
            label = _('%(low)s to %(high)s days', low=low, high=high) if high is not None \
                else _('More than %s days', low - 1)
            ages.append((label, [number, self._i360_money(value)], number, domain))
        tables.append(self._i360_table('ages', _('Open leads by age'), [_('Leads'), _('Expected value')], ages,
                                       'crm.lead'))
        axis = self._i360_axis(ctx)
        everything = branch + [('active', 'in', (True, False))]
        bought = everything + [('order_ids.state', '=', 'sale')]
        charts = [self._i360_chart('leads', _('Leads by month'), axis, [
            (_('New leads'), self._i360_monthly(axis, 'crm.lead', everything, 'create_date'), 'main'),
            (_('Bought'), self._i360_monthly(axis, 'crm.lead', bought, 'create_date'), 'second')],
            'crm.lead', everything, 'create_date')]
        return {'tiles': tiles, 'tables': tables, 'charts': charts}

    # -- stock ------------------------------------------------------------------------------------
    @api.model
    def _i360_section_stock(self, ctx):
        Lot = self.env['stock.lot']
        ids = ctx['companies'].ids
        cars = [('is_vehicle', '=', True), ('i360_vm_company_id', 'in', ids)]
        in_stock = cars + [('i360_vm_stage', 'not in', ('delivered', 'incoming'))]
        pending = cars + [('i360_inspection_pending', '=', True)]
        pending_count = Lot.search_count(pending)
        tiles = [
            self._i360_tile('in_stock', _('Vehicles in stock'), Lot.search_count(in_stock), 'stock.lot', in_stock,
                            _('Now'), kind='kpi'),
            self._i360_tile('inspect', _('Waiting for receipt inspection'), pending_count, 'stock.lot', pending,
                            icon='fa-search', alert=pending_count)]
        MoveLine = self.env['stock.move.line']
        if MoveLine.has_access('read'):
            received = [('state', '=', 'done'), ('lot_id.is_vehicle', '=', True), ('company_id', 'in', ids),
                        ('location_id.usage', '=', 'supplier'), ('date', '>=', ctx['utc_from']),
                        ('date', '<', ctx['utc_to'])]
            old = self._i360_before(ctx)
            number = MoveLine.search_count(received)
            tiles.append(self._i360_tile('received', _('Received in the period'), number, 'stock.move.line', received,
                                         icon='fa-download', kind='kpi', now=number, before=MoveLine.search_count(
                                             received[:4] + [('date', '>=', old['utc_from']),
                                                             ('date', '<', old['utc_to'])])))
        tiles.append(self._i360_handed_tile(ctx))
        transfers = [('i360_internal_transfer', '=', True), ('state', '=', 'sale'), ('company_id', 'in', ids),
                     ('date_order', '>=', ctx['utc_from']), ('date_order', '<', ctx['utc_to'])]
        if self.env['sale.order'].has_access('read'):
            tiles.append(self._i360_tile('transfers', _('Branch transfers in the period'),
                                         self.env['sale.order'].search_count(transfers), 'sale.order', transfers,
                                         icon='fa-exchange'))
        Purchase = self.env['purchase.order.line']
        if Purchase.has_access('read'):
            coming = [('i360_qty_on_the_way', '>', 0), ('company_id', 'in', ids)]
            quantity = sum(Purchase.search(coming).mapped('i360_qty_on_the_way'))
            tiles.append(self._i360_tile('coming', _('On the way from suppliers'), '%d' % quantity,
                                         'purchase.order.line', coming, icon='fa-ship', kind='kpi'))
        stage_labels = dict(Lot._fields['i360_vm_stage']._description_selection(self.env))
        stages = [key for key in stage_labels if key not in ('delivered', 'incoming')]
        matrix = defaultdict(dict)
        for company, stage, count in Lot._read_group(in_stock, ['i360_vm_company_id', 'i360_vm_stage'], ['__count']):
            matrix[company][stage] = count
        # A demo car is in stock but not offered for sale: it has its own status here.
        demo = in_stock + [('i360_vm_stage', '=', 'available'), ('i360_is_demo_car', '=', True)]
        stage_labels['demo'] = _('Demo car')
        for company, count in Lot._read_group(demo, ['i360_vm_company_id'], ['__count']):
            matrix[company]['demo'] = count
            matrix[company]['available'] -= count
        if any(row.get('demo') for row in matrix.values()):
            stages.insert(stages.index('available') + 1, 'demo')
        for_sale = in_stock + [('i360_vm_stage', '=', 'available'), ('i360_is_demo_car', '=', False)]
        stage_domains = {'demo': demo, 'available': for_sale}
        tables = [self._i360_table('branch', _('By branch and status'), [stage_labels[s] for s in stages] + [_('Total')], [
            (company.display_name, [row.get(s, 0) for s in stages] + [sum(row.values())], sum(row.values()),
             in_stock + [('i360_vm_company_id', '=', company.id)]) for company, row in matrix.items()], 'stock.lot', main=-1)]
        by_stage = {stage: sum(row.get(stage, 0) for row in matrix.values()) for stage in stages}
        tables.append(self._i360_table('stage', _('Stock by status'), [_('Vehicles')], [
            (stage_labels[stage], [number], number, stage_domains.get(stage) or in_stock + [('i360_vm_stage', '=', stage)])
            for stage, number in by_stage.items() if number], 'stock.lot', 'share'))
        tables.append(self._i360_table('location', _('By location'), [_('Vehicles')], [
            (location.display_name, [count], count, in_stock + [('i360_vm_location_id', '=', location.id)])
            for location, count in sorted(Lot._read_group(in_stock, ['i360_vm_location_id'], ['__count']),
                                          key=lambda i: -i[1])], 'stock.lot'))
        free = dict(Lot._read_group(for_sale, ['i360_spec_tmpl_id'], ['__count']))
        tables.append(self._i360_table('model', _('By model'), [_('In stock'), _('Available')], [
            (tmpl.display_name, [count, free.get(tmpl, 0)], count, in_stock + [('i360_spec_tmpl_id', '=', tmpl.id)])
            for tmpl, count in sorted(Lot._read_group(in_stock, ['i360_spec_tmpl_id'], ['__count']),
                                      key=lambda i: -i[1])], 'stock.lot'))
        buckets = dict(Lot._fields['i360_age_bucket']._description_selection(self.env))
        aged = in_stock + [('i360_age_bucket', '!=', False)]
        measures = ['__count'] + (['i360_age_cost:sum'] if ctx['manager'] else [])
        ages = {row[0]: row[1:] for row in Lot._read_group(aged, ['i360_age_bucket'], measures)}
        tables.append(self._i360_table(
            'age', _('By age in days'), [_('Vehicles')] + ([_('Stock at cost')] if ctx['manager'] else []), [
                (label, [ages[key][0]] + ([self._i360_money(ages[key][1])] if ctx['manager'] else []), ages[key][0],
                 in_stock + [('i360_age_bucket', '=', key)]) for key, label in buckets.items() if key in ages],
            'stock.lot'))
        axis = self._i360_axis(ctx)
        given = [('state', '=', 'done'), ('company_id', 'in', ids)]
        series = [(_('Handed over'), self._i360_monthly(axis, 'industry360.vehicle.handover', given, 'handover_datetime'),
                   'main')]
        if MoveLine.has_access('read'):
            series.append((_('Received'), self._i360_monthly(axis, 'stock.move.line', received[:4], 'date'), 'second'))
        charts = [self._i360_chart('flow', _('Vehicles in and out by month'), axis, series,
                                   'industry360.vehicle.handover', given, 'handover_datetime')]
        return {'tiles': tiles, 'tables': tables, 'charts': charts}
