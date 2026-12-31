import copy
from datetime import timedelta
from unittest.mock import patch

from odoo import Command, fields
from odoo.exceptions import AccessError, UserError
from odoo.tests import Form, new_test_user, tagged

from odoo.addons.industry360_automotive.tests.common import make_vin
from odoo.addons.industry360_automotive.tests.test_handover_cost import Industry360DealCase

from ..models.dms_message import RETRY_MINUTES


@tagged('post_install', '-at_install', 'industry360')
class TestDmsLink(Industry360DealCase):
    """IF-01 to IF-05 (Final Blueprint, section 04). Synthetic data only, no network."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.Message = cls.env['industry360.dms.message']
        cls.parts_account, cls.labour_account = cls.env['account.account'].create([
            {'name': 'Synthetic Parts Revenue', 'code': 'SYN401', 'account_type': 'income'},
            {'name': 'Synthetic Labour Revenue', 'code': 'SYN402', 'account_type': 'income'}])
        cls.tax = cls.env['account.tax'].create({'name': 'Synthetic VAT 15', 'amount': 15.0, 'type_tax_use': 'sale'})
        cls.finance = new_test_user(cls.env, login='i360_dms_finance', company_id=cls.company.id,
                                    groups='account.group_account_manager,industry360_automotive.group_vehicle_user')
        cls.stock_manager = new_test_user(cls.env, login='i360_dms_stock', company_id=cls.company.id,
                                          groups='stock.group_stock_manager,sales_team.group_sale_manager,purchase.group_purchase_manager')
        cls.company.write({
            'i360_dms_integration_enabled': True, 'i360_dms_branch_code': 'T-B1', 'account_sale_tax_id': cls.tax.id,
            'i360_dms_parts_account_id': cls.parts_account.id, 'i360_dms_labour_account_id': cls.labour_account.id,
            'i360_dms_finance_user_id': cls.finance.id, 'i360_dms_tolerance': 0.0})
        cls.dms_warehouse = cls.env['industry360.dms.warehouse'].create(
            {'code': 'T-W1', 'name': 'Synthetic DMS Store', 'company_id': cls.company.id})
        cls.env['industry360.dms.order.status'].create([
            {'code': 'T-10', 'name': 'Received', 'stage': 'open'}, {'code': 'T-90', 'name': 'Closed', 'stage': 'closed'}])
        cls.now = fields.Datetime.now()
        cls.n = 0

    # -- helpers -------------------------------------------------------------------------------
    def _at(self, minutes=0):
        return (self.now + timedelta(minutes=minutes)).isoformat()

    def _send(self, message_type, payload, ref=None):
        TestDmsLink.n += 1
        message = self.Message._i360_receive(message_type, payload, ref or 'T-MSG-%s' % TestDmsLink.n)
        message._i360_process()
        return message

    def _customer(self, number=1, **extra):
        return dict({'dms_customer_id': 'T-C%s' % number, 'name': 'Synthetic DMS Customer %s' % number,
                     'mobile': '05510000%02d' % number}, **extra)

    def _vehicle(self, vin, **extra):
        return dict({'vin': vin, 'dms_vehicle_id': 'T-V1', 'brand': 'Synthetic', 'model': 'X', 'timestamp': self._at()}, **extra)

    def _order(self, vin, status='T-10', **extra):
        return dict({'order_no': 'T-RO1', 'branch': 'T-B1', 'vin': vin, 'customer': self._customer(), 'pay_type': 'customer',
                     'status': status, 'date_open': self._at(), 'timestamp': self._at()}, **extra)

    def _invoice(self, **extra):
        return dict({
            'invoice_no': 'T-INV1', 'invoice_date': self._at(), 'document_type': 'invoice', 'pay_type': 'customer',
            'branch': 'T-B1', 'customer': self._customer(), 'lines': [
                {'type': 'part', 'part_no': 'P-1', 'description': 'Synthetic filter', 'quantity': 2, 'unit_price': 100.0,
                 'discount_percent': 10, 'vat_rate': 15, 'vat_amount': 27.0},
                {'type': 'labour', 'description': 'Synthetic labour', 'quantity': 1, 'unit_price': 200.0,
                 'vat_rate': 15, 'vat_amount': 30.0}],
            'amount_untaxed': 380.0, 'amount_total': 437.0}, **extra)

    def _stock(self, quantity, minutes=0, part='P-1', **extra):
        return dict({'part_no': part, 'description': 'Synthetic part %s' % part, 'uom': 'Units', 'warehouse': 'T-W1',
                     'quantity': quantity, 'retail_price': 100.0, 'timestamp': self._at(minutes)}, **extra)

    def _invoice_move(self, number='T-INV1'):
        return self.env['account.move'].search([('i360_dms_invoice_no', '=', number)])

    # -- queue ---------------------------------------------------------------------------------
    def test_link_01_received_once(self):
        """T-301: the same message twice is processed once, whatever its type."""
        first = self._send('customer', self._customer(), ref='SAME')
        again = self._send('customer', self._customer(), ref='SAME')
        self.assertEqual((first, first.state, first.repeat_count), (again, 'done', 1))
        self.assertEqual(self.env['res.partner'].search_count([('i360_dms_customer_id', '=', 'T-C1')]), 1)

    def test_link_02_retry_then_escalate(self):
        """T-301: a technical error is retried with a growing delay, then failed with a To-Do; others go on."""
        with patch.object(type(self.Message), '_i360_handle_customer', side_effect=RuntimeError('synthetic')), \
                self.assertLogs('odoo.addons.industry360_chery_dms.models.dms_message', level='WARNING'):
            message = self._send('customer', self._customer())
            self.assertEqual((message.state, message.attempts), ('retry', 1))
            self.assertGreater(message.next_try, fields.Datetime.now())
            self.Message._cron_process()
            self.assertEqual(message.attempts, 1, 'not before its time')
            for _attempt in RETRY_MINUTES:
                message.next_try = fields.Datetime.now() - timedelta(minutes=1)
                self.Message._cron_process()
            self.assertEqual(message.state, 'failed')
            self.assertEqual(message.activity_ids.user_id, self.finance)
        message.with_user(self.finance).action_process()
        self.assertEqual(message.state, 'done')
        self.assertFalse(message.activity_ids)

    def test_link_03_switched_off(self):
        """The branch switch: nothing is accepted while the integration is off."""
        self.company.i360_dms_integration_enabled = False
        with self.assertRaises(UserError):
            self._send('invoice', self._invoice())
        self.assertFalse(self._invoice_move())

    def test_link_04_rights(self):
        """Messages are settled by managers; DMS records cannot be changed by anybody in Odoo."""
        held = self._send('invoice', self._invoice())
        self.assertEqual(held.state, 'held')
        with self.assertRaises(AccessError):
            held.with_user(self.sales_user).action_process()
        held.with_user(self.finance).action_ignore()
        self.assertEqual(held.state, 'ignored')
        vin = make_vin(45001)
        self._send('customer', self._customer())
        self._send('vehicle', self._vehicle(vin))
        self._send('order', self._order(vin))
        order = self.env['industry360.dms.order'].search([('name', '=', 'T-RO1')])
        for user in (self.vehicle_manager, self.finance, self.env.user):
            with self.assertRaises(AccessError):
                order.with_user(user).with_context(i360_dms_engine=True).write({'mileage': 1})
        with self.assertRaises(AccessError):
            order.sudo().with_context(i360_dms_engine=True).write({'mileage': 1})

    def test_link_04b_arabic_exception(self):
        """An exception and its To-Do are written in the language of the person who settles them."""
        self.env['res.lang']._activate_lang('ar_001')
        self.finance.lang = 'ar_001'
        held = self._send('invoice', self._invoice())
        self.assertIn('العميل', held.error)
        self.assertIn('استثناء', held.activity_ids.summary)

    # -- IF-01 ---------------------------------------------------------------------------------
    def test_link_05_customer_matched_not_duplicated(self):
        """IF-01: an Odoo customer with the same mobile is linked and completed, not overwritten or duplicated."""
        existing = self.env['res.partner'].create({'name': 'Synthetic Existing', 'phone': '+966 55 100 0001'})
        message = self._send('customer', self._customer(email='synthetic@example.com'))
        self.assertEqual(message.state, 'done')
        self.assertEqual(existing.i360_dms_customer_id, 'T-C1')
        self.assertEqual((existing.name, existing.email), ('Synthetic Existing', 'synthetic@example.com'))
        self.assertEqual(self._send('customer', self._customer(2, mobile='0551000001')).hold_code, 'customer_many')

    def test_link_06_several_matches_wait(self):
        """IF-01: a customer that matches two records waits for a person; nothing is created."""
        self.env['res.partner'].create([{'name': 'Synthetic A', 'phone': '0551000001'},
                                        {'name': 'Synthetic B', 'i360_national_id': '1012345678'}])
        before = self.env['res.partner'].search_count([])
        message = self._send('customer', self._customer(national_id='1012345678'))
        self.assertEqual((message.state, message.hold_code), ('held', 'customer_many'))
        self.assertEqual(self.env['res.partner'].search_count([]), before)
        self.assertEqual(message.activity_ids.user_id, self.finance)

    # -- IF-02 ---------------------------------------------------------------------------------
    def test_link_07_quantity_equals_dms(self):
        """IF-02: Odoo's quantity is set equal to the DMS, up and down, without any accounting entry."""
        entries = self.env['account.move'].search_count([])
        message = self._send('stock', self._stock(12))
        self.assertEqual(message.state, 'done', message.error)
        stock = self.env['industry360.dms.part.stock'].search([('product_id.default_code', '=', 'P-1')])
        product, location = stock.product_id, self.dms_warehouse.location_id
        self.assertTrue(product.i360_dms_review, 'an unknown part is created and flagged')
        self.assertEqual((stock.dms_quantity, stock.odoo_quantity, stock.difference), (12, 12, 0))
        self.assertEqual(self._send('stock', self._stock(3, minutes=10)).state, 'done')
        stock.invalidate_recordset()
        self.assertEqual(stock.odoo_quantity, 3)
        self.assertEqual(self._send('stock', self._stock(50, minutes=5)).state, 'ignored', 'older than the last one')
        self.assertEqual(sum(product.stock_quant_ids.filtered(lambda q: q.location_id == location).mapped('quantity')), 3)
        self.assertEqual(self.env['account.move'].search_count([]), entries)
        self.assertEqual(self.env['product.product'].search_count([('default_code', '=', 'P-1')]), 1)
        self.assertEqual(product.with_context(warehouse_id=self.warehouse.id).qty_available, 0, 'not in the branch stock')

    def test_link_08_no_parts_transaction_in_odoo(self):
        """IF-02: a DMS part cannot be moved, counted, sold or bought in Odoo, whatever the rights."""
        self._send('stock', self._stock(12))
        stock = self.env['industry360.dms.part.stock'].search([('product_id.default_code', '=', 'P-1')])
        product, location = stock.product_id, self.dms_warehouse.location_id
        attempts = [
            lambda: self.env['stock.move'].with_user(self.stock_manager).create({
                'product_id': product.id, 'product_uom_qty': 1, 'product_uom': product.uom_id.id,
                'location_id': location.id, 'location_dest_id': self.stock_location.id}),
            lambda: self.env['stock.move'].with_user(self.stock_manager).create({
                'product_id': product.id, 'product_uom_qty': 1, 'product_uom': product.uom_id.id,
                'location_id': self.env.ref('stock.stock_location_suppliers').id, 'location_dest_id': self.stock_location.id}),
            lambda: self.env['stock.quant'].with_user(self.stock_manager).with_context(inventory_mode=True).create({
                'product_id': product.id, 'location_id': location.id, 'inventory_quantity': 99}),
            lambda: self.env['sale.order'].with_user(self.stock_manager).create({
                'partner_id': self.customer.id, 'order_line': [Command.create({'product_id': product.id})]}),
            lambda: self.env['purchase.order'].with_user(self.stock_manager).create({
                'partner_id': self.supplier.id, 'order_line': [Command.create({'product_id': product.id, 'product_qty': 1})]}),
            lambda: self.env['sale.order'].create({
                'partner_id': self.customer.id, 'order_line': [Command.create({'product_id': product.id})]}),
        ]
        for attempt in attempts:
            with self.assertRaises(UserError):
                attempt()
        stock.invalidate_recordset()
        self.assertEqual(stock.odoo_quantity, 12)

    def test_link_09_daily_balance(self):
        """IF-02: the daily balance corrects and reports every difference; an empty one is never applied."""
        for part, quantity in (('P-1', 10), ('P-2', 5), ('P-3', 7)):
            self._send('stock', self._stock(quantity, part=part))
        balance = {'warehouse': 'T-W1', 'timestamp': self._at(60),
                   'lines': [self._stock(10, part='P-1'), self._stock(4, part='P-2')]}
        message = self._send('stock_balance', balance)
        check = self.env[message.res_model].browse(message.res_id)
        self.assertEqual((check.part_count, check.difference_count), (2, 2))
        self.assertEqual({(l.product_id.default_code, l.odoo_quantity, l.dms_quantity, l.note) for l in check.line_ids},
                         {('P-2', 5, 4, 'changed'), ('P-3', 7, 0, 'missing')})
        self.assertFalse(self.env['industry360.dms.part.stock'].search([]).filtered('difference'))
        self.assertEqual(self._send('stock_balance', dict(balance, lines=[], timestamp=self._at(90))).state, 'held')
        self.assertEqual(self._send('stock', self._stock(1, warehouse='UNKNOWN')).hold_code, 'warehouse')
        self.assertEqual(self._send('stock', self._stock(-1, minutes=99)).hold_code, 'data')

    # -- IF-03 and IF-05 -----------------------------------------------------------------------
    def test_link_10_order_waits_for_its_references(self):
        """IF-03: an order waits for its customer and vehicle, then goes on by itself; its status follows the DMS."""
        vin = make_vin(45101)
        order_message = self._send('order', self._order(vin))
        self.assertEqual(order_message.hold_code, 'customer')
        self._send('customer', self._customer())
        self.assertEqual(order_message.hold_code, 'vehicle')
        self._send('vehicle', self._vehicle(vin, warranty_end='2030-01-31', warranty_km=100000, owner=self._customer()))
        self.assertEqual(order_message.state, 'done')
        order = self.env['industry360.dms.order'].search([('name', '=', 'T-RO1')])
        self.assertEqual((order.stage, order.invoice_missing), ('open', False))
        self._send('order', self._order(vin, status='T-90', date_close=self._at(30), timestamp=self._at(30)))
        self.assertEqual((order.stage, order.invoice_missing), ('closed', True))
        self.assertEqual(self._send('order', self._order(vin, timestamp=self._at(10))).state, 'ignored')
        self.assertEqual(self._send('order', self._order(vin, status='??', timestamp=self._at(40))).hold_code, 'status')
        self._send('invoice', self._invoice(order_no='T-RO1', vin=vin))
        self.assertEqual((order.invoice_count, order.invoice_missing), (1, False))

    def test_link_11_vehicle_linked_by_vin(self):
        """IF-05: a vehicle Odoo knows is linked by its VIN; an unknown one never creates stock."""
        _picking, lots = self._receive([(make_vin(45201), 70000.0)])
        lot = lots[make_vin(45201)]
        message = self._send('vehicle', self._vehicle(lot.name, plate='SYN 1'))
        vehicle = self.env['industry360.dms.vehicle'].browse(message.res_id)
        self.assertEqual((vehicle.lot_id, lot.i360_dms_vehicle_id), (lot, 'T-V1'))
        lots_before = self.env['stock.lot'].search_count([])
        self.assertEqual(self._send('vehicle', self._vehicle(make_vin(45202))).state, 'done')
        self.assertEqual(self.env['stock.lot'].search_count([]), lots_before)

    # -- IF-04 ---------------------------------------------------------------------------------
    def test_link_12_invoice_posted_once(self):
        """IF-04: posted once with equal totals, revenue by line type, and no stock move or cost entry."""
        self._send('customer', self._customer())
        moves = self.env['stock.move'].search_count([])
        message = self._send('invoice', self._invoice())
        self.assertEqual(message.state, 'done', message.error)
        invoice = self._invoice_move()
        self.assertEqual((invoice.state, invoice.amount_untaxed, invoice.amount_total, invoice.i360_dms_difference),
                         ('posted', 380.0, 437.0, 0.0))
        self.assertEqual(invoice.partner_id.i360_dms_customer_id, 'T-C1')
        self.assertEqual({line.account_id: line.price_subtotal for line in invoice.invoice_line_ids},
                         {self.parts_account: 180.0, self.labour_account: 200.0})
        self.assertFalse(invoice.invoice_line_ids.product_id)
        self.assertEqual(self.env['stock.move'].search_count([]), moves)
        self.assertEqual(set(invoice.line_ids.mapped('account_id.account_type')) - {'income'},
                         {'asset_receivable'} | set(self.tax.invoice_repartition_line_ids.account_id.mapped('account_type')))
        again = self._send('invoice', self._invoice())
        self.assertEqual(again.state, 'rejected', 'another message with the same invoice number')
        self.assertEqual(len(self._invoice_move()), 1)

    def test_link_13_wrong_totals_not_posted(self):
        """IF-04: a difference in a total or in a line's VAT is listed and not posted; the corrected message replaces it."""
        self._send('customer', self._customer())
        wrong = self._send('invoice', self._invoice(amount_total=437.5))
        self.assertEqual((wrong.state, wrong.hold_code), ('held', 'totals'))
        self.assertIn('437.5', wrong.error)
        self.assertFalse(self._invoice_move())
        vat = self._invoice(invoice_no='T-INV2')
        vat['lines'][0]['vat_amount'], vat['lines'][1]['vat_amount'] = 26.0, 31.0
        self.assertEqual(self._send('invoice', vat).hold_code, 'totals', 'equal totals do not hide a wrong VAT line')
        self._send('invoice', self._invoice())
        self.assertEqual((wrong.state, self._invoice_move().state), ('superseded', 'posted'))
        self.assertFalse(wrong.activity_ids)
        self.company.i360_dms_tolerance = 0.5
        self.assertEqual(self._send('invoice', self._invoice(invoice_no='T-INV3', amount_total=437.5)).state, 'done')

    def test_link_14_only_customer_paid(self):
        """IF-04: warranty and internal invoices create nothing in Odoo."""
        for pay_type in ('warranty', 'internal'):
            self.assertEqual(self._send('invoice', self._invoice(pay_type=pay_type)).state, 'ignored')
        self.assertEqual(self._send('invoice', self._invoice(pay_type='other')).state, 'held')
        self.assertFalse(self._invoice_move())

    def test_link_15_customer_from_the_invoice(self):
        """IF-04: an unknown customer holds the invoice, unless the branch creates customers from invoices."""
        held = self._send('invoice', self._invoice())
        self.assertEqual(held.hold_code, 'customer')
        self.company.i360_dms_create_customer = True
        held.with_user(self.finance).action_process()
        self.assertEqual((held.state, self._invoice_move().partner_id.name), ('done', 'Synthetic DMS Customer 1'))

    def test_link_16_credit_note(self):
        """IF-04: a credit note needs its original and reason, is linked to it and cannot exceed it."""
        self._send('customer', self._customer())
        credit = self._invoice(invoice_no='T-CN1', document_type='credit_note', original_invoice_no='T-INV1', reason='Synthetic return')
        waiting = self._send('invoice', credit)
        self.assertEqual(waiting.hold_code, 'original')
        self._send('invoice', self._invoice())
        self.assertEqual(waiting.state, 'done', 'goes on once the original arrives')
        note = self._invoice_move('T-CN1')
        self.assertEqual((note.move_type, note.reversed_entry_id, note.state), ('out_refund', self._invoice_move(), 'posted'))
        self.assertEqual(self._send('invoice', dict(credit, invoice_no='T-CN2')).hold_code, 'totals')
        self.assertEqual(self._send('invoice', dict(credit, invoice_no='T-CN3', reason='')).hold_code, 'data')

    def test_link_17_setup_missing(self):
        """Accounts and taxes are finance decisions: a missing one holds the invoice, nothing is guessed."""
        self._send('customer', self._customer())
        zero = self._invoice()
        zero['lines'][1].update(vat_rate=3.3, vat_amount=6.6)
        self.assertEqual(self._send('invoice', dict(zero, amount_total=413.6)).hold_code, 'setup')
        self.company.i360_dms_labour_account_id = False
        self.assertEqual(self._send('invoice', self._invoice(invoice_no='T-INV5')).hold_code, 'setup')
        self.assertFalse(self._invoice_move() | self._invoice_move('T-INV5'))

    def test_link_18_draft_invoice_locked(self):
        """IF-04: amounts of a received invoice change only by a DMS credit note, also while it is a draft."""
        self.company.i360_dms_auto_post = False
        self._send('customer', self._customer())
        self._send('invoice', self._invoice())
        invoice = self._invoice_move().with_user(self.finance)
        self.assertEqual(invoice.state, 'draft')
        with self.assertRaises(UserError):
            invoice.write({'invoice_line_ids': [Command.update(invoice.invoice_line_ids[0].id, {'price_unit': 1.0})]})
        with self.assertRaises(UserError):
            invoice.unlink()
        invoice.action_post()
        self.assertEqual(invoice.state, 'posted')

    def test_link_19_bad_data(self):
        """Wrong values are held with their reason and never crash the queue."""
        self._send('customer', self._customer())
        base = self._invoice()
        for change in ({'invoice_date': 'yesterday'}, {'amount_total': 'abc'}, {'amount_total': float('nan')}, {'lines': []},
                       {'document_type': 'x'}, {'branch': 'NOPE'}, {'order_no': 'NOPE'}):
            message = self._send('invoice', dict(copy.deepcopy(base), **change))
            self.assertEqual(message.state, 'held', change)
            self.assertTrue(message.error)
        self.assertFalse(self._invoice_move())

    # -- simulator -----------------------------------------------------------------------------
    def test_link_20_simulator(self):
        """T-302: every scenario goes through the same queue; off by default, administrators only."""
        if self.env['ir.module.module'].search_count([('name', '=', 'industry360_tasneem_demo'), ('state', '=', 'installed')]):
            self.skipTest('checks a clean database; the demo database has the simulator on')
        Simulator = self.env['industry360.dms.simulator']
        with self.assertRaises(UserError):
            Simulator.create({'scenario': 'visit'}).action_run()
        self.env['res.config.settings'].create({'group_i360_dms_simulator': True}).execute()
        with self.assertRaises(AccessError):
            Simulator.with_user(self.vehicle_manager).create({'scenario': 'visit'})
        expected = {'visit': {'done'}, 'parts_sale': {'done'}, 'credit': {'done'}, 'balance': {'done'}, 'repeat': {'rejected'},
                    'wrong_total': {'done', 'held'}, 'unknown_customer': {'held'}, 'warranty': {'done'}}
        for scenario, states in expected.items():
            messages = Simulator.create({'scenario': scenario})._run()
            self.assertEqual(set(messages.mapped('state')), states, '%s: %s' % (scenario, messages.mapped('error')))
        self.assertTrue(all(messages.mapped('simulated')))

    def test_link_21_views(self):
        """The new screens open for the people who use them."""
        self._send('customer', self._customer())
        self._send('vehicle', self._vehicle(make_vin(45301)))
        self._send('order', self._order(make_vin(45301)))
        self._send('invoice', self._invoice(order_no='T-RO1'))
        self._send('stock', self._stock(2))
        for xmlid in ('order', 'vehicle', 'message', 'part_stock', 'stock_check', 'invoice'):
            action = self.env['ir.actions.act_window']._for_xml_id('industry360_chery_dms.action_dms_%s' % xmlid)
            Model = self.env[action['res_model']].with_user(self.finance)
            Model.get_views([(view_id, mode) for view_id, mode in action['views']] + [(False, 'search')])
            Model.search_read([], ['display_name'], limit=5)
        Form(self._invoice_move().with_user(self.finance))
        Form(self.env['industry360.dms.order'].with_user(self.finance).search([('name', '=', 'T-RO1')]))

    def test_link_22_dashboard(self):
        """T-316: the dashboard counts what the DMS sent; the queue is shown only to who may read it."""
        def board(user):
            data = self.env['industry360.vehicle.dashboard'].with_user(user).with_company(self.company).get_dashboard(
                'dms', company_id=self.company.id)
            return data, {t['key']: t['value'] for t in data['tiles']}, {t['key']: t['rows'] for t in data['tables']}
        vin = make_vin(45401)
        self._send('customer', self._customer())
        self._send('vehicle', self._vehicle(vin))
        self._send('order', self._order(vin, 'T-90', date_close=self._at()))
        self._send('invoice', self._invoice())
        self._send('invoice', self._invoice(invoice_no='T-INV9', amount_total=999.0))
        self._send('stock', self._stock(0))
        self.env.flush_all()
        data, tiles, tables = board(self.finance)
        self.assertIn('dms', [s['key'] for s in data['sections']])
        self.assertEqual((tiles['closed'], tiles['missing'], tiles['messages']), (1, 1, 1))
        self.assertIn('380', tiles['invoiced'])
        self.assertTrue(tiles['collected'].startswith('0 '))
        self.assertEqual(tables['parts'][0]['values'], ['1', '1'])
        for tile in data['tiles']:
            self.env[tile['model']].with_user(self.finance).search_count(tile['domain'])
        seller = new_test_user(self.env, login='i360_dms_seller', company_id=self.company.id,
                               groups='industry360_automotive.group_vehicle_user')
        self.assertNotIn('messages', board(seller)[1])
