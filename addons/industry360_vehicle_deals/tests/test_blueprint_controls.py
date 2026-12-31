import base64
from contextlib import contextmanager
from datetime import timedelta

from odoo import Command, fields
from odoo.exceptions import AccessError, RedirectWarning, UserError
from odoo.tests import Form, new_test_user, tagged

from odoo.addons.industry360_automotive.tests.common import make_vin

from .test_deals import DealCase


# a real 1x1 picture: the customer's signature is an image field
PIXEL = 'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNkYPhfDwAChwGA60e6kgAAAABJRU5ErkJggg=='


@tagged('post_install', '-at_install', 'industry360')
class TestBlueprintControls(DealCase):
    """Final Blueprint controls (v0.10.0), with the settings on as delivered. Synthetic data only."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company.write({'i360_quote_reserve': True, 'i360_receipt_inspection': True,
                           'i360_bank_po_required': True, 'i360_bill_variance_check': True, 'reservation_days': 3})
        cls.buyer = new_test_user(cls.env, login='i360_bc_buyer', company_id=cls.company.id,
                                  groups='purchase.group_purchase_user,account.group_account_invoice,'
                                         'stock.group_stock_user')
        cls.purchase_manager = new_test_user(cls.env, login='i360_bc_purchase_manager', company_id=cls.company.id,
                                             groups='purchase.group_purchase_manager,account.group_account_invoice')
        cls.warehouse_user = new_test_user(cls.env, login='i360_bc_warehouse', company_id=cls.company.id,
                                           groups='stock.group_stock_user')

    @contextmanager
    def assertBlocked(self, message):
        """The action is refused with this message, and rolled back as for a real user."""
        with self.assertRaises(UserError) as error:
            yield
        self.assertRegex(str(error.exception), message)

    def _draft(self, lot=None, partner=None, price=100000.0, user=None):
        lot = lot if lot is not None else self._lot()
        return self.env['sale.order'].with_user(user or self.seller).create({
            'partner_id': (partner or self.customer).id, 'warehouse_id': self.warehouse.id,
            'order_line': [Command.create({'product_id': self.vehicle.id, 'product_uom_qty': 1, 'price_unit': price,
                                           'i360_vin_id': lot.id, 'tax_ids': [Command.clear()]})]}), lot

    # -- T-201 ----------------------------------------------------------------------------------
    def test_bc_01_issuing_reserves_three_days(self):
        """T-201: issuing the quotation reserves the VIN for three days; it is released if not confirmed."""
        order, lot = self._draft()
        self.assertEqual(lot.commercial_state, 'available', 'a draft reserves nothing')
        order.action_quotation_sent()
        self.assertEqual(lot.commercial_state, 'reserved')
        reservation = order.i360_reservation_ids
        self.assertEqual(reservation.state, 'active')
        self.assertAlmostEqual(reservation.date_expiry, fields.Datetime.now() + timedelta(days=3),
                               delta=timedelta(minutes=2))
        reservation.with_context(i360_reservation_engine=True).sudo().date_expiry = \
            fields.Datetime.now() - timedelta(minutes=1)
        self.env['industry360.vehicle.reservation']._cron_expire_reservations()
        self.assertEqual((reservation.state, lot.commercial_state), ('expired', 'available'))

    def test_bc_02_issuing_needs_a_free_vin(self):
        """T-201: no VIN, or a VIN reserved for somebody else, stops the quotation."""
        order, _lot = self._draft(lot=self.env['stock.lot'])
        with self.assertBlocked('VIN'):
            order.action_quotation_send()
        with self.assertBlocked('VIN'):
            order.action_quotation_sent()
        first, lot = self._draft(partner=self.env['res.partner'].create({'name': 'Synthetic First'}))
        first.action_quotation_sent()
        other, _lot = self._draft(lot=lot, partner=self.env['res.partner'].create({'name': 'Synthetic Second'}))
        with self.assertBlocked(lot.name):
            other.action_quotation_sent()

    def test_bc_03_vin_change_moves_the_reservation(self):
        """T-201: another VIN on an issued quotation releases the first and reserves the second."""
        order, first = self._draft()
        order.action_quotation_sent()
        second = self._lot()
        order.write({'order_line': [Command.update(order.order_line.id, {'i360_vin_id': second.id})]})
        self.assertEqual((first.commercial_state, second.commercial_state), ('available', 'reserved'))
        self.assertEqual(order.order_line.i360_reserved_vins, second.name)

    def test_bc_04_confirm_from_draft(self):
        """T-201: a quotation confirmed at once reserves its chosen VIN on the way."""
        order, lot = self._draft(price=self.vehicle.lst_price)
        order.action_confirm()
        self.assertEqual((order.state, lot.commercial_state), ('sale', 'reserved'))
        self.assertEqual(order.i360_reservation_ids.state, 'converted')

    # -- T-202 ----------------------------------------------------------------------------------
    def test_bc_05_one_open_quotation(self):
        """T-202: a second open quotation for the same customer and vehicle needs a Vehicle Manager."""
        first, _lot = self._draft()
        first.action_quotation_sent()
        second, _lot = self._draft()
        self.assertEqual(second.i360_same_quotation_id, first)
        with self.assertBlocked(first.name):
            second.action_quotation_sent()
        with self.assertRaises(AccessError):
            second.action_i360_allow_second_quotation('Synthetic: fleet')
        second.with_user(self.manager).action_i360_allow_second_quotation('Synthetic: fleet')
        second.action_quotation_sent()
        self.assertEqual(second.state, 'sent')
        self.assertEqual(second.i360_dup_approver_id, self.manager)

    def test_bc_06_versions(self):
        """T-202: every change after issuing is kept as a version."""
        order, _lot = self._draft()
        self.assertFalse(order.i360_version)
        order.action_quotation_sent()
        self.assertEqual(order.i360_version, 1)
        order.note = 'Unrelated'
        self.assertEqual(order.i360_version, 1)
        order.write({'order_line': [Command.update(order.order_line.id, {'price_unit': 101000.0})]})
        self.assertEqual(order.i360_version, 2)
        self.assertEqual(order.i360_version_ids.sorted('number').mapped('amount_total'), [100000.0, 101000.0])
        with self.assertRaises(AccessError):
            order.i360_version_ids[:1].with_user(self.manager).write({'amount_total': 1.0})
        html = self.env['ir.actions.report']._render_qweb_html(
            'industry360_automotive_reports.report_vehicle_quotation', order.ids)[0].decode()
        self.assertIn('i360_quotation_version', html)

    # -- T-203 ----------------------------------------------------------------------------------
    def test_bc_07_no_duplicate_customer(self):
        """T-203: phone in any format, ID, registration and VAT number find the registered customer."""
        Partner = self.env['res.partner'].with_user(self.seller)
        existing = Partner.create({'name': 'Synthetic Unique', 'phone': '+966 55 123 4567'})
        for phone in ('0551234567', '٠٥٥١٢٣٤٥٦٧', '00966551234567'):
            with self.assertRaises(RedirectWarning) as error:
                Partner.create({'name': 'Synthetic Copy', 'phone': phone})
            self.assertEqual(error.exception.args[1]['res_id'], existing.id, 'the message opens the record')
        existing.write({'i360_national_id': '1098765432'})
        with self.assertRaises(RedirectWarning):
            Partner.create({'name': 'Synthetic Copy', 'i360_national_id': '1098765432'})
        Partner.create({'name': 'Synthetic Fleet Co', 'is_company': True, 'company_registry': '2050111222'})
        with self.assertRaises(RedirectWarning):
            Partner.create({'name': 'Synthetic Copy', 'is_company': True, 'company_registry': '2050 111 222'})
        # A contact inside the same company may share its phone; a manager can keep a duplicate.
        Partner.create({'name': 'Synthetic Contact', 'parent_id': existing.id, 'phone': '0551234567'})
        with self.assertRaises(AccessError):
            Partner.create({'name': 'Synthetic Copy', 'phone': '0551234567', 'i360_duplicate_reason': 'Family'})
        manager = new_test_user(self.env, login='i360_bc_contact_manager', company_id=self.company.id,
                                groups='base.group_partner_manager,industry360_automotive.group_vehicle_manager')
        Partner.with_user(manager).create({'name': 'Synthetic Copy', 'phone': '0551234567',
                                           'i360_duplicate_reason': 'Family member'})

    # -- T-204 ----------------------------------------------------------------------------------
    def test_bc_08_pricelist_is_not_a_discount(self):
        """T-204: an approved price list needs no approval; a manual discount below it does."""
        self.assertTrue(self.seller.has_group('product.group_product_pricelist'))
        self.vehicle.list_price = 100000.0
        pricelist = self.env['product.pricelist'].create({
            'name': 'Synthetic Campaign', 'item_ids': [Command.create({
                'applied_on': '3_global', 'compute_price': 'percentage', 'percent_price': 5.0})]})
        order = self.env['sale.order'].with_user(self.seller).create({
            'partner_id': self.customer.id, 'warehouse_id': self.warehouse.id, 'pricelist_id': pricelist.id,
            'order_line': [Command.create({'product_id': self.vehicle.id, 'product_uom_qty': 1,
                                           'i360_vin_id': self._lot().id, 'tax_ids': [Command.clear()]})]})
        self.assertEqual(order.amount_untaxed, 95000.0)
        self.assertEqual((order.i360_disc_amount, order.i360_disc_level_required), (0.0, 'none'))
        order.order_line.price_unit = 90000.0
        order.order_line.discount = 0.0
        self.assertEqual(order.i360_disc_amount, 5000.0)
        self.assertNotEqual(order.i360_disc_level_required, 'none')

    def test_bc_09_whole_order_discount_needs_approval(self):
        """T-204: Odoo's order discount line counts as a discount (it escaped the approval before)."""
        self.vehicle.list_price = 100000.0
        order, _lot = self._draft()
        self.env['sale.order.discount'].create({
            'sale_order_id': order.id, 'discount_type': 'amount', 'discount_amount': 3000.0}).action_apply_discount()
        self.assertEqual(order.i360_disc_amount, 3000.0)
        self.assertFalse(order.i360_disc_ok)
        with self.assertBlocked('approval'):
            order.with_user(self.seller).action_confirm()

    def test_bc_10_coupon(self):
        """T-204: a coupon of an approved program lowers the price without a discount approval."""
        self.vehicle.list_price = 100000.0
        program = self.env['loyalty.program'].create({
            'name': 'Synthetic Coupon', 'program_type': 'promo_code', 'applies_on': 'current', 'trigger': 'with_code',
            'rule_ids': [Command.create({'mode': 'with_code', 'code': 'SYNTHETIC10'})],
            'reward_ids': [Command.create({'reward_type': 'discount', 'discount': 1000.0,
                                           'discount_mode': 'per_order', 'discount_applicability': 'order'})]})
        order, _lot = self._draft()
        status = order._try_apply_code('SYNTHETIC10')
        self.assertNotIn('error', status)
        coupon, rewards = next(iter(status.items()))
        order._apply_program_reward(rewards, coupon)
        self.assertTrue(order.order_line.filtered('is_reward_line'), program.name)
        self.assertEqual(order.amount_untaxed, 99000.0)
        self.assertTrue(order.i360_disc_ok)
        order.action_confirm()
        self.assertEqual(order.state, 'sale')

    # -- T-205 ----------------------------------------------------------------------------------
    def test_bc_11_price_locked_after_confirmation(self):
        """T-205: the price of a confirmed deal is final; only a Vehicle Manager can unlock it."""
        order, _lot = self._draft(price=self.vehicle.lst_price)
        order.action_confirm()
        self.assertTrue(order.locked)
        with self.assertRaises(UserError):
            order.order_line.price_unit = 1.0
        with self.assertRaises(AccessError):
            order.action_unlock()
        order.with_user(self.manager).action_unlock()
        self.assertFalse(order.locked)

    # -- T-207 ----------------------------------------------------------------------------------
    def test_bc_12_bank_po_before_invoicing(self):
        """T-207: a financed sale is invoiced only with its Bank PO; the report shows invoice and collection."""
        order, _lot = self._quote()
        financing = self.env['industry360.vehicle.financing'].create({
            'sale_order_id': order.id, 'provider_id': self.finance_bank.id, 'application_number': 'APP-BC-12',
            'approved_amount': 100000.0})
        order.action_confirm()
        with self.assertBlocked('Bank PO'):
            order._create_invoices()
        financing.bank_po_number = 'BPO-BC-12'
        self.assertEqual(financing.i360_collection_state, 'not_invoiced')
        invoice = order._create_invoices()
        invoice.action_post()
        self.assertEqual(invoice.bank_po_number, 'BPO-BC-12')
        self.assertEqual((financing.i360_collection_state, financing.i360_invoice_names), ('open', invoice.name))
        self._pay(invoice)
        financing.invalidate_recordset()
        self.assertEqual(financing.i360_collection_state, 'paid')
        report = self.env['ir.actions.report']
        for name, record in (('industry360_automotive_reports.report_vehicle_quotation', order),
                             ('account.report_invoice', invoice),
                             ('industry360_automotive_reports.report_bank_deals', financing)):
            self.assertIn('BPO-BC-12', report._render_qweb_html(name, record.ids)[0].decode(), name)

    # -- T-209 ----------------------------------------------------------------------------------
    def test_bc_13_cancellation_with_approval(self):
        """T-209: a salesperson requests the cancellation with a reason; a Vehicle Manager decides."""
        order, lot = self._draft()
        order.action_quotation_sent()
        with self.assertBlocked('reason'):
            order.action_cancel()
        order.action_i360_cancel_deal('Synthetic: customer withdrew')
        self.assertEqual((order.state, order.i360_cancel_state), ('sent', 'requested'))
        self.assertTrue(order.sudo().i360_cancel_activity_id)
        with self.assertBlocked('approval'):
            order.action_cancel()
        with self.assertRaises(AccessError):
            order.action_i360_approve_cancel()
        order.with_user(self.manager).action_i360_reject_cancel('Synthetic: call the customer')
        self.assertEqual((order.state, order.i360_cancel_state), ('sent', 'rejected'))
        order.action_i360_cancel_deal('Synthetic: customer withdrew')
        order.with_user(self.manager).action_i360_approve_cancel()
        self.assertEqual((order.state, lot.commercial_state), ('cancel', 'available'))
        self.assertEqual(order.i360_cancel_approver_id, self.manager)

    def test_bc_14_cancel_confirmed_and_draft(self):
        """T-209: a manager cancels a confirmed, locked deal; a draft never issued needs only a reason."""
        order, lot = self._draft(price=self.vehicle.lst_price)
        order.action_confirm()
        order.with_user(self.manager).action_i360_cancel_deal('Synthetic: stock error')
        self.assertEqual((order.state, lot.commercial_state), ('cancel', 'available'))
        draft, _lot = self._draft()
        draft.action_i360_cancel_deal('Synthetic: typed twice')
        self.assertEqual(draft.state, 'cancel')

    # -- T-210 ----------------------------------------------------------------------------------
    def _delivered(self):
        order, lot = self._quote()
        order.action_confirm()
        invoice = order._create_invoices()
        invoice.action_post()
        self._pay(invoice)
        self._deliver(order, lot)
        self.assertEqual(lot.commercial_state, 'delivered')
        return order, lot, invoice

    def test_bc_15_return_needs_approval(self):
        """T-210: no vehicle comes back without an approved request; closing needs receipt and credit note."""
        order, lot, invoice = self._delivered()
        with self.assertBlocked('delivered'):
            order.with_user(self.manager).action_i360_cancel_deal('Synthetic: too late')
        delivery = order.picking_ids
        wizard = self.env['stock.return.picking'].with_context(
            active_id=delivery.id, active_model='stock.picking').create({'picking_id': delivery.id})
        wizard.product_return_moves.quantity = 1
        loose = wizard._create_return()
        loose.move_ids.move_line_ids.write({'lot_id': lot.id, 'quantity': 1})
        loose.move_ids.picked = True
        with self.assertBlocked('approved return'):
            loose.with_user(self.warehouse_user).with_context(skip_sms=True).button_validate()
        loose.action_cancel()

        inspection = self.env['stock.location'].create({
            'name': 'Synthetic Inspection', 'usage': 'internal', 'company_id': order.company_id.id,
            'location_id': order.warehouse_id.lot_stock_id.id})
        order.warehouse_id.i360_return_location_id = inspection
        request = self.env['industry360.vehicle.return'].with_user(self.seller).create({
            'sale_order_id': order.id, 'lot_id': lot.id, 'reason': 'Synthetic: wrong colour'})
        request.action_request()
        with self.assertRaises(AccessError):
            request.action_approve()
        request.with_user(self.manager).action_approve()
        self.assertEqual(request.state, 'approved')
        with self.assertBlocked('not received'):
            request.action_close()
        picking = request.sudo().picking_id
        picking.move_ids.picked = True
        picking.with_user(self.warehouse_user).with_context(skip_sms=True).button_validate()
        self.assertEqual((picking.state, lot.commercial_state), ('done', 'on_hold'))
        self.assertEqual(lot.sudo().quant_ids.filtered(lambda q: q.quantity > 0).location_id, inspection)
        self.assertTrue(request.received)
        action = request.action_credit_note()
        self.assertEqual(action['context']['active_ids'], invoice.ids)
        reversal = self.env['account.move.reversal'].with_context(**action['context']).create(
            {'journal_id': invoice.journal_id.id})
        reversal.reverse_moves()
        invoice.reversal_move_ids.action_post()
        request.invalidate_recordset()
        request.action_close()
        self.assertEqual(request.state, 'done')

    def test_bc_16_exchange_opens_a_linked_deal(self):
        """T-210: an exchange is a return plus a new deal linked to it."""
        order, lot, _invoice = self._delivered()
        request = self.env['industry360.vehicle.return'].with_user(self.seller).create({
            'sale_order_id': order.id, 'lot_id': lot.id, 'return_type': 'exchange', 'reason': 'Synthetic: bigger car'})
        request.action_request()
        request.with_user(self.manager).action_approve()
        new_order = self.env['sale.order'].browse(request.action_new_deal()['res_id'])
        self.assertEqual((new_order.partner_id, new_order.i360_return_id), (order.partner_id, request))
        self.assertIn(order.name, new_order.origin)

    # -- T-212 ----------------------------------------------------------------------------------
    def test_bc_17_handover_appointment(self):
        """T-212: the appointment is in the handover calendar until the vehicle is handed over."""
        order, lot = self._quote()
        self._to_ready(order, lot)
        when = fields.Datetime.now().replace(microsecond=0) + timedelta(days=1)
        handover = self._handover(lot, i360_appointment=when)
        self.assertEqual(handover.i360_calendar_date, when)

    # -- T-220 ----------------------------------------------------------------------------------
    def test_bc_18_receipt_inspection(self):
        """T-220: a received vehicle is on hold until its inspection passes; defects keep it on hold."""
        picking, lots = self._receive([(make_vin(66001), 70000.0), (make_vin(66002), 70000.0)])
        good, bad = lots[make_vin(66001)], lots[make_vin(66002)]
        for lot in (good, bad):
            self.assertEqual((lot.commercial_state, lot.i360_vm_hold_type), ('on_hold', 'receipt_inspection'))
        with self.assertBlocked('inspection'):
            good.with_user(self.manager)._i360_vm_release('Synthetic')
        self.assertEqual(picking.i360_vm_to_inspect, 2)
        Wizard = self.env['industry360.receipt.inspection.wizard'].with_user(self.warehouse_user)
        Wizard.create({'lot_ids': [Command.set(good.ids)], 'result': 'passed'}).action_confirm()
        self.assertEqual((good.commercial_state, good.i360_inspection_result), ('available', 'passed'))
        self.assertEqual(good.i360_inspection_user_id, self.warehouse_user)
        with self.assertBlocked('defects'):
            Wizard.create({'lot_ids': [Command.set(bad.ids)], 'result': 'failed'}).action_confirm()
        png = base64.b64encode(base64.b64decode(
            'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg=='))
        photo = self.env['ir.attachment'].with_user(self.warehouse_user).create(
            {'name': 'damage.png', 'datas': png, 'mimetype': 'image/png'})
        Wizard.create({'lot_ids': [Command.set(bad.ids)], 'result': 'failed', 'note': 'Synthetic: scratch',
                       'attachment_ids': [Command.set(photo.ids)]}).action_confirm()
        self.assertEqual((bad.commercial_state, bad.i360_vm_hold_type), ('on_hold', 'receipt_defect'))
        bad.with_user(self.manager)._i360_vm_release('Synthetic: repaired')
        self.assertEqual(bad.commercial_state, 'available')

    # -- T-221 and T-223 ------------------------------------------------------------------------
    def test_bc_19_vehicles_on_the_way(self):
        """T-221: ordered vehicles are on the way, by shipment, until received."""
        po = self.env['purchase.order'].create({
            'partner_id': self.supplier.id, 'i360_bill_of_lading': 'BL-SYNTHETIC', 'i360_vessel': 'MV Synthetic',
            'order_line': [Command.create({'product_id': self.vehicle.id, 'product_qty': 3, 'price_unit': 70000.0})]})
        self.assertEqual(po.order_line.i360_qty_on_the_way, 0, 'a request for quotation is not on the way')
        po.button_confirm()
        action = self.env['ir.actions.act_window']._for_xml_id('industry360_automotive.action_vehicles_on_the_way')
        self.assertEqual(action['res_model'], 'purchase.order.line')
        line = self.env['purchase.order.line'].search(
            [('i360_qty_on_the_way', '>', 0), ('i360_bill_of_lading', '=', 'BL-SYNTHETIC')])
        self.assertEqual((line, line.i360_qty_on_the_way), (po.order_line, 3))

    def test_bc_20_bill_differences(self):
        """T-223: a vendor bill that differs from the order is posted only after a purchase manager approves."""
        picking, _lots = self._receive([(make_vin(66101), 70000.0)])
        po = picking.move_ids.purchase_line_id.order_id
        po.action_create_invoice()
        bill = po.invoice_ids
        bill.invoice_date = fields.Date.today()
        self.assertFalse(bill.i360_variance_open)
        bill.invoice_line_ids.price_unit = 71000.0
        self.assertTrue(bill.i360_variance_open)
        with self.assertBlocked('purchase manager'):
            bill.with_user(self.buyer).action_post()
        with self.assertRaises(AccessError):
            bill.with_user(self.buyer).action_i360_approve_variance()
        bill.with_user(self.purchase_manager).action_i360_approve_variance()
        self.assertFalse(bill.i360_variance_open)
        bill.invoice_line_ids.price_unit = 72000.0
        self.assertTrue(bill.i360_variance_open, 'a later change needs a new approval')
        bill.with_user(self.purchase_manager).action_i360_approve_variance()
        bill.with_user(self.buyer).action_post()
        self.assertEqual(bill.state, 'posted')

    # -- T-250 and forms ------------------------------------------------------------------------
    def test_bc_21_out_of_scope_hidden(self):
        """T-250: trade-ins, used cars and the DMS sales switch are not shown until switched on."""
        group = self.env.ref('industry360_vehicle_deals.group_used_cars')
        self.assertFalse(self.manager.has_group('industry360_vehicle_deals.group_used_cars'))
        menus = self.env['ir.ui.menu'].with_user(self.manager)._visible_menu_ids()
        for name in ('menu_vm_tradeins', 'menu_vm_used_cars'):
            self.assertNotIn(self.env.ref('industry360_vehicle_deals.%s' % name).id, menus)
        settings = self.env['res.config.settings'].get_view(view_type='form')['arch']
        self.assertNotIn('dms_owns_vehicle_sales', settings)
        self.env['res.config.settings'].create({'group_i360_used_cars': True}).execute()
        self.assertIn(group, self.env.ref('base.group_user').all_implied_ids, 'one setting brings them back')

    def test_bc_22_forms_open_per_role(self):
        """The deal and return forms work for a salesperson, with the VIN on the line."""
        view = 'industry360_vehicle_deals.view_vm_deal_form'
        lot = self._lot()
        with Form(self.env['sale.order'].with_user(self.seller), view=view) as form:
            form.partner_id = self.customer
            form.warehouse_id = self.warehouse
            with form.order_line.new() as line:
                line.product_id = self.vehicle
                line.i360_vin_id = lot
        order = form.record
        self.assertEqual(order.order_line.i360_vin_id, lot)
        action = lot.with_user(self.seller).action_i360_vm_new_quotation()
        self.assertEqual(action['context']['default_order_line'][0][2]['i360_vin_id'], lot.id)

    # -- D-04, D-19, T-206 ----------------------------------------------------------------------
    def _offer(self, code, scope='order'):
        return self.env['loyalty.program'].create({
            'name': 'Synthetic Offer %s' % code, 'program_type': 'promo_code', 'trigger': 'with_code',
            'applies_on': 'current', 'company_id': self.company.id,
            'rule_ids': [Command.create({'mode': 'with_code', 'code': code})],
            'reward_ids': [Command.create({'reward_type': 'discount', 'discount': 1, 'discount_mode': 'percent',
                                           'discount_applicability': scope,
                                           'discount_product_ids': [Command.set(self.vehicle.ids)]})]})

    def _use_offer(self, order, code, scope='order'):
        self._offer(code, scope)
        coupon, rewards = next(iter(order._try_apply_code(code).items()))
        order._apply_program_reward(rewards, coupon)

    def test_bc_23_one_offer_per_deal(self):
        """D-19: one offer needs no approval, a second one on the same deal needs the General Manager."""
        order, _lot = self._draft(price=self.vehicle.lst_price)
        order = order.with_user(self.env.user)
        self._use_offer(order, 'I360ONE')
        self.assertEqual((order.i360_offer_count, order.i360_disc_level_required), (1, 'none'))
        self._use_offer(order, 'I360TWO', 'specific')
        self.assertEqual(order.i360_offer_count, 2)
        self.assertEqual(order.i360_disc_level_required, 'gm')
        with self.assertRaises(UserError):
            order.with_user(self.seller).action_quotation_send()
        self.company.i360_single_offer = False
        order.invalidate_recordset()
        self.assertEqual(order._i360_disc_required_level(), 'none')

    def test_bc_24_discount_settled_before_sending(self):
        """SAL-01: a salesperson cannot send a discount above the limit; the manager approves it by sending."""
        self.company.write({'i360_disc_sales_pct': 2.0, 'i360_disc_sales_amount': 2000.0,
                            'i360_disc_manager_pct': 5.0, 'i360_disc_manager_amount': 5000.0})
        order, _lot = self._draft(price=97000.0)
        with self.assertRaises(UserError):
            order.action_quotation_send()
        order.with_user(self.manager).action_quotation_send()
        self.assertEqual((order.i360_disc_state, order.i360_disc_approver_id), ('approved', self.manager))

    def test_bc_25_invoice_to_the_provider(self):
        """D-04: the final invoice goes to the provider named in the approval; a deposit invoiced to the customer
        stops it."""
        bank = self.env['res.partner'].create({'name': 'Synthetic Finance Company', 'is_company': True})
        self.company.i360_bank_po_required = False
        order, _lot = self._draft(price=self.vehicle.lst_price)
        order = order.with_user(self.env.user)
        order.action_confirm()
        financing = self.env['industry360.vehicle.financing'].create({
            'sale_order_id': order.id, 'provider_id': bank.id, 'application_number': 'APP-BC25', 'approved_amount': 90000.0,
            'i360_invoice_to': 'provider'})
        self.assertFalse(order._i360_invoice_provider(), 'not before the approval')
        financing.action_submit()
        financing.action_approve()
        self.assertEqual(order._i360_invoice_provider(), bank)
        down = self.env['sale.advance.payment.inv'].with_context(active_ids=order.ids, active_model='sale.order').create(
            {'advance_payment_method': 'fixed', 'fixed_amount': 1000.0})
        deposit_invoice = down._create_invoices(order)
        self.assertEqual(deposit_invoice.partner_id, self.customer, 'the deposit is invoiced to who paid it')
        deposit_invoice.action_post()
        with self.assertBlocked('deposit was invoiced'):
            order._create_invoices(final=True)
        deposit_invoice._reverse_moves(cancel=True)
        invoice = order._create_invoices()
        self.assertEqual(invoice.partner_id, bank)
        self.assertEqual(order.partner_id, self.customer)

    def test_bc_26_online_signature_files_the_agreement(self):
        """T-206: a quotation signed online is filed as the signed agreement and its checklist item is done."""
        order, _lot = self._draft(price=self.vehicle.lst_price)
        order = order.with_user(self.env.user)
        order.action_quotation_sent()
        order.write({'signature': PIXEL, 'signed_by': 'Synthetic Customer', 'signed_on': fields.Datetime.now()})
        order.action_confirm()
        item = self.env.ref('industry360_vehicle_deals.checklist_doc_agreement')
        line = order.i360_checklist_line_ids.filtered(lambda l: l.item_id == item)
        self.assertTrue(line.done)
        self.assertEqual(line.attachment_ids.mimetype, 'application/pdf')
        self.assertIn('Synthetic Customer', line.note)
