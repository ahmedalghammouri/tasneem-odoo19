from datetime import timedelta

from odoo import _, api, fields, models

from odoo.addons.industry360_vehicle_deals.models.res_company import GM_GROUP

FINANCE_GROUPS = ('account.group_account_invoice', 'account.group_account_readonly')
AGES = ((0, 30), (31, 60), (61, 90), (91, None))


class VehicleDashboard(models.AbstractModel):
    """T-315: Finance dashboard, and the Management dashboard comparing the branches on one screen."""
    _inherit = 'industry360.vehicle.dashboard'

    @api.model
    def _i360_sections(self):
        sections = super()._i360_sections()
        user = self.env.user
        if any(user.has_group(group) for group in FINANCE_GROUPS):
            sections.append(('finance', _('Finance')))
        if user.has_group(GM_GROUP):
            sections.insert(bool(sections), ('management', _('Management')))
        return sections

    # -- shared figures -------------------------------------------------------------------------
    @api.model
    def _i360_day_domain(self, ctx, field):
        return [(field, '>=', fields.Date.to_string(ctx['from'])), (field, '<=', fields.Date.to_string(ctx['to']))]

    @api.model
    def _i360_receivable_domain(self, ids, account_type='asset_receivable'):
        return [('account_id.account_type', '=', account_type), ('account_id.non_trade', '=', False),
                ('parent_state', '=', 'posted'), ('reconciled', '=', False), ('company_id', 'in', ids)]

    @api.model
    def _i360_collected_domain(self, ctx):
        return [('payment_type', '=', 'inbound'), ('partner_type', '=', 'customer'),
                ('state', 'in', ('in_process', 'paid')), ('company_id', 'in', ctx['companies'].ids)] + \
            self._i360_day_domain(ctx, 'date')

    @api.model
    def _i360_margin_domain(self, ctx):
        return [('company_id', 'in', ctx['companies'].ids)] + self._i360_day_domain(ctx, 'invoice_date')

    @api.model
    def _i360_bank_rows(self, companies):
        """[(journal, balance)] of the bank and cash journals of the branches."""
        journals = self.env['account.journal'].search([('type', 'in', ('bank', 'cash')), ('company_id', 'in', companies.ids)])
        balances = dict(self.env['account.move.line']._read_group(
            [('account_id', 'in', journals.default_account_id.ids), ('journal_id', 'in', journals.ids),
             ('parent_state', '=', 'posted')], ['journal_id'], ['balance:sum']))
        # Entries on the bank account from other journals (opening balance) count too.
        for journal in journals:
            others = [('account_id', '=', journal.default_account_id.id), ('journal_id', '!=', journal.id),
                      ('parent_state', '=', 'posted'), ('company_id', '=', journal.company_id.id)]
            balances[journal] = (balances.get(journal) or 0.0) + (
                self.env['account.move.line']._read_group(others, [], ['balance:sum'])[0][0] or 0.0)
        return [(journal, balances[journal]) for journal in journals]

    # -- finance ----------------------------------------------------------------------------------
    @api.model
    def _i360_section_finance(self, ctx):
        Line, Payment, Move = self.env['account.move.line'], self.env['account.payment'], self.env['account.move']
        ids = ctx['companies'].ids
        today = fields.Date.context_today(self)
        collected = self._i360_collected_domain(ctx)
        paid = [('payment_type', '=', 'outbound'), ('state', 'in', ('in_process', 'paid')),
                ('company_id', 'in', ids)] + self._i360_day_domain(ctx, 'date')
        receivable = self._i360_receivable_domain(ids)
        overdue = receivable + [('date_maturity', '<', fields.Date.to_string(today))]
        payable = self._i360_receivable_domain(ids, 'liability_payable')
        banks = self._i360_bank_rows(ctx['companies'])
        bank_accounts = [('account_id', 'in', [journal.default_account_id.id for journal, _balance in banks]),
                         ('parent_state', '=', 'posted'), ('company_id', 'in', ids)]

        def total(model, domain, field):
            return model._read_group(domain, [], [field + ':sum'])[0][0] or 0.0

        old = self._i360_before(ctx)
        collected_now = total(Payment, collected, 'amount_company_currency_signed')
        paid_now = abs(total(Payment, paid, 'amount_company_currency_signed'))
        paid_old = [('payment_type', '=', 'outbound'), ('state', 'in', ('in_process', 'paid')),
                    ('company_id', 'in', ids)] + self._i360_day_domain(old, 'date')
        overdue_amount = total(Line, overdue, 'amount_residual')
        waiting = [('i360_fin_state', '=', 'requested'), ('state', '=', 'draft'), ('company_id', 'in', ids)]
        waiting_payments = Payment.search_count(waiting)
        waiting_moves = Move.search_count(waiting)
        tiles = [
            self._i360_tile('collected', _('Collected from customers'),
                            self._i360_money(collected_now), Payment._name, collected,
                            icon='fa-money', kind='kpi', now=collected_now, before=total(
                                Payment, self._i360_collected_domain(old), 'amount_company_currency_signed')),
            self._i360_tile('receivable', _('Owed by customers'),
                            self._i360_money(total(Line, receivable, 'amount_residual')), Line._name, receivable,
                            _('All periods'), 'fa-users', kind='kpi'),
            self._i360_tile('overdue', _('Overdue from customers'), self._i360_money(overdue_amount), Line._name,
                            overdue, _('All periods'), 'fa-exclamation-triangle', overdue_amount > 0),
            self._i360_tile('bank', _('Bank and cash balances'), self._i360_money(sum(b for _j, b in banks)),
                            Line._name, bank_accounts, _('Open payments not included'), 'fa-bank', kind='kpi'),
            self._i360_tile('paid', _('Paid to suppliers and customers'),
                            self._i360_money(paid_now), Payment._name, paid, icon='fa-sign-out', kind='kpi',
                            now=paid_now, before=abs(total(Payment, paid_old, 'amount_company_currency_signed')),
                            lower_is_better=True),
            self._i360_tile('payable', _('Owed to suppliers'),
                            self._i360_money(-total(Line, payable, 'amount_residual')), Line._name, payable,
                            _('All periods'), 'fa-truck'),
            self._i360_tile('pay_wait', _('Payments waiting for approval'), waiting_payments, Payment._name, waiting,
                            icon='fa-gavel', alert=waiting_payments),
            self._i360_tile('move_wait', _('Credit notes and entries waiting for approval'), waiting_moves, Move._name,
                            waiting, icon='fa-gavel', alert=waiting_moves),
        ]
        tiles += self._i360_einvoice_tiles(ids)

        ages = []
        for low, high in AGES:
            domain = overdue + [('date_maturity', '<=', fields.Date.to_string(today - timedelta(days=max(low, 1))))]
            if high is not None:
                domain.append(('date_maturity', '>=', fields.Date.to_string(today - timedelta(days=high))))
            amount, count = Line._read_group(domain, [], ['amount_residual:sum', '__count'])[0]
            label = _('%(low)s to %(high)s days', low=max(low, 1), high=high) if high else _('More than %s days', low - 1)
            ages.append((label, [count, self._i360_money(amount)], amount, domain))
        tables = [self._i360_table('ageing', _('Overdue from customers by age'), [_('Items'), _('Amount')], ages,
                                   Line._name, main=1)]
        bank_rows = [(journal.display_name, [journal.company_id.name, self._i360_money(balance)], balance,
                      [('account_id', '=', journal.default_account_id.id), ('company_id', '=', journal.company_id.id),
                       ('parent_state', '=', 'posted')]) for journal, balance in banks]
        tables.append(self._i360_table('banks', _('Bank and cash balances'), [_('Branch'), _('Balance')], bank_rows,
                                       Line._name, main=1))
        if self.env['industry360.vin.margin.report'].has_access('read'):
            tables.append(self._i360_margin_table(ctx, 'product_tmpl_id', _('Vehicle profitability by model')))
        axis = self._i360_axis(ctx)
        money_in = [d for d in collected if d[0] != 'date']
        money_out = [d for d in paid if d[0] != 'date']
        measure = 'amount_company_currency_signed:sum'
        charts = [self._i360_chart('cash', _('Collected and paid by month'), axis, [
            (_('Collected'), self._i360_monthly(axis, Payment._name, money_in, 'date', measure), 'main'),
            (_('Paid'), [abs(v) for v in self._i360_monthly(axis, Payment._name, money_out, 'date', measure)], 'second')],
            Payment._name, [('state', 'in', ('in_process', 'paid')), ('company_id', 'in', ids)], 'date', money=True)]
        return {'tiles': tiles, 'tables': tables, 'charts': charts}

    @api.model
    def _i360_einvoice_tiles(self, ids):
        """Status of the e-invoices, once the e-invoicing module is installed."""
        Move = self.env['account.move']
        if 'edi_state' not in Move._fields:
            return []
        base = [('company_id', 'in', ids), ('move_type', 'in', ('out_invoice', 'out_refund')), ('state', '=', 'posted')]
        to_send = base + [('edi_state', '=', 'to_send')]
        rejected = base + [('edi_document_ids.blocking_level', '=', 'error')]
        rejected_count = Move.search_count(rejected)
        return [self._i360_tile('edi', _('E-invoices waiting to be sent'), Move.search_count(to_send), Move._name,
                                to_send, _('All periods'), 'fa-paper-plane-o'),
                self._i360_tile('edi_error', _('E-invoices rejected'), rejected_count, Move._name, rejected,
                                _('All periods'), 'fa-ban', rejected_count)]

    @api.model
    def _i360_margin_table(self, ctx, field, title):
        Report = self.env['industry360.vin.margin.report']
        domain = self._i360_margin_domain(ctx)
        rows = []
        for record, count, revenue, cost in Report._read_group(domain, [field], ['__count', 'revenue:sum', 'cost:sum']):
            margin = (revenue or 0.0) - (cost or 0.0)
            rows.append((record.display_name, [count, self._i360_money(revenue), self._i360_money(margin),
                                               self._i360_pct(margin, revenue)],
                         margin, domain + [(field, '=', record.id)]))
        rows.sort(key=lambda row: -row[2])
        return self._i360_table('margin_' + field, title, [_('Vehicles'), _('Sales'), _('Profit'), _('Profit %')], rows,
                                Report._name, main=2)

    # -- management ---------------------------------------------------------------------------------
    @api.model
    def _i360_section_management(self, ctx):
        """The branches side by side: sales, profitability, stock and collections."""
        sales = self._i360_section_sales(ctx)
        wanted = ('units', 'amount', 'handed', 'approvals')
        tiles = [tile for tile in sales['tiles'] if tile['key'] in wanted]
        Report, Lot = self.env['industry360.vin.margin.report'], self.env['stock.lot']
        Payment, Line = self.env['account.payment'], self.env['account.move.line']
        margin_domain = self._i360_margin_domain(ctx)
        stock = [('is_vehicle', '=', True), ('i360_vm_company_id', 'in', ctx['companies'].ids),
                 ('i360_vm_stage', 'not in', ('delivered', 'incoming'))]
        old = stock + [('i360_age_days', '>', 90)]
        profit, revenue, stock_count, stock_value, collected, owed = {}, {}, {}, {}, {}, {}
        for company in ctx['companies']:
            one = dict(ctx, companies=company)
            data = Report._read_group(self._i360_margin_domain(one), [], ['revenue:sum', 'cost:sum'])[0]
            revenue[company], profit[company] = data[0] or 0.0, (data[0] or 0.0) - (data[1] or 0.0)
            lots = Lot.search(stock + [('i360_vm_company_id', '=', company.id)])
            stock_count[company] = len(lots)
            stock_value[company] = sum(lots.with_company(company).sudo().mapped('total_value'))
            collected[company] = Payment._read_group(
                self._i360_collected_domain(one), [], ['amount_company_currency_signed:sum'])[0][0] or 0.0
            owed[company] = Line._read_group(
                self._i360_receivable_domain(company.ids), [], ['amount_residual:sum'])[0][0] or 0.0
        total_profit, total_revenue = sum(profit.values()), sum(revenue.values())
        tiles.append(self._i360_tile('profit', _('Vehicle profit'), self._i360_money(total_profit), Report._name,
                                     margin_domain, self._i360_pct(total_profit, total_revenue), 'fa-line-chart', kind='kpi'))
        tiles.append(self._i360_tile('stock', _('Vehicles in stock'), sum(stock_count.values()), Lot._name, stock,
                                     self._i360_money(sum(stock_value.values())), 'fa-car', kind='kpi'))
        old_count = Lot.search_count(old)
        tiles.append(self._i360_tile('old', _('In stock more than 90 days'), old_count, Lot._name, old,
                                     icon='fa-clock-o', alert=old_count))
        tiles.append(self._i360_tile('collected', _('Collected from customers'),
                                     self._i360_money(sum(collected.values())), Payment._name,
                                     self._i360_collected_domain(ctx), icon='fa-money'))
        tiles.append(self._i360_tile('owed', _('Owed by customers'), self._i360_money(sum(owed.values())),
                                     Line._name, self._i360_receivable_domain(ctx['companies'].ids),
                                     _('All periods'), 'fa-users'))
        rows = [(company.name, [
            self._i360_money(revenue[company]), self._i360_money(profit[company]),
            self._i360_pct(profit[company], revenue[company]), stock_count[company],
            self._i360_money(stock_value[company]), self._i360_money(collected[company]),
            self._i360_money(owed[company])],
            revenue[company], self._i360_margin_domain(dict(ctx, companies=company))) for company in ctx['companies']]
        columns = [_('Sales'), _('Profit'), _('Profit %'), _('In stock'), _('Stock value'), _('Collected'), _('Owed')]
        tables = [self._i360_table('branches', _('Branches side by side'), columns, rows, Report._name, 'table')]
        tables += [table for table in sales['tables'] if table['key'] in ('branch', 'user')]
        tables.append(self._i360_margin_table(ctx, 'product_tmpl_id', _('Vehicle profitability by model')))
        axis = self._i360_axis(ctx)
        ever = [('company_id', 'in', ctx['companies'].ids)]
        profits = [(_('Sales'), self._i360_monthly(axis, Report._name, ever, 'invoice_date', 'revenue:sum'), 'main'),
                   (_('Profit'), self._i360_monthly(axis, Report._name, ever, 'invoice_date', 'deal_profit:sum'),
                    'second')]
        charts = [self._i360_chart('profit', _('Sales and profit by month'), axis, profits, Report._name, ever,
                                   'invoice_date', money=True)]
        return {'tiles': tiles, 'tables': tables, 'charts': charts}
