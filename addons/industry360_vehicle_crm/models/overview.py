from datetime import datetime, time

import pytz

from odoo import _, api, fields, models

from odoo.addons.industry360_vehicle_deals.models.res_company import MANAGER_GROUP


class VehicleOverview(models.AbstractModel):
    _name = 'industry360.vehicle.overview'
    _description = 'Vehicle Management Overview'

    @api.model
    def _i360_utc(self, day):
        tz = pytz.timezone(self.env.context.get('tz') or self.env.user.tz or 'UTC')
        local = tz.localize(datetime.combine(day, time.min))
        return local.astimezone(pytz.utc).replace(tzinfo=None)

    @api.model
    def get_overview(self):
        """All figures of the Overview home screen, in one call, with the user's own rights and
        allowed branches (record rules apply: no sudo). Each tile carries the domain of its list."""
        companies = self.env.companies
        is_manager = self.env.user.has_group(MANAGER_GROUP)
        Lot, SO = self.env['stock.lot'], self.env['sale.order']
        # Vehicles in stock always have a branch (the company of their location).
        branch = [('i360_vm_company_id', 'in', companies.ids)]
        # Used cars count too, as on the other dashboards, so that a figure is the same wherever it is shown.
        new_cars = [('is_vehicle', '=', True)] + branch
        today = fields.Date.context_today(self)
        # Month and day boundaries in the user's time zone, as UTC for the search (v0.8.1).
        month_start = self._i360_utc(today.replace(day=1))
        day_start = self._i360_utc(today)
        tiles = []

        def tile(key, label, model, domain, count=None, group=None, value=None, icon='fa-car', amount=None):
            if not self.env[model].has_access('read'):
                return
            tiles.append({'key': key, 'label': label, 'model': model, 'domain': domain, 'icon': icon,
                          'count': self.env[model].search_count(domain) if count is None else count,
                          'group': group or [], 'value': value, 'amount': amount})

        available = new_cars + [('i360_vm_stage', '=', 'available'), ('i360_is_demo_car', '=', False)]
        by_model = Lot._read_group(available, ['i360_spec_tmpl_id'], ['__count'])
        tile('available', _('Available for sale'), 'stock.lot', available,
             group=[{'label': tmpl.display_name or _('Other'), 'count': count,
                     'domain': available + [('i360_spec_tmpl_id', '=', tmpl.id)]} for tmpl, count in by_model],
             icon='fa-check-circle')
        tile('reserved', _('Reserved'), 'stock.lot', new_cars + [('i360_vm_stage', '=', 'reserved')], icon='fa-lock')
        tile('ready', _('Ready for handover'), 'stock.lot', new_cars + [('i360_vm_stage', '=', 'ready')], icon='fa-flag')
        delivered = [('state', '=', 'done'), ('handover_datetime', '>=', month_start),
                     ('company_id', 'in', companies.ids)]
        tile('delivered_month', _('Deliveries this month'), 'industry360.vehicle.handover', delivered, icon='fa-key')
        deposits = [('company_id', 'in', companies.ids)]
        tile('open_deposits', _('Open deposits'), 'industry360.vehicle.deposit',
             deposits + [('state', 'in', ('received', 'partial'))], icon='fa-money')
        tile('decision_deposits', _('Deposits needing a decision'), 'industry360.vehicle.deposit',
             deposits + [('state', '=', 'decision')], icon='fa-exclamation-triangle')
        deals = [('i360_has_vehicle', '=', True), ('i360_internal_transfer', '=', False), ('state', '!=', 'cancel'),
                 ('company_id', 'in', companies.ids)]
        counts = dict(SO._read_group(deals, ['i360_deal_stage'], ['__count'])) if SO.has_access('read') else {}
        tile('deals', _('Deals by stage'), 'sale.order', deals, count=sum(counts.values()),
             group=[{'label': label, 'count': counts.get(key, 0), 'domain': deals + [('i360_deal_stage', '=', key)]}
                    for key, label in SO._fields['i360_deal_stage']._description_selection(self.env)
                    if key != 'cancel'], icon='fa-handshake-o')
        tile('disc_pending', _('Discount approvals pending'), 'sale.order',
             deals + [('i360_disc_state', '=', 'requested')], icon='fa-percent')
        drives = [('company_id', 'in', companies.ids), ('date_start', '>=', day_start),
                  ('date_start', '<', fields.Datetime.add(day_start, days=1)), ('state', '!=', 'cancelled')]
        tile('drives_today', _('Test drives today'), 'industry360.test.drive', drives, icon='fa-road')
        if self.env.user.has_group('industry360_vehicle_deals.group_used_cars'):
            tile('tradeins', _('Trade-ins in evaluation'), 'industry360.vehicle.tradein',
                 [('company_id', 'in', companies.ids), ('state', 'in', ('draft', 'evaluated'))], icon='fa-exchange')
        tile('cancel_pending', _('Cancellations waiting for approval'), 'sale.order',
             deals + [('i360_cancel_state', '=', 'requested')], icon='fa-ban')
        tile('to_inspect', _('Waiting for receipt inspection'), 'stock.lot',
             new_cars + [('i360_inspection_pending', '=', True)], icon='fa-search')
        aged = new_cars + [('i360_age_days', '>', 90)]
        tile('aged', _('Over 90 days in stock'), 'stock.lot', aged, icon='fa-hourglass-half')
        if is_manager:
            in_stock = new_cars + [('i360_age_bucket', '!=', False)]
            cost = sum(Lot.search(in_stock).mapped('i360_age_cost'))
            currency = self.env.company.currency_id
            tile('cost', _('Stock at cost'), 'stock.lot', in_stock, value=currency.format(cost),
                 amount=cost, icon='fa-bar-chart')
        return {'tiles': tiles, 'is_manager': is_manager, 'companies': companies.mapped('name'),
                'generated': fields.Datetime.to_string(fields.Datetime.now())}
