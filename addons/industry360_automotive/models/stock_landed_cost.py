from odoo import fields, models


class StockLandedCost(models.Model):
    _inherit = 'stock.landed.cost'

    i360_lot_ids = fields.Many2many(
        'stock.lot', string='Only these VINs',
        domain="[('is_vehicle', '=', True)]",
        help='Leave empty to spread the cost over every product of the receipts. '
             'Select VINs to land the cost only on those vehicles.')

    def _get_targeted_move_ids(self):
        moves = super()._get_targeted_move_ids()
        if self.i360_lot_ids:
            moves = moves.filtered(lambda m: m.move_line_ids.lot_id & self.i360_lot_ids)
        return moves
