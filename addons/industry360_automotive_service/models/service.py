from odoo import _, api, fields, models
from odoo.exceptions import UserError


class ResCompany(models.Model):
    _inherit = 'res.company'

    i360_repair_parts_enabled = fields.Boolean(
        string='Consume Parts on Vehicle Repairs', default=False,
        help='Off until the DMS decision: the DMS executes repairs and owns spare-parts quantities, '
             'so vehicle repair orders in Odoo do not consume parts stock.')


class ResConfigSettings(models.TransientModel):
    _inherit = 'res.config.settings'

    group_i360_vehicle_repairs = fields.Boolean(
        string='Vehicle Repairs in Odoo', implied_group='industry360_automotive_service.group_vehicle_repairs')
    i360_repair_parts_enabled = fields.Boolean(
        related='company_id.i360_repair_parts_enabled', readonly=False)


class RepairOrder(models.Model):
    _inherit = 'repair.order'

    i360_is_vehicle = fields.Boolean(related='product_id.is_vehicle', string='Vehicle Repair')

    @api.model
    def _i360_vehicle_warehouse(self, lot):
        quant = lot.sudo().quant_ids.filtered(
            lambda q: q.quantity > 0 and q.location_id.usage == 'internal')[:1]
        return quant.location_id.warehouse_id

    @api.model_create_multi
    def create(self, vals_list):
        # A vehicle's repair uses the repair operation type of the warehouse (branch) where it is.
        enabled = self.env['res.groups']._is_feature_enabled('industry360_automotive_service.group_vehicle_repairs')
        for vals in vals_list:
            lot = self.env['stock.lot'].browse(vals.get('lot_id'))
            if lot.is_vehicle and not enabled:
                raise UserError(_('Vehicle repairs are created and managed in the DMS, not in Odoo.'))
            if lot and lot.is_vehicle and not vals.get('picking_type_id'):
                warehouse = self._i360_vehicle_warehouse(lot)
                if warehouse.repair_type_id:
                    vals['picking_type_id'] = warehouse.repair_type_id.id
                    vals.setdefault('company_id', warehouse.company_id.id)
                    vals.setdefault('product_id', lot.product_id.id)
        return super().create(vals_list)


class StockMove(models.Model):
    _inherit = 'stock.move'

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            repair = self.env['repair.order'].browse(vals.get('repair_id'))
            if repair and repair.product_id.is_vehicle and vals.get('repair_line_type') in ('add', 'recycle') \
                    and not repair.company_id.i360_repair_parts_enabled:
                raise UserError(_(
                    'Spare parts are not consumed on vehicle repairs in Odoo: the DMS executes the repair '
                    'and owns parts quantities (pending decision). Record the work only.'))
        return super().create(vals_list)


BRANCH_TEAMS = [
    ('team_logistics_khobar', 'Logistics - Al Khobar', 'الخدمات اللوجستية - الخبر',
     'industry360_tasneem_setup.company_branch_khobar'),
    ('team_logistics_ahsa', 'Logistics - Al Ahsa', 'الخدمات اللوجستية - الأحساء',
     'industry360_tasneem_setup.company_branch_ahsa'),
]


class HelpdeskTeam(models.Model):
    _inherit = 'helpdesk.team'

    @api.model
    def _i360_setup_service_teams(self):
        """Branch logistics teams (only where the Tasneem branch companies exist), with Odoo's
        default stages, and their Arabic names when Arabic is active. Idempotent."""
        arabic = self.env['res.lang']._lang_get('ar_001')
        # An earlier build created its own "Customer Care" team next to Odoo's default one:
        # remove that duplicate when it has no tickets (Odoo's team stays).
        old = self.env.ref('industry360_automotive_service.team_customer_care', raise_if_not_found=False)
        default = self.env.ref('helpdesk.helpdesk_team1', raise_if_not_found=False)
        if old and default and old != default and not self.env['helpdesk.ticket'].sudo().with_context(
                active_test=False).search_count([('team_id', '=', old.id)]):
            old.sudo().unlink()
        for xmlid, name, name_ar, company_xmlid in BRANCH_TEAMS:
            company = self.env.ref(company_xmlid, raise_if_not_found=False)
            if not company:
                continue
            team = self.env.ref(f'industry360_automotive_service.{xmlid}', raise_if_not_found=False)
            if not team:
                team = self.sudo().with_company(company).create({'name': name, 'company_id': company.id})
                self.env['ir.model.data']._update_xmlids([{
                    'xml_id': f'industry360_automotive_service.{xmlid}', 'record': team, 'noupdate': True}])
            if arabic:
                team.sudo().with_context(lang='ar_001').name = name_ar
        return True


class HelpdeskTicket(models.Model):
    _inherit = 'helpdesk.ticket'

    i360_lot_id = fields.Many2one(
        'stock.lot', string='Vehicle (VIN)', index='btree_not_null', domain="[('is_vehicle', '=', True)]")
    i360_sale_order_id = fields.Many2one('sale.order', string='Sales Order', index='btree_not_null')


class StockLot(models.Model):
    _inherit = 'stock.lot'

    i360_repair_count = fields.Integer(string='Repairs', compute='_compute_i360_service_counts')
    i360_ticket_count = fields.Integer(string='Tickets', compute='_compute_i360_service_counts')

    def _compute_i360_service_counts(self):
        Repair = self.env['repair.order']
        Ticket = self.env['helpdesk.ticket']
        for lot in self:
            lot.i360_repair_count = Repair.search_count([('lot_id', '=', lot.id)]) if lot.id else 0
            lot.i360_ticket_count = Ticket.search_count([('i360_lot_id', '=', lot.id)]) if lot.id else 0

    def action_i360_view_repairs(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window', 'name': _('Repairs'), 'res_model': 'repair.order',
            'view_mode': 'list,form', 'domain': [('lot_id', '=', self.id)],
            'context': {'default_lot_id': self.id, 'default_product_id': self.product_id.id},
        }

    def action_i360_view_tickets(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window', 'name': _('Tickets'), 'res_model': 'helpdesk.ticket',
            'view_mode': 'list,form', 'domain': [('i360_lot_id', '=', self.id)],
            'context': {'default_i360_lot_id': self.id},
        }
