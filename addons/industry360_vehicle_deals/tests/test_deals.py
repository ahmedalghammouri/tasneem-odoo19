import base64
from datetime import timedelta

from odoo import Command, fields
from odoo.exceptions import AccessError, UserError
from odoo.tests import new_test_user, tagged

from odoo.addons.industry360_automotive.tests.common import make_vin
from odoo.addons.industry360_automotive.tests.test_handover_cost import Industry360DealCase

SIGNATURE = base64.b64encode(b'synthetic-signature')


class DealCase(Industry360DealCase):
    """Users, accessories and helpers of the deal tests."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company.write({'i360_dep_mode': 'advance', 'i360_dep_required': False,
                           'i360_disc_sales_pct': 0.0, 'i360_disc_sales_amount': 0.0,
                           'i360_disc_manager_pct': 0.0, 'i360_disc_manager_amount': 0.0,
                           'i360_tradein_gm_threshold': 0.0})
        cls.seller = new_test_user(cls.env, login='i360_deal_seller', company_id=cls.company.id,
                                   groups='sales_team.group_sale_salesman,industry360_automotive.group_vehicle_user')
        cls.manager = new_test_user(cls.env, login='i360_deal_manager', company_id=cls.company.id,
                                    groups='sales_team.group_sale_salesman_all_leads,industry360_automotive.group_vehicle_manager,'
                                           'stock.group_stock_user')
        cls.gm = new_test_user(cls.env, login='i360_deal_gm', company_id=cls.company.id,
                               groups='sales_team.group_sale_salesman_all_leads,industry360_vehicle_deals.group_vehicle_general_manager')
        cls.evaluator = new_test_user(cls.env, login='i360_deal_evaluator', company_id=cls.company.id,
                                      groups='sales_team.group_sale_salesman,industry360_vehicle_deals.group_used_car_evaluator')
        cls.cashier = new_test_user(cls.env, login='i360_deal_cashier', company_id=cls.company.id,
                                    groups='industry360_vehicle_management.group_vehicle_cashier')
        cls.accessory_catalog = cls.env['industry360.vehicle.accessory'].create({'name': 'Synthetic Floor Mats'})
        cls.mats = cls.env['product.product'].create({
            'name': 'Synthetic Floor Mats', 'type': 'consu', 'list_price': 1000.0,
            'categ_id': cls.env.ref('industry360_vehicle_deals.product_category_accessories').id,
            'i360_accessory_id': cls.accessory_catalog.id})
        cls.tint = cls.env['product.product'].create({
            'name': 'Synthetic Window Tint', 'type': 'consu', 'list_price': 2000.0,
            'categ_id': cls.env.ref('industry360_vehicle_deals.product_category_accessories').id})
        DealCase.n = 0

    # -- helpers -----------------------------------------------------------------
    def _lot(self):
        DealCase.n += 1
        lot = self._make_lot(make_vin(880 + DealCase.n, 'TSTDL'), company=False)
        self.env['stock.quant']._update_available_quantity(self.vehicle, self.stock_location, 1, lot_id=lot)
        return lot

    def _quote(self, price=100000.0, user=None, extra_lines=(), lot=None):
        lot = lot or self._lot()
        lines = [Command.create({'product_id': self.vehicle.id, 'product_uom_qty': 1, 'price_unit': price,
                                 'tax_ids': [Command.clear()]})]
        lines += [Command.create(dict(vals, tax_ids=[Command.clear()])) for vals in extra_lines]
        order = self.env['sale.order'].with_user(user or self.seller).create({
            'partner_id': self.customer.id, 'warehouse_id': self.warehouse.id, 'order_line': lines})
        vehicle_line = order.order_line.filtered(lambda l: l.product_id == self.vehicle)
        self.env['industry360.reserve.vin.wizard'].create(
            {'sale_line_id': vehicle_line.id, 'lot_id': lot.id}).action_confirm()
        return order.with_user(self.env.user), lot

    def _deposit(self, order, amount):
        deposit = self.env['industry360.vehicle.deposit'].with_user(self.seller).create(
            {'sale_order_id': order.id, 'amount': amount, 'payment_method': 'transfer'})
        deposit.with_user(self.cashier).action_confirm_receipt()
        return deposit

    def _attach(self, name='synthetic.pdf'):
        return self.env['ir.attachment'].create({'name': name, 'datas': base64.b64encode(b'%PDF-1.4 synthetic')})

    def _complete(self, lines):
        for line in lines.filtered(lambda l: l.applicable):
            if line.attachment_required:
                line.attachment_ids = [Command.link(self._attach().id)]
            line.action_mark_done()

    def _handover(self, lot, **vals):
        handover = self.env['industry360.vehicle.handover'].create(dict({
            'lot_id': lot.id, 'recipient_name': 'Synthetic Recipient', 'recipient_id_number': '1000000001',
            'scanned_vin': lot.name, 'employee_signature': SIGNATURE, 'customer_signature': SIGNATURE,
            'odometer': 12, 'keys_count': 2}, **vals))
        return handover

    def _to_ready(self, order, lot, financing=None):
        """Confirm, invoice, pay, PDI and documents, then Ready for Handover."""
        order.action_confirm()
        invoice = order._create_invoices()
        invoice.action_post()
        if not financing:
            self._pay(invoice)
        self._passed_pdi(lot)
        self._complete(order.i360_doc_line_ids)
        lot.with_user(self.manager).action_i360_ready_for_handover()
        return invoice


@tagged('post_install', '-at_install', 'industry360')
class TestDeals(DealCase):
    """Vehicle Management Phase 2. Synthetic data only."""

    # -- 1. stages ----------------------------------------------------------------
    def test_deal_01_stages(self):
        """DEAL-01: the stage follows reservation, deposit, financing, invoice, ready and delivery."""
        order = self.env['sale.order'].create({
            'partner_id': self.customer.id, 'warehouse_id': self.warehouse.id,
            'order_line': [Command.create({'product_id': self.vehicle.id, 'product_uom_qty': 1, 'price_unit': 100000.0,
                                           'tax_ids': [Command.clear()]})]})
        self.assertEqual(order.i360_deal_stage, 'quotation')
        lot = self._lot()
        self.env['industry360.reserve.vin.wizard'].create(
            {'sale_line_id': order.order_line.id, 'lot_id': lot.id}).action_confirm()
        self.assertEqual(order.i360_deal_stage, 'reserved')
        self._deposit(order, 10000.0)
        self.assertEqual(order.i360_deal_stage, 'deposit')
        since = order.i360_deal_stage_date
        order.note = 'unrelated change'
        order.flush_recordset()
        self.assertEqual(order.i360_deal_stage_date, since, 'the stage date moves only when the stage changes')
        financing = self.env['industry360.vehicle.financing'].create({
            'sale_order_id': order.id, 'provider_id': self.finance_bank.id, 'application_number': 'APP-DEAL-01',
            'approved_amount': 70000.0, 'customer_down_payment': 20000.0})
        financing.action_submit()
        financing.action_approve()
        self.assertEqual(order.i360_deal_stage, 'financing')
        self.assertEqual(order.i360_payment_type, 'finance')
        order.action_confirm()
        invoice = order._create_invoices()
        invoice.action_post()
        self.assertEqual(order.i360_deal_stage, 'invoiced')
        self._passed_pdi(lot)
        self._complete(order.i360_doc_line_ids)
        lot.with_user(self.manager).action_i360_ready_for_handover(override_reason='Synthetic: bank pays later')
        self.assertEqual(order.i360_deal_stage, 'ready')
        self._complete(order.i360_handover_line_ids)
        self._handover(lot).action_validate()
        self.assertEqual(order.i360_deal_stage, 'delivered')
        self.assertEqual(lot.commercial_state, 'delivered')

    def test_deal_01b_cancelled(self):
        """DEAL-01b: a cancelled deal is in the Cancelled stage (hidden by the default filter)."""
        order, _lot = self._quote()
        order.i360_cancel_reason = 'Synthetic: customer changed mind'
        order._action_cancel()
        self.assertEqual(order.i360_deal_stage, 'cancel')
        open_ids = self.env['sale.order'].search([('i360_has_vehicle', '=', True), ('state', '!=', 'cancel')]).ids
        self.assertNotIn(order.id, open_ids)

    # -- 2. discount measurement ------------------------------------------------------
    def test_deal_02_discount_measurement(self):
        """DEAL-02: line discount, lowered price and complimentary accessory all count as discount."""
        order, _lot = self._quote(price=100000.0)
        self.assertEqual(order.i360_disc_amount, 0.0)
        order.order_line.discount = 2.0
        self.assertAlmostEqual(order.i360_disc_amount, 2000.0)
        self.assertAlmostEqual(order.i360_disc_pct, 2.0)
        order.order_line.write({'discount': 0.0, 'price_unit': 97000.0})
        self.assertAlmostEqual(order.i360_disc_amount, 3000.0)
        order.write({'order_line': [Command.create({'product_id': self.mats.id, 'product_uom_qty': 1,
                                                    'i360_acc_charge': 'complimentary', 'tax_ids': [Command.clear()]})]})
        mats_line = order.order_line.filtered(lambda l: l.product_id == self.mats)
        self.assertTrue(mats_line.i360_is_accessory)
        self.assertEqual(mats_line.i360_acc_fitting, 'fitted')
        self.assertEqual(mats_line.discount, 100.0)
        self.assertAlmostEqual(order.i360_acc_compl_amount, 1000.0)
        self.assertAlmostEqual(order.i360_disc_amount, 4000.0)
        self.assertAlmostEqual(order.i360_list_total, 101000.0)
        self.assertAlmostEqual(order.i360_disc_pct, round(400000.0 / 101000.0, 2))

    # -- 3. approval levels, refusal, reset ----------------------------------------------
    def test_deal_03_approval_levels(self):
        """DEAL-03: within the salesperson limit no approval; then Vehicle Manager; above it General Manager."""
        self.company.write({'i360_disc_sales_pct': 2.0, 'i360_disc_sales_amount': 2000.0,
                            'i360_disc_manager_pct': 5.0, 'i360_disc_manager_amount': 5000.0})
        order, _lot = self._quote(price=99000.0)
        self.assertEqual(order.i360_disc_level_required, 'none')
        order.order_line.price_unit = 97000.0
        self.assertEqual(order.i360_disc_level_required, 'manager')
        order.order_line.price_unit = 92000.0
        self.assertEqual(order.i360_disc_level_required, 'gm')
        order.with_user(self.seller).action_i360_request_discount_approval()
        self.assertEqual(order.i360_disc_state, 'requested')
        self.assertTrue(order.activity_ids, 'the request creates an activity')
        self.assertTrue(order.activity_ids[:1].user_id.has_group('industry360_vehicle_deals.group_vehicle_general_manager'),
                        'the request goes to a General Manager')
        with self.assertRaises(AccessError):
            order.with_user(self.manager).action_i360_approve_discount('Synthetic')
        with self.assertRaises(UserError):
            order.with_user(self.gm).action_i360_approve_discount('')
        order.with_user(self.gm).action_i360_approve_discount('Synthetic: loyal customer')
        self.assertEqual(order.i360_disc_state, 'approved')
        self.assertEqual(order.i360_disc_approver_id, self.gm)
        self.assertEqual(order.i360_disc_approved_amount, 8000.0)
        self.assertTrue(order.i360_disc_ok)

    def test_deal_04_default_every_discount_needs_manager(self):
        """DEAL-04: with no limits (pending Tasneem) any discount needs a Vehicle Manager; confirm is refused."""
        order, _lot = self._quote(price=99500.0)
        self.assertEqual(order.i360_disc_level_required, 'manager')
        with self.assertRaises(UserError):
            order.with_user(self.seller).action_confirm()
        order.with_user(self.seller).action_i360_request_discount_approval()
        order.with_user(self.manager).action_i360_reject_discount('Synthetic: too much')
        self.assertEqual(order.i360_disc_state, 'rejected')
        with self.assertRaises(UserError):
            order.with_user(self.seller).action_confirm()
        order.with_user(self.seller).action_i360_request_discount_approval()
        order.with_user(self.manager).action_i360_approve_discount('Synthetic: approved')
        order.with_user(self.seller).action_confirm()
        self.assertEqual(order.state, 'sale')

    def test_deal_05_change_resets_approval(self):
        """DEAL-05: any change of price, discount or accessories after approval resets it."""
        order, _lot = self._quote(price=99000.0)
        order.with_user(self.seller).action_i360_request_discount_approval()
        order.with_user(self.manager).action_i360_approve_discount('Synthetic')
        self.assertEqual(order.i360_disc_state, 'approved')
        order.order_line.filtered(lambda l: l.product_id == self.vehicle).price_unit = 98000.0
        self.assertEqual(order.i360_disc_state, 'none')
        with self.assertRaises(UserError):
            order.with_user(self.seller).action_confirm()
        order.with_user(self.seller).action_i360_request_discount_approval()
        order.with_user(self.manager).action_i360_approve_discount('Synthetic')
        order.write({'order_line': [Command.create({'product_id': self.tint.id, 'product_uom_qty': 1,
                                                    'i360_acc_charge': 'complimentary', 'tax_ids': [Command.clear()]})]})
        self.assertEqual(order.i360_disc_state, 'none', 'a complimentary accessory resets the approval')
        with self.assertRaises(UserError):
            order.write({'i360_disc_state': 'approved'})

    def test_deal_05b_manager_confirms_own_discount(self):
        """DEAL-05b: a Vehicle Manager may confirm a deal within the manager level directly."""
        order, _lot = self._quote(price=99000.0, user=self.manager)
        order.with_user(self.manager).action_confirm()
        self.assertEqual(order.state, 'sale')

    # -- 4. accessories -----------------------------------------------------------------
    def test_deal_06_accessories_fill_fitted_list(self):
        """DEAL-06: fitted accessories join the vehicle's list on delivery; loose ones do not; Phase 1 tags migrate."""
        order, lot = self._quote(extra_lines=[
            {'product_id': self.mats.id, 'product_uom_qty': 1, 'i360_acc_fitting': 'fitted'},
            {'product_id': self.tint.id, 'product_uom_qty': 1, 'i360_acc_fitting': 'loose'}])
        order.with_user(self.manager).action_confirm()
        self.assertFalse(lot.i360_fitted_accessory_ids)
        self._deliver(order, lot)
        fitted = lot.i360_fitted_accessory_ids
        self.assertEqual(fitted.product_id, self.mats)
        self.assertEqual(fitted.source, 'deal')
        self.assertIn(self.accessory_catalog, lot.i360_vm_accessory_ids)
        # Migration of Phase 1 tags (idempotent).
        other = self._lot()
        tag = self.env['industry360.vehicle.accessory'].create({'name': 'Synthetic Roof Rack'})
        other.i360_vm_accessory_ids = [Command.link(tag.id)]
        Fitted = self.env['industry360.vehicle.fitted.accessory']
        Fitted._i360_migrate_phase1()
        Fitted._i360_migrate_phase1()
        self.assertEqual(other.i360_fitted_accessory_ids.accessory_id, tag)
        self.assertEqual(other.i360_fitted_accessory_ids.source, 'phase1')

    # -- 5. checklists ------------------------------------------------------------------
    def test_deal_07_documents_block_ready(self):
        """DEAL-07: Ready for Handover is blocked until required documents are done; manager override is logged."""
        order, lot = self._quote()
        order.action_confirm()
        invoice = order._create_invoices()
        invoice.action_post()
        self._pay(invoice)
        self._passed_pdi(lot)
        docs = order.i360_doc_line_ids
        self.assertTrue(docs)
        self.assertFalse(any(docs.filtered(lambda l: l.applies_to == 'finance').mapped('applicable')),
                         'finance documents do not apply to a cash deal')
        with self.assertRaises(UserError):
            lot.with_user(self.manager).action_i360_ready_for_handover()
        with self.assertRaises(UserError):
            docs.filtered('attachment_required')[:1].action_mark_done()
        with self.assertRaises(UserError):
            docs[:1].write({'done': True})
        with self.assertRaises(AccessError):
            lot.with_user(self.seller).action_i360_ready_for_handover(override_reason='Synthetic')
        lot.with_user(self.manager).action_i360_ready_for_handover(override_reason='Synthetic: copies follow')
        self.assertEqual(lot.commercial_state, 'ready')
        self.assertIn('Synthetic: copies follow', lot.message_ids[:1].body)

    def test_deal_08_handover_checklist_and_dealer_fields(self):
        """DEAL-08: delivery blocked until required handover items are done; dealer fields; warranty = delivery date."""
        order, lot = self._quote()
        self._to_ready(order, lot)
        handover = self._handover(lot, i360_plate='SYN 1234', i360_istimara_number='IST-0001',
                                  i360_istimara_expiry=fields.Date.today() + timedelta(days=365),
                                  i360_policy_number='POL-0001')
        with self.assertRaises(UserError):
            handover.action_validate()
        self._complete(order.i360_handover_line_ids)
        handover.action_validate()
        self.assertEqual(handover.state, 'done')
        self.assertEqual(lot.i360_plate, 'SYN 1234')
        self.assertEqual(lot.i360_istimara_number, 'IST-0001')
        self.assertEqual(lot.i360_keys_delivered, 2)
        self.assertEqual(lot.i360_warranty_start,
                         fields.Datetime.context_timestamp(handover, handover.handover_datetime).date())
        html = self.env['ir.actions.report']._render_qweb_html(
            'industry360_automotive_reports.report_handover_record', handover.ids)[0].decode()
        self.assertIn('SYN 1234', html)
        self.assertIn('i360_handover_checklist', html)

    def test_deal_08b_handover_override(self):
        """DEAL-08b: a Vehicle Manager overrides the handover checklist with a reason, logged."""
        order, lot = self._quote()
        self._to_ready(order, lot)
        with self.assertRaises(AccessError):
            order.with_user(self.seller).action_i360_override_handover_checklist('Synthetic')
        with self.assertRaises(UserError):
            order.with_user(self.manager).action_i360_override_handover_checklist('')
        order.with_user(self.manager).action_i360_override_handover_checklist('Synthetic: customer in a hurry')
        self._handover(lot).action_validate()
        self.assertEqual(lot.commercial_state, 'delivered')
        self.assertEqual(order.i360_handover_override_by_id, self.manager)

    # -- 6. trade-ins ----------------------------------------------------------------------
    def _tradein(self, order=None, value=40000.0, **vals):
        return self.env['industry360.vehicle.tradein'].with_user(self.seller).create(dict({
            'partner_id': self.customer.id, 'sale_order_id': order.id if order else False,
            'company_id': self.company.id, 'make': 'Synthetic Make', 'model': 'Synthetic Model', 'year': 2020,
            'vin': make_vin(DealCase.n + 500, 'TSTTR'), 'odometer': 85000, 'offered_value': value}, **vals))

    def test_deal_09_tradein_states_and_rights(self):
        """DEAL-09: evaluator evaluates, manager approves, GM above the threshold; value fixed after approval."""
        DealCase.n += 1
        tradein = self._tradein()
        self.assertTrue(tradein.condition_line_ids, 'default condition checklist')
        with self.assertRaises(AccessError):
            tradein.with_user(self.seller).action_evaluate()
        tradein.with_user(self.evaluator).action_evaluate()
        self.assertEqual(tradein.state, 'evaluated')
        self.assertEqual(tradein.evaluator_id, self.evaluator)
        with self.assertRaises(AccessError):
            tradein.with_user(self.seller).action_approve()
        tradein.with_user(self.manager).action_approve()
        self.assertEqual(tradein.state, 'approved')
        self.assertEqual(tradein.approved_value, 40000.0)
        with self.assertRaises(UserError):
            tradein.with_user(self.seller).write({'offered_value': 45000.0})
        # Second level above the threshold.
        self.company.i360_tradein_gm_threshold = 30000.0
        DealCase.n += 1
        big = self._tradein(value=50000.0)
        big.with_user(self.evaluator).action_evaluate()
        self.assertTrue(big.needs_gm)
        big.with_user(self.manager).action_approve()
        self.assertEqual(big.state, 'evaluated', 'still waiting for the General Manager')
        big.with_user(self.gm).action_approve()
        self.assertEqual(big.state, 'approved')
        self.assertEqual(big.gm_approved_by_id, self.gm)
        # Expiry.
        DealCase.n += 1
        old = self._tradein(value=10000.0)
        old.with_user(self.evaluator).action_evaluate()
        old._i360_set({'validity_date': fields.Date.today() - timedelta(days=1)})
        self.env['industry360.vehicle.tradein']._cron_expire()
        self.assertEqual(old.state, 'expired')

    def test_deal_10_tradein_intake(self):
        """DEAL-10: received trade-in: used variant, lot in Used Cars at the approved value, draft bill without tax;
        used cars stay out of the new-vehicle kanban and the allowance reduces the balance."""
        order, _lot = self._quote()
        DealCase.n += 1
        tradein = self._tradein(order=order, value=40000.0)
        tradein.with_user(self.evaluator).action_evaluate()
        tradein.with_user(self.manager).action_approve()
        tradein.with_user(self.seller).action_accept()
        self.assertEqual(order.i360_tradein_allowance, 40000.0)
        self.assertEqual(order.i360_balance_due, order.amount_total - 40000.0)
        tradein.with_user(self.manager).action_receive()
        self.assertEqual(tradein.state, 'received')
        lot = tradein.lot_id
        self.assertTrue(lot.product_id.product_tmpl_id.i360_is_used)
        self.assertEqual(lot.product_id.tracking, 'serial')
        self.assertEqual(lot.product_id.categ_id, self.env.ref('industry360_vehicle_deals.product_category_used_vehicles'))
        self.assertEqual(tradein.picking_id.state, 'done')
        self.assertEqual(tradein.picking_id.location_dest_id, self.warehouse.i360_used_location_id)
        self.assertAlmostEqual(lot.total_value, 40000.0)
        bill = tradein.bill_id
        self.assertEqual((bill.move_type, bill.state), ('in_invoice', 'draft'))
        self.assertEqual(bill.partner_id, self.customer)
        self.assertFalse(bill.invoice_line_ids.tax_ids)
        self.assertAlmostEqual(bill.amount_total, 40000.0)
        action = self.env.ref('industry360_vehicle_management.action_vm_vehicles')
        domain = [d for d in eval(action.domain, {'allowed_company_ids': [self.company.id]})]
        self.assertNotIn(lot, self.env['stock.lot'].search(domain))
        used = self.env.ref('industry360_vehicle_deals.action_vm_used_cars')
        self.assertIn(lot, self.env['stock.lot'].search(eval(used.domain, {'allowed_company_ids': [self.company.id]})))
        # A deal selling the used car shows the FR-07 warning.
        sale = self.env['sale.order'].create({'partner_id': self.customer.id, 'order_line': [
            Command.create({'product_id': lot.product_id.id, 'product_uom_qty': 1, 'price_unit': 45000.0})]})
        self.company.i360_fr07_confirmed = False
        sale.invalidate_recordset(['i360_fr07_pending'])
        self.assertTrue(sale.i360_fr07_pending)
        self.company.i360_fr07_confirmed = True
        sale.invalidate_recordset(['i360_fr07_pending'])
        self.assertFalse(sale.i360_fr07_pending)

    # -- 7. FNC-03 ---------------------------------------------------------------------------
    def test_deal_11_fnc03(self):
        """DEAL-11: financing must match the invoice to the halala; mismatch blocks readiness; override logged;
        the bank pro forma shows the financed amount."""
        order, lot = self._quote(price=100000.0)
        self._deposit(order, 10000.0)
        financing = self.env['industry360.vehicle.financing'].create({
            'sale_order_id': order.id, 'provider_id': self.finance_bank.id, 'application_number': 'APP-DEAL-11',
            'approved_amount': 70000.0, 'customer_down_payment': 19999.99})
        html = self.env['ir.actions.report']._render_qweb_html(
            'industry360_automotive_reports.report_vehicle_proforma', order.ids)[0].decode()
        self.assertIn('i360_proforma_financing', html)
        self.assertIn('70,000.01', html, 'financed amount = total - deposits - trade-in - down payment')
        financing.action_submit()
        financing.action_approve()
        order.action_confirm()
        invoice = order._create_invoices()
        invoice.action_post()
        self._passed_pdi(lot)
        self._complete(order.i360_doc_line_ids)
        self.assertTrue(order.i360_fnc_mismatch)
        self.assertAlmostEqual(order.i360_fnc_difference, 0.01)
        with self.assertRaises(UserError) as error:
            lot.with_user(self.manager).action_i360_ready_for_handover()
        self.assertIn('FNC-03', str(error.exception))
        financing.write({'customer_down_payment': 20000.0})
        order.invalidate_recordset()
        self.assertFalse(order.i360_fnc_mismatch)
        financing.write({'customer_down_payment': 15000.0})
        lot.with_user(self.manager).action_i360_ready_for_handover(override_reason='Synthetic: bank letter amended')
        self.assertEqual(lot.commercial_state, 'ready')

    # -- 8. DMS switch, multi-company ---------------------------------------------------------
    def test_deal_12_dms_switch(self):
        """DEAL-12: with vehicle sales in the DMS the deal's confirm, invoice and handover actions are locked."""
        order, _lot = self._quote()
        self.assertFalse(order.i360_dms_locked)
        self.company.dms_owns_vehicle_sales = True
        order.invalidate_recordset(['i360_dms_locked'])
        self.assertTrue(order.i360_dms_locked)
        arch = self.env.ref('industry360_vehicle_deals.view_vm_deal_form').arch
        self.assertIn('i360_dms_locked', arch)
        with self.assertRaises(UserError):
            order.with_user(self.manager).action_confirm()
        order.state = 'sale'
        with self.assertRaises(UserError):
            order.action_i360_deal_handover()
        self.company.dms_owns_vehicle_sales = False

    def test_deal_13_multi_company(self):
        """DEAL-13: trade-ins and checklist lines of another branch are not visible."""
        other = self.env['res.company'].create({'name': 'Synthetic Branch Deals'})
        DealCase.n += 1
        mine = self._tradein()
        theirs = self.env['industry360.vehicle.tradein'].create({
            'partner_id': self.customer.id, 'company_id': other.id, 'make': 'X', 'model': 'Y', 'offered_value': 1.0})
        visible = self.env['industry360.vehicle.tradein'].with_user(self.seller).search([])
        self.assertIn(mine, visible)
        self.assertNotIn(theirs, visible)
        order, _lot = self._quote()
        lines = self.env['industry360.deal.checklist.line'].with_user(self.seller).search([('order_id', '=', order.id)])
        self.assertTrue(lines)
        other_order = self.env['sale.order'].create({
            'partner_id': self.customer.id, 'company_id': other.id,
            'order_line': [Command.create({'product_id': self.vehicle.id, 'product_uom_qty': 1, 'price_unit': 1.0,
                                           'tax_ids': [Command.clear()]})]})
        self.assertTrue(other_order.sudo().i360_checklist_line_ids)
        hidden = self.env['industry360.deal.checklist.line'].with_user(self.seller).search(
            [('order_id', '=', other_order.id)])
        self.assertFalse(hidden)

    # -- v0.8.1 review fixes -----------------------------------------------------------------------
    def test_deal_14_v081_language_and_formats(self):
        """DEAL-14 (v0.8.1): plain years; the approval To-Do is in the approver's language with formatted amounts
        and the translated role; seeded condition items have their Arabic; Confirm hidden while pending."""
        for xmlid in ('industry360_vehicle_deals.view_vehicle_tradein_list',
                      'industry360_vehicle_deals.view_vehicle_tradein_form'):
            arch = self.env.ref(xmlid).arch
            self.assertRegex(arch, r'name="year"[^>]*enable_formatting', xmlid)
        self.env['res.lang']._activate_lang('ar_001')
        (self.manager | self.gm | self.env.ref('base.user_admin')).write({'lang': 'ar_001'})
        order, _lot = self._quote(price=98500.0)
        order.with_user(self.seller).action_i360_request_discount_approval()
        activity = order.activity_ids[:1]
        self.assertIn('اعتماد الخصم', activity.summary)
        self.assertIn('1,500.00', activity.note)
        self.assertIn('مدير السيارات', activity.note)
        self.assertNotIn('Vehicle Manager', activity.note)
        arch = self.env.ref('industry360_vehicle_deals.view_vm_deal_form').arch
        self.assertIn("i360_disc_state == 'requested'", arch)
        DealCase.n += 1
        tradein = self._tradein()
        first = tradein.condition_line_ids.sorted('sequence')[:1]
        self.assertEqual(first.with_context(lang='en_US').name, 'Exterior body and paint')
        self.assertNotEqual(first.with_context(lang='ar_001').name, 'Exterior body and paint')

    def test_deal_15_v081_checklists_and_handover(self):
        """DEAL-15 (v0.8.1): only items for the deal's payment type show; handovers get a branch number; the v0.4
        check boxes become done checklist items; the old fields are hidden from the form."""
        order, lot = self._quote()
        self.assertFalse(order.i360_doc_line_ids.filtered(lambda l: l.applies_to == 'finance'))
        self.assertTrue(order.i360_checklist_line_ids.filtered(lambda l: l.applies_to == 'finance'),
                        'finance items exist but are hidden from a cash deal')
        self._to_ready(order, lot)
        self._complete(order.i360_handover_line_ids)
        handover = self._handover(lot)
        handover.action_validate()
        self.assertTrue(handover.name.startswith('HND/'), handover.name)
        # Migration of the v0.4 check boxes into the checklist.
        order2, lot2 = self._quote()
        self._to_ready(order2, lot2)
        order2.with_user(self.manager).action_i360_override_handover_checklist('Synthetic: old record')
        old = self._handover(lot2)
        old.with_context(i360_handover_engine=True).write({'doc_plates': True})
        old.action_validate()
        self.env['industry360.vehicle.handover']._i360_migrate_handover_documents()
        plates = order2.i360_handover_line_ids.filtered(lambda l: l.code == 'doc_plates')
        self.assertTrue(plates.done)
        arch = self.env['industry360.vehicle.handover'].get_view(
            self.env.ref('industry360_automotive.view_vehicle_handover_form').id)['arch']
        self.assertRegex(arch, r'<group[^>]*invisible="[^"]*"[^>]*>\s*<field name="doc_registration"')

    def test_deal_16_v081_card_proforma_used_price(self):
        """DEAL-16 (v0.8.1): photo fallback ends with a car silhouette; a financed pro forma shows one block;
        a used car has no price after intake and its deal cannot be confirmed until a manager sets one."""
        bare = self.env['product.product'].create({'name': 'Synthetic bare car', 'type': 'consu', 'is_storable': True,
                                                   'tracking': 'serial', 'is_vehicle': True, 'list_price': 1.0})
        order = self.env['sale.order'].create({'partner_id': self.customer.id, 'order_line': [
            Command.create({'product_id': bare.id, 'product_uom_qty': 1, 'price_unit': 1.0})]})
        self.assertEqual(order.i360_deal_image, self.env['sale.order']._i360_silhouette())
        financed, _lot = self._quote()
        self._deposit(financed, 5000.0)
        self.env['industry360.vehicle.financing'].create({
            'sale_order_id': financed.id, 'provider_id': self.finance_bank.id, 'application_number': 'APP-V081',
            'approved_amount': 75000.0, 'customer_down_payment': 20000.0})
        html = self.env['ir.actions.report']._render_qweb_html(
            'industry360_automotive_reports.report_vehicle_proforma', financed.ids)[0].decode()
        self.assertIn('i360_proforma_financing', html)
        self.assertNotIn('i360_proforma_deposits', html)
        cash, _lot = self._quote()
        self._deposit(cash, 5000.0)
        html = self.env['ir.actions.report']._render_qweb_html(
            'industry360_automotive_reports.report_vehicle_proforma', cash.ids)[0].decode()
        self.assertIn('i360_proforma_deposits', html)
        # Used car price.
        deal, _lot = self._quote()
        DealCase.n += 1
        tradein = self._tradein(order=deal, value=30000.0)
        tradein.with_user(self.evaluator).action_evaluate()
        tradein.with_user(self.manager).action_approve()
        tradein.with_user(self.seller).action_accept()
        tradein.with_user(self.manager).action_receive()
        used = tradein.lot_id
        self.assertEqual(used.product_id.lst_price, 0.0)
        self.assertTrue(used.i360_price_not_set)
        sale = self.env['sale.order'].create({'partner_id': self.customer.id, 'warehouse_id': self.warehouse.id,
                                              'order_line': [Command.create({'product_id': used.product_id.id,
                                                                             'product_uom_qty': 1, 'price_unit': 0.0,
                                                                             'tax_ids': [Command.clear()]})]})
        self.env['industry360.reserve.vin.wizard'].create(
            {'sale_line_id': sale.order_line.id, 'lot_id': used.id}).action_confirm()
        with self.assertRaises(UserError):
            sale.with_user(self.manager).action_confirm()
        with self.assertRaises(AccessError):
            used.with_user(self.seller).write({'i360_used_price': 35000.0})
        used.with_user(self.manager).write({'i360_used_price': 35000.0})
        self.assertFalse(used.i360_price_not_set)
        sale.order_line.price_unit = 35000.0
        sale.with_user(self.manager).action_confirm()
        self.assertEqual(sale.state, 'sale')
