import socket
from unittest.mock import patch

from odoo import Command
from odoo.exceptions import AccessError, UserError
from odoo.tests import tagged

from odoo.addons.industry360_automotive.tests.common import make_vin
from odoo.addons.industry360_automotive.tests.test_handover_cost import Industry360DealCase

from ..models.dms_adapter import CheryDmsAdapter, DmsNotConfigured


@tagged('post_install', '-at_install', 'industry360')
class TestDmsSkeleton(Industry360DealCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        Brand = cls.env['industry360.vehicle.brand']
        cls.dms_brand = Brand.create({'name': 'Synthetic DMS Brand', 'dms_owns_sales': True})
        cls.free_brand = Brand.create({'name': 'Synthetic Free Brand', 'dms_owns_sales': False})
        cls.vehicle_tmpl.i360_brand_id = cls.dms_brand
        cls.free_tmpl = cls.env['product.template'].create({
            'name': 'Synthetic Free Sedan', 'type': 'consu', 'is_storable': True, 'tracking': 'serial',
            'is_vehicle': True, 'categ_id': cls.vehicle_categ.id, 'invoice_policy': 'order',
            'i360_brand_id': cls.free_brand.id})

    def _quotation(self, product, lot):
        order = self.env['sale.order'].create({
            'partner_id': self.customer.id,
            'order_line': [Command.create({'product_id': product.id, 'product_uom_qty': 1, 'price_unit': 90000.0})]})
        self.env['industry360.reserve.vin.wizard'].create(
            {'sale_line_id': order.order_line.id, 'lot_id': lot.id}).action_confirm()
        return order

    def test_dms_01_installed_and_switch_off(self):
        """DMS-01: the module installs with the integration switch off and empty mapping and log."""
        self.assertFalse(self.env.company.i360_dms_integration_enabled)
        self.assertFalse(self.env['res.config.settings'].create({}).i360_dms_integration_enabled)
        self.assertFalse(self.env['industry360.dms.field.mapping'].search_count([]))
        self.assertFalse(self.env['industry360.dms.sync.log'].search_count([]))
        crons = self.env['ir.cron'].with_context(active_test=False).search([
            ('model_id.model', 'like', 'industry360.dms%')])
        self.assertFalse(crons, 'nothing is scheduled')

    def test_dms_02_adapter_raises_without_network(self):
        """DMS-02: every adapter method raises 'not configured' and makes no network call."""
        adapter = CheryDmsAdapter(self.env)
        order = self.env['sale.order'].create({'partner_id': self.customer.id})
        with patch.object(socket, 'create_connection', side_effect=AssertionError('network call')) as conn, \
                patch.object(socket.socket, 'connect', side_effect=AssertionError('network call')) as sock:
            for call in (lambda: adapter.fetch_vehicles(), lambda: adapter.push_sale(order),
                         lambda: adapter.fetch_status('X')):
                with self.assertRaisesRegex(DmsNotConfigured, 'waiting for Chery DMS specification'):
                    call()
            conn.assert_not_called()
            sock.assert_not_called()

    def test_dms_03_dms_owned_brand_blocks_customer_sale(self):
        """DMS-03: a DMS-owned brand blocks sale confirmation; a non-DMS brand still confirms."""
        _picking, lots = self._receive([(make_vin(98001), 70000.0)])
        blocked = self._quotation(self.vehicle, lots[make_vin(98001)])
        with self.assertRaisesRegex(UserError, 'Synthetic DMS Brand'):
            blocked.action_confirm()
        self.assertEqual(blocked.state, 'draft')

        free_variant = self.free_tmpl.product_variant_id
        po = self.env['purchase.order'].create({
            'partner_id': self.supplier.id,
            'order_line': [Command.create({'product_id': free_variant.id, 'product_qty': 1, 'price_unit': 50000.0})]})
        po.button_confirm()
        picking = po.picking_ids
        picking.move_ids.move_line_ids.unlink()
        self.env['stock.move.line'].create({
            'move_id': picking.move_ids.id, 'picking_id': picking.id, 'product_id': free_variant.id,
            'product_uom_id': picking.move_ids.product_uom.id, 'location_id': picking.location_id.id,
            'location_dest_id': picking.location_dest_id.id, 'lot_name': make_vin(98002), 'quantity': 1})
        picking.move_ids.picked = True
        picking.button_validate()
        free_lot = self.env['stock.lot'].search([('name', '=', make_vin(98002))])
        allowed = self._quotation(free_variant, free_lot)
        allowed.action_confirm()
        self.assertEqual(allowed.state, 'sale')

    def test_dms_04_purchase_stock_transfer_still_work(self):
        """DMS-04: for a DMS-owned brand, purchase, stock moves and internal transfers still work."""
        picking, lots = self._receive([(make_vin(98101), 70000.0)])  # purchase + receipt
        lot = lots[make_vin(98101)]
        self.assertEqual(picking.state, 'done')
        self.assertEqual(lot.commercial_state, 'available')
        showroom = self.env['stock.location'].create({
            'name': 'Synthetic DMS Showroom', 'location_id': self.stock_location.id, 'usage': 'internal'})
        lot.location_id = showroom  # internal move
        self.assertEqual(lot.location_id, showroom)
        transfer = self.env['sale.order'].create({
            'partner_id': self.customer.id, 'i360_internal_transfer': True,
            'order_line': [Command.create({'product_id': self.vehicle.id, 'product_uom_qty': 1,
                                           'price_unit': lot.standard_price})]})
        self.env['industry360.reserve.vin.wizard'].create(
            {'sale_line_id': transfer.order_line.id, 'lot_id': lot.id}).action_confirm()
        transfer.action_confirm()
        self.assertEqual(transfer.state, 'sale', 'inter-branch transfers are not DMS customer sales')

    def test_dms_05_reference_fields_read_only(self):
        """DMS-05: DMS reference fields are empty and only an administrator can set them."""
        lot = self._make_lot(make_vin(98201))
        order = self.env['sale.order'].with_user(self.sales_user).create({'partner_id': self.customer.id})
        self.assertFalse(lot.i360_dms_vehicle_id)
        self.assertFalse(order.i360_dms_order_ref)
        with self.assertRaises(AccessError):
            lot.with_user(self.vehicle_manager).write({'i360_dms_vehicle_id': 'X'})
        with self.assertRaises(AccessError):
            order.with_user(self.sales_user).write({'i360_dms_order_ref': 'X'})
        lot.write({'i360_dms_vehicle_id': 'REF-1'})  # superuser in tests, like the future integration
        self.assertEqual(lot.i360_dms_vehicle_id, 'REF-1')
