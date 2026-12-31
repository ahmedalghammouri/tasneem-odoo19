"""SYNTHETIC Phase 3 demo data: demo cars, test drives, vehicle interest on leads, back-dated receipts for the
ageing report. Idempotent: runs once, marked by the demo car VIN TSNDM000000001007."""
from datetime import timedelta

from odoo import api, fields, models

from .hooks import FAKE_PDF, FAKE_SIGNATURE, Demo, vin

AGE_DAYS = {  # VIN: days since the receipt (synthetic)
    'TSNDM000000001002': 40, 'TSNDM000000001004': 75, 'TSNDM000000001005': 120, 'TSNDM000000002002': 200,
    'TSNDM000000002003': 35, 'TSNDM000000001006': 95,
}
INTEREST = {  # lead name: (template xmlid, payment, budget, branch xmlid, trade-in)
    'Sample SUV A enquiry (synthetic)': ('product_sample_suv_a', 'cash', 125000.0, 'company_branch_khobar', False),
    'Fleet of two pickups (synthetic)': ('product_sample_pickup_c', 'finance', 220000.0, 'company_branch_ahsa', False),
    'Sedan B test drive (synthetic)': ('product_sample_sedan_b', 'finance', 90000.0, 'company_branch_khobar', True),
    'Sample SUV A quotation (synthetic)': ('product_sample_suv_a', 'finance', 130000.0, 'company_branch_ahsa', True),
    'Pickup C bank financing (synthetic)': ('product_sample_pickup_c', 'finance', 110000.0, 'company_branch_khobar', False),
}


