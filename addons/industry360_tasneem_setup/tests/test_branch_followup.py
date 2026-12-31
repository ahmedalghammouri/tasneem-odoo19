import json
import logging

from odoo import Command
from odoo.exceptions import AccessError, UserError
from odoo.tests import TransactionCase, new_test_user, tagged

_logger = logging.getLogger(__name__)
M = 'industry360_tasneem_setup'


class TasneemBranchCase(TransactionCase):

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
        cls.variant = cls.env.ref(f'{M}.product_sample_sedan_b').product_variant_ids[0]
        cls.supplier = cls.env['res.partner'].create({'name': 'Synthetic Supplier X'})
        cls.customer = cls.env['res.partner'].create({'name': 'Synthetic Customer X'})
        cls.expense_account = cls.env['account.account'].search([
            ('account_type', '=', 'expense'), ('company_ids', 'in', cls.main.id)], limit=1)
        cls.lc_product = cls.env['product.product'].create({
            'name': 'Synthetic Freight X', 'type': 'service', 'landed_cost_ok': True})

    def _receive_at(self, company, warehouse, vin, price):
        po = self.env['purchase.order'].with_company(company).create({
            'partner_id': self.supplier.id, 'company_id': company.id,
            'picking_type_id': warehouse.in_type_id.id,
            'order_line': [Command.create({'product_id': self.variant.id, 'product_qty': 1,
                                           'price_unit': price, 'tax_ids': [Command.clear()]})],
        })
        po.button_confirm()
        picking = po.picking_ids
        move = picking.move_ids
        move.move_line_ids.unlink()
        self.env['stock.move.line'].with_company(company).create({
            'move_id': move.id, 'picking_id': picking.id, 'product_id': self.variant.id,
            'product_uom_id': move.product_uom.id, 'location_id': move.location_id.id,
            'location_dest_id': move.location_dest_id.id, 'lot_name': vin, 'quantity': 1})
        move.picked = True
        picking.with_company(company).button_validate()
        self.assertEqual(picking.state, 'done')
        lot = self.env['stock.lot'].search([('name', '=', vin)])
        self.assertEqual(lot.commercial_state, 'on_hold', 'T-220: on hold until the receipt inspection')
        lot._i360_record_receipt_inspection('passed')
        return picking, lot

    def _sell_at(self, company, warehouse, lot, price, user=None):
        order = self.env['sale.order'].with_company(company).create({
            'partner_id': self.customer.id, 'company_id': company.id, 'warehouse_id': warehouse.id,
            'order_line': [Command.create({'product_id': lot.product_id.id, 'product_uom_qty': 1,
                                           'price_unit': price, 'tax_ids': [Command.clear()]})],
        })
        wizard = self.env['industry360.reserve.vin.wizard'].with_company(company).create(
            {'sale_line_id': order.order_line.id, 'lot_id': lot.id})
        wizard.action_confirm()
        order.action_confirm()
        invoice = order._create_invoices()
        invoice.action_post()
        picking = order.picking_ids
        picking.action_assign()
        move = picking.move_ids
        if move.move_line_ids:
            move.move_line_ids[:1].lot_id = lot
        else:
            self.env['stock.move.line'].with_company(company).create({
                'move_id': move.id, 'picking_id': picking.id, 'product_id': lot.product_id.id,
                'product_uom_id': move.product_uom.id, 'location_id': move.location_id.id,
                'location_dest_id': move.location_dest_id.id, 'lot_id': lot.id, 'quantity': 1})
        move.picked = True
        picking.with_company(company).with_context(skip_sms=True).button_validate()
        self.assertEqual(picking.state, 'done')
        return order, invoice, picking

    def _lot_cost(self, lot):
        return {company.name: {
            'standard_price': lot.with_company(company).standard_price,
            'total_value': lot.with_company(company).total_value,
            'qty': lot.with_company(company).product_qty,
        } for company in self.all_companies}

    def _entries(self, companies):
        lines = self.env['account.move.line'].search([
            ('company_id', 'in', companies.ids), ('parent_state', '=', 'posted'),
            ('product_id', '=', self.variant.id)])
        return [{
            'company': line.company_id.name, 'move': line.move_id.name, 'type': line.move_id.move_type,
            'account': f'{line.account_id.code} {line.account_id.name}',
            'account_type': line.account_id.account_type, 'balance': line.balance,
        } for line in lines]


