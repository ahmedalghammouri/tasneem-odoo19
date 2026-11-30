from odoo import fields, models, tools


class CommissionReport(models.Model):
    """PAY-05: delivered deals per salesperson per month (count, total, discount). Calculates nothing."""
    _name = 'industry360.commission.report'
    _description = 'Delivered Deals per Salesperson'
    _auto = False
    _order = 'month desc, user_id'

    user_id = fields.Many2one('res.users', string='Salesperson', readonly=True)
    company_id = fields.Many2one('res.company', string='Branch', readonly=True)
    order_id = fields.Many2one('sale.order', string='Deal', readonly=True)
    month = fields.Date(string='Delivery Month', readonly=True)
    delivery_date = fields.Datetime(string='Delivered on', readonly=True)
    deal_count = fields.Integer(string='Deals', readonly=True)
    amount_untaxed = fields.Monetary(string='Total (untaxed)', readonly=True, currency_field='currency_id')
    amount_total = fields.Monetary(string='Total', readonly=True, currency_field='currency_id')
    discount = fields.Monetary(string='Discount Given', readonly=True, currency_field='currency_id')
    currency_id = fields.Many2one('res.currency', readonly=True)

    def init(self):
        tools.drop_view_if_exists(self.env.cr, self._table)
        self.env.cr.execute("""
            CREATE OR REPLACE VIEW %s AS (
                SELECT so.id AS id, so.id AS order_id, so.user_id, so.company_id, so.currency_id,
                       h.handover_datetime AS delivery_date,
                       date_trunc('month', h.handover_datetime)::date AS month,
                       1 AS deal_count, so.amount_untaxed, so.amount_total,
                       COALESCE(so.i360_disc_amount, 0) AS discount
                  FROM sale_order so
                  JOIN LATERAL (
                        SELECT max(hh.handover_datetime) AS handover_datetime
                          FROM industry360_vehicle_handover hh
                         WHERE hh.sale_order_id = so.id AND hh.state = 'done'
                  ) h ON h.handover_datetime IS NOT NULL
                 WHERE so.state = 'sale' AND COALESCE(so.i360_internal_transfer, false) = false
            )""" % self._table)
