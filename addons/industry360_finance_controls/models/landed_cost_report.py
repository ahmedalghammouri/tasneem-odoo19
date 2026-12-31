from odoo import fields, models, tools


class LandedCostReport(models.Model):
    """T-224: the cost of each shipment and how it was spread over its vehicles, one row per cost line and VIN."""
    _name = 'industry360.landed.cost.report'
    _description = 'Landed Cost by Vehicle'
    _auto = False
    _order = 'date desc, cost_id desc, lot_id'
    _depends = {
        'stock.landed.cost': ['state', 'date', 'company_id', 'vendor_bill_id', 'i360_late_vins'],
        'stock.valuation.adjustment.lines': ['cost_id', 'move_id', 'additional_landed_cost', 'quantity', 'former_cost'],
        'stock.move.line': ['lot_id', 'move_id', 'quantity'],
        'purchase.order': ['i360_bill_of_lading', 'i360_vessel'],
    }

    cost_id = fields.Many2one('stock.landed.cost', string='Landed Cost', readonly=True)
    date = fields.Date(readonly=True)
    company_id = fields.Many2one('res.company', string='Company', readonly=True)
    currency_id = fields.Many2one('res.currency', readonly=True)
    purchase_id = fields.Many2one('purchase.order', string='Purchase Order', readonly=True)
    partner_id = fields.Many2one('res.partner', string='Supplier', readonly=True)
    shipment = fields.Char(string='Shipment', readonly=True)
    vendor_bill_id = fields.Many2one('account.move', string='Vendor Bill', readonly=True)
    cost_product_id = fields.Many2one('product.product', string='Cost Type', readonly=True)
    lot_id = fields.Many2one('stock.lot', string='VIN', readonly=True)
    product_id = fields.Many2one('product.product', string='Vehicle Model', readonly=True)
    purchase_cost = fields.Monetary(string='Cost before', readonly=True, currency_field='currency_id', aggregator=None)
    amount = fields.Monetary(string='Added Cost', readonly=True, currency_field='currency_id')
    late = fields.Boolean(string='After the Sale', readonly=True)

    def init(self):
        tools.drop_view_if_exists(self.env.cr, self._table)
        self.env.cr.execute(f"""
            CREATE OR REPLACE VIEW {self._table} AS (
                SELECT MIN(sml.id) * 100000 + val.id AS id,
                       lc.id AS cost_id, lc.date, lc.company_id, c.currency_id, lc.vendor_bill_id,
                       po.id AS purchase_id, po.partner_id,
                       COALESCE(po.i360_bill_of_lading, po.i360_vessel, po.name) AS shipment,
                       cl.product_id AS cost_product_id, sml.lot_id, sm.product_id,
                       val.former_cost / NULLIF(val.quantity, 0) AS purchase_cost,
                       val.additional_landed_cost * SUM(sml.quantity) / NULLIF(val.quantity, 0) AS amount,
                       COALESCE(lc.i360_late_vins LIKE '%' || l.name || '%', FALSE) AS late
                  FROM stock_valuation_adjustment_lines val
                  JOIN stock_landed_cost lc ON lc.id = val.cost_id AND lc.state = 'done'
                  JOIN stock_landed_cost_lines cl ON cl.id = val.cost_line_id
                  JOIN res_company c ON c.id = lc.company_id
                  JOIN stock_move sm ON sm.id = val.move_id
                  JOIN stock_move_line sml ON sml.move_id = sm.id AND sml.lot_id IS NOT NULL
                  JOIN stock_lot l ON l.id = sml.lot_id
             LEFT JOIN purchase_order_line pol ON pol.id = sm.purchase_line_id
             LEFT JOIN purchase_order po ON po.id = pol.order_id
              GROUP BY val.id, lc.id, c.currency_id, po.id, cl.product_id, sml.lot_id, l.name, sm.product_id
            )""")
