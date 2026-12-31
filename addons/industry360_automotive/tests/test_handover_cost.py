import base64

from odoo import Command
from odoo.exceptions import AccessError, UserError
from odoo.tests import tagged

from .common import Industry360VehicleCase, make_vin

SIGNATURE = base64.b64encode(b'synthetic-signature')


class Industry360DealCase(Industry360VehicleCase):
    """Full deal helpers: valued vehicle product, purchase receipt, sale, invoice, payment."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        account_model = cls.env['account.account']
        cls.stock_account = account_model.search([
            ('account_type', '=', 'asset_current'), ('company_ids', 'in', cls.company.id)], limit=1)
        cls.expense_account = account_model.search([
            ('account_type', '=', 'expense'), ('company_ids', 'in', cls.company.id)], limit=1)
        cls.vehicle_categ = cls.env['product.category'].create({
            'name': 'Synthetic Vehicles',
            'property_cost_method': 'average',
            'property_valuation': 'real_time',
            'property_stock_valuation_account_id': cls.stock_account.id,
        })
        cls.vehicle_tmpl.write({
            'categ_id': cls.vehicle_categ.id,
            'invoice_policy': 'order',
            'list_price': 100000.0,
        })
        cls.bank_journal = cls.env['account.journal'].search(
            [('type', '=', 'bank'), ('company_id', '=', cls.company.id)], limit=1)
        cls.lc_product = cls.env['product.product'].create({
            'name': 'Synthetic Freight', 'type': 'service', 'landed_cost_ok': True,
            'property_account_expense_id': cls.expense_account.id,
        })
        cls.finance_bank = cls.env['res.partner'].create({'name': 'Synthetic Finance Bank'})
        cls.pdi_template = cls.env.ref('industry360_automotive.pdi_template_standard')

    # -- purchasing ------------------------------------------------------
    def _receive(self, vin_prices, one_line=False):
        """Receive vehicles from one PO. ``vin_prices``: list of (vin, unit price)."""
        if one_line:
            price = vin_prices[0][1]
            lines = [Command.create({'product_id': self.vehicle.id, 'product_qty': len(vin_prices),
                                     'price_unit': price})]
        else:
            lines = [Command.create({'product_id': self.vehicle.id, 'product_qty': 1, 'price_unit': price})
                     for _vin, price in vin_prices]
        po = self.env['purchase.order'].create({'partner_id': self.supplier.id, 'order_line': lines})
        po.button_confirm()
        picking = po.picking_ids
        moves = picking.move_ids
        moves.move_line_ids.unlink()
        vins = iter(vin for vin, _price in vin_prices)
        for move in moves:
            for _i in range(int(move.product_uom_qty)):
                self.env['stock.move.line'].create({
                    'move_id': move.id, 'picking_id': picking.id, 'product_id': self.vehicle.id,
                    'product_uom_id': move.product_uom.id, 'location_id': move.location_id.id,
                    'location_dest_id': move.location_dest_id.id, 'lot_name': next(vins), 'quantity': 1})
        moves.picked = True
        picking.button_validate()
        self.assertEqual(picking.state, 'done')
        lots = self.env['stock.lot'].search([('name', 'in', [v for v, _p in vin_prices])])
        return picking, {lot.name: lot for lot in lots}

    def _landed_cost(self, picking, amount, lots=None):
        cost = self.env['stock.landed.cost'].create({
            'picking_ids': [Command.set(picking.ids)],
            'i360_lot_ids': [Command.set(lots.ids)] if lots else False,
            'cost_lines': [Command.create({
                'product_id': self.lc_product.id, 'name': 'Freight', 'price_unit': amount,
                'split_method': 'equal', 'account_id': self.expense_account.id})],
        })
        cost.compute_landed_cost()
        cost.button_validate()
        self.assertEqual(cost.state, 'done')
        return cost

    # -- selling ---------------------------------------------------------
    def _sale(self, lot, price=100000.0, confirm=True, invoice=True, pay=True, pdi=True):
        order = self.env['sale.order'].create({
            'partner_id': self.customer.id,
            'order_line': [Command.create({'product_id': self.vehicle.id, 'product_uom_qty': 1,
                                           'price_unit': price, 'tax_ids': [Command.clear()]})],
        })
        wizard = self.env['industry360.reserve.vin.wizard'].create(
            {'sale_line_id': order.order_line.id, 'lot_id': lot.id})
        wizard.action_confirm()
        inv = self.env['account.move']
        if confirm:
            order.action_confirm()
            self._complete_checklists(order)
            if invoice:
                inv = order._create_invoices()
                inv.action_post()
                if pay:
                    self._pay(inv)
        if pdi:
            self._passed_pdi(lot)
        return order, inv

    def _complete_checklists(self, order):
        """With the Deals module installed, the deal's required documents and handover items are completed
        (v0.8.1: the Phase 0 gates are tested with the checklists on)."""
        if 'i360_checklist_line_ids' not in order._fields:
            return
        attachment = self.env['ir.attachment'].create({'name': 'synthetic.pdf', 'datas': SIGNATURE})
        for line in order.i360_checklist_line_ids.filtered(lambda l: l.applicable):
            if line.attachment_required:
                line.attachment_ids = [Command.link(attachment.id)]
            line.action_mark_done()

    def _pay(self, invoice):
        self.env['account.payment.register'].with_context(
            active_model='account.move', active_ids=invoice.ids, force_payment_move=True,
        ).create({'journal_id': self.bank_journal.id})._create_payments()
        self.assertIn(invoice.payment_state, ('paid', 'in_payment'))

    def _passed_pdi(self, lot, issue=False):
        pdi = self.env['industry360.vehicle.pdi'].create({'lot_id': lot.id, 'template_id': self.pdi_template.id})
        pdi.action_start()
        pdi.line_ids.write({'result': 'ok'})
        if issue:
            pdi.line_ids[0].write({'result': 'issue', 'note': 'Scratch on bumper'})
            return pdi
        pdi.action_pass()
        return pdi

    def _deliver(self, order, lot):
        picking = order.picking_ids.filtered(lambda p: p.state not in ('done', 'cancel'))
        picking.action_assign()
        move = picking.move_ids
        line = move.move_line_ids[:1]
        if line:
            line.lot_id = lot
        else:
            self.env['stock.move.line'].create({
                'move_id': move.id, 'picking_id': picking.id, 'product_id': lot.product_id.id,
                'product_uom_id': move.product_uom.id, 'location_id': move.location_id.id,
                'location_dest_id': move.location_dest_id.id, 'lot_id': lot.id, 'quantity': 1})
        move.picked = True
        picking.with_context(skip_sms=True).button_validate()
        self.assertEqual(picking.state, 'done')
        return picking

    def _return(self, picking, lot):
        wizard = self.env['stock.return.picking'].with_context(
            active_id=picking.id, active_model='stock.picking').create({'picking_id': picking.id})
        wizard.product_return_moves.quantity = 1
        return_picking = wizard._create_return()
        move = return_picking.move_ids
        if not move.move_line_ids:
            self.env['stock.move.line'].create({
                'move_id': move.id, 'picking_id': return_picking.id, 'product_id': lot.product_id.id,
                'product_uom_id': move.product_uom.id, 'location_id': move.location_id.id,
                'location_dest_id': move.location_dest_id.id, 'lot_id': lot.id, 'quantity': 1})
        move.move_line_ids.write({'lot_id': lot.id, 'quantity': 1})
        move.picked = True
        return_picking.with_context(skip_sms=True).button_validate()
        self.assertEqual(return_picking.state, 'done')
        return return_picking

    def _handover(self, lot, scanned_vin, **vals):
        return self.env['industry360.vehicle.handover'].create(dict({
            'lot_id': lot.id, 'scanned_vin': scanned_vin, 'recipient_name': 'Synthetic Recipient',
            'recipient_id_number': '1000000001', 'capacity': 'customer', 'odometer': 12,
            'employee_signature': SIGNATURE, 'customer_signature': SIGNATURE,
            'doc_registration': True, 'doc_tax_invoice': True,
        }, **vals))


@tagged('post_install', '-at_install', 'industry360')
class TestPdiHandover(Industry360DealCase):

    def test_tc_pdi_01_open_issue_blocks_passing(self):
        """TC-PDI-01: checklist from the template; pending or open issues block passing."""
        lot = self._make_lot(make_vin(71001))
        pdi = self.env['industry360.vehicle.pdi'].create({'lot_id': lot.id, 'template_id': self.pdi_template.id})
        pdi.action_start()
        self.assertEqual(len(pdi.line_ids), len(self.pdi_template.item_ids))
        self.assertGreaterEqual(len(pdi.line_ids), 10)
        with self.assertRaises(UserError):
            pdi.action_pass()  # all checks pending
        pdi.line_ids.write({'result': 'ok'})
        pdi.line_ids[2].write({'result': 'issue', 'note': 'Paint chip on door'})
        self.assertEqual(pdi.open_issue_count, 1)
        with self.assertRaises(UserError):
            pdi.action_pass()
        with self.assertRaises(UserError):
            pdi.write({'state': 'passed'})
        pdi.line_ids[2].resolved = True
        pdi.action_pass()
        self.assertEqual(pdi.state, 'passed')
        self.assertTrue(pdi.date)
        with self.assertRaises(UserError):
            pdi.line_ids[0].result = 'issue'
        failed = self.env['industry360.vehicle.pdi'].create({'lot_id': lot.id, 'template_id': self.pdi_template.id})
        failed.action_start()
        failed.action_fail()
        self.assertEqual(failed.state, 'failed')
        self.assertEqual(lot._i360_latest_pdi(), failed, 'the latest inspection counts')

    def test_tc_hnd_01_gate_each_condition(self):
        """TC-HND-01: the gate refuses each missing condition, passes when all are met, override is logged."""
        _picking, lots = self._receive([(make_vin(72000 + i), 70000.0) for i in range(1, 8)])
        lot = lambda i: lots[make_vin(72000 + i)]  # noqa: E731
        not_paid_msg = 'not fully paid'

        # 1. order not confirmed
        self._sale(lot(1), confirm=False)
        errors = lot(1)._i360_handover_gate_errors()
        self.assertTrue(any('not confirmed' in e for e in errors), errors)
        with self.assertRaises(UserError):
            lot(1).action_i360_ready_for_handover()

        # 2. no posted invoice
        self._sale(lot(2), invoice=False)
        errors = lot(2)._i360_handover_gate_errors()
        self.assertTrue(any('No posted customer invoice' in e for e in errors), errors)

        # 3. invoice not paid and no financing: the only missing condition
        self._sale(lot(3), pay=False)
        errors = lot(3)._i360_handover_gate_errors()
        self.assertEqual(len(errors), 1, errors)
        self.assertIn(not_paid_msg, errors[0])
        with self.assertRaises(UserError):
            lot(3).action_i360_ready_for_handover()

        # 4. financing approved but not released: still refused; released with letter: accepted
        order4, _inv = self._sale(lot(4), pay=False)
        financing = self.env['industry360.vehicle.financing'].create({
            'sale_order_id': order4.id, 'provider_id': self.finance_bank.id,
            'application_number': 'APP-HND', 'approved_amount': 100000.0})
        # The deal is now financed: its finance documents apply too (Deals module installed).
        self._complete_checklists(order4)
        financing.action_submit()
        financing.action_approve()
        self.assertEqual(len(lot(4)._i360_handover_gate_errors()), 1)
        financing.approval_letter = base64.b64encode(b'%PDF synthetic')
        financing.action_release()
        self.assertEqual(lot(4)._i360_handover_gate_errors(), [])

        # 5. no inspection / inspection with an open issue
        self._sale(lot(5), pdi=False)
        errors = lot(5)._i360_handover_gate_errors()
        self.assertEqual(len(errors), 1, errors)
        self.assertIn('inspection', errors[0])
        self._passed_pdi(lot(5), issue=True)
        self.assertEqual(len(lot(5)._i360_handover_gate_errors()), 1)

        # 6. everything met
        self._sale(lot(6))
        self.assertEqual(lot(6)._i360_handover_gate_errors(), [])
        self.assertEqual(self.env['stock.lot']._i360_zatca_errors(self.env['account.move']), [],
                         'ZATCA check is skipped when l10n_sa_edi is not in use')
        lot(6).with_user(self.vehicle_user).action_i360_ready_for_handover()
        self.assertEqual(lot(6).commercial_state, 'ready')

        # 7. manager override with a reason, logged in the chatter
        self._sale(lot(7), pay=False)
        with self.assertRaises(UserError):
            lot(7).with_user(self.vehicle_manager).action_i360_ready_for_handover(override_reason='  ')
        with self.assertRaises(AccessError):
            lot(7).with_user(self.vehicle_user).action_i360_ready_for_handover(override_reason='VIP customer')
        wizard = self.env['industry360.handover.override.wizard'].with_user(self.vehicle_manager).create(
            {'lot_id': lot(7).id, 'reason': 'Bank transfer confirmed by phone'})
        self.assertIn(not_paid_msg, wizard.missing_checks)
        wizard.action_confirm()
        self.assertEqual(lot(7).commercial_state, 'ready')
        message = lot(7).message_ids.filtered(lambda m: 'Bank transfer confirmed by phone' in (m.body or ''))
        self.assertTrue(message, 'override reason is logged')

    def test_tc_hnd_03_handover_scanned_vin(self):
        """TC-HND-03: a wrong scanned VIN is refused; the right one validates the delivery and is logged."""
        _picking, lots = self._receive([(make_vin(73001), 70000.0)])
        lot = lots[make_vin(73001)]
        order, _inv = self._sale(lot)
        lot.action_i360_ready_for_handover()
        handover = self._handover(lot, make_vin(73002))
        with self.assertRaisesRegex(UserError, 'does not match'):
            handover.action_validate()
        handover.write({'scanned_vin': make_vin(73001).lower(), 'customer_signature': False})
        with self.assertRaisesRegex(UserError, 'customer signature'):
            handover.action_validate()
        handover.write({'customer_signature': SIGNATURE})
        self.assertEqual(handover.sale_order_id, order)
        handover.action_validate()
        self.assertEqual(handover.state, 'done')
        self.assertTrue(handover.handover_datetime)
        self.assertEqual(handover.picking_id.state, 'done')
        self.assertEqual(handover.picking_id.move_line_ids.lot_id, lot)
        self.assertEqual(lot.commercial_state, 'delivered')
        self.assertEqual(lot.odometer, 12)
        self.assertTrue(lot.message_ids.filtered(lambda m: 'Handed over to Synthetic Recipient' in (m.body or '')))
        with self.assertRaises(UserError):
            handover.write({'recipient_name': 'Someone else'})

    def test_handover_requires_ready_state(self):
        _picking, lots = self._receive([(make_vin(74001), 70000.0)])
        lot = lots[make_vin(74001)]
        self._sale(lot)
        handover = self._handover(lot, make_vin(74001))
        with self.assertRaisesRegex(UserError, 'not Ready'):
            handover.action_validate()


@tagged('post_install', '-at_install', 'industry360')
class TestReturnsCost(Industry360DealCase):

    def _sold_and_delivered(self, number, cost=70000.0, price=100000.0):
        picking_in, lots = self._receive([(make_vin(number), cost)])
        lot = lots[make_vin(number)]
        order, invoice = self._sale(lot, price=price)
        delivery = self._deliver(order, lot)
        return lot, order, invoice, delivery, picking_in

    def test_tc_ret_02_return_goes_on_hold_until_new_pdi(self):
        """TC-RET-02: a returned vehicle goes On Hold and is locked until a new PDI passes and a manager releases it."""
        lot, _order, _inv, delivery, _in = self._sold_and_delivered(81001)
        self.assertEqual(lot.commercial_state, 'delivered')
        self._return(delivery, lot)
        self.assertEqual(lot.commercial_state, 'on_hold')
        self.assertTrue(lot.i360_needs_pdi)
        reservation = self._make_reservation(lot)
        with self.assertRaises(UserError):
            reservation.action_reserve()
        with self.assertRaisesRegex(UserError, 'new inspection'):
            lot.with_user(self.vehicle_manager).action_i360_release_hold()
        self._passed_pdi(lot)
        self.assertFalse(lot.i360_needs_pdi)
        with self.assertRaises(AccessError):
            lot.with_user(self.vehicle_user).action_i360_release_hold()
        lot.with_user(self.vehicle_manager).action_i360_release_hold()
        self.assertEqual(lot.commercial_state, 'available')
        reservation.action_reserve()
        self.assertEqual(lot.commercial_state, 'reserved')

    def test_tc_ret_03_credit_note_by_reversal(self):
        """TC-RET-03: after the return, the standard reversal issues the credit note and VIN revenue nets to zero."""
        lot, _order, invoice, delivery, _in = self._sold_and_delivered(82001)
        self._return(delivery, lot)
        row = self.env['industry360.vin.margin.report'].search([('lot_id', '=', lot.id)])
        self.assertAlmostEqual(row.revenue, 100000.0)
        reversal = self.env['account.move.reversal'].with_context(
            active_model='account.move', active_ids=invoice.ids).create({
                'reason': 'Vehicle returned', 'journal_id': invoice.journal_id.id})
        action = reversal.refund_moves()
        credit_note = self.env['account.move'].browse(action.get('res_id'))
        self.assertEqual(credit_note.move_type, 'out_refund')
        credit_note.action_post()
        self.assertEqual(credit_note.reversed_entry_id, invoice)
        self.env.invalidate_all()
        row = self.env['industry360.vin.margin.report'].search([('lot_id', '=', lot.id)])
        self.assertAlmostEqual(row.revenue, 0.0)
        self.assertAlmostEqual(row.cost, 0.0, msg='a fully credited sale has no margin')
        self.assertAlmostEqual(row.margin, 0.0)

    def test_tc_ret_04_old_pdi_does_not_count_after_return(self):
        """TC-RET-04: an inspection passed before the return does not count for the next handover."""
        lot, _order, _inv, delivery, _in = self._sold_and_delivered(83001)
        old_pdi = lot.pdi_ids.filtered(lambda p: p.state == 'passed')
        self.assertTrue(old_pdi)
        self._return(delivery, lot)
        self.assertFalse(lot._i360_latest_pdi(), 'the pre-return inspection is ignored')
        new_pdi = self._passed_pdi(lot)
        self.assertEqual(lot._i360_latest_pdi(), new_pdi)

    def test_tc_cst_01_landed_cost_on_one_vin(self):
        """TC-CST-01: a landed cost on one of two VINs of the same receipt line changes only that VIN's cost."""
        picking, lots = self._receive([(make_vin(91001), 70000.0), (make_vin(91002), 70000.0)], one_line=True)
        lot_a, lot_b = lots[make_vin(91001)], lots[make_vin(91002)]
        self.assertEqual(len(picking.move_ids), 2, 'one stock move per VIN')
        self.assertEqual(len(picking.move_ids.purchase_line_id), 1)
        self.assertAlmostEqual(lot_a.standard_price, 70000.0)
        self.assertAlmostEqual(lot_b.standard_price, 70000.0)
        self._landed_cost(picking, 1500.0, lots=lot_a)
        self.assertAlmostEqual(lot_a.standard_price, 71500.0)
        self.assertAlmostEqual(lot_a.total_value, 71500.0)
        self.assertAlmostEqual(lot_b.standard_price, 70000.0)
        self.assertAlmostEqual(lot_b.total_value, 70000.0)

    def test_tc_cst_02_each_vin_keeps_its_cost(self):
        """TC-CST-02: two VINs of one variant with different purchase prices keep their own cost at sale."""
        _picking, lots = self._receive([(make_vin(92001), 70000.0), (make_vin(92002), 76000.0)])
        lot_a, lot_b = lots[make_vin(92001)], lots[make_vin(92002)]
        self.assertAlmostEqual(lot_a.standard_price, 70000.0)
        self.assertAlmostEqual(lot_b.standard_price, 76000.0)
        def cost_of_sales(move):
            account = self.vehicle.with_company(self.company)._get_product_accounts()['expense']
            return sum(move.line_ids.filtered(
                lambda l: l.display_type == 'cogs' and l.account_id == account).mapped('balance'))

        order, inv = self._sale(lot_b)
        self.assertAlmostEqual(cost_of_sales(inv), 76000.0, msg='the invoice books the cost of the VIN, not the average')
        delivery = self._deliver(order, lot_b)
        self.assertAlmostEqual(delivery.move_ids.value, 76000.0)
        # Invoiced after the delivery, and taken back by a credit note while other costs are in stock.
        _picking, more = self._receive([(make_vin(92003), 81000.0)])
        order_a, _none = self._sale(lot_a, invoice=False)
        self._deliver(order_a, lot_a)
        invoice_a = order_a._create_invoices()
        invoice_a.action_post()
        self.assertAlmostEqual(cost_of_sales(invoice_a), 70000.0)
        refund = invoice_a._reverse_moves([{'invoice_date': invoice_a.invoice_date}])
        refund.action_post()
        self.assertAlmostEqual(cost_of_sales(refund), -70000.0)
        self.assertAlmostEqual(more[make_vin(92003)].standard_price, 81000.0)
        self.assertAlmostEqual(lot_a.standard_price, 70000.0)
        row = self.env['industry360.vin.margin.report'].search([('lot_id', '=', lot_b.id)])
        self.assertAlmostEqual(row.cost, 76000.0)

    def test_tc_cst_03_landed_cost_after_sale(self):
        """TC-CST-03: a landed cost validated after the sale reaches the VIN's cost in the margin report."""
        lot, _order, _inv, delivery, picking_in = self._sold_and_delivered(93001)
        self.assertAlmostEqual(delivery.move_ids.value, 70000.0)
        cost = self._landed_cost(picking_in, 2000.0, lots=lot)
        self.env.invalidate_all()
        receipt_move = picking_in.move_ids
        self.assertAlmostEqual(receipt_move.value, 72000.0, msg='the receipt value includes the landed cost')
        row = self.env['industry360.vin.margin.report'].search([('lot_id', '=', lot.id)])
        self.assertAlmostEqual(row.cost, 72000.0)
        self.assertAlmostEqual(row.margin, 28000.0)
        # How Odoo 19 itself handles it (documented, not changed by this module):
        self.assertAlmostEqual(row.delivery_value, 70000.0, msg='the delivery value is not revised')
        self.assertFalse(cost.account_move_id, 'no stock entry when nothing of the receipt is left in stock')

    def test_tc_cst_04_return_at_original_cost(self):
        """TC-CST-04: a returned vehicle comes back at its original cost."""
        lot, _order, _inv, delivery, _in = self._sold_and_delivered(94001, cost=68000.0)
        return_picking = self._return(delivery, lot)
        self.assertAlmostEqual(return_picking.move_ids.value, 68000.0)
        self.assertAlmostEqual(lot.standard_price, 68000.0)
        self.assertAlmostEqual(lot.total_value, 68000.0)

    def test_tc_mrg_01_margin_report(self):
        """TC-MRG-01: margin report numbers equal invoice revenue minus VIN cost."""
        picking_in, lots = self._receive([(make_vin(95001), 70000.0)])
        lot = lots[make_vin(95001)]
        self._landed_cost(picking_in, 1000.0, lots=lot)
        order, invoice = self._sale(lot, price=100000.0)
        self._deliver(order, lot)
        self.env.invalidate_all()
        row = self.env['industry360.vin.margin.report'].search([('lot_id', '=', lot.id)])
        self.assertEqual(len(row), 1)
        self.assertEqual(row.sale_order_id, order)
        self.assertAlmostEqual(row.revenue, invoice.amount_untaxed)
        self.assertAlmostEqual(row.revenue, 100000.0)
        self.assertAlmostEqual(row.cost, 71000.0)
        self.assertAlmostEqual(row.margin, 29000.0)
        self.assertAlmostEqual(row.margin_percent, 29.0)
        # The status shows its label, not the technical key (EN and AR).
        self.assertEqual(row._fields['commercial_state'].type, 'selection')
        self.assertEqual(row.commercial_state, 'delivered')
        labels = dict(row._fields['commercial_state']._description_selection(self.env))
        self.assertEqual(labels['delivered'], 'Delivered')
        if self.env['res.lang']._lang_get('ar_001'):
            ar = dict(row.with_context(lang='ar_001')._fields['commercial_state']._description_selection(
                self.env(context=dict(self.env.context, lang='ar_001'))))
            ar_env = self.env(context=dict(self.env.context, lang='ar_001'))
            lot_ar = dict(self.env['stock.lot']._fields['commercial_state']._description_selection(ar_env))
            self.assertEqual(ar['delivered'], lot_ar['delivered'], 'same Arabic label as on the vehicle')
        with self.assertRaises(AccessError):
            self.env['industry360.vin.margin.report'].with_user(self.vehicle_user).search([])
        self.assertTrue(self.env['industry360.vin.margin.report'].with_user(self.vehicle_manager).search(
            [('lot_id', '=', lot.id)]))

    def test_tc_mrg_02_no_margin_without_posted_invoice(self):
        """TC-MRG-02: a reserved or confirmed but uninvoiced VIN is not in the margin report."""
        _picking, lots = self._receive([(make_vin(96001), 68000.0), (make_vin(96002), 68000.0)])
        reserved, confirmed = lots[make_vin(96001)], lots[make_vin(96002)]
        self._sale(reserved, confirm=False)
        _order, invoice = self._sale(confirmed, invoice=False)
        self.assertFalse(invoice)
        self.env.invalidate_all()
        Report = self.env['industry360.vin.margin.report']
        self.assertFalse(Report.search([('lot_id', 'in', (reserved | confirmed).ids)]),
                         'no posted invoice, no margin row')
        self.assertEqual(reserved.commercial_state, 'reserved')
