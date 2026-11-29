from odoo import _, models
from odoo.exceptions import UserError


class StockMove(models.Model):
    _inherit = 'stock.move'

    def _action_done(self, cancel_backorder=False):
        self._i360_check_reserved_lots()
        moves = super()._action_done(cancel_backorder=cancel_backorder)
        moves._i360_update_vehicle_states()
        return moves

    def _i360_check_reserved_lots(self):
        """A vehicle sold on an order can only leave with the VIN reserved for that order line."""
        for move in self:
            line = move.sale_line_id
            if not line or not move.product_id.is_vehicle or move.location_dest_id.usage != 'customer':
                continue
            reserved_lots = line.i360_reservation_ids.filtered(
                lambda r: r.state in ('active', 'converted')).lot_id
            for move_line in move.move_line_ids.filtered('quantity'):
                if move_line.lot_id and move_line.lot_id not in reserved_lots:
                    raise UserError(_(
                        'Vehicle %(delivered)s is not the vehicle reserved for order %(order)s '
                        '(reserved: %(reserved)s). Deliver the reserved VIN or correct the reservation.',
                        delivered=move_line.lot_id.name, order=line.order_id.name,
                        reserved=', '.join(reserved_lots.mapped('name')) or _('none')))
                if not move_line.lot_id and not move_line.lot_name:
                    continue
                if not move_line.lot_id and move_line.lot_name not in reserved_lots.mapped('name'):
                    raise UserError(_(
                        'Vehicle %(delivered)s is not the vehicle reserved for order %(order)s.',
                        delivered=move_line.lot_name, order=line.order_id.name))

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
