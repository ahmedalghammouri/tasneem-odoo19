from odoo import fields, models


class ReservationCancelWizard(models.TransientModel):
    _name = 'industry360.reservation.cancel.wizard'
    _description = 'Cancel a Vehicle Reservation'

    reservation_id = fields.Many2one('industry360.vehicle.reservation', required=True)
    reason = fields.Text(string='Reason', required=True)

    def action_confirm(self):
        self.ensure_one()
        self.reservation_id.action_cancel(reason=self.reason)
        return {'type': 'ir.actions.act_window_close'}
