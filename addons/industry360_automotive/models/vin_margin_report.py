from odoo import fields, models, tools

from .stock_lot import COMMERCIAL_STATES


class VinMarginReport(models.Model):
    """Margin per sold vehicle.

    Only VINs with a posted customer invoice are listed: a reserved or quoted vehicle
    has no margin yet.
    Revenue: posted customer invoice and credit note lines of the VIN's order line
    (company currency, credit notes subtract). When credit notes cancel the invoices
    completely (vehicle returned), the sale has no margin: cost and margin show 0.
    Cost: value of the VIN's receipt move(s) from the supplier, which in Odoo 19
    includes landed costs, even those validated after the sale. A vehicle loaded as opening
    stock has no supplier receipt: its cost is the value of its last delivery.
    Delivery value: value Odoo put on the delivery move at delivery time, shown for
    comparison (it does not change when a landed cost is added later).
    """
    _name = 'industry360.vin.margin.report'
    _description = 'Vehicle Margin by VIN'
    _auto = False
    _order = 'lot_id desc'
    # Pending changes on these fields are flushed before the view is read.
    _depends = {
        'industry360.vehicle.reservation': ['lot_id', 'sale_line_id', 'sale_order_id', 'state'],
        'sale.order': ['company_id', 'partner_id', 'user_id', 'i360_internal_transfer'],
        'sale.order.line': ['product_uom_qty', 'invoice_lines'],
        'account.move': ['state', 'move_type', 'invoice_date'],
        'account.move.line': ['balance', 'move_id'],
        'stock.move': ['value', 'quantity', 'state', 'date', 'location_id', 'location_dest_id'],
        'stock.move.line': ['lot_id', 'quantity', 'move_id'],
        'stock.lot': ['product_id', 'commercial_state'],
        'product.product': ['product_tmpl_id'],
        'res.company': ['currency_id'],
    }

    lot_id = fields.Many2one('stock.lot', string='VIN', readonly=True)
    product_id = fields.Many2one('product.product', string='Vehicle Model', readonly=True)
    product_tmpl_id = fields.Many2one('product.template', string='Model', readonly=True)
    user_id = fields.Many2one('res.users', string='Salesperson', readonly=True)
    invoice_date = fields.Date(string='Invoice Date', readonly=True)
    company_id = fields.Many2one('res.company', string='Company', readonly=True)
    currency_id = fields.Many2one('res.currency', string='Currency', readonly=True)
    sale_order_id = fields.Many2one('sale.order', string='Sales Order', readonly=True)
    partner_id = fields.Many2one('res.partner', string='Customer', readonly=True)
    commercial_state = fields.Selection(COMMERCIAL_STATES, string='Commercial Status', readonly=True)
    revenue = fields.Monetary(string='Revenue', readonly=True, currency_field='currency_id')
    cost = fields.Monetary(string='Vehicle Cost', readonly=True, currency_field='currency_id')
    margin = fields.Monetary(string='Margin', readonly=True, currency_field='currency_id')
    margin_percent = fields.Float(string='Margin %', readonly=True, aggregator='avg')
    delivery_value = fields.Monetary(string='Value at Delivery', readonly=True, currency_field='currency_id')

    def _i360_with(self):
        """Common table expressions added by other modules: {name: SQL}."""
        return {}

    def _i360_select(self):
        """Columns added by other modules: {field name: SQL expression}."""
        return {}

    def _i360_joins(self):
        return ''

    def init(self):
        extra_with = ''.join(f""",
                {name} AS ({query})""" for name, query in self._i360_with().items())
        extra_select = ''.join(f""",
                       {expression} AS {name}""" for name, expression in self._i360_select().items())
        tools.drop_view_if_exists(self.env.cr, self._table)
        self.env.cr.execute(f"""
            CREATE OR REPLACE VIEW {self._table} AS (
                WITH res AS (
                    SELECT DISTINCT ON (r.lot_id) r.lot_id, r.sale_line_id, r.sale_order_id
                      FROM industry360_vehicle_reservation r
                      JOIN sale_order rso ON rso.id = r.sale_order_id
                     WHERE r.sale_line_id IS NOT NULL AND r.state IN ('active', 'converted')
                       AND rso.i360_internal_transfer IS NOT TRUE
                  ORDER BY r.lot_id, r.id DESC
                ),
                rev AS (
                    SELECT res.lot_id,
                           -SUM(aml.balance) / NULLIF(MAX(sol.product_uom_qty), 0) AS revenue,
                           MIN(am.invoice_date) FILTER (WHERE am.move_type = 'out_invoice') AS invoice_date
                      FROM res
                      JOIN sale_order_line sol ON sol.id = res.sale_line_id
                      JOIN sale_order_line_invoice_rel rel ON rel.order_line_id = sol.id
                      JOIN account_move_line aml ON aml.id = rel.invoice_line_id
                      JOIN account_move am ON am.id = aml.move_id
                     WHERE am.state = 'posted' AND am.move_type IN ('out_invoice', 'out_refund')
                  GROUP BY res.lot_id
                    HAVING BOOL_OR(am.move_type = 'out_invoice')
                ),
                receipt AS (
                    SELECT sml.lot_id,
                           SUM(sm.value * sml.quantity / NULLIF(sm.quantity, 0)) AS cost
                      FROM stock_move_line sml
                      JOIN stock_move sm ON sm.id = sml.move_id
                      JOIN stock_location src ON src.id = sm.location_id
                     WHERE sm.state = 'done' AND src.usage = 'supplier' AND sml.lot_id IS NOT NULL
                  GROUP BY sml.lot_id
                ),
                last_delivery AS (
                    SELECT DISTINCT ON (sml.lot_id) sml.lot_id,
                           sm.value * sml.quantity / NULLIF(sm.quantity, 0) AS value
                      FROM stock_move_line sml
                      JOIN stock_move sm ON sm.id = sml.move_id
                      JOIN stock_location dest ON dest.id = sm.location_dest_id
                     WHERE sm.state = 'done' AND dest.usage = 'customer' AND sml.lot_id IS NOT NULL
                  ORDER BY sml.lot_id, sm.date DESC, sm.id DESC
                ),
                cost AS (
                    SELECT rev.lot_id, COALESCE(NULLIF(receipt.cost, 0), last_delivery.value) AS cost
                      FROM rev
                 LEFT JOIN receipt ON receipt.lot_id = rev.lot_id
                 LEFT JOIN last_delivery ON last_delivery.lot_id = rev.lot_id
                ),
                delivered AS (
                    SELECT sml.lot_id,
                           SUM(sm.value * sml.quantity / NULLIF(sm.quantity, 0)) AS delivery_value
                      FROM stock_move_line sml
                      JOIN stock_move sm ON sm.id = sml.move_id
                      JOIN stock_location dest ON dest.id = sm.location_dest_id
                     WHERE sm.state = 'done' AND dest.usage = 'customer' AND sml.lot_id IS NOT NULL
                  GROUP BY sml.lot_id
                ){extra_with}
                SELECT l.id AS id,
                       l.id AS lot_id,
                       l.product_id,
                       pp.product_tmpl_id,
                       so.user_id,
                       rev.invoice_date,
                       so.company_id,
                       c.currency_id,
                       res.sale_order_id,
                       so.partner_id,
                       l.commercial_state,
                       rev.revenue,
                       CASE WHEN rev.revenue <> 0 THEN COALESCE(cost.cost, 0) ELSE 0 END AS cost,
                       CASE WHEN rev.revenue <> 0 THEN rev.revenue - COALESCE(cost.cost, 0) ELSE 0 END AS margin,
                       CASE WHEN rev.revenue <> 0
                            THEN (rev.revenue - COALESCE(cost.cost, 0)) / rev.revenue * 100
                       END AS margin_percent,
                       COALESCE(delivered.delivery_value, 0) AS delivery_value{extra_select}
                  FROM stock_lot l
                  JOIN product_product pp ON pp.id = l.product_id
                  JOIN res ON res.lot_id = l.id
                  JOIN sale_order so ON so.id = res.sale_order_id
                  JOIN res_company c ON c.id = so.company_id
                  JOIN rev ON rev.lot_id = l.id
             LEFT JOIN cost ON cost.lot_id = l.id
             LEFT JOIN delivered ON delivered.lot_id = l.id
                  {self._i360_joins()}
            )
        """)
