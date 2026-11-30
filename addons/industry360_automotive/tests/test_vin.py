from odoo import Command
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tests import tagged

from .common import Industry360VehicleCase, make_vin


@tagged('post_install', '-at_install', 'industry360')
class TestVin(Industry360VehicleCase):

    def test_tc_vin_01_po_receipt_five_vins_one_product(self):
        """TC-VIN-01: five VINs on one variant from one PO receipt give 5 lots on 1 product."""
        vins = [make_vin(n, prefix='PRCVH') for n in range(1, 5)] + ['prcvh-0000 0000 0005']
        po = self.env['purchase.order'].create({
            'partner_id': self.supplier.id,
            'order_line': [Command.create({
                'product_id': self.vehicle.id, 'product_qty': 5, 'price_unit': 20000.0})],
        })
        po.button_confirm()
        picking = po.picking_ids
        self.assertEqual(len(picking), 1)
        move = picking.move_ids
        move.move_line_ids.unlink()
        self.env['stock.move.line'].create([{
            'move_id': move.id,
            'picking_id': picking.id,
            'product_id': self.vehicle.id,
            'product_uom_id': move.product_uom.id,
            'location_id': move.location_id.id,
            'location_dest_id': move.location_dest_id.id,
            'lot_name': vin,
            'quantity': 1,
        } for vin in vins])
        move.picked = True
        picking.button_validate()
        self.assertEqual(picking.state, 'done')

        lots = self.env['stock.lot'].search([('product_id', '=', self.vehicle.id)])
        self.assertEqual(len(lots), 5)
        self.assertEqual(len(lots.product_id), 1)
        self.assertIn('PRCVH000000000005', lots.mapped('name'), 'VIN typed during receipt is normalized')
        self.assertEqual(set(lots.mapped('commercial_state')), {'available'})
        self.assertEqual(lots.supplier_id, self.supplier)
        self.assertTrue(all(lots.mapped('receipt_date')))
        self.assertEqual(set(lots.mapped('location_id').ids), {move.location_dest_id.id})

    def test_tc_vin_11_model_year_without_thousands_separator(self):
        """TC-VIN-11: every lot view shows the model year as 2026, not 2,026."""
        from lxml import etree
        views = self.env['stock.lot'].get_views([(False, 'form'), (False, 'list')])['views']
        for view_type in ('form', 'list'):
            nodes = etree.fromstring(views[view_type]['arch']).xpath("//field[@name='model_year']")
            self.assertTrue(nodes, f'model_year is in the {view_type} view')
            for node in nodes:
                self.assertIn("'enable_formatting': false", node.get('options') or '',
                              f'{view_type} view formats the model year without separator')

    def test_tc_vin_02_normalization(self):
        """TC-VIN-02: 'lsjw 54 4u5 nb 123456' is stored as LSJW544U5NB123456."""
        lot = self._make_lot('lsjw 54 4u5 nb 123456', state='incoming')
        self.assertEqual(lot.name, 'LSJW544U5NB123456')
        self.assertEqual(lot.vin, 'LSJW544U5NB123456')
        lot2 = self._make_lot('lsjw-544u5-nb-654321', state='incoming')
        self.assertEqual(lot2.name, 'LSJW544U5NB654321')

    def test_tc_vin_03_unique_across_companies(self):
        """TC-VIN-03: same VIN in a second company/warehouse is refused via create()."""
        company2 = self.env['res.company'].create({'name': 'Synthetic Second Company'})
        warehouse2 = self.env['stock.warehouse'].search([('company_id', '=', company2.id)], limit=1)
        self.assertTrue(warehouse2, 'the second company has its own warehouse')
        self._make_lot('LSJW544U5NB111111', state='incoming')
        with self.assertRaises(ValidationError):
            self.env['stock.lot'].with_company(company2).create({
                'name': 'lsjw544u5nb-111111',
                'product_id': self.vehicle.id,
                'company_id': company2.id,
            })
        with self.assertRaises(ValidationError):
            self.env['stock.lot'].create([
                {'name': 'LSJW544U5NB222222', 'product_id': self.vehicle.id, 'company_id': self.company.id},
                {'name': 'LSJW544U5NB222222', 'product_id': self.vehicle.id, 'company_id': company2.id},
            ])
        # The database index is the last line of defence.
        self.env.cr.execute("""
            SELECT indexdef FROM pg_indexes
             WHERE tablename = 'stock_lot' AND indexdef ILIKE '%%UNIQUE%%' AND indexdef ILIKE '%%(vin)%%'
        """)
        indexdef = self.env.cr.fetchone()
        self.assertTrue(indexdef, 'a unique index on stock_lot.vin exists')
        self.assertIn('vin IS NOT NULL', indexdef[0])

    def test_tc_vin_04_invalid_format(self):
        """TC-VIN-04: wrong length or letters I/O/Q are refused."""
        for bad in ('LSJW544U5NB12345', 'LSJW544U5NB1234567', 'ISJW544U5NB123456',
                    'LSJW544O5NB123456', 'LSJW544U5NQ123456', 'LSJW544U5NB12345*'):
            with self.subTest(vin=bad), self.assertRaises(ValidationError):
                self._make_lot(bad, state='incoming')

    def test_tc_vin_06_vin_correction(self):
        """TC-VIN-06: VIN edit refused without wizard, refused for non-corrector, allowed with reason and logged."""
        lot = self._make_lot(make_vin(601))
        new_vin = make_vin(602)
        with self.assertRaises(UserError):
            lot.write({'name': new_vin})
        with self.assertRaises(UserError):
            lot.with_user(self.vehicle_manager).write({'name': new_vin})
        self.assertEqual(lot.name, make_vin(601))

        wizard_model = self.env['industry360.vin.correction.wizard']
        with self.assertRaises(AccessError):
            wizard_model.with_user(self.vehicle_user).create({
                'lot_id': lot.id, 'new_vin': new_vin, 'reason': 'Typo on receipt'})

        wizard = wizard_model.with_user(self.corrector).create({
            'lot_id': lot.id, 'new_vin': new_vin, 'reason': '   '})
        with self.assertRaises(UserError):
            wizard.action_confirm()

        wizard = wizard_model.with_user(self.corrector).create({
            'lot_id': lot.id, 'new_vin': new_vin.lower(), 'reason': 'Typo on receipt'})
        wizard.action_confirm()
        self.assertEqual(lot.name, new_vin)
        self.assertEqual(lot.vin, new_vin)
        log = self.env['industry360.vin.correction.log'].search([('lot_id', '=', lot.id)])
        self.assertEqual(len(log), 1)
        self.assertEqual(log.old_vin, make_vin(601))
        self.assertEqual(log.new_vin, new_vin)
        self.assertEqual(log.reason, 'Typo on receipt')
        self.assertEqual(log.user_id, self.corrector)
        self.assertTrue(log.date)
        with self.assertRaises(UserError):
            log.write({'reason': 'changed'})
        with self.assertRaises(UserError):
            log.unlink()
        with self.assertRaises(UserError):
            self.env['industry360.vin.correction.log'].create({
                'lot_id': lot.id, 'old_vin': 'x', 'new_vin': 'y', 'reason': 'z',
                'user_id': self.env.user.id, 'date': '2026-01-01 00:00:00'})

    def test_tc_vin_07_internal_move_keeps_commercial_state(self):
        """TC-VIN-07: moving a reserved lot to another location leaves commercial_state unchanged."""
        lot = self._make_lot(make_vin(701))
        self.env['stock.quant']._update_available_quantity(self.vehicle, self.stock_location, 1, lot_id=lot)
        reservation = self._make_reservation(lot)
        reservation.action_reserve()
        self.assertEqual(lot.commercial_state, 'reserved')
        showroom = self.env['stock.location'].create({
            'name': 'Synthetic Showroom', 'location_id': self.stock_location.id, 'usage': 'internal'})
        lot.location_id = showroom
        lot.invalidate_recordset()
        self.assertEqual(lot.location_id, showroom)
        self.assertEqual(lot.commercial_state, 'reserved')
        self.assertEqual(reservation.state, 'active')

    def test_tc_vin_09_preflight_lists_duplicates(self):
        """TC-VIN-09: the preflight lists lots that would share a normalized VIN."""
        company2 = self.env['res.company'].create({'name': 'Synthetic Preflight Company'})
        tmpl = self.env['product.template'].create({
            'name': 'Synthetic Not Yet Vehicle', 'type': 'consu', 'is_storable': True,
            'tracking': 'serial', 'company_id': False})
        product = tmpl.product_variant_id
        lot_a = self.env['stock.lot'].create({
            'name': 'LSJW544U5NB999999', 'product_id': product.id, 'company_id': self.company.id})
        lot_b = self.env['stock.lot'].create({
            'name': 'lsjw-544u5nb 999999', 'product_id': product.id, 'company_id': company2.id})
        self.assertEqual(self.env['stock.lot'].i360_preflight_duplicate_vins(), [],
                         'not a vehicle product yet: nothing reported')
        duplicates = self.env['stock.lot'].i360_preflight_duplicate_vins(product_tmpl_ids=tmpl.ids)
        self.assertEqual(len(duplicates), 1)
        self.assertEqual(duplicates[0]['vin'], 'LSJW544U5NB999999')
        self.assertEqual(sorted(duplicates[0]['lot_ids']), sorted((lot_a | lot_b).ids))
        self.assertEqual(sorted(duplicates[0]['company_ids']), sorted((self.company | company2).ids))
        with self.assertRaises(ValidationError):
            tmpl.write({'is_vehicle': True})

    def test_vehicle_product_requires_serial_tracking(self):
        with self.assertRaises(ValidationError):
            self.env['product.template'].create({
                'name': 'Synthetic Bad Vehicle', 'type': 'consu', 'is_storable': True,
                'tracking': 'lot', 'is_vehicle': True})
        with self.assertRaises(ValidationError):
            self.vehicle_tmpl.write({'tracking': 'none'})

    def test_states_not_writable_directly(self):
        lot = self._make_lot(make_vin(801))
        with self.assertRaises(UserError):
            lot.write({'commercial_state': 'delivered'})
        with self.assertRaises(UserError):
            lot.write({'clearance_state': 'cleared'})
        with self.assertRaises(UserError):
            self.env['stock.lot'].create({
                'name': make_vin(802), 'product_id': self.vehicle.id, 'commercial_state': 'available'})
        with self.assertRaises(AccessError):
            lot.with_user(self.vehicle_user).action_i360_put_on_hold()
        lot.with_user(self.vehicle_manager).action_i360_put_on_hold()
        self.assertEqual(lot.commercial_state, 'on_hold')
        lot.with_user(self.vehicle_manager).action_i360_clearance_cleared()
        self.assertEqual(lot.clearance_state, 'cleared')