class ResCompanyCrm(models.Model):
    _inherit = 'res.company'

    @api.model
    def _i360_demo_crm(self):
        if 'industry360.test.drive' not in self.env:
            return True
        Lot = self.env['stock.lot'].sudo().with_context(lang='en_US')
        if Lot.search_count([('name', '=', vin(1007))]):
            return self._i360_demo_crm_stock()
        if not self.env['sale.order'].sudo().search_count([('client_order_ref', '=', 'DEMO-DEAL-A')]):
            return True
        demo = Demo(self.env)
        demo.partners()
        env = demo.env
        S = 'industry360_tasneem_setup'
        env['stock.warehouse']._i360_crm_fill_demo_locations()
        # Two new vehicles become the demo cars of the branches.
        _po, _receipt, lots_khb = demo.receive(demo.khb, demo.wh_khb, demo.suppliers[0], [(demo.suv[0], vin(1007), 95000.0)])
        _po, _receipt, lots_ahs = demo.receive(demo.ahs, demo.wh_ahs, demo.suppliers[1], [(demo.sedan[0], vin(2005), 68000.0)])
        admin = env.ref('base.user_admin')
        for lot in lots_khb | lots_ahs:
            lot._i360_set_commercial_state('available')
            lot.invalidate_recordset()
            lot.with_user(admin).with_context(allowed_company_ids=env.companies.ids).action_i360_make_demo_car()
        car_khb, car_ahs = lots_khb, lots_ahs

        # Vehicle interest on the demo leads.
        leads = {l.name: l for l in env['crm.lead'].sudo().with_context(active_test=False).search(
            [('name', 'in', list(INTEREST))])}
        for name, (tmpl, payment, budget, branch, tradein) in INTEREST.items():
            lead = leads.get(name)
            if not lead:
                continue
            template = env.ref(f'{S}.{tmpl}')
            lead.write({'i360_interest_tmpl_id': template.id,
                        'i360_interest_product_id': template.product_variant_ids[:1].id,
                        'i360_payment_pref': payment, 'i360_budget': budget, 'i360_has_tradein': tradein,
                        'i360_branch_id': env.ref(f'{S}.{branch}').id})
            if not lead.partner_id:
                lead._handle_partner_assignment(create_missing=True)

        # Test drives around today.
        users = {u.login: u for u in env['res.users'].sudo().search([('login', 'like', 'demo.sales')])}
        seller_khb = users.get('demo.sales.khb') or admin
        seller_ahs = users.get('demo.sales.ahs') or admin
        customers = env['res.partner'].sudo().search([('name', '=like', 'Demo Customer %')], order='name')
        today = fields.Datetime.to_datetime(fields.Date.context_today(self))
        Drive = env['industry360.test.drive'].sudo()
        licence = {'licence_number': 'LIC-DEMO-0001 (synthetic)',
                   'licence_expiry': fields.Date.context_today(self) + timedelta(days=400),
                   'licence_attachment': FAKE_PDF, 'licence_filename': 'licence-synthetic.pdf'}

        def drive(car, company, customer, user, hour, days=0, lead=None, **vals):
            start = today + timedelta(days=days, hours=hour)
            return Drive.with_context(allowed_company_ids=env.companies.ids).create(dict(licence, **dict({
                'lot_id': car.id, 'company_id': company.id, 'partner_id': customer.id, 'user_id': user.id,
                'lead_id': lead.id if lead else False, 'date_start': start, 'date_end': start + timedelta(hours=1),
                'odometer_out': 120, 'fuel_out': 'three_quarters'}, **vals)))

        lead_sedan = leads.get('Sedan B test drive (synthetic)')
        done = drive(car_khb, demo.khb, customers[2], seller_khb, 7, days=-1, lead=lead_sedan,
                     customer_signature=FAKE_SIGNATURE, staff_signature=FAKE_SIGNATURE)
        done.action_out()
        done.write({'odometer_in': 134, 'fuel_in': 'half', 'damage_note': 'Small stone chip on the windscreen (synthetic).'})
        image = self._i360_demo_deals_image(env)
        env['industry360.vehicle.photo'].sudo().create({
            'lot_id': car_khb.id, 'name': 'Windscreen chip (synthetic)', 'image_1920': image,
            'photo_type_id': env.ref('industry360_vehicle_crm.photo_type_test_drive').id,
            'i360_test_drive_id': done.id, 'company_id': demo.khb.id})
        done.outcome = 'interested'
        done.action_return()
        out = drive(car_khb, demo.khb, customers[4], seller_khb, 8, lead=leads.get('Sample SUV A enquiry (synthetic)'))
        out.action_out()
        drive(car_khb, demo.khb, customers[1], seller_khb, 11)
        drive(car_khb, demo.khb, customers[3], seller_khb, 7, days=1)
        drive(car_ahs, demo.ahs, customers[5], seller_ahs, 9, lead=leads.get('Sample SUV A quotation (synthetic)'))
        no_show = drive(car_ahs, demo.ahs, customers[0], seller_ahs, 13, days=-2)
        no_show.action_no_show()

        # Back-date the demo receipts so the ageing report shows every bucket.
        for number, days in AGE_DAYS.items():
            lot = Lot.search([('name', '=', number)], limit=1)
            lines = env['stock.move.line'].sudo().search([('lot_id', '=', lot.id), ('state', '=', 'done')],
                                                           order='date asc, id asc', limit=1)
            if lines:
                when = fields.Datetime.now() - timedelta(days=days)
                lines.write({'date': when})
                lines.move_id.write({'date': when})
        env['stock.lot']._cron_i360_ageing()
        return self._i360_demo_crm_stock()

    @api.model
    def _i360_demo_crm_stock(self):
        """Available vehicles of each model for the Overview and the VIN suggestions (idempotent)."""
        if self.env['stock.lot'].sudo().search_count([('name', '=', vin(1008))]):
            return True
        demo = Demo(self.env)
        demo.partners()
        _po, _r, lots_khb = demo.receive(demo.khb, demo.wh_khb, demo.suppliers[0], [
            (demo.suv[1], vin(1008), 95000.0), (demo.sedan[2], vin(1009), 69500.0), (demo.pickup[0], vin(1010), 82000.0)])
        _po, _r, lots_ahs = demo.receive(demo.ahs, demo.wh_ahs, demo.suppliers[1], [
            (demo.suv[3], vin(2006), 96000.0), (demo.sedan[1], vin(2007), 68000.0)])
        (lots_khb | lots_ahs)._i360_set_commercial_state('available')
        demo.env['stock.lot']._cron_i360_ageing()
        return True
