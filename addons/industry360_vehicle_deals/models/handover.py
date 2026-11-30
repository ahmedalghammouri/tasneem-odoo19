from odoo import _, fields, models
from odoo.exceptions import UserError


class VehicleHandover(models.Model):
    _inherit = 'industry360.vehicle.handover'

    i360_plate = fields.Char(string='Plate Number')
    i360_istimara_number = fields.Char(string='Istimara Number')
    i360_istimara_expiry = fields.Date(string='Istimara Expiry')
    i360_insurer_id = fields.Many2one('res.partner', string='Insurer')
    i360_policy_number = fields.Char(string='Insurance Policy Number')
    i360_policy_expiry = fields.Date(string='Policy Expiry')
    i360_warranty_start = fields.Date(string='Warranty Start', related='lot_id.i360_warranty_start')
    i360_checklist_line_ids = fields.One2many(related='sale_order_id.i360_handover_line_ids',
                                              string='Handover Checklist', readonly=False)
    i360_fitted_accessories = fields.Char(string='Fitted Accessories', compute='_compute_i360_fitted_accessories')

    def _compute_i360_fitted_accessories(self):
        for handover in self:
            order = handover.sale_order_id
            lines = order._i360_fitted_accessory_lines() if order else order
            handover.i360_fitted_accessories = ', '.join(lines.mapped('product_id.display_name')) if lines else ''

    def action_validate(self):
        self.ensure_one()
        order = self.sale_order_id
        if order:
            errors = order._i360_handover_gate_errors()
            if errors:
                raise UserError(_(
                    'The vehicle cannot be handed over yet:\n%(errors)s\nA Vehicle Manager can override the '
                    'handover checklist with a reason.', errors='\n'.join('- %s' % e for e in errors)))
        res = super().action_validate()
        self.lot_id.sudo().write({
            'i360_plate': self.i360_plate, 'i360_istimara_number': self.i360_istimara_number,
            'i360_istimara_expiry': self.i360_istimara_expiry, 'i360_insurer_id': self.i360_insurer_id.id,
            'i360_policy_number': self.i360_policy_number, 'i360_policy_expiry': self.i360_policy_expiry,
            'i360_delivery_odometer': self.odometer, 'i360_keys_delivered': self.keys_count,
            'i360_warranty_start': fields.Datetime.context_timestamp(self, self.handover_datetime).date(),
        })
        return res
