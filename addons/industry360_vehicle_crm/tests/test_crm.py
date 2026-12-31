import base64
from datetime import timedelta

from odoo import Command, fields
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tests import new_test_user, tagged

from odoo.addons.industry360_automotive.tests.common import make_vin
from odoo.addons.industry360_automotive.tests.test_handover_cost import Industry360DealCase


class CrmCase(Industry360DealCase):
    """Users and helpers of the CRM tests."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.warehouse._i360_crm_fill_demo_locations()
        cls.seller = new_test_user(cls.env, login='i360_crm_seller', company_id=cls.company.id,
                                   groups='sales_team.group_sale_salesman_all_leads,industry360_automotive.group_vehicle_user')
        cls.manager = new_test_user(cls.env, login='i360_crm_manager', company_id=cls.company.id,
                                    groups='sales_team.group_sale_salesman_all_leads,'
                                           'industry360_automotive.group_vehicle_manager,stock.group_stock_user')
        CrmCase.n = 0

    def _lot(self, company=None):
        CrmCase.n += 1
        lot = self._make_lot(make_vin(660 + CrmCase.n, 'TSTCR'), company=False)
        self.env['stock.quant']._update_available_quantity(self.vehicle, self.stock_location, 1, lot_id=lot)
        return lot

    def _demo_car(self):
        lot = self._lot()
        lot.with_user(self.manager).action_i360_make_demo_car()
        return lot

    def _drive(self, lot, start, hours=1, user=None, **vals):
        return self.env['industry360.test.drive'].with_user(user or self.seller).create(dict({
            'lot_id': lot.id, 'partner_id': self.customer.id, 'company_id': self.company.id,
            'date_start': start, 'date_end': start + timedelta(hours=hours),
            'licence_number': 'LIC-0001', 'licence_expiry': fields.Date.today() + timedelta(days=200),
            'licence_attachment': base64.b64encode(b'%PDF synthetic licence')}, **vals))


@tagged('post_install', '-at_install', 'industry360')
class TestVehicleCrm(CrmCase):
    """Vehicle Management Phase 3. Synthetic data only."""

    # -- demo cars --------------------------------------------------------------------
    def test_crm_01_demo_car(self):
        """CRM-01: a demo car sits in the Demo location, cannot be reserved or sold; only a manager changes it."""
        lot = self._lot()
        with self.assertRaises(AccessError):
            lot.with_user(self.seller).action_i360_make_demo_car()
        lot.with_user(self.manager).action_i360_make_demo_car()
        self.assertTrue(lot.i360_is_demo_car)
        quant = lot.quant_ids.filtered(lambda q: q.quantity > 0)
        self.assertEqual(quant.location_id, self.warehouse.i360_demo_location_id)
        with self.assertRaises(UserError):
            lot.write({'i360_is_demo_car': False})
        order = self.env['sale.order'].create({'partner_id': self.customer.id, 'warehouse_id': self.warehouse.id,
                                               'order_line': [Command.create({'product_id': self.vehicle.id,
                                                                              'product_uom_qty': 1})]})
        with self.assertRaises(UserError):
            self.env['industry360.reserve.vin.wizard'].create(
                {'sale_line_id': order.order_line.id, 'lot_id': lot.id}).action_confirm()
        with self.assertRaises(AccessError):
            lot.with_user(self.seller).action_i360_end_demo_car()
        lot.with_user(self.manager).action_i360_end_demo_car()
        self.assertFalse(lot.i360_is_demo_car)
        self.assertEqual(lot.quant_ids.filtered(lambda q: q.quantity > 0).location_id, self.stock_location)

    # -- test drives -----------------------------------------------------------------------
    def test_crm_02_overlap_refused(self):
        """CRM-02: an overlapping booking of the same demo car is refused; back-to-back is fine."""
        car = self._demo_car()
        start = fields.Datetime.now().replace(microsecond=0) + timedelta(days=1)
        self._drive(car, start, hours=2)
        with self.assertRaises(UserError):
            self._drive(car, start + timedelta(hours=1))
        self._drive(car, start + timedelta(hours=2))
        other = self._demo_car()
        self._drive(other, start + timedelta(minutes=30))
        with self.assertRaises(ValidationError):
            self._drive(other, start + timedelta(days=2), hours=-1)
        with self.assertRaises(UserError):
            self._drive(self._lot(), start)

    def test_crm_03_licence_and_one_out(self):
        """CRM-03: the licence must be valid before Out; only one drive Out per car."""
        car = self._demo_car()
        start = fields.Datetime.now().replace(microsecond=0)
        expired = self._drive(car, start, licence_expiry=fields.Date.today() - timedelta(days=1))
        with self.assertRaises(UserError):
            expired.action_out()
        expired.write({'licence_expiry': fields.Date.today() + timedelta(days=30)})
        expired.action_out()
        self.assertEqual(expired.state, 'out')
        later = self._drive(car, start + timedelta(hours=3))
        with self.assertRaises(UserError):
            later.action_out()
        with self.assertRaises(UserError):
            expired.write({'state': 'returned'})

    def test_crm_04_return_follow_up(self):
        """CRM-04: on return the salesperson gets a follow-up and the lead's chatter shows the drive."""
        lead = self.env['crm.lead'].create({'name': 'Synthetic lead', 'partner_id': self.customer.id,
                                            'type': 'opportunity', 'user_id': self.seller.id})
        car = self._demo_car()
        drive = self._drive(car, fields.Datetime.now().replace(microsecond=0), lead_id=lead.id,
                            odometer_out=100, user_id=self.seller.id)
        drive.action_out()
        drive.write({'odometer_in': 112, 'damage_note': 'No damage (synthetic)'})
        with self.assertRaises(UserError):
            drive.action_return()  # T-211: the outcome comes first
        drive.outcome = 'interested'
        drive.action_return()
        self.assertEqual(drive.state, 'returned')
        self.assertTrue(drive.activity_ids.filtered(lambda a: a.user_id == self.seller))
        self.assertTrue(lead.message_ids.filtered(lambda m: drive.name in (m.body or '') and '12' in m.body))
        html = self.env['ir.actions.report']._render_qweb_html(
            'industry360_vehicle_crm.report_test_drive', drive.ids)[0].decode()
        self.assertIn(car.name, html)
        self.assertIn('traffic regulations', html)
        drive2 = self._drive(car, fields.Datetime.now().replace(microsecond=0) + timedelta(days=3))
        drive2.action_no_show()
        self.assertEqual(drive2.state, 'no_show')

    # -- leads ------------------------------------------------------------------------------
    def test_crm_05_lead_fields_and_buttons(self):
        """CRM-05: vehicle interest on the lead; Book Test Drive, New Deal with VIN suggestions, Trade-in."""
        lots = self._lot() | self._lot()
        reserved = self._lot()
        self.env['industry360.reserve.vin.wizard'].create({'sale_line_id': self.env['sale.order'].create({
            'partner_id': self.customer.id, 'warehouse_id': self.warehouse.id,
            'order_line': [Command.create({'product_id': self.vehicle.id, 'product_uom_qty': 1})]}).order_line.id,
            'lot_id': reserved.id}).action_confirm()
        demo = self._demo_car()
        lead = self.env['crm.lead'].create({
            'name': 'Synthetic SUV interest', 'partner_id': self.customer.id, 'type': 'opportunity',
            'i360_interest_tmpl_id': self.vehicle_tmpl.id, 'i360_interest_product_id': self.vehicle.id,
            'i360_payment_pref': 'finance', 'i360_budget': 120000.0, 'i360_has_tradein': True,
            'i360_branch_id': self.company.id})
        action = lead.action_i360_book_test_drive()
        self.assertEqual(action['context']['default_lead_id'], lead.id)
        self.assertEqual(lead.action_i360_tradein_evaluation()['context']['default_i360_lead_id'], lead.id)
        wizard = self.env['industry360.new.deal.wizard'].with_context(default_lead_id=lead.id).create({})
        self.assertEqual(wizard.product_id, self.vehicle)
        self.assertTrue(lots <= wizard.suggested_lot_ids)
        self.assertNotIn(reserved, wizard.suggested_lot_ids)
        self.assertNotIn(demo, wizard.suggested_lot_ids)
        wizard.lot_id = lots[0]
        result = wizard.action_create()
        order = self.env['sale.order'].browse(result['res_id'])
        self.assertEqual(order.opportunity_id, lead)
        self.assertEqual(order.i360_deal_lot_id, lots[0])
        lead.invalidate_recordset(['i360_converted', 'i360_deal_count'])
        self.assertTrue(lead.i360_converted)
        self.assertEqual(lead.i360_deal_count, 1)
        other_branch = self.env['res.company'].create({'name': 'Synthetic Branch CRM'})
        self.assertFalse(self.env['sale.order']._i360_suggest_lots(self.vehicle, other_branch))

    # -- overview ------------------------------------------------------------------------------
    def test_crm_06_overview(self):
        """CRM-06: overview figures from one server method, per branch and per right (cost for managers)."""
        self._lot()
        self.env['stock.lot']._cron_i360_ageing()
        data = self.env['industry360.vehicle.overview'].with_user(self.manager).get_overview()
        tiles = {t['key']: t for t in data['tiles']}
        for key in ('available', 'reserved', 'ready', 'delivered_month', 'open_deposits', 'decision_deposits',
                    'deals', 'disc_pending', 'drives_today', 'aged', 'cost'):
            self.assertIn(key, tiles)
        self.assertGreaterEqual(tiles['available']['count'], 1)
        seller = self.env['industry360.vehicle.overview'].with_user(self.seller).get_overview()
        self.assertNotIn('cost', {t['key'] for t in seller['tiles']}, 'cost only for Vehicle Managers')
        other = self.env['res.company'].create({'name': 'Synthetic Branch Overview'})
        outsider = new_test_user(self.env, login='i360_crm_outsider', company_id=other.id, company_ids=[other.id],
                                 groups='sales_team.group_sale_salesman_all_leads,industry360_automotive.group_vehicle_user')
        theirs = self.env['industry360.vehicle.overview'].with_user(outsider).get_overview()
        mine_deals = {t['key']: t for t in seller['tiles']}['deals']['count']
        their_deals = {t['key']: t for t in theirs['tiles']}['deals']['count']
        self.assertGreaterEqual(mine_deals, their_deals)
        self.assertEqual({t['key']: t for t in theirs['tiles']}['available']['count'], 0)

    # -- ageing ---------------------------------------------------------------------------------
    def test_crm_07_ageing_buckets(self):
        """CRM-07: age in days from the first receipt into the company, in the configured buckets."""
        lot = self._lot()
        self.env['stock.lot']._cron_i360_ageing()
        self.assertEqual(lot.i360_age_bucket, '000-030')
        line = self.env['stock.move.line'].search([('lot_id', '=', lot.id)], limit=1)
        old = fields.Datetime.now() - timedelta(days=95)
        if line:
            line.date = old
        else:
            lot.i360_vm_in_stock_since = old.date()
        self.env['stock.lot']._cron_i360_ageing()
        if line:
            self.assertEqual(lot.i360_age_days, 95)
            self.assertEqual(lot.i360_age_bucket, '091-180')
        self.company.i360_age_buckets = '45,100'
        if line:
            self.assertEqual(lot.i360_age_bucket, '046-100')
        with self.assertRaises(ValidationError):
            self.company.i360_age_buckets = '60,30'
        self.assertTrue(lot.with_user(self.manager).i360_age_cost >= 0)
        with self.assertRaises(AccessError):
            lot.with_user(self.seller).read(['i360_age_cost'])

    def test_crm_07b_ageing_on_receipt(self):
        """CRM-07: a vehicle is in the ageing figures as soon as its receipt is validated."""
        self.vehicle.standard_price = 50000
        lot = self._make_lot(make_vin(980, 'TSTCR'), company=False)
        move = self.env['stock.move'].create({
            'product_id': self.vehicle.id, 'product_uom_qty': 1, 'price_unit': 50000,
            'location_id': self.env.ref('stock.stock_location_suppliers').id,
            'location_dest_id': self.stock_location.id, 'company_id': self.company.id})
        move._action_confirm()
        move.move_line_ids.unlink()
        self.env['stock.move.line'].create({'move_id': move.id, 'lot_id': lot.id, 'quantity': 1,
                                            'product_id': self.vehicle.id, 'location_id': move.location_id.id,
                                            'location_dest_id': move.location_dest_id.id})
        move.picked = True
        move._action_done()
        self.assertEqual(lot.i360_age_bucket, '000-030')
        self.assertEqual(lot.i360_age_cost, lot.with_company(self.company).total_value)
        overview = self.env['industry360.vehicle.overview'].with_user(self.manager).get_overview()
        cost = {t['key']: t for t in overview['tiles']}['cost']['amount']
        self.assertEqual(cost, sum(self.env['stock.lot'].search([
            ('is_vehicle', '=', True), ('i360_age_bucket', '!=', False),
            ('i360_vm_company_id', '=', self.company.id)]).mapped('total_value')))

    def test_crm_08_multi_company(self):
        """CRM-08: test drives of another branch are not visible."""
        other = self.env['res.company'].create({'name': 'Synthetic Branch TD'})
        car = self._demo_car()
        mine = self._drive(car, fields.Datetime.now().replace(microsecond=0) + timedelta(days=5))
        theirs = self.env['industry360.test.drive'].create({
            'lot_id': car.id, 'partner_id': self.customer.id, 'company_id': other.id,
            'date_start': fields.Datetime.now() + timedelta(days=9), 'date_end': fields.Datetime.now() + timedelta(days=9, hours=1)})
        visible = self.env['industry360.test.drive'].with_user(self.seller).search([])
        self.assertIn(mine, visible)
        self.assertNotIn(theirs, visible)

    # -- v0.8.1 review fixes -----------------------------------------------------------------------
    def test_crm_09_v081_drive_rules(self):
        """CRM-09 (v0.8.1): licence copy required before Out; a duplicate gets a new number; the calendar title
        shows the model and the customer; the follow-up is in the salesperson's language."""
        self.env['res.lang']._activate_lang('ar_001')
        car = self._demo_car()
        start = fields.Datetime.now().replace(microsecond=0) + timedelta(hours=1)
        drive = self._drive(car, start, licence_attachment=False)
        with self.assertRaises(UserError):
            drive.action_out()
        copy = drive.copy({'date_start': start + timedelta(days=2), 'date_end': start + timedelta(days=2, hours=1)})
        self.assertNotEqual(copy.name, drive.name)
        self.assertTrue(copy.name.startswith('TD/'))
        self.assertIn(self.customer.name, drive.display_name)
        self.assertIn(self.vehicle_tmpl.name, drive.display_name)
        self.seller.lang = 'ar_001'
        drive.licence_attachment = base64.b64encode(b'%PDF synthetic licence')
        drive.action_out()
        drive.outcome = 'interested'
        drive.action_return()
        activity = drive.activity_ids.filtered(lambda a: a.user_id == self.seller)
        self.assertTrue(activity)
        self.assertIn('متابعة', activity.summary, 'the follow-up is in Arabic for an Arabic salesperson')

    def test_crm_10_v081_overview_deliveries_and_buckets(self):
        """CRM-10 (v0.8.1): a handover dated this month counts in Deliveries this month; the last age bucket is
        "Over 180" (no '>' that flips in Arabic)."""
        _picking, lots = self._receive([(make_vin(77101, 'TSTCR'), 70000.0)])
        lot = lots[make_vin(77101, 'TSTCR')]
        order, _inv = self._sale(lot)
        lot.with_user(self.manager).action_i360_ready_for_handover()
        before = {t['key']: t for t in self.env['industry360.vehicle.overview'].with_user(self.manager)
                  .get_overview()['tiles']}['delivered_month']['count']
        self.env['industry360.vehicle.handover'].create({
            'lot_id': lot.id, 'scanned_vin': lot.name, 'recipient_name': 'Synthetic', 'recipient_id_number': '1',
            'employee_signature': base64.b64encode(b'sig'), 'customer_signature': base64.b64encode(b'sig')}
        ).action_validate()
        after = {t['key']: t for t in self.env['industry360.vehicle.overview'].with_user(self.manager)
                 .get_overview()['tiles']}['delivered_month']['count']
        self.assertEqual(after, before + 1)
        self.env['res.lang']._activate_lang('ar_001')
        labels_en = dict(self.env['stock.lot']._fields['i360_age_bucket']._description_selection(self.env))
        labels_ar = dict(self.env['stock.lot']._fields['i360_age_bucket']._description_selection(
            self.env(context={'lang': 'ar_001'})))
        self.assertEqual(labels_en['over-180'], 'Over 180')
        self.assertNotIn('>', labels_ar['over-180'])
        self.assertEqual(labels_en['000-030'], '0-30')
