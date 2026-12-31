from odoo import _, api, fields, models
from odoo.exceptions import UserError

from odoo.addons.industry360_automotive.models.customer_identity import phone_key


class CrmLead(models.Model):
    _inherit = 'crm.lead'

    i360_interest_tmpl_id = fields.Many2one(
        'product.template', string='Model of Interest', tracking=True,
        domain="[('is_vehicle', '=', True), ('i360_is_used', '=', False)]")
    i360_interest_product_id = fields.Many2one(
        'product.product', string='Spec of Interest', tracking=True,
        domain="[('product_tmpl_id', '=', i360_interest_tmpl_id)]")
    i360_payment_pref = fields.Selection([('cash', 'Cash'), ('finance', 'Finance')], string='Payment Preference',
                                         tracking=True)
    i360_budget = fields.Monetary(string='Budget', currency_field='company_currency')
    i360_has_tradein = fields.Boolean(string='Has a Trade-in')
    i360_branch_id = fields.Many2one('res.company', string='Preferred Branch', tracking=True)
    i360_test_drive_ids = fields.One2many('industry360.test.drive', 'lead_id', string='Test Drives')
    i360_test_drive_count = fields.Integer(compute='_compute_i360_counts')
    i360_tradein_count = fields.Integer(compute='_compute_i360_counts')
    i360_deal_count = fields.Integer(string='Deals', compute='_compute_i360_deal_stats', store=True)
    i360_converted = fields.Boolean(string='Converted to a Deal', compute='_compute_i360_deal_stats', store=True)

    @api.onchange('i360_interest_tmpl_id')
    def _onchange_i360_interest_tmpl(self):
        if self.i360_interest_product_id.product_tmpl_id != self.i360_interest_tmpl_id:
            self.i360_interest_product_id = False

    @api.depends('order_ids.state', 'order_ids.i360_has_vehicle')
    def _compute_i360_deal_stats(self):
        for lead in self:
            deals = lead.order_ids.filtered(lambda o: o.i360_has_vehicle and o.state != 'cancel')
            lead.i360_deal_count = len(deals)
            lead.i360_converted = bool(deals)

    def _compute_i360_counts(self):
        Tradein = self.env['industry360.vehicle.tradein']
        for lead in self:
            lead.i360_test_drive_count = len(lead.i360_test_drive_ids)
            lead.i360_tradein_count = Tradein.search_count([('i360_lead_id', '=', lead.id)]) if lead.id else 0

    def _find_matching_partner(self):
        """T-203: a registered phone number is the same customer, also when the email differs or is missing."""
        partner = super()._find_matching_partner()
        if not partner and self.phone:
            partner = self.env['res.partner']._i360_find_by_identity(i360_phone_key=phone_key(self.phone))[0]
        return partner

    def _i360_customer(self):
        self.ensure_one()
        if not self.partner_id:
            self.partner_id = self._find_matching_partner()
        if not self.partner_id:
            self._handle_partner_assignment(create_missing=True)
        if not self.partner_id:
            raise UserError(_('Set the customer of the lead first.'))
        return self.partner_id

    def _i360_branch(self):
        return self.i360_branch_id or self.company_id or self.env.company

    def action_i360_book_test_drive(self):
        self.ensure_one()
        return {'type': 'ir.actions.act_window', 'name': _('Book Test Drive'), 'res_model': 'industry360.test.drive',
                'view_mode': 'form', 'target': 'current',
                'context': {'default_lead_id': self.id, 'default_partner_id': self._i360_customer().id,
                            'default_user_id': (self.user_id or self.env.user).id,
                            'default_company_id': self._i360_branch().id,
                            'i360_interest_product_id': self.i360_interest_product_id.id}}

    def action_i360_new_deal(self):
        self.ensure_one()
        if not (self.i360_interest_product_id or self.i360_interest_tmpl_id):
            raise UserError(_('Choose the model (and if known the spec) of interest first.'))
        return {'type': 'ir.actions.act_window', 'name': _('New Deal'), 'res_model': 'industry360.new.deal.wizard',
                'view_mode': 'form', 'target': 'new', 'context': {'default_lead_id': self.id}}

    def action_i360_tradein_evaluation(self):
        self.ensure_one()
        return {'type': 'ir.actions.act_window', 'name': _('Trade-in Evaluation'),
                'res_model': 'industry360.vehicle.tradein', 'view_mode': 'form', 'target': 'current',
                'context': {'default_partner_id': self._i360_customer().id, 'default_i360_lead_id': self.id,
                            'default_company_id': self._i360_branch().id}}

    def action_i360_view_test_drives(self):
        self.ensure_one()
        return {'type': 'ir.actions.act_window', 'name': _('Test Drives'), 'res_model': 'industry360.test.drive',
                'view_mode': 'list,form', 'domain': [('lead_id', '=', self.id)]}

    def action_i360_view_tradeins(self):
        self.ensure_one()
        return {'type': 'ir.actions.act_window', 'name': _('Trade-ins'), 'res_model': 'industry360.vehicle.tradein',
                'view_mode': 'list,form', 'domain': [('i360_lead_id', '=', self.id)]}


class VehicleTradein(models.Model):
    _inherit = 'industry360.vehicle.tradein'

    i360_lead_id = fields.Many2one('crm.lead', string='Lead', index='btree_not_null')


class SaleOrder(models.Model):
    _inherit = 'sale.order'

    @api.model
    def _i360_suggest_lots(self, product, company):
        """Available new VINs of a spec in a branch, oldest in stock first (VIN suggestions)."""
        domain = [('is_vehicle', '=', True), ('commercial_state', '=', 'available'), ('i360_is_demo_car', '=', False),
                  ('i360_is_used', '=', False), ('i360_vm_company_id', '=', company.id)]
        if product._name == 'product.template':
            domain.append(('product_id.product_tmpl_id', '=', product.id))
        else:
            domain.append(('product_id', '=', product.id))
        return self.env['stock.lot'].search(domain, order='i360_vm_in_stock_since asc, id asc')