@tagged('post_install', '-at_install', 'industry360')
class TestBranchFollowup(TasneemBranchCase):

    def test_tc_cst_05_cost_across_branches(self):
        """TC-CST-05: bought at Al Khobar with a landed cost, moved to Al Ahsa, sold at Al Ahsa."""
        obs = {}
        receipt, lot = self._receive_at(self.khobar, self.wh_khb, 'TSNCX000000000501', 70000.0)
        obs['1_after_receipt_khb'] = self._lot_cost(lot)
        cost = self.env['stock.landed.cost'].with_company(self.khobar).create({
            'company_id': self.khobar.id,
            'picking_ids': [Command.set(receipt.ids)],
            'i360_lot_ids': [Command.set(lot.ids)],
            'cost_lines': [Command.create({'product_id': self.lc_product.id, 'name': 'Freight',
                                           'price_unit': 1500.0, 'split_method': 'equal',
                                           'account_id': self.expense_account.id})],
        })
        cost.compute_landed_cost()
        cost.button_validate()
        obs['2_after_landed_cost_khb'] = self._lot_cost(lot)
        obs['2_landed_cost_entry'] = cost.account_move_id.name or None

        transfer_order, dispatch, transfer_in = lot.action_i360_transfer_to_branch(self.ahsa)
        obs['3_transfer_price'] = transfer_order.order_line.price_unit
        obs['3_transfer_taxes'] = transfer_order.order_line.tax_ids.mapped('name')
        obs['3_dispatch_value'] = dispatch.move_ids.value
        obs['3_dispatch_dest'] = dispatch.location_dest_id.complete_name
        obs['3_after_dispatch'] = self._lot_cost(lot)
        transfer_invoice = transfer_order.invoice_ids
        obs['3_khb_transfer_invoice'] = (transfer_invoice.name, transfer_invoice.journal_id.code,
                                         transfer_invoice.amount_untaxed, transfer_invoice.amount_tax)
        bill = self.env['account.move'].search([('company_id', '=', self.ahsa.id), ('move_type', '=', 'in_invoice'),
                                                 ('auto_invoice_id', '=', transfer_invoice.id)])
        obs['3_ahs_bill'] = (bill.name, bill.state, bill.journal_id.code, bill.amount_untaxed, bill.amount_tax)
        with self.assertRaises(UserError):
            transfer_invoice.button_draft()  # a second bill would follow
        transfer_in.button_validate()
        obs['4_branch_receipt_value'] = transfer_in.move_ids.value
        obs['4_after_branch_receipt'] = self._lot_cost(lot)

        order, invoice, delivery = self._sell_at(self.ahsa, self.wh_ahs, lot, 95000.0)
        obs['5_delivery_value_ahs'] = delivery.move_ids.value
        obs['5_after_delivery'] = self._lot_cost(lot)
        report = self.env['industry360.vin.margin.report'].search([('lot_id', '=', lot.id)])
        obs['6_margin_report'] = {'revenue': report.revenue, 'cost': report.cost, 'margin': report.margin,
                                  'delivery_value': report.delivery_value, 'order': report.sale_order_id.name}
        obs['7_journal_lines'] = self._entries(self.all_companies)
        cogs_ahs = sum(l['balance'] for l in obs['7_journal_lines']
                       if l['company'] == self.ahsa.name and l['account_type'] == 'expense_direct_cost')
        khb_lines = [l for l in obs['7_journal_lines'] if l['company'] == self.khobar.name]
        khb_margin = -sum(l['balance'] for l in khb_lines
                          if l['account_type'] in ('income', 'income_other', 'expense_direct_cost'))
        obs['7_cogs_ahs'] = cogs_ahs
        obs['7_khb_margin_on_transfer'] = khb_margin
        _logger.info('TC-CST-05 OBSERVATIONS %s', json.dumps(obs, default=str, indent=1))

        self.assertAlmostEqual(obs['3_transfer_price'], 71500.0, msg='transfer priced at the VIN cost')
        self.assertFalse(obs['3_transfer_taxes'], 'no VAT on the inter-branch sale (one taxable person)')
        self.assertTrue(transfer_invoice.journal_id.i360_inter_branch)
        self.assertEqual(bill.state, 'posted')
        self.assertTrue(bill.journal_id.i360_inter_branch)
        self.assertAlmostEqual(bill.amount_tax, 0.0)
        self.assertAlmostEqual(lot.with_company(self.ahsa).standard_price, 71500.0,
                               msg='Al Ahsa lot cost after the transfer')
        self.assertAlmostEqual(obs['4_branch_receipt_value'], 71500.0)
        self.assertAlmostEqual(obs['5_delivery_value_ahs'], 71500.0)
        self.assertAlmostEqual(cogs_ahs, 71500.0, msg='COGS on the Al Ahsa customer invoice')
        self.assertAlmostEqual(khb_margin, 0.0, msg='Al Khobar makes no margin on the transfer')
        self.assertAlmostEqual(report.cost, 71500.0, msg='margin report: original cost incl. landed cost')
        self.assertEqual(report.sale_order_id, order, 'the report shows the customer sale, not the transfer')
        for move in transfer_invoice | bill:
            if 'edi_document_ids' in move._fields:
                self.assertFalse(move.edi_document_ids, 'inter-branch documents are not queued for ZATCA')

    def test_tc_inv_04_vin_in_transit_cannot_be_sold(self):
        """TC-INV-04: a VIN in transit between branches cannot be reserved or sold in either branch."""
        _receipt, lot = self._receive_at(self.khobar, self.wh_khb, 'TSNCX000000000505', 65000.0)
        # Started from the vehicle form through the "Transfer to Branch" wizard.
        action = lot.action_i360_open_branch_transfer()
        wizard = self.env[action['res_model']].with_context(**action['context']).create(
            {'dest_company_id': self.ahsa.id})
        self.assertEqual(wizard.source_company_id, self.khobar)
        receipt_action = wizard.action_confirm()
        transfer_in = self.env['stock.picking'].browse(receipt_action['res_id'])
        self.assertEqual(transfer_in.company_id, self.ahsa)
        self.assertEqual(lot.commercial_state, 'incoming')
        for company, warehouse in ((self.khobar, self.wh_khb), (self.ahsa, self.wh_ahs)):
            order = self.env['sale.order'].with_company(company).create({
                'partner_id': self.customer.id, 'company_id': company.id, 'warehouse_id': warehouse.id,
                'order_line': [Command.create({'product_id': lot.product_id.id, 'product_uom_qty': 1,
                                               'price_unit': 90000.0})]})
            wizard = self.env['industry360.reserve.vin.wizard'].with_company(company).create(
                {'sale_line_id': order.order_line.id, 'lot_id': lot.id})
            self.assertNotIn(lot, wizard.available_lot_ids)
            with self.assertRaises(UserError):
                wizard.action_confirm()
            reservation = self.env['industry360.vehicle.reservation'].create(
                {'lot_id': lot.id, 'partner_id': self.customer.id})
            with self.assertRaises(UserError):
                reservation.action_reserve()
            with self.assertRaises(UserError):
                order.action_confirm()
        with self.assertRaises(UserError):
            lot.action_i360_transfer_to_branch(self.khobar)
        transfer_in.button_validate()
        self.assertEqual(lot.commercial_state, 'available')

    def test_tc_sec_02_branch_visibility(self):
        """TC-SEC-02: what an Al Khobar-only sales user sees of Al Ahsa, and whether they can sell its vehicles."""
        obs = {}
        _r, lot_ahs = self._receive_at(self.ahsa, self.wh_ahs, 'TSNCX000000000502', 60000.0)
        _r, lot_khb = self._receive_at(self.khobar, self.wh_khb, 'TSNCX000000000503', 60000.0)
        # An Al Ahsa quotation and invoice to look for.
        ahs_order = self.env['sale.order'].with_company(self.ahsa).create({
            'partner_id': self.customer.id, 'company_id': self.ahsa.id,
            'order_line': [Command.create({'product_id': self.variant.id, 'product_uom_qty': 1, 'price_unit': 1})]})
        ahs_invoice = self.env['account.move'].with_company(self.ahsa).create({
            'move_type': 'out_invoice', 'partner_id': self.customer.id, 'company_id': self.ahsa.id,
            'invoice_line_ids': [Command.create({'name': 'Synthetic', 'quantity': 1, 'price_unit': 1})]})

        user = new_test_user(
            self.env, login='khb_sales',
            groups='sales_team.group_sale_salesman_all_leads,industry360_automotive.group_vehicle_user',
            company_id=self.khobar.id, company_ids=[Command.set(self.khobar.ids)])
        uenv = self.env(user=user, context={'allowed_company_ids': self.khobar.ids})

        def can_see(model, record):
            try:
                return bool(uenv[model].search([('id', '=', record.id)]))
            except AccessError:
                return 'no access right'

        obs['lot_ahs_visible'] = can_see('stock.lot', lot_ahs)
        obs['lot_khb_visible'] = can_see('stock.lot', lot_khb)
        obs['quant_ahs_visible'] = can_see('stock.quant', lot_ahs.quant_ids[:1])
        obs['order_ahs_visible'] = can_see('sale.order', ahs_order)
        obs['invoice_ahs_visible'] = can_see('account.move', ahs_invoice)

        khb_order = uenv['sale.order'].create({
            'partner_id': self.customer.id,
            'order_line': [Command.create({'product_id': self.variant.id, 'product_uom_qty': 1, 'price_unit': 1})]})
        obs['khb_order_warehouse'] = khb_order.warehouse_id.code
        wizard = uenv['industry360.reserve.vin.wizard'].create({'sale_line_id': khb_order.order_line.id,
                                                              'lot_id': lot_ahs.id})
        obs['wizard_lists_ahs_lot'] = lot_ahs in wizard.available_lot_ids
        obs['wizard_lists_khb_lot'] = lot_khb in wizard.available_lot_ids
        try:
            wizard.action_confirm()
            obs['wizard_reserve_ahs_lot'] = 'allowed'
        except UserError as e:
            obs['wizard_reserve_ahs_lot'] = f'refused: {e.args[0]}'
        try:
            reservation = uenv['industry360.vehicle.reservation'].create({
                'lot_id': lot_ahs.id, 'partner_id': self.customer.id,
                'sale_order_id': khb_order.id, 'sale_line_id': khb_order.order_line.id})
            reservation.action_reserve()
            obs['direct_reserve_ahs_lot_on_khb_order'] = 'allowed'
            reservation.action_cancel(reason='test')
        except (UserError, AccessError) as e:
            obs['direct_reserve_ahs_lot_on_khb_order'] = f'refused: {e.args[0]}'
        try:
            reservation = uenv['industry360.vehicle.reservation'].create({
                'lot_id': lot_ahs.id, 'partner_id': self.customer.id})
            reservation.action_reserve()
            obs['reserve_ahs_lot_without_order'] = 'allowed'
            reservation.action_cancel(reason='test')
        except (UserError, AccessError) as e:
            obs['reserve_ahs_lot_without_order'] = f'refused: {e.args[0]}'
        _logger.info('TC-SEC-02 OBSERVATIONS %s', json.dumps(obs, default=str, indent=1))

        self.assertFalse(obs['order_ahs_visible'])
        self.assertFalse(obs['invoice_ahs_visible'])
        self.assertFalse(obs['wizard_lists_ahs_lot'])
        self.assertTrue(obs['wizard_reserve_ahs_lot'].startswith('refused'))
        self.assertTrue(obs['direct_reserve_ahs_lot_on_khb_order'].startswith('refused'),
                        'a Khobar order cannot reserve an Al Ahsa vehicle')
        self.assertTrue(obs['reserve_ahs_lot_without_order'].startswith('refused'),
                        'a Khobar-only user cannot reserve a vehicle in stock at Al Ahsa')
