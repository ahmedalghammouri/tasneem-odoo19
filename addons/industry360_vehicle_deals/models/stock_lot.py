from odoo import api, fields, models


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
