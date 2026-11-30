"""SYNTHETIC extras for the user manual screens. Idempotent, runs on install and upgrade."""
from odoo import Command, api, models

S = 'industry360_tasneem_setup'

LEADS = [
    # (name, contact, stage xmlid, team xmlid)
    ('Sample SUV A enquiry (synthetic)', 'Lead Contact 01 (synthetic)', 'crm.stage_lead1', f'{S}.crm_team_khobar'),
    ('Fleet of two pickups (synthetic)', 'Lead Contact 02 (synthetic)', 'crm.stage_lead2', f'{S}.crm_team_ahsa'),
    ('Sedan B test drive (synthetic)', 'Lead Contact 03 (synthetic)', f'{S}.crm_stage_test_drive', f'{S}.crm_team_khobar'),
    ('Sample SUV A quotation (synthetic)', 'Lead Contact 04 (synthetic)', 'crm.stage_lead3', f'{S}.crm_team_ahsa'),
    ('Pickup C bank financing (synthetic)', 'Lead Contact 05 (synthetic)', f'{S}.crm_stage_financing_deposit', f'{S}.crm_team_khobar'),
]


class ResCompany(models.Model):
    _inherit = 'res.company'

    @api.model
    def _i360_demo_manual_extras(self):
        demo_receipt = self.env['stock.picking'].sudo().search([
            ('partner_id.name', '=', 'Demo Vehicle Distributor A (synthetic)'),
            ('picking_type_code', '=', 'incoming'), ('state', '=', 'done')], order='id', limit=1)
        if not demo_receipt:
            return True  # demo flow not run yet: the post-init hook calls this again
        self._i360_demo_brand()
        self._i360_demo_leads()
        self._i360_demo_draft_landed_cost(demo_receipt)
        self._i360_demo_photos()
        return True

    # -- placeholder photos (plain coloured car silhouettes, no real brand images) ----------
    COLOURS = {'white': (236, 238, 241), 'black': (38, 41, 46), 'silver': (178, 184, 191)}

    @api.model
    def _i360_demo_image(self, title, colour_name, view='side'):
        import base64
        import io

        from PIL import Image, ImageDraw, ImageFont
        body = self.COLOURS.get((colour_name or '').lower(), (60, 110, 160))
        img = Image.new('RGB', (1280, 800), (222, 230, 236))
        d = ImageDraw.Draw(img)
        d.rectangle((0, 560, 1280, 800), fill=(196, 202, 208))
        outline = (90, 96, 104)
        if view == 'interior':
            d.rounded_rectangle((240, 180, 1040, 620), radius=60, fill=(70, 74, 80))
            d.ellipse((330, 300, 590, 560), outline=(200, 200, 200), width=24)
            d.rounded_rectangle((700, 300, 960, 420), radius=20, fill=(30, 140, 200))
        else:
            d.rounded_rectangle((180, 380, 1100, 560), radius=70, fill=body, outline=outline, width=4)
            d.polygon([(360, 390), (470, 250), (830, 250), (960, 390)], fill=body, outline=outline)
            d.polygon([(420, 380), (500, 275), (630, 275), (630, 380)], fill=(170, 205, 230))
            d.polygon([(660, 380), (660, 275), (800, 275), (890, 380)], fill=(170, 205, 230))
            for cx in (370, 910):
                d.ellipse((cx - 85, 470, cx + 85, 640), fill=(35, 35, 38))
                d.ellipse((cx - 40, 515, cx + 40, 595), fill=(170, 170, 175))
        try:
            font = ImageFont.load_default(size=44)
        except TypeError:
            font = ImageFont.load_default()
        d.text((40, 30), title, fill=(30, 35, 40), font=font)
        d.text((40, 90), 'SYNTHETIC PLACEHOLDER', fill=(120, 126, 134), font=font)
        buffer = io.BytesIO()
        img.save(buffer, format='JPEG', quality=80)
        return base64.b64encode(buffer.getvalue())

    def _i360_demo_photos(self):
        if 'industry360.vehicle.photo' not in self.env:
            return
        Photo = self.env['industry360.vehicle.photo'].sudo()
        exterior = self.env.ref('industry360_vehicle_management.photo_type_exterior')
        interior = self.env.ref('industry360_vehicle_management.photo_type_interior')
        variants = self.env['product.product'].sudo().search([('is_vehicle', '=', True)])
        for variant in variants.with_context(lang='en_US'):
            if Photo.search_count([('product_id', '=', variant.id)]):
                continue
            colour = variant.product_template_attribute_value_ids.filtered(
                lambda v: v.attribute_id.name.lower() in ('colour', 'color')).name
            Photo.create({'product_id': variant.id, 'photo_type_id': exterior.id, 'is_main': True,
                          'name': variant.display_name,
                          'image_1920': self._i360_demo_image(variant.display_name, colour)})
        for number in ('TSNDM000000001002', 'TSNDM000000002003'):
            lot = self.env['stock.lot'].sudo().with_context(lang='en_US').search([('name', '=', number)], limit=1)
            if not lot or Photo.search_count([('lot_id', '=', lot.id)]):
                continue
            colour = lot.product_id.product_template_attribute_value_ids.filtered(
                lambda v: v.attribute_id.name.lower() in ('colour', 'color')).name
            Photo.create([
                {'lot_id': lot.id, 'photo_type_id': exterior.id, 'is_main': True, 'name': f'{lot.name} front',
                 'image_1920': self._i360_demo_image(f'{lot.name} (this vehicle)', colour)},
                {'lot_id': lot.id, 'photo_type_id': interior.id, 'name': f'{lot.name} interior',
                 'image_1920': self._i360_demo_image(f'{lot.name} interior', colour, view='interior')},
            ])

    def _i360_demo_brand(self):
        if 'industry360.vehicle.brand' not in self.env:
            return
        Brand = self.env['industry360.vehicle.brand'].sudo()
        if not Brand.search_count([('name', '=', 'Sample Brand (synthetic)')]):
            Brand.create({'name': 'Sample Brand (synthetic)', 'dms_owns_sales': False})

    def _i360_demo_leads(self):
        if 'crm.lead' not in self.env:
            return
        Lead = self.env['crm.lead'].sudo()
        for name, contact, stage, team in LEADS:
            if Lead.with_context(active_test=False).search_count([('name', '=', name)]):
                continue
            team = self.env.ref(team)
            Lead.with_company(team.company_id).create({
                'name': name, 'contact_name': contact, 'type': 'opportunity',
                'stage_id': self.env.ref(stage).id, 'team_id': team.id,
                'company_id': team.company_id.id, 'user_id': False,
                'phone': '+966 55 000 0000', 'expected_revenue': 0.0,
            })

    def _i360_demo_draft_landed_cost(self, receipt):
        LandedCost = self.env['stock.landed.cost'].sudo()
        if LandedCost.search_count([('state', '=', 'draft'), ('picking_ids', 'in', receipt.ids)]):
            return
        product = self.env['product.product'].sudo().search(
            [('name', '=', 'Demo Freight and Clearance')], limit=1)
        lot = receipt.move_line_ids.lot_id.filtered(lambda l: l.commercial_state == 'available')[:1] \
            or receipt.move_line_ids.lot_id[:1]
        if not product or not lot:
            return
        company = receipt.company_id
        LandedCost.with_company(company).create({
            'company_id': company.id,
            'picking_ids': [Command.set(receipt.ids)],
            'i360_lot_ids': [Command.set(lot.ids)],
            'cost_lines': [Command.create({'product_id': product.id, 'name': 'Late customs fee (synthetic)',
                                           'price_unit': 750.0, 'split_method': 'equal'})],
        })
