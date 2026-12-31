from odoo import _, models
from odoo.exceptions import UserError


class StockMove(models.Model):
    _inherit = 'stock.move'

    def _action_done(self, cancel_backorder=False):
        # Odoo 19 updates lot costs (company-dependent) in the active company. Validate a
        # single-company batch in its own company so a branch's vehicles get that branch's cost
        # even when the user's active company is another one (e.g. the parent company).
        if len(self.company_id) == 1 and self.company_id != self.env.company:
            self = self.with_company(self.company_id)
        self = self | self._i360_split_vehicle_receipts()
        self._i360_check_reserved_lots()
        moves = super()._action_done(cancel_backorder=cancel_backorder)
        moves._i360_update_vehicle_states()
        return moves

    def _set_value(self, correction_quantity=None):
        # Posting a vehicle bill updates the cost of its VIN. The accountant who posts it has no write access to
        # vehicles, and needs none: the value comes from the posted document.
        if not self.env.su and any(self.sudo().mapped('product_id.is_vehicle')):
            self = self.sudo()
        return super()._set_value(correction_quantity=correction_quantity)

    def _i360_split_vehicle_receipts(self):
        """Give each received vehicle its own stock move.

        Odoo 19 values lots of a shared move pro rata and lands costs on moves, so one
        move per VIN keeps each vehicle's purchase price and landed costs separate.
        Uses the standard move split; quantities and the purchase line link are kept.
        """
        new_moves = self.env['stock.move']
        for move in self:
            if move.state in ('done', 'cancel', 'draft') or not move.product_id.is_vehicle \
                    or move.location_id.usage != 'supplier':
                continue
            lines = move.move_line_ids.filtered(lambda ml: ml.quantity and (ml.lot_id or ml.lot_name))
            original_lines = move.move_line_ids
            for line in lines[1:]:
                vals_list = move._split(line.quantity_product_uom)
                if not vals_list:
                    continue
                new_move = self.env['stock.move'].create(vals_list)
                new_move._action_confirm(merge=False)
                line.move_id = new_move
                # Drop any line the confirmation generated: the VIN line is the only one.
                (new_move.move_line_ids - original_lines).unlink()
                new_move.picked = move.picked
                new_moves |= new_move
            (move.move_line_ids - original_lines).unlink()
        return new_moves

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

        Only these transitions are driven by stock moves:
        - first receipt from a supplier: incoming -> on_hold until the receipt inspection is recorded
          (company setting; without it, and from another branch: incoming -> available)
        - delivery to a customer: any -> delivered
        - return from a customer: delivered -> on_hold (inspection before resale)
        - sent from stock to a transit location (another branch/company): -> incoming,
          so the vehicle cannot be reserved or sold anywhere until it is received
        Internal moves never change the commercial status.
        """
        lot_model = self.env['stock.lot']
        received = to_inspect = delivered = returned = in_transit = lot_model
        for line in self.move_line_ids:
            lot = line.lot_id
            if line.state != 'done' or not lot.is_vehicle:
                continue
            src, dest = line.location_id.usage, line.location_dest_id.usage
            if dest == 'transit' and src == 'internal':
                in_transit |= lot
            elif dest == 'customer':
                delivered |= lot
            elif dest == 'internal' and src == 'customer' and lot.commercial_state == 'delivered':
                returned |= lot
            elif dest == 'internal' and src != 'internal' and lot.commercial_state == 'incoming':
                if src == 'supplier' and line.move_id.company_id.i360_receipt_inspection \
                        and not line.move_id._i360_is_inter_branch_receipt():
                    to_inspect |= lot
                else:
                    received |= lot
        in_transit._i360_set_commercial_state('incoming')
        received._i360_set_commercial_state('available')
        to_inspect._i360_require_receipt_inspection()
        returned._i360_set_commercial_state('on_hold')
        returned._i360_on_customer_return()
        if delivered:
            delivered._i360_set_commercial_state('delivered')
            reservations = self.env['industry360.vehicle.reservation'].sudo().search([
                ('lot_id', 'in', delivered.ids), ('state', '=', 'active')])
            reservations._i360_set_state('converted')

    def _i360_is_inter_branch_receipt(self):
        """A vehicle sent by another branch was inspected when the group first received it."""
        self.ensure_one()
        supplier = self.picking_id.partner_id or self.purchase_line_id.order_id.partner_id
        return bool(supplier.commercial_partner_id.sudo().ref_company_ids or supplier.sudo().ref_company_ids)
