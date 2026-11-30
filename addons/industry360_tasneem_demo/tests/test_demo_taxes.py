from odoo.tests import TransactionCase, tagged


@tagged('post_install', '-at_install')
class TestDemoTaxes(TransactionCase):
    """v0.6.2: on a fresh install with demo data, every vehicle line of the demo orders
    carries the company's default sales tax (the demo used to create them without VAT)."""

    def test_demo_vehicle_lines_have_default_sales_tax(self):
        orders = self.env['sale.order'].sudo().search([('partner_id.name', '=like', 'Demo Customer %')])
        lines = orders.order_line.filtered(lambda l: l.product_id.product_tmpl_id.is_vehicle)
        self.assertTrue(lines, 'the demo should create vehicle order lines')
        for line in lines:
            company = line.order_id.company_id
            tax = company.account_sale_tax_id or company.root_id.account_sale_tax_id
            self.assertTrue(tax, f'{company.name} has no default sales tax')
            self.assertIn(tax, line.tax_ids, f'{line.order_id.name}: vehicle line without the default sales tax')
            self.assertGreater(line.price_tax, 0, f'{line.order_id.name}: VAT is 0')
