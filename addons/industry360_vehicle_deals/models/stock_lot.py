from odoo import _, api, fields, models
from odoo.exceptions import AccessError, UserError


class StockLot(models.Model):
    _inherit = 'stock.lot'

    i360_is_used = fields.Boolean(related='product_id.product_tmpl_id.i360_is_used', store=True, string='Used Car')
    i360_fitted_accessory_ids = fields.One2many('industry360.vehicle.fitted.accessory', 'lot_id',
                                                string='Accessories Fitted')
    i360_tradein_id = fields.Many2one('industry360.vehicle.tradein', string='Trade-in',
                                      compute='_compute_i360_tradein_id')
    # Dealer fields recorded at handover (HND-02).
    i360_plate = fields.Char(string='Plate Number', readonly=True, copy=False)
    i360_istimara_number = fields.Char(string='Istimara Number', readonly=True, copy=False)
    i360_istimara_expiry = fields.Date(string='Istimara Expiry', readonly=True, copy=False)
    i360_insurer_id = fields.Many2one('res.partner', string='Insurer', readonly=True, copy=False)
    i360_policy_number = fields.Char(string='Insurance Policy Number', readonly=True, copy=False)
    i360_policy_expiry = fields.Date(string='Policy Expiry', readonly=True, copy=False)
    i360_delivery_odometer = fields.Integer(string='Odometer at Delivery (km)', readonly=True, copy=False)
    i360_keys_delivered = fields.Integer(string='Keys Handed Over', readonly=True, copy=False)
    i360_warranty_start = fields.Date(string='Warranty Start', readonly=True, copy=False,
                                      help='The delivery date (handover).')

    # v0.8.1: a used car has no sale price after intake until a Vehicle Manager sets one.
    i360_used_price = fields.Float(related='product_id.lst_price', readonly=False, string='Used Car Sale Price',
                                   groups='industry360_automotive.group_vehicle_manager')
    i360_price_not_set = fields.Boolean(compute='_compute_i360_price_not_set', string='Price not Set')

    @api.depends('product_id.lst_price', 'i360_is_used')
    def _compute_i360_price_not_set(self):
        for lot in self:
            lot.i360_price_not_set = bool(lot.i360_is_used and not lot.sudo().product_id.lst_price)

    def write(self, vals):
        if 'i360_used_price' in vals:
            # The used-car price is set by a Vehicle Manager on the vehicle (field restricted to that group);
            # it is stored on the used-car variant, which managers cannot edit directly.
            if not self.env.su and not self.env.user.has_group('industry360_automotive.group_vehicle_manager'):
                raise AccessError(_('Only a Vehicle Manager can set the sale price of a used car.'))
            vals = dict(vals)
            price = vals.pop('i360_used_price')
            for lot in self:
                if not lot.i360_is_used:
                    raise UserError(_('Only a used car takes its sale price here.'))
                lot.product_id.sudo().lst_price = price
            if not vals:
                return True
        return super().write(vals)

    def _compute_i360_tradein_id(self):
        Tradein = self.env['industry360.vehicle.tradein']
        for lot in self:
            lot.i360_tradein_id = Tradein.search([('lot_id', '=', lot.id)], limit=1) if lot.id else Tradein

    def _i360_handover_gate_errors(self):
        errors = super()._i360_handover_gate_errors()
        order = self._i360_sale_reservation().sale_order_id
        if order:
            errors += order._i360_ready_gate_errors()
        return errors

    @api.model
    def _i360_vm_kanban_domain(self):
        return [('i360_is_used', '=', False)]
