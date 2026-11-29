from odoo import fields, models


class StockLot(models.Model):
    _inherit = 'stock.lot'

    i360_opening_receipt_date = fields.Datetime(
        string='Opening Receipt Date', readonly=True, copy=False,
        help='Original receipt date of a vehicle loaded as opening stock (it has no purchase receipt in Odoo).')

    def _compute_receipt_info(self):
        super()._compute_receipt_info()
        for lot in self:
            if not lot.receipt_date and lot.i360_opening_receipt_date:
                lot.receipt_date = lot.i360_opening_receipt_date
