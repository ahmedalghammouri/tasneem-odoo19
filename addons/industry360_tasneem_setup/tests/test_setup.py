from odoo import Command
from odoo.tests import TransactionCase, new_test_user, tagged

from ..hooks import BRANCH_LOCATIONS, PO_APPROVAL_AMOUNT

M = 'industry360_tasneem_setup'


@tagged('post_install', '-at_install', 'industry360')
class TestTasneemSetup(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.main = cls.env.ref('base.main_company')
        cls.khobar = cls.env.ref(f'{M}.company_branch_khobar')
        cls.ahsa = cls.env.ref(f'{M}.company_branch_ahsa')
        cls.all_companies = cls.main | cls.khobar | cls.ahsa
        cls.env = cls.env(context=dict(cls.env.context, allowed_company_ids=cls.all_companies.ids))
        cls.wh_khb = cls.env.ref(f'{M}.warehouse_khb')
        cls.wh_ahs = cls.env.ref(f'{M}.warehouse_ahs')
        cls.suv = cls.env.ref(f'{M}.product_sample_suv_a')
        cls.variant = cls.suv.product_variant_ids[0]

    def test_tc_org_01_company_and_localization(self):
        """TC-ORG-01: company, Saudi Arabia, SAR and the Saudi chart of accounts."""
        self.assertEqual(self.main.name, 'Tasneem Co. for Vehicle Trading')
        self.assertEqual(self.main.country_id, self.env.ref('base.sa'))
        self.assertEqual(self.main.currency_id, self.env.ref('base.SAR'))
        self.assertEqual(self.main.chart_template, 'sa')
        self.assertEqual(self.main.account_fiscal_country_id, self.env.ref('base.sa'))
        self.assertFalse(self.main.vat, 'VAT number stays empty until the client provides it')
        self.assertFalse(self.main.company_registry, 'CR stays empty until the client provides it')
        self.assertTrue(self.env['account.tax'].search_count([('company_id', '=', self.main.id)]),
                        'Saudi taxes were loaded')
        self.assertIn('ar_001', self.env['res.lang'].search([]).mapped('code'))
        self.assertIn('en_US', self.env['res.lang'].search([]).mapped('code'))

    def test_tc_vin_10_model_year_from_variant(self):
        """TC-VIN-10: a new VIN takes its model year from the variant; existing ones are filled on upgrade."""
        Lot = self.env['stock.lot']
        for variant in self.suv.product_variant_ids:
            year_value = variant.product_template_attribute_value_ids.filtered(
                lambda v: v.attribute_id == self.env.ref(f'{M}.attr_model_year')).product_attribute_value_id
            expected = int(year_value.with_context(lang='en_US').name)
            lot = Lot.create({'name': f'TSNYR{variant.id:012d}', 'product_id': variant.id,
                              'company_id': False})
            self.assertEqual(lot.model_year, expected)
        kept = Lot.create({'name': 'TSNYR999999999999', 'product_id': self.variant.id,
                           'company_id': False, 'model_year': 2024})
        self.assertEqual(kept.model_year, 2024, 'a model year given on creation is kept')
        kept.model_year = 0
        Lot._i360_fill_missing_model_years()
        self.assertEqual(kept.model_year, Lot._i360_variant_model_year(self.variant))
        self.assertIn(kept.model_year, (2025, 2026))

    def test_tc_org_02_branches(self):
        """TC-ORG-02: two branches under the company, sharing its localization."""
        branches = self.env['res.company'].search([('parent_id', '=', self.main.id)])
        self.assertEqual(branches, self.khobar | self.ahsa)
        for branch in branches:
            self.assertEqual(branch.root_id, self.main)
            self.assertEqual(branch.country_id, self.env.ref('base.sa'))
            self.assertEqual(branch.currency_id, self.env.ref('base.SAR'))
            self.assertEqual(branch.chart_template, 'sa')
        self.assertEqual(self.wh_khb.company_id, self.khobar)
        self.assertEqual(self.wh_khb.code, 'KHB')
        self.assertEqual(self.wh_ahs.company_id, self.ahsa)
        self.assertEqual(self.wh_ahs.code, 'AHS')
        self.assertTrue(self.khobar in self.env.ref('base.user_admin').company_ids)

    def test_tc_inv_01_locations_per_warehouse(self):
        """TC-INV-01: Yard, Showroom, Inspection, On Hold, Accessories in each branch; one transit location."""
        for warehouse in (self.wh_khb, self.wh_ahs):
            children = self.env['stock.location'].search([('location_id', '=', warehouse.lot_stock_id.id)])
            for slug, label in BRANCH_LOCATIONS:
                location = self.env.ref(f'{M}.location_{warehouse.code.lower()}_{slug}')
                self.assertIn(location, children)
                self.assertEqual(location.name, label)
                self.assertEqual(location.usage, 'internal')
                self.assertEqual(location.warehouse_id, warehouse)
        transit = self.env.ref('stock.stock_location_inter_company')
        self.assertTrue(transit.active)
        self.assertEqual(transit.usage, 'transit')
        self.assertFalse(transit.company_id)

    def test_tc_inv_03_inter_branch_transfer(self):
        """TC-INV-03: a VIN sent to another branch stays in transit until the receiving branch validates."""
        lot = self.env['stock.lot'].with_company(self.khobar).create({
            'name': 'TSNMX000000000301', 'product_id': self.variant.id, 'company_id': self.khobar.id})
        self.assertFalse(lot.company_id, 'vehicle VINs are shared by all branches')
        yard = self.env.ref(f'{M}.location_khb_yard')
        self.env['stock.quant'].with_company(self.khobar)._update_available_quantity(
            self.variant, yard, 1, lot_id=lot)
        lot._i360_set_commercial_state('available')

        order, delivery, receipt = lot.action_i360_transfer_to_branch(self.ahsa)
        self.assertEqual(order.company_id, self.khobar)
        self.assertTrue(order.i360_internal_transfer)
        self.assertEqual(delivery.state, 'done')
        self.assertEqual(receipt.company_id, self.ahsa)
        transit = self.env.ref('stock.stock_location_inter_company')
        self.assertEqual(lot.quant_ids.filtered(lambda q: q.quantity > 0).location_id, transit)
        self.assertEqual(lot.commercial_state, 'incoming', 'in transit: not available anywhere')
        self.assertNotEqual(receipt.state, 'done')
        self.assertFalse(lot.quant_ids.filtered(
            lambda q: q.quantity > 0 and q.location_id.warehouse_id == self.wh_ahs))
        self.assertEqual(receipt.move_ids.move_line_ids.lot_id, lot, 'the receipt carries the same VIN')
        receipt.button_validate()
        self.assertEqual(receipt.state, 'done')
        location = lot.quant_ids.filtered(lambda q: q.quantity > 0).location_id
        self.assertEqual(location.warehouse_id, self.wh_ahs)
        self.assertEqual(lot.commercial_state, 'available')

    def test_tc_pur_01_po_approval_threshold(self):
        """TC-PUR-01: a purchase order above the threshold needs a manager's approval."""
        self.assertEqual(self.khobar.po_double_validation, 'two_step')
        self.assertEqual(self.khobar.po_double_validation_amount, PO_APPROVAL_AMOUNT)
        buyer = new_test_user(self.env, login='tsn_buyer', groups='purchase.group_purchase_user',
                              company_id=self.khobar.id, company_ids=[Command.set(self.all_companies.ids)])
        manager = new_test_user(self.env, login='tsn_buyer_mgr', groups='purchase.group_purchase_manager',
                                company_id=self.khobar.id, company_ids=[Command.set(self.all_companies.ids)])
        supplier = self.env['res.partner'].create({'name': 'Synthetic Supplier PUR'})

        def make_po(price):
            return self.env['purchase.order'].with_user(buyer).with_company(self.khobar).create({
                'partner_id': supplier.id,
                'company_id': self.khobar.id,
                'order_line': [Command.create({'product_id': self.variant.id, 'product_qty': 1,
                                               'price_unit': price, 'tax_ids': [Command.clear()]})],
            })

        small = make_po(PO_APPROVAL_AMOUNT - 1000)
        small.button_confirm()
        self.assertEqual(small.state, 'purchase')
        big = make_po(PO_APPROVAL_AMOUNT + 1000)
        big.button_confirm()
        self.assertEqual(big.state, 'to approve')
        big.with_user(buyer).button_approve()
        self.assertEqual(big.state, 'to approve', 'the buyer cannot approve it')
        big.with_user(manager).button_approve()
        self.assertEqual(big.state, 'purchase')

    def test_tc_crm_01_stages_and_teams(self):
        """TC-CRM-01: one sales team per branch, the dealership pipeline and lost reasons."""
        team_khb = self.env.ref(f'{M}.crm_team_khobar')
        team_ahs = self.env.ref(f'{M}.crm_team_ahsa')
        self.assertEqual(team_khb.company_id, self.khobar)
        self.assertEqual(team_ahs.company_id, self.ahsa)
        self.assertTrue(team_khb.use_opportunities and team_ahs.use_opportunities)
        stages = self.env['crm.stage'].search([], order='sequence, id')
        self.assertEqual(stages.mapped('name'),
                         ['Lead', 'Qualified', 'Test Drive', 'Quotation', 'Financing/Deposit', 'Won'])
        self.assertTrue(stages[-1].is_won)
        reasons = self.env['crm.lost.reason'].search([]).mapped('name')
        for reason in ('Price too high', 'Financing rejected', 'Vehicle not available'):
            self.assertIn(reason, reasons)

    def test_catalogue_category_and_variants(self):
        category = self.env.ref(f'{M}.product_category_vehicles')
        for company in self.all_companies:
            self.assertEqual(category.with_company(company).property_cost_method, 'average')
            self.assertEqual(category.with_company(company).property_valuation, 'real_time')
        self.assertEqual(len(self.suv.product_variant_ids), 12)
        self.assertTrue(self.suv.is_vehicle and self.suv.lot_valuated)
        self.assertEqual(self.suv.tracking, 'serial')
        main = self.env.ref('base.main_company')
        self.assertTrue(main.account_sale_tax_id, 'the Saudi chart sets a default sales tax')
        self.assertEqual(self.suv.with_company(main).taxes_id, main.account_sale_tax_id,
                         'vehicle products get the company default sales tax')
        self.assertEqual(self.suv.with_company(main).supplier_taxes_id, main.account_purchase_tax_id)
        plans = self.env['account.analytic.plan'].search([]).mapped('name')
        self.assertIn('Branch', plans)
        self.assertIn('Department', plans)
        calendars = (self.env.ref('industry360_tasneem_setup.calendar_khobar')
                     | self.env.ref('industry360_tasneem_setup.calendar_ahsa'))
        self.assertEqual(calendars.company_id, self.khobar | self.ahsa)
        self.assertEqual(len(self.env['hr.department'].search([('name', 'in', [
            'Sales', 'Warehouse', 'Finance', 'HR', 'Management', 'Service'])])), 6)
