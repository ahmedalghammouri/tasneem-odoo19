from datetime import timedelta

from odoo import Command, fields
from odoo.exceptions import AccessError, UserError
from odoo.tests import new_test_user, tagged

from odoo.addons.industry360_automotive.tests.common import make_vin
from odoo.addons.industry360_automotive.tests.test_handover_cost import Industry360DealCase


@tagged('post_install', '-at_install', 'industry360')
class TestFinanceControls(Industry360DealCase):
    """T-224, T-231, T-232, T-315. Synthetic data only."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company.write({'i360_payment_approval': True, 'i360_credit_note_approval': True,
                           'i360_entry_approval': True})
        groups = 'account.group_account_user,account.group_account_invoice'
        cls.accountant = new_test_user(cls.env, login='i360_fc_accountant', company_id=cls.company.id, groups=groups)
        cls.approver = new_test_user(
            cls.env, login='i360_fc_approver', company_id=cls.company.id,
            groups=groups + ',industry360_finance_controls.group_payment_approver,'
                            'industry360_finance_controls.group_entry_approver')
        cls.manager = new_test_user(cls.env, login='i360_fc_manager', company_id=cls.company.id,
                                    groups='account.group_account_manager')
        cls.vehicle_categ.property_account_expense_categ_id = cls.env['account.account'].search([
            ('account_type', '=', 'expense_direct_cost'), ('company_ids', 'in', cls.company.id)], limit=1)

    def _bill(self, amount=1000.0, user=None):
        bill = self.env['account.move'].with_user(user or self.accountant).create({
            'move_type': 'in_invoice', 'partner_id': self.supplier.id, 'invoice_date': fields.Date.today(),
            'ref': 'SYN-%s' % amount,
            'invoice_line_ids': [Command.create({'name': 'Synthetic', 'price_unit': amount, 'tax_ids': [Command.clear()],
                                                 'account_id': self.expense_account.id})]})
        bill.action_post()
        return bill

    def _register(self, bill, user, **vals):
        return self.env['account.payment.register'].with_user(user).with_context(
            active_model='account.move', active_ids=bill.ids, force_payment_move=True).create(
            dict({'journal_id': self.bank_journal.id}, **vals))._create_payments()

    # -- payments ---------------------------------------------------------------------------
    def test_fc_01_payment_prepared_then_approved(self):
        """The bill payment stays a draft; the preparer cannot approve; the approver confirms it and the bill is paid."""
        bill = self._bill()
        payment = self._register(bill, self.accountant)
        self.assertEqual((payment.state, payment.i360_fin_state), ('draft', 'requested'))
        self.assertEqual(bill.payment_state, 'not_paid')
        with self.assertRaises(UserError):
            payment.with_user(self.accountant).action_post()
        with self.assertRaises(AccessError):
            payment.with_user(self.accountant).action_i360_fin_approve()
        payment.with_user(self.approver).action_i360_fin_approve()
        self.assertIn(payment.state, ('in_process', 'paid'))
        self.assertEqual(payment.i360_fin_approver_id, self.approver)
        self.assertIn(bill.payment_state, ('paid', 'in_payment'))

    def test_fc_02_approver_cannot_approve_own(self):
        payment = self._register(self._bill(2000), self.approver)
        with self.assertRaises(UserError):
            payment.with_user(self.approver).action_i360_fin_approve()
        with self.assertRaises(UserError):
            payment.with_user(self.approver).write({'i360_fin_state': 'approved'})

    def test_fc_03_change_needs_new_approval(self):
        payment = self._register(self._bill(3000), self.accountant)
        payment.with_user(self.accountant).amount = 2500
        self.assertEqual(payment.i360_fin_state, 'none')
        payment.with_user(self.accountant).action_i360_fin_request()
        payment.with_user(self.approver).action_i360_fin_reject('Wrong bank')
        self.assertEqual((payment.i360_fin_state, payment.i360_fin_reason), ('rejected', 'Wrong bank'))
        with self.assertRaises(UserError):
            payment.with_user(self.approver).action_post()

    def test_fc_04_customer_receipt_free(self):
        """Money received needs no approval, and everything is free when the setting is off."""
        receipt = self.env['account.payment'].with_user(self.accountant).create({
            'payment_type': 'inbound', 'partner_type': 'customer', 'partner_id': self.customer.id, 'amount': 100,
            'journal_id': self.bank_journal.id})
        receipt.action_post()
        self.assertNotEqual(receipt.state, 'draft')
        self.company.i360_payment_approval = False
        self.assertIn(self._register(self._bill(400), self.accountant).state, ('in_process', 'paid'))

    # -- credit notes and entries --------------------------------------------------------------
    def _invoice(self):
        invoice = self.env['account.move'].with_user(self.accountant).create({
            'move_type': 'out_invoice', 'partner_id': self.customer.id, 'invoice_date': fields.Date.today(),
            'invoice_line_ids': [Command.create({'name': 'Synthetic', 'price_unit': 500, 'tax_ids': [Command.clear()]})]})
        invoice.action_post()
        return invoice

    def test_fc_05_credit_note(self):
        invoice = self._invoice()
        wizard = self.env['account.move.reversal'].with_user(self.accountant).with_context(
            active_model='account.move', active_ids=invoice.ids).create({
                'reason': 'Synthetic', 'journal_id': invoice.journal_id.id})
        note = self.env['account.move'].browse(wizard.refund_moves()['res_id']).with_user(self.accountant)
        with self.assertRaises(UserError):
            note.action_post()
        note.action_i360_fin_request()
        note.with_user(self.approver).action_i360_fin_approve()
        note.action_post()
        self.assertEqual(note.state, 'posted')
        self.assertEqual(note.reversed_entry_id, invoice)

    def test_fc_06_credit_note_needs_its_invoice(self):
        note = self.env['account.move'].with_user(self.accountant).create({
            'move_type': 'out_refund', 'partner_id': self.customer.id, 'invoice_date': fields.Date.today(),
            'invoice_line_ids': [Command.create({'name': 'Synthetic', 'price_unit': 500, 'tax_ids': [Command.clear()]})]})
        with self.assertRaisesRegex(UserError, 'refers to its invoice'):
            note.action_post()

    def test_fc_07_manual_entry(self):
        journal = self.env['account.journal'].search([('type', '=', 'general'), ('company_id', '=', self.company.id)], limit=1)
        entry = self.env['account.move'].with_user(self.accountant).create({
            'move_type': 'entry', 'journal_id': journal.id, 'line_ids': [
                Command.create({'account_id': self.expense_account.id, 'debit': 50, 'name': 'x'}),
                Command.create({'account_id': self.stock_account.id, 'credit': 50, 'name': 'x'})]})
        with self.assertRaises(UserError):
            entry.action_post()
        wizard = self.env['validate.account.move'].with_user(self.accountant).create({'move_ids': [Command.set(entry.ids)]})
        with self.assertRaises(UserError):
            wizard.validate_move()
        entry.action_i360_fin_request()
        entry.line_ids[0].write({'name': 'label only'})
        entry.with_user(self.approver).action_i360_fin_approve()
        entry.action_post()
        self.assertEqual(entry.state, 'posted')

    # -- period lock -----------------------------------------------------------------------------
    def test_fc_08_lock_and_reopen(self):
        day = fields.Date.today() - timedelta(days=400)
        Wizard = self.env['industry360.period.lock.wizard']
        with self.assertRaises(AccessError):
            Wizard.with_user(self.accountant).create({'company_id': self.company.id, 'reason': 'x', 'new_date': day})
        Wizard.with_user(self.manager).create({'company_id': self.company.id, 'new_date': day,
                                               'reason': 'Month closed'}).action_apply()
        self.assertEqual(self.company.fiscalyear_lock_date, day)
        with self.assertRaisesRegex(UserError, 'reason'):
            self.company.write({'fiscalyear_lock_date': False})
        Wizard.with_user(self.manager).create({'company_id': self.company.id, 'new_date': False,
                                               'reason': 'Late supplier bill'}).action_apply()
        self.assertFalse(self.company.fiscalyear_lock_date)
        logs = self.env['industry360.period.lock.log'].search([('company_id', '=', self.company.id)], limit=2)
        self.assertEqual(logs.mapped('action'), ['reopen', 'lock'])
        self.assertEqual(logs[0].reason, 'Late supplier bill')
        self.assertEqual(logs[0].user_id, self.manager)
        with self.assertRaises(UserError):
            logs.unlink()

    # -- late landed cost --------------------------------------------------------------------------
    def test_fc_09_late_cost(self):
        """D-11: two vehicles of one receipt, one sold: its share goes to cost of sales, the other's to stock."""
        vin1, vin2 = make_vin(901, 'TSTFC'), make_vin(902, 'TSTFC')
        picking, lots = self._receive([(vin1, 50000), (vin2, 60000)])
        order, _invoice = self._sale(lots[vin1])
        self._deliver(order, lots[vin1])
        cost = self._landed_cost(picking, 1000)
        self.assertEqual(cost.i360_late_vins, vin1)
        entry = cost.i360_late_move_id
        self.assertEqual(entry.state, 'posted')
        target = self.vehicle_categ.property_account_expense_categ_id
        self.assertEqual(entry.line_ids.filtered(lambda l: l.account_id == target).debit, 500)
        self.assertEqual(entry.line_ids.filtered(lambda l: l.account_id == self.expense_account).credit, 500)
        self.env.flush_all()
        rows = self.env['industry360.landed.cost.report'].search([('cost_id', '=', cost.id)])
        self.assertEqual({r.lot_id.name: (r.amount, r.late) for r in rows}, {vin1: (500, True), vin2: (500, False)})

    def test_fc_13_finance_roles_on_vehicles(self):
        """The accountant and the finance manager post the bill and the invoice of a vehicle and land its freight,
        with their own rights; they cannot change the vehicle itself."""
        accounting = 'account.group_account_user,industry360_finance_controls.group_vehicle_finance'
        roles = {'accountant': accounting, 'manager': accounting + ',account.group_account_manager'}
        for number, (login, groups) in enumerate(roles.items()):
            user = new_test_user(self.env, login='i360_fc_role_%s' % login, company_id=self.company.id, groups=groups)
            vin = make_vin(910 + number, 'TSTFC')
            picking, lots = self._receive([(vin, 50000)])
            lot, order = lots[vin], picking.move_ids.purchase_line_id.order_id
            order.with_user(user).action_create_invoice()
            bill = order.invoice_ids
            bill.write({'invoice_date': fields.Date.today(), 'ref': 'SYN-FC13-%s' % login})
            bill.with_user(user).action_post()
            self.assertEqual(bill.state, 'posted')
            self.assertEqual(lot.with_company(self.company).total_value, 50000)
            Cost = self.env['stock.landed.cost'].with_user(user)
            cost = Cost.create({
                'company_id': self.company.id, 'picking_ids': [Command.set(picking.ids)],
                'cost_lines': [Command.create({'name': 'Freight', 'product_id': self.lc_product.id, 'price_unit': 900,
                                               'split_method': 'equal', 'account_id': self.expense_account.id})]})
            cost.compute_landed_cost()
            cost.button_validate()
            self.assertEqual((cost.state, cost.account_move_id.company_id), ('done', self.company))
            lot.invalidate_recordset()
            self.assertEqual(lot.with_company(self.company).total_value, 50900)
            self.assertEqual(lot.i360_age_cost, 50900)
            sale, _none = self._sale(lot, invoice=False)
            invoice = sale.with_user(user)._create_invoices()
            invoice.action_post()
            self.assertEqual(invoice.state, 'posted')
            with self.assertRaises(AccessError):
                lot.with_user(user).write({'ref': 'CHANGED'})

    def test_fc_10_cost_after_invoice_before_delivery(self):
        vin = make_vin(903, 'TSTFC')
        picking, lots = self._receive([(vin, 50000)])
        order, invoice = self._sale(lots[vin])
        # Reset and posted again, as on the screen: one transaction for each step.
        self.env.flush_all()
        self.env.invalidate_all()
        invoice.button_draft()
        self.env.flush_all()
        invoice.action_post()
        self.env.flush_all()
        cost = self._landed_cost(picking, 700)
        credit = cost.i360_late_move_id.line_ids.filtered('credit')
        self.assertEqual((credit.account_id, credit.credit), (self.stock_account, 700))
        self._deliver(order, lots[vin])
        refund = invoice._reverse_moves([{'invoice_date': invoice.invoice_date}])
        refund.action_post()
        back = refund.line_ids.filtered(lambda l: l.display_type == 'cogs' and l.account_id == self.stock_account)
        self.assertEqual(back.debit, 50700, 'the invoice and the late cost, as the vehicle left the stock')
        # On time: no entry at all.
        vin = make_vin(904, 'TSTFC')
        picking, lots = self._receive([(vin, 50000)])
        self.assertFalse(self._landed_cost(picking, 700).i360_late_move_id)

    def test_fc_11_return_at_original_cost(self):
        """D-11: a returned vehicle comes back at the cost it left with."""
        vin = make_vin(905, 'TSTFC')
        _picking, lots = self._receive([(vin, 50000)])
        order, _invoice = self._sale(lots[vin])
        self._deliver(order, lots[vin])
        delivery = order.picking_ids.filtered(lambda p: p.picking_type_code == 'outgoing' and p.state == 'done')
        wizard = self.env['stock.return.picking'].with_context(
            active_id=delivery.id, active_ids=delivery.ids, active_model='stock.picking',
            i360_return_engine=True).create({})
        wizard.product_return_moves.quantity = 1
        back = wizard._create_return()
        back.move_ids.picked = True
        back.with_context(i360_return_engine=True, skip_sms=True).button_validate()
        self.assertEqual(back.state, 'done')
        self.assertEqual(back.move_ids.value, 50000)

    # -- dashboards --------------------------------------------------------------------------------
    def test_fc_12_dashboards(self):
        vin = make_vin(906, 'TSTFC')
        _picking, lots = self._receive([(vin, 50000)])
        self._sale(lots[vin], price=80000)
        self._register(self._bill(1234), self.accountant)
        self.env.flush_all()
        Dashboard = self.env['industry360.vehicle.dashboard']
        data = Dashboard.with_user(self.manager).get_dashboard('finance', 'month', self.company.id)
        tiles = {t['key']: t for t in data['tiles']}
        self.assertGreaterEqual(tiles['pay_wait']['value'], 1)
        self.assertEqual({t['key'] for t in data['tables']}, {'ageing', 'banks', 'margin_product_tmpl_id'})
        for tile in tiles.values():
            self.env[tile['model']].with_user(self.manager).search_count(tile['domain'])
        for table in data['tables']:
            for row in table['rows']:
                self.env[table['model']].with_user(self.manager).search_count(row['domain'])
        data = Dashboard.with_user(self.accountant).get_dashboard()
        keys = [s['key'] for s in data['sections']]
        self.assertIn('finance', keys)
        self.assertNotIn('management', keys)
        with self.assertRaises(UserError):
            Dashboard.with_user(self.accountant).get_dashboard('management')
        gm = new_test_user(self.env, login='i360_fc_gm', company_id=self.company.id,
                           groups='industry360_vehicle_deals.group_vehicle_general_manager')
        data = Dashboard.with_user(gm).get_dashboard('management', 'month', self.company.id)
        self.assertEqual(data['tables'][0]['key'], 'branches')
        self.assertEqual(len(data['tables'][0]['rows']), 1)
