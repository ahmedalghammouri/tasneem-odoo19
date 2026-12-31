from odoo import _, api, fields, models
from odoo.exceptions import ValidationError

MANAGER_GROUP = 'industry360_automotive.group_vehicle_manager'
GM_GROUP = 'industry360_vehicle_deals.group_vehicle_general_manager'
EVALUATOR_GROUP = 'industry360_vehicle_deals.group_used_car_evaluator'


class ResCompany(models.Model):
    _inherit = 'res.company'

    @api.model
    def _i360_deals_upgrade_steps(self):
        """v0.8.1 upgrade steps, idempotent: handover numbers, v0.4 handover check boxes into the checklist,
        the owner's manual item code, Arabic of the seeded trade-in condition items."""
        manual = self.env.ref('industry360_vehicle_deals.checklist_hnd_manual', raise_if_not_found=False)
        if manual and not manual.code:
            manual.sudo().code = 'doc_owner_manual'
        Handover = self.env['industry360.vehicle.handover']
        Handover._i360_number_existing()
        Handover._i360_migrate_handover_documents()
        Condition = self.env['industry360.vehicle.tradein.condition'].sudo()
        from .tradein import DEFAULT_ITEMS
        langs = [code for code, _name in self.env['res.lang'].get_installed() if code != 'en_US']
        for term in DEFAULT_ITEMS:
            english = term._translate('en_US')
            for line in Condition.with_context(lang='en_US').search([('name', '=', english)]):
                for code in langs:
                    if line.with_context(lang=code).name == english:
                        line.with_context(i360_condition_translation=True).update_field_translations(
                            'name', {code: term._translate(code)})
        return True

    @api.model
    def _i360_enable_pricelists(self):
        """T-204: price lists on for everyone (as the Sales setting does), with a default list per company."""
        group = self.env.ref('product.group_product_pricelist')
        employees = self.env.ref('base.group_user').sudo()
        if group not in employees.all_implied_ids:
            employees.implied_ids = [(4, group.id)]
            self.env.registry.clear_cache('groups')
        self.sudo().search([])._activate_or_create_pricelists()
        return True

    i360_single_offer = fields.Boolean(
        string='One Offer per Deal', default=True,
        help='A vehicle deal takes one promotion or coupon. A second one on the same deal needs the General Manager. '
             'A manual discount on top of an offer follows the discount limits.')
    # SAL-01: with 0, every discount needs a Vehicle Manager.
    i360_disc_sales_pct = fields.Float(
        string='Salesperson Discount Limit (%)', default=0.0,
        help='A salesperson can confirm a deal without approval only within both salesperson limits. '
             '0 = no discount without approval.')
    i360_disc_sales_amount = fields.Monetary(
        string='Salesperson Discount Limit (SR)', currency_field='currency_id', default=0.0)
    i360_disc_manager_pct = fields.Float(
        string='Vehicle Manager Discount Limit (%)', default=0.0,
        help='Above this limit a General Manager approves. 0 = no upper limit.')
    i360_disc_manager_amount = fields.Monetary(
        string='Vehicle Manager Discount Limit (SR)', currency_field='currency_id', default=0.0)
    # Trade-ins.
    i360_tradein_gm_threshold = fields.Monetary(
        string='Trade-in General Manager Threshold', currency_field='currency_id', default=0.0,
        help='Trade-ins valued above this amount also need a General Manager. 0 = no second level.')
    i360_tradein_validity_days = fields.Integer(string='Trade-in Offer Validity (days)', default=7)
    i360_fr07_confirmed = fields.Boolean(
        string='Used-car Tax Treatment Confirmed (FR-07)',
        help='Set by the accountant once the trade-in accounting and used-car VAT treatment (FR-07) '
             'is decided. Until then deals selling a used car show a warning.')

    @api.constrains('i360_disc_sales_pct', 'i360_disc_manager_pct', 'i360_disc_sales_amount',
                    'i360_disc_manager_amount', 'i360_tradein_gm_threshold', 'i360_tradein_validity_days')
    def _check_i360_deal_limits(self):
        for company in self:
            if min(company.i360_disc_sales_pct, company.i360_disc_manager_pct, company.i360_disc_sales_amount,
                   company.i360_disc_manager_amount, company.i360_tradein_gm_threshold) < 0:
                raise ValidationError(_('Discount limits and thresholds cannot be negative.'))
            if company.i360_disc_sales_pct > 100 or company.i360_disc_manager_pct > 100:
                raise ValidationError(_('A discount limit in percent cannot exceed 100.'))
            if company.i360_tradein_validity_days < 1:
                raise ValidationError(_('The trade-in offer validity must be at least one day.'))


class ResConfigSettings(models.TransientModel):
    _inherit = 'res.config.settings'

    i360_single_offer = fields.Boolean(related='company_id.i360_single_offer', readonly=False)
    group_i360_used_cars = fields.Boolean(
        string='Trade-ins and Used Cars', implied_group='industry360_vehicle_deals.group_used_cars')

    i360_disc_sales_pct = fields.Float(related='company_id.i360_disc_sales_pct', readonly=False)
    i360_disc_sales_amount = fields.Monetary(related='company_id.i360_disc_sales_amount', readonly=False)
    i360_disc_manager_pct = fields.Float(related='company_id.i360_disc_manager_pct', readonly=False)
    i360_disc_manager_amount = fields.Monetary(related='company_id.i360_disc_manager_amount', readonly=False)
    i360_tradein_gm_threshold = fields.Monetary(related='company_id.i360_tradein_gm_threshold', readonly=False)
    i360_tradein_validity_days = fields.Integer(related='company_id.i360_tradein_validity_days', readonly=False)
    i360_fr07_confirmed = fields.Boolean(related='company_id.i360_fr07_confirmed', readonly=False)


class StockWarehouse(models.Model):
    _inherit = 'stock.warehouse'

    i360_accessories_location_id = fields.Many2one(
        'stock.location', string='Accessories Location', check_company=True,
        domain="[('usage', '=', 'internal'), ('company_id', '=', company_id)]",
        help='Accessories sold on a deal are delivered from this location.')
    i360_used_location_id = fields.Many2one(
        'stock.location', string='Used Cars Location', check_company=True,
        domain="[('usage', '=', 'internal'), ('company_id', '=', company_id)]",
        help='Trade-in vehicles are received into this location.')

    @api.model
    def _i360_deals_fill_locations(self):
        """Accessories: the existing 'Accessories' location under the warehouse stock, if any.
        Used Cars: created under the warehouse stock. Idempotent."""
        Location = self.env['stock.location'].sudo()
        for warehouse in self.sudo().search([]):
            vals = {}
            if not warehouse.i360_accessories_location_id:
                accessories = Location.search([
                    ('location_id', '=', warehouse.lot_stock_id.id), ('name', '=', 'Accessories')], limit=1)
                if accessories:
                    vals['i360_accessories_location_id'] = accessories.id
            if not warehouse.i360_used_location_id:
                used = Location.search([
                    ('location_id', '=', warehouse.lot_stock_id.id), ('name', '=', 'Used Cars')], limit=1)
                if not used:
                    used = Location.create({
                        'name': 'Used Cars', 'location_id': warehouse.lot_stock_id.id,
                        'usage': 'internal', 'company_id': warehouse.company_id.id})
                vals['i360_used_location_id'] = used.id
            if vals:
                warehouse.write(vals)
        return True

    @api.model_create_multi
    def create(self, vals_list):
        warehouses = super().create(vals_list)
        warehouses._i360_deals_fill_locations()
        return warehouses
