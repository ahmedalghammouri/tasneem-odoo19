import base64
import io

from PIL import Image

from odoo import Command
from odoo.exceptions import AccessError, UserError
from odoo.tests import new_test_user, tagged
from odoo.tools import mute_logger
from odoo.tools.safe_eval import safe_eval

from odoo.addons.industry360_automotive.tests.common import Industry360VehicleCase, make_vin


def png(width=40, height=30, colour=(200, 30, 30)):
    buffer = io.BytesIO()
    Image.new('RGB', (width, height), colour).save(buffer, format='PNG')
    return base64.b64encode(buffer.getvalue())


@tagged('post_install', '-at_install', 'industry360')
class TestVehicleManagement(Industry360VehicleCase):
    """Synthetic data only."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.Photo = cls.env['industry360.vehicle.photo']
        cls.type_exterior = cls.env.ref('industry360_vehicle_management.photo_type_exterior')
        cls.type_damage = cls.env.ref('industry360_vehicle_management.photo_type_damage_receipt')
        cls.stock_user = new_test_user(
            cls.env, login='i360_vm_stock_user', groups='stock.group_stock_user,industry360_automotive.group_vehicle_user')
        cls.other_company = cls.env['res.company'].create({'name': 'Synthetic Branch B'})
        cls.other_warehouse = cls.env['stock.warehouse'].search([('company_id', '=', cls.other_company.id)], limit=1)

    def _stock_lot(self, number, state='available', location=None):
        lot = self._make_lot(make_vin(number, 'TSTVM'), state=state, company=False)
        self.env['stock.quant']._update_available_quantity(
            self.vehicle, location or self.stock_location, 1, lot_id=lot)
        lot.invalidate_recordset()
        return lot

    def _action_domain(self, company_ids):
        action = self.env.ref('industry360_vehicle_management.action_vm_vehicles')
        return safe_eval(action.domain, {'allowed_company_ids': company_ids})

    # -- app action and stage -------------------------------------------
    def test_vm_01_action_shows_only_vehicles(self):
        """VM-01: the Vehicles action lists vehicle lots only."""
        lot = self._stock_lot(1)
        other_product = self.env['product.product'].create(
            {'name': 'Synthetic Battery', 'is_storable': True, 'tracking': 'lot'})
        other_lot = self.env['stock.lot'].create({'name': 'SYN-BATT-1', 'product_id': other_product.id})
        found = self.env['stock.lot'].search(self._action_domain([self.company.id]))
        self.assertIn(lot, found)
        self.assertNotIn(other_lot, found)

    def test_vm_02_stage_for_each_state(self):
        """VM-02: the lifecycle stage follows commercial status and location; On Hold is a flag."""
        expected = {
            'incoming': ('incoming', False), 'available': ('available', False), 'on_hold': ('on_hold', True),
            'reserved': ('reserved', False), 'ready': ('ready', False), 'delivered': ('delivered', False),
        }
        for number, (state, (stage, on_hold)) in enumerate(expected.items(), start=10):
            lot = self._make_lot(make_vin(number, 'TSTVM'), state=state, company=False)
            self.assertEqual((lot.i360_vm_stage, lot.i360_vm_on_hold), (stage, on_hold), state)
        transit = self.env['stock.location'].create({'name': 'Synthetic Transit', 'usage': 'transit'})
        lot = self._stock_lot(20, location=transit)
        self.assertEqual(lot.i360_vm_location_id, transit)
        self.assertEqual(lot.i360_vm_stage, 'incoming', 'an available vehicle in transit is incoming')
        lot = self._stock_lot(21)
        self.assertEqual(lot.i360_vm_company_id, self.company)
        self.assertEqual(lot.i360_vm_warehouse_id, self.warehouse)
        self.assertEqual(lot.i360_vm_stage, 'available')

    # -- photos ---------------------------------------------------------
    def test_vm_03_one_main_photo(self):
        """VM-03: the first photo becomes main; setting another one keeps exactly one main photo."""
        lot = self._stock_lot(30)
        first = self.Photo.create({'lot_id': lot.id, 'image_1920': png(), 'photo_type_id': self.type_exterior.id})
        second = self.Photo.create({'lot_id': lot.id, 'image_1920': png(colour=(0, 0, 200))})
        self.assertTrue(first.is_main)
        self.assertFalse(second.is_main)
        second.action_set_main()
        self.assertEqual((first.is_main, second.is_main), (False, True))
        second.unlink()
        self.assertTrue(first.is_main, 'the next photo takes over as main')
        with self.assertRaises(Exception), mute_logger('odoo.sql_db'):
            self.Photo.create({'lot_id': lot.id, 'product_id': self.vehicle.id, 'image_1920': png()})

    def test_vm_04_spec_photo_fallback(self):
        """VM-04: main image = own main photo, else the specification's main photo, else the product image."""
        lot = self._stock_lot(40)
        self.vehicle.image_1920 = png(colour=(0, 150, 0))
        lot.invalidate_recordset()
        self.assertEqual(lot.i360_vm_image_1024, self.vehicle.image_1024)
        spec = self.Photo.create({'product_id': self.vehicle.id, 'image_1920': png(colour=(150, 0, 150))})
        self.assertFalse(spec.company_id, 'specification photos are shared by all branches')
        lot.invalidate_recordset()
        self.assertEqual(lot.i360_vm_image_1024, spec.image_1024)
        own = self.Photo.create({'lot_id': lot.id, 'image_1920': png(colour=(10, 10, 10))})
        lot.invalidate_recordset()
        self.assertEqual(lot.i360_vm_image_1024, own.image_1024)
        self.assertEqual(lot.i360_vm_photo_count, 2, 'own photo plus specification photo, as in the gallery')

    def test_vm_05_image_resize(self):
        """VM-05: a large upload is kept at most 1920 px, with thumbnails."""
        lot = self._stock_lot(50)
        photo = self.Photo.create({'lot_id': lot.id, 'image_1920': png(3000, 2000)})
        size = Image.open(io.BytesIO(base64.b64decode(photo.image_1920))).size
        self.assertEqual(max(size), 1920)
        thumb = Image.open(io.BytesIO(base64.b64decode(photo.image_128))).size
        self.assertLessEqual(max(thumb), 128)

    def test_vm_06_photo_rights(self):
        """VM-06: users delete only their own photos of an undelivered vehicle; evidence photos are manager-only."""
        lot = self._stock_lot(60)
        Photo = self.Photo.with_user(self.stock_user)
        own = Photo.create({'lot_id': lot.id, 'image_1920': png(), 'photo_type_id': self.type_exterior.id})
        damage = Photo.create({'lot_id': lot.id, 'image_1920': png(), 'photo_type_id': self.type_damage.id})
        theirs = self.Photo.with_user(self.vehicle_user).create({'lot_id': lot.id, 'image_1920': png()})
        with self.assertRaises(AccessError):
            theirs.with_user(self.stock_user).unlink()
        with self.assertRaises(AccessError):
            damage.unlink()
        own.unlink()
        spec = self.Photo.create({'product_id': self.vehicle.id, 'image_1920': png()})
        with self.assertRaises(AccessError):
            spec.with_user(self.stock_user).unlink()
        mine = Photo.create({'lot_id': lot.id, 'image_1920': png()})
        lot._i360_set_commercial_state('delivered')
        with self.assertRaises(UserError):
            mine.unlink()
        (damage | theirs | mine).with_user(self.vehicle_manager).unlink()
        self.assertFalse((damage | theirs | mine).exists())

    def test_vm_07_multi_company(self):
        """VM-07: a branch sees only its own vehicles and photos unless it works in both companies."""
        lot_a = self._stock_lot(70)
        lot_b = self._stock_lot(71, location=self.other_warehouse.lot_stock_id)
        self.assertEqual(lot_b.i360_vm_company_id, self.other_company)
        Lot = self.env['stock.lot']
        self.assertEqual(Lot.search(self._action_domain([self.company.id]) + [('id', 'in', (lot_a | lot_b).ids)]), lot_a)
        self.assertEqual(Lot.search(self._action_domain([self.other_company.id]) + [('id', 'in', (lot_a | lot_b).ids)]), lot_b)
        self.assertEqual(Lot.search(self._action_domain([self.company.id, self.other_company.id])
                                    + [('id', 'in', (lot_a | lot_b).ids)]), lot_a | lot_b)
        photo_b = self.Photo.create({'lot_id': lot_b.id, 'image_1920': png()})
        self.assertEqual(photo_b.company_id, self.other_company)
        self.assertFalse(self.Photo.with_user(self.stock_user).search([('id', '=', photo_b.id)]),
                         'a user of branch A does not see branch B photos')
        with self.assertRaises(AccessError):
            self.Photo.with_user(self.stock_user).create({'lot_id': lot_b.id, 'image_1920': png()})

    # -- INV-02 ---------------------------------------------------------
    def _receive(self, number):
        vin = make_vin(number, 'TSTVM')
        picking = self.env['stock.picking'].create({
            'picking_type_id': self.warehouse.in_type_id.id, 'partner_id': self.supplier.id,
            'location_id': self.env.ref('stock.stock_location_suppliers').id,
            'location_dest_id': self.stock_location.id,
            'move_ids': [Command.create({
                'product_id': self.vehicle.id, 'product_uom_qty': 1,
                'location_id': self.env.ref('stock.stock_location_suppliers').id,
                'location_dest_id': self.stock_location.id})],
        })
        picking.action_confirm()
        move = picking.move_ids
        move.move_line_ids.unlink()
        self.env['stock.move.line'].create({
            'move_id': move.id, 'picking_id': picking.id, 'product_id': self.vehicle.id,
            'product_uom_id': move.product_uom.id, 'location_id': move.location_id.id,
            'location_dest_id': move.location_dest_id.id, 'lot_name': vin, 'quantity': 1})
        move.picked = True
        picking.button_validate()
        lot = self.env['stock.lot'].search([('name', '=', vin)])
        if lot.commercial_state == 'incoming':
            lot._i360_set_commercial_state('available')
        return picking, lot

    def test_vm_08_receipt_with_defects(self):
        """VM-08 (INV-02): a VIN received with defects goes On Hold with photos, a manager activity,
        cannot be reserved, and only a Vehicle Manager releases it with a note."""
        hold_location = self.env['stock.location'].create(
            {'name': 'On Hold', 'location_id': self.warehouse.view_location_id.id, 'usage': 'internal'})
        self.env['stock.warehouse']._i360_vm_fill_hold_locations()
        self.assertEqual(self.warehouse.i360_vm_hold_location_id, hold_location)
        picking, lot = self._receive(80)
        self.assertTrue(picking.i360_vm_has_vehicles)
        Wizard = self.env['industry360.receipt.defect.wizard'].with_user(self.stock_user)
        wizard = Wizard.create({'picking_id': picking.id, 'lot_id': lot.id, 'note': 'Scratch on the rear door'})
        with self.assertRaises(UserError):
            wizard.action_confirm()  # at least one damage photo
        attachment = self.env['ir.attachment'].with_user(self.stock_user).create(
            {'name': 'damage.png', 'datas': png(), 'mimetype': 'image/png',
             'res_model': 'industry360.receipt.defect.wizard', 'res_id': wizard.id})
        wizard.attachment_ids = attachment
        wizard.action_confirm()
        lot.invalidate_recordset()
        self.assertEqual(lot.commercial_state, 'on_hold')
        self.assertEqual(lot.i360_vm_hold_type, 'receipt_defect')
        self.assertEqual(lot.i360_vm_location_id, hold_location, 'moved to the On Hold location')
        self.assertEqual(lot.i360_vm_photo_ids.photo_type_id, self.type_damage)
        self.assertTrue(lot.activity_ids, 'the branch Vehicle Manager gets an activity')
        self.assertTrue(lot.activity_ids.user_id.has_group('industry360_automotive.group_vehicle_manager'))
        reservation = self._make_reservation(lot)
        with self.assertRaises(UserError):
            reservation.action_reserve()
        with self.assertRaises(AccessError):
            lot.with_user(self.stock_user)._i360_vm_release('Repaired')
        with self.assertRaises(UserError):
            lot.with_user(self.vehicle_manager)._i360_vm_release('')
        lot.with_user(self.vehicle_manager)._i360_vm_release('Door repaired by the body shop')
        lot.invalidate_recordset()
        self.assertEqual(lot.commercial_state, 'available')
        self.assertEqual(lot.i360_vm_location_id, self.stock_location, 'back where it was received')
        self.assertFalse(lot.i360_vm_hold_type)

    def test_vm_09_manual_hold_needs_reason(self):
        """VM-09: any vehicle user can put a vehicle on hold with a reason; release is for managers."""
        lot = self._stock_lot(90)
        wizard = self.env['industry360.vehicle.hold.wizard'].with_user(self.vehicle_user)
        with self.assertRaises(UserError):
            wizard.create({'lot_id': lot.id, 'mode': 'hold', 'reason': ' '}).action_confirm()
        wizard.create({'lot_id': lot.id, 'mode': 'hold', 'reason': 'Waiting for a spare key'}).action_confirm()
        self.assertEqual(lot.commercial_state, 'on_hold')
        with self.assertRaises(AccessError):
            wizard.create({'lot_id': lot.id, 'mode': 'release', 'reason': 'Key arrived'}).action_confirm()
        self.env['industry360.vehicle.hold.wizard'].with_user(self.vehicle_manager).create(
            {'lot_id': lot.id, 'mode': 'release', 'reason': 'Key arrived'}).action_confirm()
        self.assertEqual(lot.commercial_state, 'available')

    # -- RES-02 ---------------------------------------------------------
    def test_vm_10_reservation_extension_manager_only(self):
        """VM-10 (RES-02): only a Vehicle Manager can change the expiry of an active reservation."""
        lot = self._stock_lot(100)
        reservation = self._make_reservation(lot, user=self.sales_user)
        reservation.with_user(self.sales_user).date_expiry = reservation.date_expiry  # draft: allowed
        reservation.action_reserve()
        self.assertEqual(reservation.state, 'active')
        new_expiry = reservation.date_expiry.replace(year=reservation.date_expiry.year + 1)
        with self.assertRaises(AccessError):
            reservation.with_user(self.sales_user).write({'date_expiry': new_expiry})
        with self.assertRaises(AccessError):
            reservation.with_user(self.vehicle_user).write({'date_expiry': new_expiry})
        reservation.with_user(self.vehicle_manager).write({'date_expiry': new_expiry})
        self.assertEqual(reservation.date_expiry, new_expiry)

    # -- cost fields and quotation photo ---------------------------------
    def test_vm_11_cost_fields_for_managers_only(self):
        """VM-11: cost and margin fields are readable by Vehicle Managers only (field-level groups)."""
        lot = self._stock_lot(110)
        with self.assertRaises(AccessError):
            lot.with_user(self.vehicle_user).read(['i360_vm_cost'])
        self.assertIn('i360_vm_cost', lot.with_user(self.vehicle_manager).read(['i360_vm_cost'])[0])

    def test_vm_12_quotation_photo_setting(self):
        """VM-12: the printed quotation shows vehicle photos only when the company setting is on."""
        self.Photo.create({'product_id': self.vehicle.id, 'image_1920': png()})
        order = self.env['sale.order'].create({
            'partner_id': self.customer.id,
            'order_line': [Command.create({'product_id': self.vehicle.id, 'product_uom_qty': 1})]})
        self.company.i360_vm_quote_photo = False
        self.assertEqual(order._i360_vm_quote_photos(), [])
        self.company.i360_vm_quote_photo = True
        self.assertEqual(len(order._i360_vm_quote_photos()), 1)
        html = self.env['ir.actions.report']._render_qweb_html(
            'industry360_automotive_reports.report_vehicle_quotation', order.ids)[0].decode()
        self.assertIn('i360_vm_quote_photo', html)

    # -- v0.5.1: hold details on every path --------------------------------
    def _assert_hold(self, lot, hold_type, user):
        self.assertEqual(lot.commercial_state, 'on_hold')
        self.assertEqual(lot.i360_vm_stage, 'on_hold')
        self.assertEqual(lot.i360_vm_hold_type, hold_type)
        self.assertTrue(lot.i360_vm_hold_reason)
        self.assertEqual(lot.i360_vm_hold_user_id, user)
        self.assertTrue(lot.i360_vm_hold_date)

    def test_vm_13_hold_details_manual_and_defect(self):
        """VM-13: manual hold and received-with-defects fill type, reason, user and date; release clears them."""
        lot = self._stock_lot(130)
        self.env['industry360.vehicle.hold.wizard'].with_user(self.vehicle_user).create(
            {'lot_id': lot.id, 'mode': 'hold', 'reason': 'Waiting for a spare key'}).action_confirm()
        self._assert_hold(lot, 'manual', self.vehicle_user)
        self.assertEqual(lot.i360_vm_hold_reason, 'Waiting for a spare key')
        lot.with_user(self.vehicle_manager)._i360_vm_release('Key arrived')
        self.assertFalse(lot.i360_vm_hold_type or lot.i360_vm_hold_reason or lot.i360_vm_hold_user_id)
        picking, lot2 = self._receive(131)
        wizard = self.env['industry360.receipt.defect.wizard'].with_user(self.stock_user).create(
            {'picking_id': picking.id, 'lot_id': lot2.id, 'note': 'Dent on the bonnet'})
        wizard.attachment_ids = self.env['ir.attachment'].with_user(self.stock_user).create(
            {'name': 'dent.png', 'datas': png(), 'mimetype': 'image/png'})
        wizard.action_confirm()
        self._assert_hold(lot2, 'receipt_defect', self.stock_user)
        self.assertEqual(lot2.i360_vm_hold_reason, 'Dent on the bonnet')

    def test_vm_14_hold_details_customer_return_and_inventory_button(self):
        """VM-14: a customer return and the Inventory form's button also record the hold details."""
        lot = self._stock_lot(140)
        lot._i360_set_commercial_state('delivered')
        lot._i360_set_commercial_state('on_hold')  # what the return of a delivery does (stock_move)
        self._assert_hold(lot, 'customer_return', self.env.user)
        lot2 = self._stock_lot(141)
        lot2.with_user(self.vehicle_manager).action_i360_put_on_hold()
        self._assert_hold(lot2, 'manual', self.vehicle_manager)
        lot3 = self._stock_lot(142)
        lot3._i360_set_commercial_state('on_hold')  # any other path
        self._assert_hold(lot3, 'other', self.env.user)

    def test_vm_15_backfill_hold_details(self):
        """VM-15: vehicles already on hold without details get 'Reason not recorded (before v0.5.1)'."""
        lot = self._stock_lot(150)
        lot._i360_set_commercial_state('on_hold')
        lot.write({'i360_vm_hold_type': False, 'i360_vm_hold_reason': False})
        self.env['stock.lot']._i360_vm_backfill_hold_details()
        self.assertEqual(lot.i360_vm_hold_type, 'other')
        self.assertEqual(lot.i360_vm_hold_reason, 'Reason not recorded (before v0.5.1)')
        # a stage stored before On Hold was a stage is recomputed
        lot.flush_recordset()
        self.env.cr.execute("UPDATE stock_lot SET i360_vm_stage = 'available' WHERE id = %s", [lot.id])
        lot.invalidate_recordset()
        self.env['stock.lot']._i360_vm_backfill_hold_details()
        lot.invalidate_recordset()
        self.assertEqual(lot.i360_vm_stage, 'on_hold')

    def test_vm_16_prices_in_company_currency(self):
        """VM-16: list price and cost are monetary in the vehicle's company currency."""
        lot = self._stock_lot(160)
        self.assertEqual(lot.i360_vm_currency_id, self.company.currency_id)
        self.assertEqual(lot._fields['i360_vm_list_price'].type, 'monetary')
        self.assertEqual(lot._fields['i360_vm_cost'].type, 'monetary')

    # -- v0.5.1: every vehicle menu is in the app ---------------------------
    def _app_menus(self, user=None):
        Menu = self.env['ir.ui.menu']
        root = self.env.ref('industry360_vehicle_management.menu_vm_root')
        menus = Menu.search([('id', 'child_of', root.id)])
        if user:  # what the user's menu bar shows
            visible = Menu.with_user(user)._visible_menu_ids()
            menus = menus.filtered(lambda m: m.id in visible)
        return menus

    def test_vm_17_menus_moved_to_the_app(self):
        """VM-17: no vehicle menu remains under Inventory; each vehicle action opens from the app."""
        inventory = self.env.ref('stock.menu_stock_root')
        self.assertFalse(self.env.ref('industry360_automotive.menu_i360_vehicles_root', raise_if_not_found=False))
        vehicle_models = ('industry360.vehicle.reservation', 'industry360.vehicle.pdi',
                          'industry360.vehicle.handover', 'industry360.vehicle.financing',
                          'industry360.vin.correction.log', 'industry360.vin.margin.report',
                          'industry360.pdi.template', 'industry360.vehicle.brand',
                          'industry360.import.opening.vins')
        under_inventory = self.env['ir.ui.menu'].search([('id', 'child_of', inventory.id)])
        for menu in under_inventory.filtered('action'):
            self.assertNotIn(getattr(menu.action, 'res_model', False), vehicle_models,
                             f'{menu.complete_name} is a vehicle menu under Inventory')
        app_actions = self._app_menus().mapped('action')
        for xmlid in ('industry360_vehicle_management.action_vm_vehicles',
                      'industry360_automotive.action_vehicle_reservation',
                      'industry360_automotive.action_vehicle_pdi',
                      'industry360_automotive.action_vehicle_handover',
                      'industry360_automotive.action_vehicle_financing',
                      'industry360_vehicle_management.action_vm_deposits',
                      'industry360_automotive.action_vin_correction_log',
                      'industry360_automotive.action_vin_margin_report',
                      'industry360_automotive.action_pdi_template'):
            self.assertIn(self.env.ref(xmlid), app_actions, xmlid)
        # The app itself opens its Dashboards menu.
        actions = [menu.action for menu in self.env['ir.ui.menu'].search(
            [('action', '!=', False), ('parent_id', '!=', False)])]
        for action in [a for a in app_actions if a and getattr(a, 'res_model', '') != 'res.config.settings']:
            self.assertEqual(actions.count(action), 1, f'{action.name} has exactly one menu')

    def test_vm_18_menus_per_role(self):
        """VM-18: a salesperson does not see Margin; a warehouse user sees PDI and photos but not cost."""
        salesperson = new_test_user(self.env, login='i360_vm_salesperson',
                                    groups='sales_team.group_sale_salesman,industry360_automotive.group_vehicle_user')
        margin = self.env.ref('industry360_vehicle_management.menu_vm_margin')
        pdi = self.env.ref('industry360_vehicle_management.menu_vm_pdi')
        self.assertNotIn(margin, self._app_menus(salesperson))
        self.assertIn(margin, self._app_menus(self.vehicle_manager))
        warehouse = new_test_user(self.env, login='i360_vm_warehouse', groups='stock.group_stock_user')
        visible = self._app_menus(warehouse)
        self.assertIn(pdi, visible)
        self.assertNotIn(margin, visible)
        lot = self._stock_lot(180)
        self.env['industry360.vehicle.pdi'].with_user(warehouse).search([('lot_id', '=', lot.id)])
        self.Photo.with_user(warehouse).create({'lot_id': lot.id, 'image_1920': png()})
        with self.assertRaises(AccessError):
            lot.with_user(warehouse).read(['i360_vm_cost'])
