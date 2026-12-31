from odoo import Command
from odoo.exceptions import UserError
from odoo.tests import TransactionCase, new_test_user, tagged

from odoo.addons.industry360_automotive.tests.common import make_vin

S = 'industry360_tasneem_setup'


@tagged('post_install', '-at_install', 'industry360')
class TestService(TransactionCase):
    """Runs on the Tasneem setup (branches as child companies); skipped without it."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.khobar = cls.env.ref(f'{S}.company_branch_khobar', raise_if_not_found=False)
        if not cls.khobar:
            return
        cls.ahsa = cls.env.ref(f'{S}.company_branch_ahsa')
        cls.main = cls.env.ref('base.main_company')
        cls.env = cls.env(context=dict(cls.env.context, allowed_company_ids=(cls.main | cls.khobar | cls.ahsa).ids))
        cls.repairs_group = cls.env.ref('industry360_automotive_service.group_vehicle_repairs')
        cls.env.ref('base.group_user').implied_ids += cls.repairs_group  # the setting is off by default
        cls.wh_khb = cls.env.ref(f'{S}.warehouse_khb')
        cls.wh_ahs = cls.env.ref(f'{S}.warehouse_ahs')
        cls.variant = cls.env.ref(f'{S}.product_sample_sedan_b').product_variant_ids[0]
        cls.customer = cls.env['res.partner'].create({'name': 'Synthetic Service Customer'})
        cls.part = cls.env['product.product'].create({'name': 'Synthetic Oil Filter', 'is_storable': True})

    def setUp(self):
        super().setUp()
        if not self.khobar:
            self.skipTest('Tasneem setup not installed')

    def _vehicle_at(self, warehouse, number):
        lot = self.env['stock.lot'].create({'name': make_vin(number, prefix='SRVCX'), 'product_id': self.variant.id})
        self.env['stock.quant'].with_company(warehouse.company_id)._update_available_quantity(
            self.variant, warehouse.lot_stock_id, 1, lot_id=lot)
        return lot

    def _repair(self, lot, company):
        return self.env['repair.order'].with_company(company).create({
            'product_id': lot.product_id.id, 'lot_id': lot.id, 'partner_id': self.customer.id})

    def test_srv_01_repair_per_branch_on_vehicle(self):
        """SRV-01: a repair for a VIN uses its branch's repair operation type and shows on the vehicle."""
        for warehouse, number in ((self.wh_khb, 1), (self.wh_ahs, 2)):
            lot = self._vehicle_at(warehouse, number)
            repair = self._repair(lot, warehouse.company_id)
            self.assertTrue(warehouse.repair_type_id)
            self.assertEqual(repair.picking_type_id, warehouse.repair_type_id)
            self.assertEqual(repair.company_id, warehouse.company_id)
            self.assertEqual(repair.lot_id, lot)
            self.assertEqual(lot.i360_repair_count, 1)
            self.assertEqual(lot.action_i360_view_repairs()['domain'], [('lot_id', '=', lot.id)])

    def test_srv_02_vehicle_repair_consumes_no_parts(self):
        """SRV-02: a vehicle repair order consumes no spare-parts stock (DMS owns parts)."""
        self.env['stock.quant'].with_company(self.khobar)._update_available_quantity(
            self.part, self.wh_khb.lot_stock_id, 10)
        lot = self._vehicle_at(self.wh_khb, 3)
        repair = self._repair(lot, self.khobar)
        self.assertFalse(self.khobar.i360_repair_parts_enabled, 'off by default')
        with self.assertRaisesRegex(UserError, 'DMS'):
            repair.write({'move_ids': [Command.create({
                'product_id': self.part.id, 'product_uom_qty': 1, 'repair_line_type': 'add'})]})
        repair.action_validate()
        repair.action_repair_start()
        repair.action_repair_end()
        self.assertEqual(repair.state, 'done')
        self.assertEqual(self.part.with_company(self.khobar).qty_available, 10, 'parts stock unchanged')
        self.assertFalse(self.env['stock.move'].search([('repair_id', '=', repair.id), ('repair_line_type', '=', 'add')]))

    def test_srv_03_ticket_with_vin_on_vehicle(self):
        """SRV-03: a ticket with a VIN shows on the vehicle; the teams exist per branch."""
        team_khb = self.env.ref('industry360_automotive_service.team_logistics_khobar')
        team_ahs = self.env.ref('industry360_automotive_service.team_logistics_ahsa')
        care = self.env.ref('helpdesk.helpdesk_team1')  # Odoo's default team: Customer Care
        self.assertEqual(care.name, 'Customer Care')
        self.assertEqual(self.env['helpdesk.team'].search_count(
            [('name', '=', 'Customer Care'), ('company_id', '=', self.main.id)]), 1, 'no duplicate team')
        self.assertEqual(team_khb.with_context(lang='ar_001').name, 'الخدمات اللوجستية - الخبر')
        self.assertEqual((team_khb.company_id, team_ahs.company_id, care.company_id), (self.khobar, self.ahsa, self.main))
        self.assertTrue(team_khb.stage_ids, "Odoo's default stages")
        lot = self._vehicle_at(self.wh_khb, 4)
        ticket = self.env['helpdesk.ticket'].create({
            'name': 'Synthetic: scratch reported at delivery', 'team_id': team_khb.id,
            'partner_id': self.customer.id, 'i360_lot_id': lot.id})
        self.assertEqual(ticket.company_id, self.khobar)
        self.assertEqual(lot.i360_ticket_count, 1)

    def test_srv_04_branch_user_sees_own_branch_only(self):
        """SRV-04: a user allowed only in Al Khobar sees only Al Khobar tickets and repairs."""
        team_khb = self.env.ref('industry360_automotive_service.team_logistics_khobar')
        team_ahs = self.env.ref('industry360_automotive_service.team_logistics_ahsa')
        t_khb = self.env['helpdesk.ticket'].create({'name': 'Synthetic KHB', 'team_id': team_khb.id})
        t_ahs = self.env['helpdesk.ticket'].create({'name': 'Synthetic AHS', 'team_id': team_ahs.id})
        r_khb = self._repair(self._vehicle_at(self.wh_khb, 5), self.khobar)
        r_ahs = self._repair(self._vehicle_at(self.wh_ahs, 6), self.ahsa)
        user = new_test_user(self.env, login='khb_service',
                             groups='helpdesk.group_helpdesk_manager,stock.group_stock_user',
                             company_id=self.khobar.id, company_ids=[Command.set(self.khobar.ids)])
        uenv = self.env(user=user, context={'allowed_company_ids': self.khobar.ids})
        tickets = uenv['helpdesk.ticket'].search([('id', 'in', (t_khb | t_ahs).ids)])
        repairs = uenv['repair.order'].search([('id', 'in', (r_khb | r_ahs).ids)])
        self.assertEqual(tickets.ids, t_khb.ids)
        self.assertEqual(repairs.ids, r_khb.ids)

    def test_srv_06_repairs_run_in_the_dms(self):
        """T-250: with the setting off, a vehicle repair order cannot be created in Odoo."""
        lot = self._vehicle_at(self.wh_khb, 7)
        self.env.ref('base.group_user').implied_ids -= self.repairs_group
        self.env['res.groups'].flush_model()
        self.env.registry.clear_cache('groups')
        with self.assertRaisesRegex(UserError, 'DMS'):
            self._repair(lot, self.khobar)

    def test_srv_05_arabic_labels(self):
        """SRV-05: the Arabic labels of this module load."""
        self.env['res.lang']._activate_lang('ar_001')
        ar = self.env(context=dict(self.env.context, lang='ar_001'))
        self.assertEqual(ar['helpdesk.ticket']._fields['i360_lot_id'].get_description(ar)['string'],
                         'السيارة (رقم الهيكل)')
        self.assertEqual(ar['stock.lot']._fields['i360_repair_count'].get_description(ar)['string'], 'الإصلاحات')
