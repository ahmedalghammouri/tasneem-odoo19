import base64

from odoo import Command
from odoo.exceptions import AccessError, UserError
from odoo.tests import tagged

from odoo.addons.industry360_automotive.tests.common import Industry360VehicleCase, make_vin

HEADER = 'vin,model,model_year,trim,colour,branch,location,unit_cost,landed_cost,commercial_state,received_date\n'


@tagged('post_install', '-at_install', 'industry360')
class TestImportOpeningVins(Industry360VehicleCase):
    """Synthetic data only."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        Attribute = cls.env['product.attribute']
        year = Attribute.create({'name': 'Model Year', 'create_variant': 'always',
                                 'value_ids': [Command.create({'name': '2025'}), Command.create({'name': '2026'})]})
        colour = Attribute.create({'name': 'Colour', 'create_variant': 'always',
                                   'value_ids': [Command.create({'name': 'White'})]})
        cls.categ = cls.env['product.category'].create({
            'name': 'Synthetic Migration Vehicles', 'property_cost_method': 'average', 'property_valuation': 'real_time'})
        cls.tmpl = cls.env['product.template'].create({
            'name': 'Synthetic Import SUV', 'type': 'consu', 'is_storable': True, 'tracking': 'serial',
            'is_vehicle': True, 'categ_id': cls.categ.id,
            'attribute_line_ids': [
                Command.create({'attribute_id': year.id, 'value_ids': [Command.set(year.value_ids.ids)]}),
                Command.create({'attribute_id': colour.id, 'value_ids': [Command.set(colour.value_ids.ids)]}),
            ]})
        cls.yard = cls.env['stock.location'].create({
            'name': 'Synthetic Yard', 'location_id': cls.stock_location.id, 'usage': 'internal'})
        cls.existing = cls._make_lot(make_vin(99901))
        cls.code = cls.warehouse.code

    def _wizard(self, rows, user=None):
        content = HEADER + ''.join(row + '\n' for row in rows)
        model = self.env['industry360.import.opening.vins']
        if user:
            model = model.with_user(user)
        return model.create({'file': base64.b64encode(content.encode()), 'filename': 'synthetic.csv'})

    def _row(self, vin, model='Synthetic Import SUV', year='2025', colour='White', branch=None,
             location='Synthetic Yard', unit='70000', landed='1500', state='available', date='2026-01-15'):
        return ','.join([vin, model, year, '', colour, branch or self.code, location, unit, landed, state, date])

    def test_mig_04_dry_run_in_arabic(self):
        """MIG-04: an Arabic user's dry run matches the English model and attribute names of the CSV."""
        if not self.env['res.lang']._lang_get('ar_001'):
            self.skipTest('Arabic is not installed')
        self.tmpl.with_context(lang='ar_001').name = 'سيارة اختبار اصطناعية'
        attribute = self.tmpl.attribute_line_ids.attribute_id.filtered(lambda a: a.name == 'Colour')
        attribute.with_context(lang='ar_001').name = 'اللون'
        attribute.value_ids.with_context(lang='ar_001').name = 'أبيض'
        wizard = self._wizard([self._row(make_vin(99301))]).with_context(lang='ar_001')
        wizard.action_check()
        self.assertEqual(wizard.valid_count, 1, wizard.line_ids.mapped('error'))
        self.assertEqual(wizard.line_ids.product_id, self.tmpl.product_variant_ids.filtered(
            lambda v: '2025' in v.product_template_attribute_value_ids.mapped('name')))

    def test_mig_01_dry_run_lists_errors_and_imports_nothing(self):
        """MIG-01: the dry run validates VIN, uniqueness, variant, branch, location and cost; nothing is created."""
        lots_before = self.env['stock.lot'].search_count([])
        wizard = self._wizard([
            self._row(make_vin(99001)),
            self._row('tsnmx 0000 0000 9002', state='on_hold'),
            self._row(make_vin(99001)),                       # duplicate in the file
            self._row(make_vin(99901)),                       # already in Odoo
            self._row(make_vin(99004), model='Unknown Model'),
            self._row(make_vin(99005), year='1999'),          # no such variant
            self._row(make_vin(99006), unit='abc'),
            self._row(make_vin(99007), unit='-5'),
            self._row(make_vin(99008), branch='NOWHERE'),
            self._row(make_vin(99009), location='No Such Place'),
            self._row('SHORTVIN'),
            self._row(make_vin(99011), state='delivered'),
        ])
        wizard.action_check()
        self.assertEqual(wizard.state, 'checked')
        self.assertEqual(wizard.valid_count, 2)
        self.assertEqual(wizard.error_count, 10)
        errors = {line.row_number: line.error for line in wizard.line_ids}
        self.assertFalse(errors[2])
        self.assertFalse(errors[3])
        self.assertIn('duplicate VIN in the file', errors[4])
        self.assertIn('already exists', errors[5])
        self.assertIn('unknown variant', errors[6])
        self.assertIn('unknown variant', errors[7])
        self.assertIn('bad unit_cost', errors[8])
        self.assertIn('bad unit_cost', errors[9])
        self.assertIn('unknown branch', errors[10])
        self.assertIn('unknown location', errors[11])
        self.assertIn('invalid VIN format', errors[12])
        self.assertIn('commercial state', errors[13])
        self.assertIn('Nothing has been imported', wizard.result_message)
        self.assertEqual(self.env['stock.lot'].search_count([]), lots_before)
        with self.assertRaises(UserError):
            wizard.action_import()
        self.assertEqual(self.env['stock.lot'].search_count([]), lots_before)

    def test_mig_02_import_through_inventory_adjustment(self):
        """MIG-02: valid rows create the VINs and opening stock at unit + landed cost via the standard adjustment."""
        wizard = self._wizard([
            self._row(make_vin(99101)),
            self._row('tsnmx-0000-0000-9102', year='2026', unit='80000', landed='0', state='on_hold'),
        ])
        wizard.action_check()
        self.assertEqual(wizard.error_count, 0)
        wizard.action_import()
        self.assertEqual(wizard.state, 'done')
        lot_a = self.env['stock.lot'].search([('name', '=', make_vin(99101))])
        lot_b = self.env['stock.lot'].search([('name', '=', 'TSNMX000000009102')])
        self.assertTrue(lot_a and lot_b, 'VINs are normalized and created')
        company = self.warehouse.company_id
        for lot, cost, state in ((lot_a, 71500.0, 'available'), (lot_b, 80000.0, 'on_hold')):
            quant = lot.quant_ids.filtered(lambda q: q.quantity > 0)
            self.assertEqual(quant.location_id, self.yard)
            self.assertEqual(quant.quantity, 1.0)
            self.assertAlmostEqual(lot.with_company(company).standard_price, cost)
            self.assertAlmostEqual(lot.with_company(company).total_value, cost)
            self.assertEqual(lot.commercial_state, state)
            move = self.env['stock.move'].search([('move_line_ids.lot_id', '=', lot.id), ('state', '=', 'done')])
            self.assertEqual(move.location_id.usage, 'inventory', 'standard inventory adjustment move')
            self.assertTrue(move.is_inventory)
            self.assertAlmostEqual(move.value, cost)
        self.assertEqual(str(lot_a.receipt_date.date()), '2026-01-15', 'received date kept for aging')

    def test_mig_03_vehicle_manager_only(self):
        """MIG-03: only Vehicle Managers can use the import."""
        with self.assertRaises(AccessError):
            self._wizard([self._row(make_vin(99201))], user=self.vehicle_user)
        wizard = self._wizard([self._row(make_vin(99201))], user=self.vehicle_manager)
        wizard.action_check()
        self.assertEqual(wizard.valid_count, 1)
