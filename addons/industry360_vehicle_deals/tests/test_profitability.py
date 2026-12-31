from odoo.tests import tagged

from .test_deals import DealCase


@tagged('post_install', '-at_install', 'industry360')
class TestProfitability(DealCase):
    """T-317: profit of the deal by VIN, model, branch and salesperson. Synthetic data only."""

    def _row(self, lot):
        self.env.flush_all()
        self.env.invalidate_all()
        return self.env['industry360.vin.margin.report'].search([('lot_id', '=', lot.id)])

    def test_accessories_and_discounts(self):
        """Accessories sold and given for free, and a discount on the whole order, reach the deal profit only."""
        (self.mats | self.tint).is_storable = True
        self.mats.standard_price = 400.0
        self.tint.standard_price = 700.0
        for product in self.mats | self.tint:
            self.env['stock.quant']._update_available_quantity(
                product, self.warehouse.i360_accessories_location_id or self.stock_location, 5)
        discount = self.env['product.product'].create({'name': 'Synthetic order discount', 'type': 'service',
                                                       'list_price': 0.0, 'invoice_policy': 'order'})
        order, lot = self._quote(price=100000.0, extra_lines=[
            {'product_id': self.mats.id, 'product_uom_qty': 1, 'price_unit': 1000.0},
            {'product_id': self.tint.id, 'product_uom_qty': 1, 'price_unit': 2000.0,
             'i360_acc_charge': 'complimentary'},
            {'product_id': discount.id, 'product_uom_qty': 1, 'price_unit': -500.0}])
        order.user_id = self.seller
        order.with_user(self.seller).action_i360_request_discount_approval()
        order.with_user(self.gm).action_i360_approve_discount('Synthetic')
        order.action_confirm()
        accessories = order.order_line.filtered('i360_is_accessory')
        moves = accessories.move_ids
        for move in moves:
            move.quantity = 1.0
            move.picked = True
        moves._action_done()
        for line in accessories:
            line.product_id.invoice_policy = 'order'
        order._create_invoices().action_post()
        row = self._row(lot)
        self.assertEqual(row.user_id, self.seller)
        self.assertEqual(row.product_tmpl_id, self.vehicle.product_tmpl_id)
        self.assertTrue(row.invoice_date)
        self.assertAlmostEqual(row.revenue, 100000.0)
        self.assertAlmostEqual(row.accessory_revenue, 1000.0)
        self.assertAlmostEqual(row.accessory_cost, 1100.0, msg='the free accessory still costs its stock value')
        self.assertAlmostEqual(row.order_discount, -500.0)
        self.assertAlmostEqual(row.deal_profit, row.margin + 1000.0 - 1100.0 - 500.0)

    def test_grouping(self):
        """The report groups by model, branch, salesperson and month."""
        order, lot = self._quote()
        order.action_confirm()
        order._create_invoices().action_post()
        self.env.flush_all()
        groups = self.env['industry360.vin.margin.report']._read_group(
            [('lot_id', '=', lot.id)], ['company_id', 'product_tmpl_id', 'user_id', 'invoice_date:month'],
            ['deal_profit:sum'])
        self.assertEqual(len(groups), 1)
        self.assertEqual(groups[0][0], self.company)

    def test_opening_stock_cost(self):
        """A vehicle without a supplier receipt (opening stock) takes the cost it was delivered at."""
        order, lot = self._quote()
        order.action_confirm()
        order._create_invoices().action_post()
        self.assertAlmostEqual(self._row(lot).cost, 0.0, msg='not delivered yet: no cost known')
        move = order.order_line.move_ids
        self.env.cr.execute("""UPDATE stock_move SET state = 'done', quantity = 1, value = 64000 WHERE id = %s""", [move.id])
        if not move.move_line_ids:
            self.env['stock.move.line'].create({'move_id': move.id, 'lot_id': lot.id, 'quantity': 1,
                                                'product_id': lot.product_id.id})
        self.env.cr.execute("UPDATE stock_move_line SET lot_id = %s, quantity = 1 WHERE move_id = %s", [lot.id, move.id])
        row = self._row(lot)
        self.assertAlmostEqual(row.cost, 64000.0)
        self.assertAlmostEqual(row.margin, 36000.0)
