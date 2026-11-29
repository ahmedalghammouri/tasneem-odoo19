from odoo import Command
from odoo.tests import tagged

from .test_branch_followup import TasneemBranchCase

M = 'industry360_tasneem_setup'


@tagged('post_install', '-at_install', 'industry360')
class TestBranchAccounting(TasneemBranchCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.branches = [
            (cls.khobar, cls.wh_khb, 'khb', cls.env.ref(f'{M}.analytic_branch_khobar')),
            (cls.ahsa, cls.wh_ahs, 'ahs', cls.env.ref(f'{M}.analytic_branch_ahsa')),
        ]
        cls.service = cls.env['product.product'].create({
            'name': 'Synthetic Accessory', 'type': 'service', 'invoice_policy': 'order'})

    def _order(self, company, warehouse, product=None, price=1000.0):
        return self.env['sale.order'].with_company(company).create({
            'partner_id': self.customer.id, 'company_id': company.id, 'warehouse_id': warehouse.id,
            'order_line': [Command.create({'product_id': (product or self.service).id,
                                           'product_uom_qty': 1, 'price_unit': price})]})

    def test_acc_01_branch_journals(self):
        """ACC-01: each branch has its own customer invoice, cash and bank journals."""
        for company, _wh, code, _analytic in self.branches:
            sales = self.env.ref(f'{M}.journal_sales_{code}')
            cash = self.env.ref(f'{M}.journal_cash_{code}')
            bank = self.env.ref(f'{M}.journal_bank_{code}')
            self.assertEqual((sales | cash | bank).company_id, company)
            self.assertEqual((sales.type, cash.type, bank.type), ('sale', 'cash', 'bank'))
            self.assertTrue(sales.refund_sequence, 'dedicated credit note sequence')
            self.assertFalse(bank.bank_account_id, 'no IBAN or account number')
        for journal in self.env['account.journal'].search([('i360_inter_branch', '=', True)]):
            if 'edi_format_ids' in journal._fields:
                self.assertFalse(journal.edi_format_ids, f'{journal.code} has no e-invoicing format')
        self.assertIn(self.env.ref('stock_account.group_lot_on_invoice'),
                      self.env.ref('base.group_user').implied_ids,
                      'printed invoices list the VIN (Display Lots & Serial Numbers on Invoices)')
        sar = self.env.ref('base.SAR')
        for pricelist in self.env['product.pricelist'].search([('company_id', 'in', (self.main | self.khobar | self.ahsa).ids)]):
            self.assertEqual(pricelist.currency_id, sar, f'{pricelist.display_name} is in SAR')

    def test_acc_02_invoice_and_credit_note_per_branch(self):
        """ACC-02: invoices and credit notes of each branch land in its journal and sequence."""
        for company, warehouse, code, _analytic in self.branches:
            journal = self.env.ref(f'{M}.journal_sales_{code}')
            order = self._order(company, warehouse)
            order.action_confirm()
            invoice = order._create_invoices()
            self.assertEqual(invoice.journal_id, journal)
            invoice.action_post()
            self.assertTrue(invoice.name.startswith(f'{journal.code}/'), invoice.name)
            credit_note = invoice._reverse_moves(cancel=True)
            self.assertEqual(credit_note.journal_id, journal)
            self.assertTrue(credit_note.name.startswith(f'R{journal.code}/'), credit_note.name)

    def test_acc_03_deposit_and_payment_default_to_branch_journals(self):
        """ACC-03: deposits and payments of an Al Ahsa order default to Al Ahsa's own journals."""
        order = self._order(self.ahsa, self.wh_ahs)
        action = order.action_i360_register_deposit()
        self.assertEqual(action['context']['default_journal_id'], self.env.ref(f'{M}.journal_bank_ahs').id)
        payment = self.env['account.payment'].with_company(self.ahsa).with_context(**action['context']).create(
            {'amount': 500.0})
        self.assertEqual(payment.journal_id, self.env.ref(f'{M}.journal_bank_ahs'))
        order.action_confirm()
        invoice = order._create_invoices()
        invoice.action_post()
        wizard = self.env['account.payment.register'].with_company(self.ahsa).with_context(
            active_model='account.move', active_ids=invoice.ids).create({})
        self.assertIn(wizard.journal_id, self.env.ref(f'{M}.journal_cash_ahs') | self.env.ref(f'{M}.journal_bank_ahs'),
                      "the branch's own cash or bank journal is proposed first")

    def test_acc_04_branch_analytic_on_sale_invoice_purchase(self):
        """ACC-04: the branch analytic is set on sale order, invoice and purchase lines."""
        for company, warehouse, _code, analytic in self.branches:
            expected = {str(analytic.id): 100.0}
            order = self._order(company, warehouse)
            self.assertEqual(order.order_line.analytic_distribution, expected)
            order.action_confirm()
            invoice = order._create_invoices()
            self.assertEqual(invoice.invoice_line_ids.analytic_distribution, expected)
            po = self.env['purchase.order'].with_company(company).create({
                'partner_id': self.supplier.id, 'company_id': company.id,
                'order_line': [Command.create({'product_id': self.variant.id, 'product_qty': 1, 'price_unit': 10})]})
            self.assertEqual(po.order_line.analytic_distribution, expected)

    def test_acc_05_internal_transfer_operation_type(self):
        """ACC-05: Yard -> Showroom with the warehouse's internal transfer type keeps the commercial state."""
        for warehouse in (self.wh_khb, self.wh_ahs, self.env.ref(f'{M}.warehouse_ho')):
            self.assertTrue(warehouse.int_type_id.active, f'{warehouse.code} internal transfers active')
        _receipt, lot = self._receive_at(self.khobar, self.wh_khb, 'TSNCX000000000601', 60000.0)
        yard = lot.quant_ids.filtered(lambda q: q.quantity > 0).location_id
        showroom = self.env.ref(f'{M}.location_khb_showroom')
        picking = self.env['stock.picking'].with_company(self.khobar).create({
            'picking_type_id': self.wh_khb.int_type_id.id, 'location_id': yard.id, 'location_dest_id': showroom.id,
            'move_ids': [Command.create({'product_id': lot.product_id.id, 'product_uom_qty': 1,
                                        'location_id': yard.id, 'location_dest_id': showroom.id})]})
        picking.action_confirm()
        picking.action_assign()
        picking.move_ids.move_line_ids.lot_id = lot
        picking.move_ids.picked = True
        picking.button_validate()
        self.assertEqual(picking.state, 'done')
        self.assertEqual(lot.quant_ids.filtered(lambda q: q.quantity > 0).location_id, showroom)
        self.assertEqual(lot.commercial_state, 'available')
