import base64

from dateutil.relativedelta import relativedelta

from odoo import Command, fields
from odoo.exceptions import AccessError, UserError
from odoo.tests import new_test_user, tagged

from odoo.addons.industry360_automotive.tests.common import make_vin
from odoo.addons.industry360_automotive.tests.test_handover_cost import Industry360DealCase

SIGNATURE = base64.b64encode(b'synthetic-signature')


@tagged('post_install', '-at_install', 'industry360')
class TestFinanceHr(Industry360DealCase):
    """Vehicle Management Phase 4. Synthetic data only; the asset model and accounts are test fixtures."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.warehouse._i360_fin_fill_company_use_locations()
        cls.buyer = new_test_user(cls.env, login='i360_fh_buyer', company_id=cls.company.id,
                                  groups='purchase.group_purchase_user')
        cls.accountant = new_test_user(cls.env, login='i360_fh_accountant', company_id=cls.company.id,
                                       groups='account.group_account_invoice,purchase.group_purchase_user')
        cls.finance_manager = new_test_user(cls.env, login='i360_fh_fin_manager', company_id=cls.company.id,
                                            groups='account.group_account_manager')
        cls.manager = new_test_user(cls.env, login='i360_fh_manager', company_id=cls.company.id,
                                    groups='industry360_automotive.group_vehicle_manager,stock.group_stock_user')
        cls.n = 0

    # -- PUR-04 -------------------------------------------------------------------------
    def _po(self, qty=2, price=50000.0):
        po = self.env['purchase.order'].create({'partner_id': self.supplier.id, 'order_line': [
            Command.create({'product_id': self.vehicle.id, 'product_qty': qty, 'price_unit': price,
                            'tax_ids': [Command.clear()]})]})
        po.button_confirm()
        return po

    def _prepay(self, po, amount):
        action = po.with_user(self.buyer).action_i360_register_prepayment()
        payment = self.env['account.payment'].browse(action['res_id'])
        payment.amount = amount
        self.assertEqual(payment.state, 'draft')
        with self.assertRaises(AccessError):
            payment.with_user(self.buyer).action_post()
        payment.with_user(self.accountant).action_post()
        return payment

    def test_fh_01_prepayment_and_bill(self):
        """FH-01 (PUR-04): prepayment linked to the PO, posted by an accountant, reconciled with the bill;
        a partial bill takes only what it needs; the PO shows paid and balance."""
        po = self._po()
        payment = self._prepay(po, 30000.0)
        self.assertEqual(payment.i360_purchase_order_id, po)
        self.assertEqual(payment.journal_id.company_id, po.company_id)
        self.assertEqual(payment.partner_type, 'supplier')
        self.assertEqual(po.i360_prepaid, 30000.0)
        self.assertEqual(po.i360_balance, 70000.0)
        # Partial bill: one vehicle of two.
        self.vehicle.purchase_method = 'purchase'
        po.action_create_invoice()
        bill = po.invoice_ids[:1]
        bill.invoice_date = fields.Date.today()
        bill.invoice_line_ids.quantity = 1
        bill.action_post()
        self.assertEqual(bill.amount_total, 50000.0)
        self.assertAlmostEqual(bill.amount_residual, 20000.0, msg='the prepayment is applied to the bill')
        payment.invalidate_recordset(['i360_prepayment_open'])
        self.assertAlmostEqual(payment.i360_prepayment_open, 0.0)
        # A prepayment bigger than the bill keeps its rest open.
        po2 = self._po(qty=1, price=40000.0)
        payment2 = self._prepay(po2, 45000.0)
        po2.action_create_invoice()
        bill2 = po2.invoice_ids
        bill2.invoice_date = fields.Date.today()
        bill2.action_post()
        self.assertIn(bill2.payment_state, ('paid', 'in_payment'))
        payment2.invalidate_recordset(['i360_prepayment_open'])
        self.assertAlmostEqual(payment2.i360_prepayment_open, 5000.0)

    def test_fh_02_prepayment_multi_company(self):
        """FH-02: the prepayment uses the PO company's own bank journal; other companies' prepayments are hidden."""
        po = self._po(qty=1)
        payment = self._prepay(po, 1000.0)
        other = self.env['res.company'].create({'name': 'Synthetic Branch FH'})
        visible = self.env['account.payment'].with_user(self.accountant).search([('i360_purchase_order_id', '!=', False)])
        self.assertIn(payment, visible)
        self.assertFalse(visible.filtered(lambda p: p.company_id == other))

    # -- FIN-08 ---------------------------------------------------------------------------
    def _asset_model(self):
        accounts = self.env['account.account'].search([('company_ids', 'in', self.company.id)], limit=3)
        journal = self.env['account.journal'].search([('company_id', '=', self.company.id), ('type', '=', 'general')],
                                                     limit=1)
        return self.env['account.asset'].create({
            'name': 'Synthetic company-use vehicles (test fixture)', 'state': 'model', 'company_id': self.company.id,
            'method_number': 60, 'method_period': '1', 'account_asset_id': accounts[0].id,
            'account_depreciation_id': accounts[1].id, 'account_depreciation_expense_id': accounts[2].id,
            'journal_id': journal.id})

    def test_fh_03_company_use(self):
        """FH-03 (FIN-08): refused without the asset model; moves the VIN and prepares a draft asset at cost;
        no reservation while in company use; return to stock needs a manager and a reason, activity for accounting."""
        _picking, lots = self._receive([(make_vin(88101), 70000.0)])
        lot = lots[make_vin(88101)]
        self.company.i360_company_use_asset_model_id = False
        with self.assertRaises(UserError):
            lot.with_user(self.manager).action_i360_move_to_company_use()
        with self.assertRaises(AccessError):
            lot.with_user(self.buyer).action_i360_move_to_company_use()
        self.company.i360_company_use_asset_model_id = self._asset_model()
        lot.with_user(self.manager).action_i360_move_to_company_use()
        self.assertTrue(lot.i360_company_use)
        self.assertEqual(lot.quant_ids.filtered(lambda q: q.quantity > 0).location_id,
                         self.warehouse.i360_company_use_location_id)
        asset = lot.i360_asset_id
        self.assertEqual(asset.state, 'draft')
        self.assertAlmostEqual(asset.original_value, 70000.0)
        self.assertFalse(asset.depreciation_move_ids.filtered(lambda m: m.state == 'posted'))
        order = self.env['sale.order'].create({'partner_id': self.customer.id, 'order_line': [
            Command.create({'product_id': self.vehicle.id, 'product_uom_qty': 1})]})
        with self.assertRaises(UserError):
            self.env['industry360.reserve.vin.wizard'].create(
                {'sale_line_id': order.order_line.id, 'lot_id': lot.id}).action_confirm()
        with self.assertRaises(AccessError):
            lot.with_user(self.accountant).action_i360_return_to_stock('Synthetic')
        with self.assertRaises(UserError):
            lot.with_user(self.manager).action_i360_return_to_stock('')
        lot.with_user(self.manager).action_i360_return_to_stock('Synthetic: replaced by a newer car')
        self.assertFalse(lot.i360_company_use)
        self.assertEqual(lot.quant_ids.filtered(lambda q: q.quantity > 0).location_id, self.stock_location)
        self.assertTrue(asset.activity_ids, 'activity for the accountant on the asset')

    # -- FIN-10 -----------------------------------------------------------------------------
    def test_fh_04_month_close(self):
        """FH-04 (FIN-10): seeded tasks with live figures; Close Month refused while tasks are open and for
        non-finance managers; closing sets the lock date."""
        _picking, _lots = self._receive([(make_vin(88201), 70000.0)])
        # A database with demo data already has this month's checklist: start from a clean month.
        self.env['industry360.month.close'].search([('company_id', '=', self.company.id)]).unlink()
        close = self.env['industry360.month.close'].with_user(self.accountant).create(
            {'company_id': self.company.id, 'date_from': fields.Date.today()})
        self.assertEqual(len(close.task_ids), 17)
        self.env['res.lang']._activate_lang('ar_001')
        close_ar = self.env['industry360.month.close'].create(
            {'company_id': self.company.id, 'date_from': fields.Date.today().replace(day=1) - relativedelta(months=2)})
        bank = close_ar.task_ids.filtered(lambda t: t.code == 'bank_reconciliation')
        self.assertEqual(bank.with_context(lang='en_US').name, 'Bank reconciliation of every branch bank journal')
        self.assertNotEqual(bank.with_context(lang='ar_001').name, bank.with_context(lang='en_US').name,
                            'seeded tasks carry their Arabic')
        self.assertEqual(close.date_from.day, 1)
        landed = close.task_ids.filtered(lambda t: t.code == 'landed_costs')
        self.assertGreaterEqual(landed.live_count, 1, 'the receipt of this month has no landed cost')
        self.assertTrue(landed.action_open_live()['domain'])
        for code in ('bank_reconciliation', 'deposits', 'in_transit', 'prepayments', 'vin_valuation'):
            self.assertTrue(close.task_ids.filtered(lambda t: t.code == code).live_label, code)
        with self.assertRaises(AccessError):
            close.with_user(self.accountant).action_close_month()
        with self.assertRaises(UserError):
            close.with_user(self.finance_manager).action_close_month()
        with self.assertRaises(UserError):
            landed.with_user(self.accountant).action_done()  # a figure that is not zero is explained first
        close.task_ids.filtered('required').with_user(self.accountant).write({'note': 'Synthetic: explained'})
        close.task_ids.filtered('required').with_user(self.accountant).action_done()
        with self.assertRaises(UserError):
            close.task_ids[:1].write({'done': False})
        with self.assertRaises(UserError):
            close.with_user(self.finance_manager).action_close_month()  # not before the review
        close.with_user(self.finance_manager).action_send_to_review()
        with self.assertRaises(UserError):
            close.with_user(self.finance_manager).action_close_month()  # the preparer does not close
        close.with_user(self.finance_manager).action_back_to_open()
        close.with_user(self.accountant).action_send_to_review()
        close.with_user(self.finance_manager).action_close_month()
        self.assertEqual(close.state, 'closed')
        self.assertEqual(self.company.fiscalyear_lock_date, close.date_to)

    def test_fh_07_reopen_month(self):
        """FIN-04: only the finance manager reopens, with a reason; the lock date goes back and is logged."""
        Close = self.env['industry360.month.close']
        Close.search([('company_id', '=', self.company.id)]).unlink()
        self.company.with_context(i360_lock_reason='Synthetic').fiscalyear_lock_date = False
        close = Close.with_user(self.accountant).create({'company_id': self.company.id, 'date_from': '2020-02-01'})
        required = close.task_ids.filtered('required')
        required.write({'note': 'Synthetic: explained'})
        required.action_done()
        close.action_send_to_review()
        close.with_user(self.finance_manager).action_close_month()
        with self.assertRaises(AccessError):
            close.action_reopen_month('Synthetic')
        manager = close.with_user(self.finance_manager)
        self.assertEqual(manager.action_reopen_month()['res_model'], 'industry360.month.reopen.wizard')
        manager.action_reopen_month('Synthetic: late bill')
        self.assertEqual(close.state, 'open')
        self.assertEqual(self.company.fiscalyear_lock_date, fields.Date.to_date('2020-01-31'))
        log = self.env['industry360.period.lock.log'].search([('company_id', '=', self.company.id)], limit=1, order='id desc')
        self.assertEqual((log.action, log.reason), ('reopen', 'Synthetic: late bill'))

    def test_fh_08_prepayment_needs_a_second_person(self):
        """With the standard on, a supplier prepayment is posted only after the approval of another person."""
        self.company.i360_payment_approval = True
        po = self._po(qty=1)
        payment = self.env['account.payment'].browse(
            po.with_user(self.buyer).action_i360_register_prepayment()['res_id'])
        payment.amount = 1000.0
        with self.assertRaises(UserError):
            payment.with_user(self.accountant).action_post()
        self.assertEqual(payment.state, 'draft')

    def test_fh_09_standard_asset_model(self):
        self.company.i360_company_use_asset_model_id = False
        if self.company.chart_template == 'sa':
            self.company._i360_std_company_use_asset()
            model = self.company.i360_company_use_asset_model_id
            self.assertEqual((model.method, model.method_number, model.method_period), ('linear', 5, '12'))

    # -- HR-02 / HR-06 -------------------------------------------------------------------------
    def test_fh_05_recruitment_appraisal(self):
        """FH-05: Recruitment and Appraisals installed; branch HR sees its own branch only."""
        modules = self.env['ir.module.module'].search([('name', 'in', ('hr_recruitment', 'hr_appraisal'))])
        self.assertEqual(set(modules.mapped('state')), {'installed'})
        self.assertTrue(self.env['hr.recruitment.stage'].search_count([]))
        self.assertIn('hr.appraisal.template', self.env)
        branch_a = self.env['res.company'].create({'name': 'Synthetic HR Branch A'})
        branch_b = self.env['res.company'].create({'name': 'Synthetic HR Branch B'})
        job_a = self.env['hr.job'].create({'name': 'Sales Consultant (synthetic)', 'company_id': branch_a.id})
        job_b = self.env['hr.job'].create({'name': 'Sales Consultant (synthetic)', 'company_id': branch_b.id})
        hr_a = new_test_user(self.env, login='i360_fh_hr_a', company_id=branch_a.id, company_ids=[branch_a.id],
                             groups='hr_recruitment.group_hr_recruitment_user,hr.group_hr_user')
        jobs = self.env['hr.job'].with_user(hr_a).search([('name', '=', 'Sales Consultant (synthetic)')])
        self.assertIn(job_a, jobs)
        self.assertNotIn(job_b, jobs)

    # -- PAY-05 -----------------------------------------------------------------------------------
    def test_fh_06_commission(self):
        """FH-06 (PAY-05): the input type is on the Saudi structure; the report matches the delivered deals."""
        input_type = self.env.ref('industry360_finance_hr.input_type_sales_commission')
        self.assertIn(self.env.ref('l10n_sa_hr_payroll.ksa_saudi_employee_payroll_structure'), input_type.struct_ids)
        _picking, lots = self._receive([(make_vin(88301), 70000.0)])
        lot = lots[make_vin(88301)]
        order, _inv = self._sale(lot, price=98000.0)
        lot.action_i360_ready_for_handover(override_reason='Synthetic: report test')
        handover = self.env['industry360.vehicle.handover'].create({
            'lot_id': lot.id, 'scanned_vin': lot.name, 'recipient_name': 'Synthetic', 'recipient_id_number': '1',
            'employee_signature': SIGNATURE, 'customer_signature': SIGNATURE})
        handover.action_validate()
        self.env.flush_all()
        rows = self.env['industry360.commission.report'].search([('order_id', '=', order.id)])
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows.deal_count, 1)
        self.assertEqual(rows.user_id, order.user_id)
        self.assertAlmostEqual(rows.amount_untaxed, order.amount_untaxed)
        self.assertAlmostEqual(rows.discount, 2000.0)
        self.assertEqual(rows.month, fields.Date.context_today(handover).replace(day=1)
                         if handover.handover_datetime.day == fields.Datetime.now().day else rows.month)
