import base64
from datetime import timedelta

from odoo import Command, fields
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tests import tagged

from .common import Industry360VehicleCase, make_vin

INCOME_TYPES = ('income', 'income_other')


@tagged('post_install', '-at_install', 'industry360')
class TestSalesCycle(Industry360VehicleCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.vehicle_tmpl.write({'invoice_policy': 'order', 'list_price': 100000.0})
        cls.bank_journal = cls.env['account.journal'].search(
            [('type', '=', 'bank'), ('company_id', '=', cls.company.id)], limit=1)
        cls.finance_bank = cls.env['res.partner'].create({'name': 'Synthetic Finance Bank', 'is_company': True})

    # ------------------------------------------------------------------
    # helpers
    # ------------------------------------------------------------------
    def _stocked_lot(self, number, product=None, location=None):
        lot = self._make_lot(make_vin(number), product=product)
        self.env['stock.quant']._update_available_quantity(
            lot.product_id, location or self.stock_location, 1, lot_id=lot)
        return lot

    def _order(self, user=None, company=None, partner=None):
        model = self.env['sale.order']
        if user:
            model = model.with_user(user)
        if company:
            model = model.with_company(company)
        vals = {
            'partner_id': (partner or self.customer).id,
            'order_line': [Command.create({'product_id': self.vehicle.id, 'product_uom_qty': 1,
                                           'price_unit': 100000.0})],
        }
        if company:
            vals['company_id'] = company.id
        return model.create(vals)

    def _reserve_line(self, line, lot, user=None):
        wizard_model = self.env['industry360.reserve.vin.wizard']
        if user:
            wizard_model = wizard_model.with_user(user)
        wizard = wizard_model.create({'sale_line_id': line.id, 'lot_id': lot.id})
        wizard.action_confirm()
        return line.i360_reservation_ids.filtered(lambda r: r.lot_id == lot)

    def _deposit(self, order, amount):
        payment = self.env['account.payment'].with_context(force_payment_move=True).create({
            'payment_type': 'inbound',
            'partner_type': 'customer',
            'partner_id': order.partner_id.id,
            'amount': amount,
            'journal_id': self.bank_journal.id,
            'i360_sale_order_id': order.id,
        })
        payment.action_post()
        return payment

    def _invoice(self, order):
        invoice = order._create_invoices()
        invoice.action_post()
        return invoice

    # ------------------------------------------------------------------
    # tests
    # ------------------------------------------------------------------
    def test_tc_sal_01_reserve_from_order_and_confirm(self):
        """TC-SAL-01: reserve a VIN from the order line; confirming requires the reservation."""
        self.company.reservation_days = 5
        lot = self._stocked_lot(11001)
        not_in_stock = self._make_lot(make_vin(11002))
        on_hold = self._stocked_lot(11003)
        on_hold._i360_set_commercial_state('on_hold')
        other_tmpl = self.env['product.template'].create({
            'name': 'Synthetic SUV', 'type': 'consu', 'is_storable': True, 'tracking': 'serial', 'is_vehicle': True})
        other_variant_lot = self._stocked_lot(11004, product=other_tmpl.product_variant_id)

        order = self._order(user=self.sales_user)
        line = order.order_line
        with self.assertRaises(UserError):
            order.action_confirm()

        wizard = self.env['industry360.reserve.vin.wizard'].with_user(self.sales_user).create(
            {'sale_line_id': line.id, 'lot_id': lot.id})
        self.assertIn(lot, wizard.available_lot_ids)
        for excluded in (not_in_stock, on_hold, other_variant_lot):
            self.assertNotIn(excluded, wizard.available_lot_ids)
        before = fields.Datetime.now()
        wizard.action_confirm()
        reservation = line.i360_reservation_ids
        self.assertEqual(len(reservation), 1)
        self.assertEqual(reservation.state, 'active')
        self.assertEqual(reservation.sale_order_id, order)
        self.assertEqual(reservation.lot_id, lot)
        self.assertAlmostEqual(reservation.date_expiry, before + timedelta(days=5), delta=timedelta(minutes=5))
        self.assertEqual(lot.commercial_state, 'reserved')
        self.assertEqual(line.i360_reserved_vins, lot.name)

        bad = self.env['industry360.reserve.vin.wizard'].create({'sale_line_id': line.id, 'lot_id': not_in_stock.id})
        with self.assertRaises(UserError):
            bad.action_confirm()

        order.with_user(self.sales_user).action_confirm()
        self.assertEqual(order.state, 'sale')
        self.assertEqual(reservation.state, 'converted', 'a confirmed sale keeps the vehicle; the reservation no longer expires')
        self.assertEqual(lot.commercial_state, 'reserved')

    def test_tc_sal_04_reserve_wizard_from_line_button(self):
        """TC-SAL-04: the Reserve VIN wizard opened like the line button (view defaults) shows the
        order, product and warehouse, offers the VIN, and explains when none is in this warehouse."""
        from odoo.tests import Form
        lot = self._stocked_lot(14001)
        order = self._order()
        action = order.order_line.action_i360_reserve_vin()
        with Form(self.env[action['res_model']].with_context(**action['context'])) as wizard_form:
            self.assertEqual(wizard_form.sale_order_id, order)
            self.assertEqual(wizard_form.product_id, self.vehicle)
            self.assertEqual(wizard_form.warehouse_id, order.warehouse_id)
            self.assertIn(lot, wizard_form.available_lot_ids)
            self.assertFalse(wizard_form.availability_message)
            wizard_form.lot_id = lot
        wizard = wizard_form.save()
        wizard.action_confirm()
        self.assertEqual(order.order_line.i360_reservation_ids.lot_id, lot)

        other_wh = self.env['stock.warehouse'].create({'name': 'Synthetic Empty Branch', 'code': 'SEB'})
        other_lot = self._stocked_lot(14002)
        empty_order = self._order()
        empty_order.warehouse_id = other_wh
        action = empty_order.order_line.action_i360_reserve_vin()
        with Form(self.env[action['res_model']].with_context(**action['context'])) as wizard_form:
            self.assertFalse(wizard_form.available_lot_ids)
            self.assertIn('SEB', wizard_form.availability_message)
            self.assertIn(f'{self.warehouse.name} (1)', wizard_form.availability_message)
            wizard_form.lot_id = other_lot
        with self.assertRaises(UserError):
            wizard_form.save().action_confirm()

    def test_tc_sal_03_dms_owns_vehicle_sales(self):
        """TC-SAL-03: with dms_owns_vehicle_sales, confirmation needs a manager-set standalone flag."""
        self.company.dms_owns_vehicle_sales = True
        lot = self._stocked_lot(13001)
        order = self._order()
        self._reserve_line(order.order_line, lot)
        with self.assertRaises(UserError):
            order.action_confirm()
        with self.assertRaises(AccessError):
            order.with_user(self.sales_user).write({'standalone_channel': True})
        order.with_user(self.vehicle_manager).write({'standalone_channel': True})
        order.action_confirm()
        self.assertEqual(order.state, 'sale')

        # Orders without vehicles are not affected.
        service = self.env['product.product'].create({'name': 'Synthetic Service', 'type': 'service'})
        plain = self.env['sale.order'].create({
            'partner_id': self.customer.id,
            'order_line': [Command.create({'product_id': service.id, 'product_uom_qty': 1})]})
        plain.action_confirm()
        self.assertEqual(plain.state, 'sale')

    def test_tc_hnd_02_deliver_only_reserved_lot(self):
        """TC-HND-02: delivering a different VIN than the reserved one is refused."""
        lot_a = self._stocked_lot(21001)
        lot_b = self._stocked_lot(21002)
        order = self._order()
        self._reserve_line(order.order_line, lot_a)
        order.action_confirm()
        picking = order.picking_ids
        self.assertEqual(len(picking), 1)
        picking.action_assign()
        move = picking.move_ids
        move.move_line_ids.unlink()
        self.env['stock.move.line'].create({
            'move_id': move.id, 'picking_id': picking.id, 'product_id': self.vehicle.id,
            'product_uom_id': move.product_uom.id, 'location_id': move.location_id.id,
            'location_dest_id': move.location_dest_id.id, 'lot_id': lot_b.id, 'quantity': 1})
        move.picked = True
        with self.assertRaisesRegex(UserError, lot_b.name):
            picking.button_validate()
        self.assertEqual(lot_b.commercial_state, 'available')
        move.move_line_ids.lot_id = lot_a
        picking.button_validate()
        self.assertEqual(picking.state, 'done')
        self.assertEqual(lot_a.commercial_state, 'delivered')
        self.assertEqual(lot_b.commercial_state, 'available')

    def test_tc_fnc_01_financing_fields(self):
        """TC-FNC-01: financing record fields and workflow."""
        order = self._order()
        financing = self.env['industry360.vehicle.financing'].with_user(self.sales_user).create({
            'sale_order_id': order.id,
            'provider_id': self.finance_bank.id,
            'application_number': 'APP-0001',
            'customer_down_payment': 20000.0,
        })
        self.assertEqual(financing.state, 'draft')
        self.assertEqual(financing.partner_id, self.customer)
        self.assertEqual(financing.company_id, order.company_id)
        with self.assertRaises(UserError):
            financing.write({'state': 'released'})
        financing.action_submit()
        with self.assertRaises(UserError):
            financing.action_approve()  # no approved amount yet
        financing.approved_amount = 80000.0
        financing.action_approve()
        with self.assertRaises(UserError):
            financing.action_release()  # no approval letter yet
        financing.write({
            'approval_letter': base64.b64encode(b'%PDF-1.4 synthetic approval letter'),
            'approval_letter_filename': 'approval.pdf',
        })
        financing.action_release()
        self.assertEqual(financing.state, 'released')
        self.assertEqual(financing.approved_amount, 80000.0)
        self.assertEqual(financing.customer_down_payment, 20000.0)
        self.assertTrue(financing.approval_letter)
        with self.assertRaises(UserError):
            self.env['industry360.vehicle.financing'].create({
                'sale_order_id': order.id, 'provider_id': self.finance_bank.id,
                'application_number': 'APP-0002', 'state': 'released'})

    def test_tc_bpo_01_bank_po_unique_per_company(self):
        """TC-BPO-01: duplicate Bank PO refused in a company, allowed in another company."""
        financing_model = self.env['industry360.vehicle.financing']
        order1, order2 = self._order(), self._order()
        financing_model.create({'sale_order_id': order1.id, 'provider_id': self.finance_bank.id,
                                'application_number': 'A1', 'bank_po_number': 'BPO-001'})
        with self.assertRaisesRegex(ValidationError, 'BPO-001'):
            financing_model.create({'sale_order_id': order2.id, 'provider_id': self.finance_bank.id,
                                    'application_number': 'A2', 'bank_po_number': ' BPO-001 '})
        second = financing_model.create({'sale_order_id': order2.id, 'provider_id': self.finance_bank.id,
                                         'application_number': 'A2'})
        with self.assertRaises(ValidationError):
            second.write({'bank_po_number': 'BPO-001'})

        company2 = self.env['res.company'].create({'name': 'Synthetic Bank PO Company'})
        self.env.user.company_ids |= company2
        order3 = self._order(company=company2)
        other = financing_model.with_company(company2).create({
            'sale_order_id': order3.id, 'provider_id': self.finance_bank.id,
            'application_number': 'A3', 'bank_po_number': 'BPO-001'})
        self.assertEqual(other.company_id, company2)
        self.env.cr.execute("""
            SELECT indexdef FROM pg_indexes
             WHERE tablename = 'industry360_vehicle_financing' AND indexdef ILIKE '%%UNIQUE%%'
               AND indexdef ILIKE '%%bank_po_number%%'
        """)
        indexdef = self.env.cr.fetchone()
        self.assertTrue(indexdef)
        self.assertIn('company_id', indexdef[0])

    def test_tc_bpo_02_po_and_invoice_carry_reference(self):
        """TC-BPO-02: the purchase order and the customer invoice carry the Bank PO number."""
        lot = self._stocked_lot(32001)
        order = self._order()
        self._reserve_line(order.order_line, lot)
        order.action_confirm()
        purchase = self.env['purchase.order'].create({
            'partner_id': self.supplier.id,
            'order_line': [Command.create({'product_id': self.vehicle.id, 'product_qty': 1, 'price_unit': 70000.0})],
        })
        financing = self.env['industry360.vehicle.financing'].create({
            'sale_order_id': order.id, 'provider_id': self.finance_bank.id,
            'application_number': 'APP-BPO', 'purchase_order_id': purchase.id, 'bank_po_number': 'BPO-777'})
        self.assertEqual(purchase.bank_po_number, 'BPO-777')
        self.assertEqual(order.bank_po_number, 'BPO-777')
        invoice = self._invoice(order)
        self.assertEqual(invoice.bank_po_number, 'BPO-777')
        financing.bank_po_number = 'BPO-778'
        self.assertEqual(invoice.bank_po_number, 'BPO-778', 'a corrected number reaches existing invoices')
        self.assertEqual(purchase.bank_po_number, 'BPO-778')
        self.assertEqual(self.env['account.move'].search([('bank_po_number', '=', 'BPO-778')]), invoice)
        self.assertEqual(self.env['purchase.order'].search([('bank_po_number', '=', 'BPO-778')]), purchase)
        groups = self.env['account.move']._read_group(
            [('bank_po_number', '!=', False)], ['bank_po_number'], ['__count'])
        self.assertIn(('BPO-778', 1), groups)

    def test_tc_fin_05_deposit_is_advance_applied_to_invoice(self):
        """TC-FIN-05: a deposit is an advance (no revenue) and is applied to the final invoice."""
        lot = self._stocked_lot(35001)
        order = self._order()
        reservation = self._reserve_line(order.order_line, lot)
        payment = self._deposit(order, 10000.0)
        payment.i360_reservation_id = reservation
        self.assertTrue(payment.move_id, 'the deposit has a journal entry')
        self.assertFalse(payment.move_id.line_ids.filtered(lambda l: l.account_id.account_type in INCOME_TYPES),
                         'no revenue at deposit time')
        receivable = payment.move_id.line_ids.filtered(lambda l: l.account_id.account_type == 'asset_receivable')
        self.assertAlmostEqual(sum(receivable.mapped('balance')), -10000.0)
        self.assertEqual(order.i360_deposit_total, 10000.0)
        self.assertEqual(reservation.deposit_ids, payment)

        order.action_confirm()
        invoice = self._invoice(order)
        self.assertTrue(invoice.line_ids.filtered(lambda l: l.account_id.account_type in INCOME_TYPES))
        self.assertAlmostEqual(invoice.amount_residual, invoice.amount_total - 10000.0)
        self.assertEqual(invoice.payment_state, 'partial')
        self.assertTrue(all(receivable.mapped('reconciled')), 'the deposit is fully used on the invoice')

    def test_tc_res_05b_cancel_with_deposit_requires_decision(self):
        """TC-RES-05b: cancelling an order with a deposit needs a decision approved by a Vehicle Manager."""
        lot = self._stocked_lot(55001)
        # Salespeople only see their own orders, so the sales user owns this one.
        order = self._order(user=self.sales_user).with_user(self.env.user)
        reservation = self._reserve_line(order.order_line, lot)
        self._deposit(order, 5000.0)
        payments_before = self.env['account.payment'].search_count([])
        with self.assertRaises(UserError):
            order.action_cancel()  # no reason
        order.i360_cancel_reason = 'Customer withdrew'
        with self.assertRaises(UserError):
            order.action_cancel()  # no decision
        order.with_user(self.sales_user).deposit_decision = 'retain'
        with self.assertRaises(UserError):
            order.action_cancel()  # decision not approved
        with self.assertRaises(AccessError):
            order.with_user(self.sales_user).action_i360_approve_deposit_decision()
        with self.assertRaises(UserError):
            order.with_user(self.sales_user).write({'deposit_decision_approver_id': self.sales_user.id})
        order.with_user(self.vehicle_manager).action_i360_approve_deposit_decision()
        self.assertEqual(order.deposit_decision_approver_id, self.vehicle_manager)
        order.action_cancel()
        self.assertEqual(order.state, 'cancel')
        self.assertEqual(reservation.state, 'cancelled')
        self.assertEqual(reservation.cancel_reason, 'Customer withdrew')
        self.assertEqual(lot.commercial_state, 'available')
        self.assertEqual(self.env['account.payment'].search_count([]), payments_before,
                         'the decision is recorded only; no payment is created')

    def test_cancel_without_deposit_releases_lot(self):
        lot = self._stocked_lot(56001)
        order = self._order()
        reservation = self._reserve_line(order.order_line, lot)
        order.action_confirm()
        with self.assertRaises(UserError):
            order.action_cancel()
        order.i360_cancel_reason = 'Duplicate order'
        order.action_cancel()
        self.assertEqual(reservation.state, 'cancelled')
        self.assertEqual(lot.commercial_state, 'available')

    def test_tc_ret_01_cancel_after_invoice_needs_credit_note(self):
        """TC-RET-01: after a posted invoice, cancelling is refused until a credit note fully reverses it."""
        lot = self._stocked_lot(61001)
        order = self._order()
        self._reserve_line(order.order_line, lot)
        order.action_confirm()
        invoice = self._invoice(order)
        order.i360_cancel_reason = 'Financing rejected'
        with self.assertRaisesRegex(UserError, 'credit note'):
            order.action_cancel()
        self.assertEqual(order.state, 'sale')
        credit_note = invoice._reverse_moves(cancel=True)
        self.assertEqual(credit_note.state, 'posted')
        self.assertEqual(invoice.payment_state, 'reversed')
        order.action_cancel()
        self.assertEqual(order.state, 'cancel')
        self.assertEqual(lot.commercial_state, 'available')
