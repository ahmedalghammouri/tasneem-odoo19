from odoo import Command
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tests import new_test_user, tagged
from odoo.tools import mute_logger

from odoo.addons.industry360_automotive.tests.common import Industry360VehicleCase, make_vin


@tagged('post_install', '-at_install', 'industry360')
class TestDeposits(Industry360VehicleCase):
    """Synthetic data only."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.Deposit = cls.env['industry360.vehicle.deposit']
        cls.tax = cls.env['account.tax'].create({
            'name': 'Synthetic VAT 15%', 'amount': 15.0, 'type_tax_use': 'sale', 'company_id': cls.company.id})
        cls.vehicle.taxes_id = cls.tax
        cls.cashier = new_test_user(cls.env, login='i360_dep_cashier',
                                    groups='industry360_vehicle_management.group_vehicle_cashier')
        cls.seller = new_test_user(cls.env, login='i360_dep_seller',
                                   groups='sales_team.group_sale_salesman,industry360_automotive.group_vehicle_user')
        cls.approver = new_test_user(cls.env, login='i360_dep_approver',
                                     groups='sales_team.group_sale_salesman,industry360_automotive.group_vehicle_manager')
        cls.income = cls.env['account.account'].search([
            ('company_ids', 'in', cls.company.root_id.id), ('account_type', 'in', ('income_other', 'income'))], limit=1)
        cls.company.write({'i360_dep_mode': 'advance', 'i360_dep_required': False, 'i360_dep_min_amount': 0.0,
                           'i360_dep_retained_account_id': cls.income.id})
        cls.n = 0

    def _order(self, price=100000.0, partner=None):
        TestDeposits.n += 1
        lot = self._make_lot(make_vin(700 + TestDeposits.n, 'TSTDP'), company=False)
        self.env['stock.quant']._update_available_quantity(self.vehicle, self.stock_location, 1, lot_id=lot)
        order = self.env['sale.order'].create({
            'partner_id': (partner or self.customer).id, 'warehouse_id': self.warehouse.id,
            'order_line': [Command.create({'product_id': self.vehicle.id, 'product_uom_qty': 1, 'price_unit': price})]})
        self.env['industry360.reserve.vin.wizard'].create(
            {'sale_line_id': order.order_line.id, 'lot_id': lot.id}).action_confirm()
        return order

    def _deposit(self, order, amount, confirm=True, user=None):
        deposit = self.Deposit.with_user(user or self.seller).create(
            {'sale_order_id': order.id, 'amount': amount, 'payment_method': 'transfer'})
        if confirm:
            deposit.with_user(self.cashier).action_confirm_receipt()
        return deposit.with_user(self.env.user)

    def _invoice(self, order, final=False):
        if order.state != 'sale':
            order.action_confirm()
        invoice = order._create_invoices(final=final)
        invoice.action_post()
        return invoice

    # -- branch -----------------------------------------------------------
    def test_dep_01_cross_branch_refused(self):
        """DEP-01: a deposit's branch is the order's branch."""
        other = self.env['res.company'].create({'name': 'Synthetic Branch Z'})
        order = self._order()
        with self.assertRaises(ValidationError):
            self.Deposit.create({'sale_order_id': order.id, 'company_id': other.id, 'amount': 1000.0,
                                 'payment_method': 'cash'})

    def test_dep_02_journal_of_other_company_refused(self):
        """DEP-02: the journal must belong to the order's branch."""
        other = self.env['res.company'].create({'name': 'Synthetic Branch Y'})
        journal = self.env['account.journal'].create({'name': 'Synthetic Y Bank', 'code': 'SYB', 'type': 'bank',
                                                      'company_id': other.id})
        order = self._order()
        with self.assertRaises(UserError):
            self.Deposit.create({'sale_order_id': order.id, 'amount': 1000.0, 'payment_method': 'transfer',
                                 'journal_id': journal.id})

    # -- receipt and application --------------------------------------------
    def test_dep_03_several_deposits(self):
        """DEP-03: several deposits on one order are all applied to the invoice."""
        order = self._order()
        d1, d2 = self._deposit(order, 3000.0), self._deposit(order, 2000.0)
        self.assertTrue(d1.name.startswith('DEP/'))
        self.assertNotEqual(d1.name, d2.name)
        self.assertEqual((d1.state, d2.state), ('received', 'received'))
        self.assertEqual(d1.payment_id.journal_id.company_id, order.company_id)
        self.assertFalse(d1.payment_id.move_id.line_ids.tax_ids, 'Mode A: no VAT on the advance')
        invoice = self._invoice(order)
        self.assertAlmostEqual(invoice.amount_total - invoice.amount_residual, 5000.0)
        self.assertEqual((d1.state, d2.state), ('applied', 'applied'))
        self.assertEqual(order.i360_vm_deposit_received, 5000.0)

    def test_dep_04_excess_left_open_with_activity(self):
        """DEP-04: a deposit larger than the invoice stays Partially Applied with the excess and an activity."""
        order = self._order(price=5000.0)
        deposit = self._deposit(order, 8000.0)
        invoice = self._invoice(order)
        self.assertIn(invoice.payment_state, ('paid', 'in_payment'))
        self.assertEqual(deposit.state, 'partial')
        self.assertAlmostEqual(deposit.amount_open, 8000.0 - invoice.amount_total)
        self.assertTrue(deposit.activity_ids.filtered(lambda a: 'excess' in (a.summary or '').lower()))
        invoice.invalidate_recordset()
        self.assertAlmostEqual(invoice.i360_vm_deposit_excess, deposit.amount_open)

    def test_dep_05_pro_forma_deposits_and_balance(self):
        """DEP-05: the pro forma lists the deposits and the balance due (FIN-09)."""
        order = self._order()
        deposit = self._deposit(order, 10000.0)
        html = self.env['ir.actions.report']._render_qweb_html(
            'industry360_automotive_reports.report_vehicle_proforma', order.ids)[0].decode()
        self.assertIn(deposit.name, html)
        self.assertIn('i360_balance_due', html)
        self.assertIn(f'{order.amount_total - 10000.0:,.2f}', html)

    # -- reservation ----------------------------------------------------------
    def test_dep_06_reservation_needs_deposit_when_required(self):
        """DEP-06: with 'deposit required', Reserve VIN is refused until a deposit of the minimum is received."""
        self.company.write({'i360_dep_required': True, 'i360_dep_min_amount': 5000.0})
        lot = self._make_lot(make_vin(799, 'TSTDP'), company=False)
        self.env['stock.quant']._update_available_quantity(self.vehicle, self.stock_location, 1, lot_id=lot)
        order = self.env['sale.order'].create({
            'partner_id': self.customer.id, 'warehouse_id': self.warehouse.id,
            'order_line': [Command.create({'product_id': self.vehicle.id, 'product_uom_qty': 1})]})
        wizard = self.env['industry360.reserve.vin.wizard'].create({'sale_line_id': order.order_line.id, 'lot_id': lot.id})
        with self.assertRaises(UserError):
            wizard.action_confirm()
        self._deposit(order, 2000.0)
        with self.assertRaises(UserError):
            wizard.action_confirm()
        self._deposit(order, 3000.0)
        wizard.action_confirm()
        self.assertEqual(lot.commercial_state, 'reserved')

    def test_dep_07_expiry_with_deposit_needs_decision(self):
        """DEP-07: when a reservation with a deposit expires, the deposit needs a decision (activity)."""
        order = self._order()
        deposit = self._deposit(order, 4000.0)
        reservation = order.i360_reservation_ids
        self.env.cr.execute("UPDATE industry360_vehicle_reservation SET date_expiry = now() - interval '1 hour' "
                            "WHERE id = %s", [reservation.id])
        reservation.invalidate_recordset()
        self.env['industry360.vehicle.reservation']._cron_expire_reservations()
        self.assertEqual(reservation.state, 'expired')
        self.assertEqual(deposit.state, 'decision')
        self.assertTrue(deposit.activity_ids)

    # -- decisions -------------------------------------------------------------
    def _decide(self, deposit, decision, amount=None, user=None):
        wizard = self.env['industry360.deposit.decision.wizard'].with_user(user or self.vehicle_manager).create({
            'deposit_id': deposit.id, 'decision': decision, 'amount': amount or deposit.amount_open,
            'reason': 'Synthetic decision'})
        wizard.action_confirm()

    def test_dep_08_refund_mode_a(self):
        """DEP-08: refund approval prepares a draft refund payment; posting it closes the deposit."""
        order = self._order()
        deposit = self._deposit(order, 6000.0)
        order.write({'i360_cancel_reason': 'Synthetic: customer withdrew'})
        order._action_cancel()
        self.assertEqual(deposit.state, 'decision')
        self._decide(deposit, 'refund')
        self.assertEqual(deposit.state, 'refund_approved')
        refund = deposit.refund_payment_id
        self.assertEqual((refund.state, refund.payment_type, refund.journal_id), ('draft', 'outbound', deposit.journal_id))
        refund.action_post()
        self.assertEqual(deposit.state, 'refunded')
        self.assertAlmostEqual(deposit.amount_open, 0.0)

    def test_dep_09_retain_mode_a(self):
        """DEP-09: retain approval prepares a draft entry to the retained deposits account; posting it closes."""
        order = self._order()
        deposit = self._deposit(order, 6000.0)
        self._decide(deposit, 'retain')
        move = deposit.retain_move_id
        self.assertEqual(move.state, 'draft')
        self.assertIn(self.income, move.line_ids.account_id)
        move.action_post()
        self.assertEqual(deposit.state, 'retained')

    def test_dep_10_retain_refused_without_account(self):
        """DEP-10: retaining is refused while no retained deposits account is set."""
        self.company.i360_dep_retained_account_id = False
        deposit = self._deposit(self._order(), 6000.0)
        with self.assertRaises(UserError):
            self._decide(deposit, 'retain')
        self.assertEqual(deposit.state, 'received')

    def test_dep_11_transfer(self):
        """DEP-11: a deposit moves to another order of the same customer; another customer is refused."""
        deposit = self._deposit(self._order(), 2500.0)
        target = self._order()
        new = deposit._i360_transfer(target, 'Synthetic: customer chose another car') if False else \
            deposit.with_user(self.vehicle_manager)._i360_transfer(target, 'Synthetic: customer chose another car')
        self.assertEqual(deposit.state, 'transferred')
        self.assertEqual((new.sale_order_id, new.state, new.payment_id), (target, 'received', deposit.payment_id))
        self.assertEqual(new.payment_id.i360_sale_order_id, target)
        other_customer = self.env['res.partner'].create({'name': 'Synthetic Other Customer'})
        with self.assertRaises(UserError):
            new.with_user(self.vehicle_manager)._i360_transfer(self._order(partner=other_customer), 'Synthetic')

    def test_dep_12_rewrite_of_received_deposit_refused(self):
        """DEP-12: a received deposit's order cannot be rewritten (deposit or payment)."""
        deposit = self._deposit(self._order(), 2500.0)
        other = self._order()
        with self.assertRaises(UserError):
            deposit.write({'sale_order_id': other.id})
        with self.assertRaises(UserError):
            deposit.payment_id.write({'i360_sale_order_id': other.id})

    # -- rights -----------------------------------------------------------------
    def test_dep_13_cashier_confirms_receipt(self):
        """DEP-13: a salesperson cannot confirm the receipt; a cashier can."""
        deposit = self._deposit(self._order(), 1500.0, confirm=False)
        self.assertEqual(deposit.state, 'draft')
        with self.assertRaises(AccessError):
            deposit.with_user(self.seller).action_confirm_receipt()
        deposit.with_user(self.cashier).action_confirm_receipt()
        self.assertEqual(deposit.state, 'received')
        self.assertEqual(deposit.received_by_id, self.cashier)

    def test_dep_14_manager_approval_without_order_rights(self):
        """DEP-14: a Vehicle Manager approves without write access to someone else's order."""
        order = self._order()
        deposit = self._deposit(order, 3000.0)
        with self.assertRaises(AccessError), mute_logger('odoo.addons.base.models.ir_rule'):
            order.with_user(self.approver).write({'note': 'x'})
        self._decide(deposit, 'refund', user=self.approver)
        self.assertEqual(deposit.state, 'refund_approved')
        with self.assertRaises(AccessError):
            self._decide(self._deposit(self._order(), 1000.0), 'refund', user=self.seller)

    # -- Mode B -------------------------------------------------------------------
    def test_dep_15_mode_b_down_payment_invoice(self):
        """DEP-15: Mode B posts a down-payment tax invoice, the final invoice deducts it, a refund uses a credit note."""
        self.company.i360_dep_mode = 'downpayment'
        order = self._order(price=100000.0)
        deposit = self._deposit(order, 11500.0)
        self.assertEqual(deposit.mode, 'downpayment')
        dp_invoice = deposit.invoice_id
        self.assertEqual(dp_invoice.state, 'posted')
        self.assertAlmostEqual(dp_invoice.amount_total, 11500.0)
        self.assertAlmostEqual(dp_invoice.amount_tax, 1500.0, msg='the order taxes apply to the down payment')
        self.assertIn(dp_invoice.payment_state, ('paid', 'in_payment'))
        final = self._invoice(order, final=True)
        self.assertAlmostEqual(final.amount_total, order.amount_total - 11500.0)
        self.assertEqual(deposit.state, 'applied')
        # refund through a credit note
        order2 = self._order(price=100000.0)
        deposit2 = self._deposit(order2, 5750.0)
        self._decide(deposit2, 'refund')
        self.assertEqual(deposit2.refund_credit_note_id.move_type, 'out_refund')
        self.assertEqual(deposit2.refund_credit_note_id.state, 'draft')
        deposit2.refund_credit_note_id.action_post()
        deposit2.refund_payment_id.action_post()
        self.assertEqual(deposit2.state, 'refunded')

    # -- v0.6.1 ---------------------------------------------------------------
    def test_dep_16_activity_in_assignee_language(self):
        """DEP-16: an Arabic-speaking assignee receives the activity in Arabic, an English one in English."""
        self.env['res.lang']._activate_lang('ar_001')
        arabic = new_test_user(self.env, login='i360_dep_ar_manager', lang='ar_001',
                               groups='industry360_automotive.group_vehicle_manager')
        deposit = self._deposit(self._order(), 1000.0)
        from odoo.addons.industry360_vehicle_management.models.deposit import T_DECISION_NOTE, T_DECISION_SUMMARY
        deposit._i360_activity_for(arabic, T_DECISION_SUMMARY, T_DECISION_NOTE, why='-', deposit=deposit.name,
                                   amount='1,000.00')
        deposit._i360_activity_for(self.vehicle_manager, T_DECISION_SUMMARY, T_DECISION_NOTE, why='-',
                                   deposit=deposit.name, amount='1,000.00')
        ar = deposit.activity_ids.filtered(lambda a: a.user_id == arabic)
        en = deposit.activity_ids.filtered(lambda a: a.user_id == self.vehicle_manager)
        self.assertEqual(en.summary, 'Deposit decision needed')
        self.assertEqual(ar.summary, T_DECISION_SUMMARY._translate('ar_001'))
        self.assertNotEqual(ar.summary, en.summary, 'the Arabic translation is loaded')

    def test_dep_17_vin_and_reservation_kept_after_cancel(self):
        """DEP-17: cancelling the order keeps the deposit's VIN and reservation as history (and on the receipt)."""
        order = self._order()
        deposit = self._deposit(order, 1000.0)
        lot = deposit.lot_id
        self.assertTrue(lot)
        order.write({'i360_cancel_reason': 'Synthetic'})
        order._action_cancel()
        deposit.invalidate_recordset()
        self.assertEqual(deposit.lot_id, lot)
        self.assertEqual(deposit.reservation_id.state, 'cancelled')
        html = self.env['ir.actions.report']._render_qweb_html(
            'industry360_vehicle_management.report_vehicle_deposit', deposit.ids)[0].decode()
        self.assertIn(lot.name, html)

    def test_dep_18_printouts_rtl_dates_and_minus(self):
        """DEP-18: Arabic printouts are right-to-left; dates are dd/mm/yyyy; the deposit line reads -amount."""
        self.env['res.lang']._activate_lang('ar_001')
        order = self._order()
        deposit = self._deposit(order, 10000.0)
        self.customer.lang = 'ar_001'
        receipt = self.env['ir.actions.report']._render_qweb_html(
            'industry360_vehicle_management.report_vehicle_deposit', deposit.ids)[0].decode()
        self.assertIn('dir="rtl"', receipt)
        self.assertIn(deposit.date.strftime('%d/%m/%Y'), receipt)
        proforma = self.env['ir.actions.report']._render_qweb_html(
            'industry360_automotive_reports.report_vehicle_proforma', order.ids)[0].decode()
        self.assertIn('dir="rtl"', proforma)
        i = proforma.find('i360_proforma_deposits')
        # v0.6.2: the deposit is a positive "Less: deposit received" line, formatted like the totals,
        # and the whole page (company header included) follows the customer's language.
        block = proforma[i:i + 900]
        self.assertRegex(block, r'i360_deposit_amount[^>]*><span class="oe_currency_value">10,000\.00<', block)
        self.assertRegex(proforma, r'<(?:html|body)[^>]*dir="rtl"', proforma[:600])
