from odoo import fields, models


class VinMarginReport(models.Model):
    """T-317: profit of the whole deal per vehicle.

    ``margin`` stays the margin of the vehicle alone. Next to it: the accessories invoiced with the vehicle and
    their stock cost (complimentary ones have a cost and no revenue) and the discounts given on the whole order.
    An order with several vehicles shares them equally between its invoiced vehicles.
    This is a management report: it does not decide how the accountant books accessories (D-11).
    """
    _inherit = 'industry360.vin.margin.report'
    _depends = {
        'sale.order.line': ['order_id', 'price_subtotal', 'is_downpayment', 'display_type', 'product_id'],
        'product.template': ['is_vehicle', 'i360_is_accessory'],
        'stock.move': ['sale_line_id'],
    }

    accessory_revenue = fields.Monetary(string='Accessories Sold', readonly=True, currency_field='currency_id')
    accessory_cost = fields.Monetary(string='Accessories Cost', readonly=True, currency_field='currency_id',
                                     help='Stock value of the accessories delivered with the deal.')
    order_discount = fields.Monetary(string='Order Discounts', readonly=True, currency_field='currency_id',
                                     help='Discounts, promotions and coupons on the whole order, as a negative amount.')
    deal_profit = fields.Monetary(string='Deal Profit', readonly=True, currency_field='currency_id',
                                  help='Vehicle margin + accessories sold - accessories cost + order discounts.')

    def _i360_with(self):
        return dict(
            super()._i360_with(),
            deal_size="""
                    SELECT res.sale_order_id, COUNT(*) AS vehicles
                      FROM res JOIN rev ON rev.lot_id = res.lot_id
                  GROUP BY res.sale_order_id""",
            extra_revenue="""
                    SELECT sol.order_id,
                           -SUM(aml.balance) FILTER (WHERE t.i360_is_accessory) AS accessories,
                           -SUM(aml.balance) FILTER (WHERE t.i360_is_accessory IS NOT TRUE
                                                       AND sol.price_subtotal < 0) AS discounts
                      FROM sale_order_line sol
                      JOIN product_product p ON p.id = sol.product_id
                      JOIN product_template t ON t.id = p.product_tmpl_id
                      JOIN sale_order_line_invoice_rel rel ON rel.order_line_id = sol.id
                      JOIN account_move_line aml ON aml.id = rel.invoice_line_id
                      JOIN account_move am ON am.id = aml.move_id
                     WHERE am.state = 'posted' AND am.move_type IN ('out_invoice', 'out_refund')
                       AND sol.is_downpayment IS NOT TRUE AND t.is_vehicle IS NOT TRUE
                  GROUP BY sol.order_id""",
            extra_cost="""
                    SELECT sol.order_id,
                           SUM(CASE WHEN dest.usage = 'customer' AND src.usage <> 'customer' THEN sm.value
                                    WHEN src.usage = 'customer' AND dest.usage <> 'customer' THEN -sm.value
                                    ELSE 0 END) AS accessories
                      FROM stock_move sm
                      JOIN sale_order_line sol ON sol.id = sm.sale_line_id
                      JOIN product_product p ON p.id = sm.product_id
                      JOIN product_template t ON t.id = p.product_tmpl_id
                      JOIN stock_location src ON src.id = sm.location_id
                      JOIN stock_location dest ON dest.id = sm.location_dest_id
                     WHERE sm.state = 'done' AND t.i360_is_accessory
                  GROUP BY sol.order_id""")

    def _i360_select(self):
        revenue = 'COALESCE(extra_revenue.accessories, 0) / deal_size.vehicles'
        cost = 'COALESCE(extra_cost.accessories, 0) / deal_size.vehicles'
        discount = 'COALESCE(extra_revenue.discounts, 0) / deal_size.vehicles'
        return dict(
            super()._i360_select(),
            accessory_revenue=revenue, accessory_cost=cost, order_discount=discount,
            deal_profit=f"""CASE WHEN rev.revenue <> 0 THEN rev.revenue - COALESCE(cost.cost, 0) ELSE 0 END
                       + {revenue} - {cost} + {discount}""")

    def _i360_joins(self):
        return super()._i360_joins() + """
                  JOIN deal_size ON deal_size.sale_order_id = res.sale_order_id
             LEFT JOIN extra_revenue ON extra_revenue.order_id = res.sale_order_id
             LEFT JOIN extra_cost ON extra_cost.order_id = res.sale_order_id"""
