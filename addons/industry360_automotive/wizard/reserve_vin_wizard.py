from odoo import _, api, fields, models
from odoo.exceptions import UserError


class ReserveVinWizard(models.TransientModel):
    _name = 'industry360.reserve.vin.wizard'
    _description = 'Reserve a VIN for a Sales Order Line'

    sale_line_id = fields.Many2one('sale.order.line', required=True, readonly=True)
    sale_order_id = fields.Many2one(related='sale_line_id.order_id')
    product_id = fields.Many2one(related='sale_line_id.product_id')
    warehouse_id = fields.Many2one(related='sale_line_id.order_id.warehouse_id')
    available_lot_ids = fields.Many2many('stock.lot', compute='_compute_available_lot_ids')
    lot_id = fields.Many2one(
        'stock.lot', string='VIN', required=True, domain="[('id', 'in', available_lot_ids)]")
    date_expiry = fields.Datetime(
        string='Expires On', required=True,
        default=lambda self: self.env['industry360.vehicle.reservation']._default_date_expiry())

    @api.depends('sale_line_id')
    def _compute_available_lot_ids(self):
        for wizard in self:
            wizard.available_lot_ids = wizard._i360_available_lots()

    def _i360_available_lots(self):
        """Available vehicles of the line's variant with stock in the order's warehouse."""
        self.ensure_one()
        line = self.sale_line_id
        if not line:
            return self.env['stock.lot']
        domain = [
            ('product_id', '=', line.product_id.id),
            ('is_vehicle', '=', True),
            ('commercial_state', '=', 'available'),
            ('quant_ids.quantity', '>', 0),
            ('quant_ids.location_id.usage', '=', 'internal'),
        ]
        warehouse = line.order_id.warehouse_id
        if warehouse:
            domain.append(('quant_ids.location_id', 'child_of', warehouse.view_location_id.id))
        return self.env['stock.lot'].sudo().search(domain)

    def action_confirm(self):
        self.ensure_one()
        if self.lot_id not in self._i360_available_lots():
            raise UserError(_(
                'Vehicle %s is not available in the warehouse of this order.', self.lot_id.name))
        line = self.sale_line_id
        reservation = self.env['industry360.vehicle.reservation'].create({
            'lot_id': self.lot_id.id,
            'partner_id': line.order_id.partner_id.id,
            'sale_order_id': line.order_id.id,
            'sale_line_id': line.id,
            'user_id': line.order_id.user_id.id or self.env.user.id,
            'date_expiry': self.date_expiry,
        })
        reservation.action_reserve()
        return {'type': 'ir.actions.act_window_close'}
