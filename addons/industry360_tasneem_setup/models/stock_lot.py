from odoo import api, models


class StockLot(models.Model):
    _inherit = 'stock.lot'

    @api.model_create_multi
    def create(self, vals_list):
        # A vehicle moves between branches (separate companies), and Odoo's company check
        # only accepts a lot of the same company or without company. VINs are unique across
        # all companies anyway, so vehicle lots are created without a company. This also lets
        # the inter-company receipt keep the same lot (sale_purchase_stock_inter_company_rules).
        products = self.env['product.product']
        for vals in vals_list:
            product_id = vals.get('product_id', self.env.context.get('default_product_id'))
            if product_id and products.browse(product_id).is_vehicle:
                vals['company_id'] = False
        lots = super().create(vals_list)
        lots.filtered(lambda l: l.is_vehicle and l.company_id).write({'company_id': False})
        return lots
