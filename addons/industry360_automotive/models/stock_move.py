from odoo import models


class StockMove(models.Model):
    _inherit = 'stock.move'

    def _action_done(self, cancel_backorder=False):
        moves = super()._action_done(cancel_backorder=cancel_backorder)
        moves._i360_update_vehicle_states()
        return moves

    def _i360_update_vehicle_states(self):
        """Follow physical moves of vehicles in their commercial status.

        Only three transitions are driven by stock moves:
        - first receipt into stock: incoming -> available
        - delivery to a customer: any -> delivered
        - return from a customer: delivered -> on_hold (inspection before resale)
        Internal moves never change the commercial status.
        """
        lot_model = self.env['stock.lot']
        received = delivered = returned = lot_model
        for line in self.move_line_ids:
            lot = line.lot_id
            if line.state != 'done' or not lot.is_vehicle:
                continue
            src, dest = line.location_id.usage, line.location_dest_id.usage
            if dest == 'customer':
                delivered |= lot
            elif dest == 'internal' and src == 'customer' and lot.commercial_state == 'delivered':
                returned |= lot
            elif dest == 'internal' and src != 'internal' and lot.commercial_state == 'incoming':
                received |= lot
        received._i360_set_commercial_state('available')
        returned._i360_set_commercial_state('on_hold')
        if delivered:
            delivered._i360_set_commercial_state('delivered')
            reservations = self.env['industry360.vehicle.reservation'].sudo().search([
                ('lot_id', 'in', delivered.ids), ('state', '=', 'active')])
            reservations._i360_set_state('converted')
