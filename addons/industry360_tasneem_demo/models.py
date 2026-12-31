from markupsafe import Markup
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
        self._i360_demo_hold_reasons()
        self._i360_demo_fix_deposits()
        self._i360_demo_deposit_people()
        self._i360_demo_deals()
        self._i360_demo_crm()
        self._i360_demo_finance_hr()
        self._i360_demo_dms()
        self._i360_demo_arabic_chatter()
        return True

    DEMO_PEOPLE = {
        # branch company xmlid: (cashier login, cashier name, salesperson login, salesperson name)
        'company_branch_khobar': ('demo.cashier.khb', 'Demo Cashier Al Khobar (synthetic)',
                                  'demo.sales.khb', 'Demo Salesperson Al Khobar (synthetic)'),
        'company_branch_ahsa': ('demo.cashier.ahs', 'Demo Cashier Al Ahsa (synthetic)',
                                'demo.sales.ahs', 'Demo Salesperson Al Ahsa (synthetic)'),
    }

    def _i360_demo_user(self, login, name, company, groups):
        Users = self.env['res.users'].sudo().with_context(active_test=False, no_reset_password=True)
        user = Users.search([('login', '=', login)], limit=1)
        if not user:
            user = Users.create({
                'login': login, 'name': name, 'lang': 'ar_001', 'company_id': company.id,
                'company_ids': [Command.set(company.ids)],
                'group_ids': [Command.set([self.env.ref(g).id for g in groups])],
            })
        return user

    def _i360_demo_deposit_people(self):
        """v0.6.1: synthetic cashier and salesperson per branch (Arabic), used as the receiver and the
        salesperson of the demo deposits; the demo deposits' chatter and activities are rewritten in
        Arabic; the cancelled demo order keeps its VIN and reservation on its deposit."""
        if 'industry360.vehicle.deposit' not in self.env:
            return
        S = 'industry360_tasneem_setup'
        Deposit = self.env['industry360.vehicle.deposit'].sudo()
        marker = 'i360-demo-ar-v061'
        for xmlid, (c_login, c_name, s_login, s_name) in self.DEMO_PEOPLE.items():
            company = self.env.ref(f'{S}.{xmlid}')
            cashier = self._i360_demo_user(c_login, c_name, company, [
                'base.group_user', 'industry360_vehicle_management.group_vehicle_cashier'])
            seller = self._i360_demo_user(s_login, s_name, company, [
                'base.group_user', 'sales_team.group_sale_salesman', 'industry360_automotive.group_vehicle_user'])
            for deposit in Deposit.search([('company_id', '=', company.id), ('note', 'ilike', 'synthetic demo')]):
                note = (deposit.note or '').replace(f'\n{marker}', '')
                if note != (deposit.note or ''):
                    deposit._i360_write({'note': note})
                if deposit.received_by_id == cashier and deposit.message_ids.filtered(
                        lambda m: marker in (m.body or '')):
                    continue
                order = deposit.sale_order_id.sudo()
                order.with_context(tracking_disable=True).user_id = seller
                vals = {'received_by_id': cashier.id}
                if not deposit.reservation_id:
                    reservation = order.i360_reservation_ids.sorted('id', reverse=True)[:1] \
                        or deposit.payment_id.i360_reservation_id
                    vals['reservation_id'] = reservation.id
                deposit._i360_write(vals)
                # chatter and activities in Arabic (the demo users read Arabic)
                self.env['mail.message'].sudo().search([
                    ('model', '=', deposit._name), ('res_id', '=', deposit.id)]).unlink()
                deposit.activity_ids.sudo().unlink()
                ar = deposit.with_user(cashier).with_context(lang='ar_001')
                ar.message_post(body=Markup('تم إنشاء العربون (بيانات اصطناعية).<span class=\"d-none\">%s</span>') % marker)
                ar._i360_post(self.env['industry360.vehicle.deposit']._i360_received_term(),
                              user=cashier.name, mode=dict(deposit._fields['mode']._description_selection(
                                  deposit.with_context(lang='ar_001').env))[deposit.mode or 'advance'])
                if deposit.state == 'decision':
                    deposit._i360_write({'state': 'received'})
                    deposit.with_user(cashier).with_context(lang='ar_001')._i360_needs_decision(
                        self.env['industry360.vehicle.deposit']._i360_cancelled_term())

    def _i360_demo_fix_deposits(self):
        """v0.6.0: the demo deposits were posted in the parent company's bank. Recreate them as deposit
        documents in their branch's bank journal (synthetic data), and point the retained deposits
        account of the dev companies to an 'other income' account (pending the accountant)."""
        if 'industry360.vehicle.deposit' not in self.env:
            return
        Deposit = self.env['industry360.vehicle.deposit'].sudo()
        payments = self.env['account.payment'].sudo().search([
            ('i360_sale_order_id', '!=', False), ('i360_vm_deposit_id', '=', False),
            ('payment_type', '=', 'inbound'), ('state', 'in', ('in_process', 'paid'))]).filtered(
            lambda p: p.company_id != p.i360_sale_order_id.company_id)
        for payment in payments:
            order = payment.i360_sale_order_id
            receivable = payment.move_id.line_ids.filtered(lambda l: l.account_id.account_type == 'asset_receivable')
            invoices = receivable.matched_debit_ids.debit_move_id.move_id.filtered(lambda m: m.move_type == 'out_invoice')
            receivable.remove_move_reconcile()
            payment.action_draft()
            payment.action_cancel()
            deposit = Deposit.with_company(order.company_id).create({
                'sale_order_id': order.id, 'amount': payment.amount, 'payment_method': 'transfer',
                'date': payment.date, 'note': 'Synthetic demo deposit recreated in the branch bank journal (v0.6.0); '
                                              f'replaces payment {payment.name}.'})
            if order.state == 'cancel':
                # the order was cancelled after the deposit was received: recreate the receipt as it was
                received = deposit._i360_receive_as_advance()
                deposit._i360_write({'state': 'received', 'mode': 'advance', 'payment_id': received.id,
                                     'amount_open': deposit.amount})
            else:
                deposit.action_confirm_receipt()
            invoices.filtered(lambda m: m.state == 'posted')._i360_apply_deposits()
            deposit._i360_refresh()
            if order.state == 'cancel':
                deposit._i360_needs_decision('The order was cancelled (synthetic demo).')
        # dev only: 'Other Income' of the Saudi chart, labelled pending the accountant (FR-06)
        account = self.env['account.account'].sudo().with_context(lang='en_US').search([
            ('name', '=', 'Other Income'), ('account_type', 'in', ('income', 'income_other'))], limit=1)
        for company in self.env['res.company'].sudo().search([]):
            current = company.i360_dep_retained_account_id
            if account and (not current or current.with_context(lang='en_US').name == 'Cash Difference Gain'):
                company.i360_dep_retained_account_id = account

    # -- placeholder photos (plain drawings, no real brand images) --------------------------
    COLOURS = {'white': (236, 238, 241), 'black': (38, 41, 46), 'silver': (178, 184, 191)}
    DEMO_IMAGE_MARK = 'Synthetic demo image (v2)'
    DEMO_HOLD_REASONS = {
        'TSNDM000000001001': ('customer_return', 'Returned by the customer (synthetic): new inspection required.'),
        'TSNDM000000001005': ('manual', 'Waiting for a missing spare key (synthetic).'),
    }

    @api.model
    def _i360_demo_image(self, colour_name, view='side'):
        """A centred drawing that survives cover-cropping, with only a small label at the bottom."""
        import base64
        import io

        from PIL import Image, ImageDraw, ImageFont
        body = self.COLOURS.get((colour_name or '').lower(), (60, 110, 160))
        width, height = 1280, 800
        img = Image.new('RGB', (width, height), (224, 231, 236))
        d = ImageDraw.Draw(img)
        d.rectangle((0, 560, width, height), fill=(198, 204, 210))
        outline = (92, 98, 106)
        if view == 'interior':
            d.rounded_rectangle((340, 190, 940, 600), radius=60, fill=(70, 74, 80))
            d.ellipse((400, 300, 620, 520), outline=(205, 205, 205), width=22)
            d.rounded_rectangle((680, 300, 880, 400), radius=18, fill=(30, 140, 200))
        else:
            # centred car: body 340..940 so a square crop of the middle still shows the whole car
            d.rounded_rectangle((330, 390, 950, 540), radius=60, fill=body, outline=outline, width=4)
            d.polygon([(450, 398), (540, 285), (760, 285), (850, 398)], fill=body, outline=outline)
            d.polygon([(495, 390), (560, 305), (640, 305), (640, 390)], fill=(170, 205, 230))
            d.polygon([(660, 390), (660, 305), (740, 305), (805, 390)], fill=(170, 205, 230))
            for cx in (465, 815):
                d.ellipse((cx - 70, 470, cx + 70, 610), fill=(35, 35, 38))
                d.ellipse((cx - 32, 508, cx + 32, 572), fill=(170, 170, 175))
        try:
            font = ImageFont.load_default(size=22)
        except TypeError:
            font = ImageFont.load_default()
        label = 'Synthetic demo image'
        box = d.textbbox((0, 0), label, font=font)
        d.text(((width - (box[2] - box[0])) / 2, height - 44), label, fill=(110, 116, 124), font=font)
        buffer = io.BytesIO()
        img.save(buffer, format='JPEG', quality=82)
        return base64.b64encode(buffer.getvalue())

    def _i360_demo_colour(self, product):
        return product.with_context(lang='en_US').product_template_attribute_value_ids.filtered(
            lambda v: v.attribute_id.name.lower() in ('colour', 'color')).name

    def _i360_demo_photos(self):
        if 'industry360.vehicle.photo' not in self.env:
            return
        Photo = self.env['industry360.vehicle.photo'].sudo()
        exterior = self.env.ref('industry360_vehicle_management.photo_type_exterior')
        interior = self.env.ref('industry360_vehicle_management.photo_type_interior')
        variants = self.env['product.product'].sudo().search([('is_vehicle', '=', True)])
        for variant in variants.with_context(lang='en_US'):
            photos = Photo.search([('product_id', '=', variant.id)])
            if not photos:
                Photo.create({'product_id': variant.id, 'photo_type_id': exterior.id, 'is_main': True,
                              'name': variant.display_name, 'note': self.DEMO_IMAGE_MARK,
                              'image_1920': self._i360_demo_image(self._i360_demo_colour(variant))})
            else:  # v1 demo images had large text: redraw them once
                for photo in photos.filtered(lambda p: p.name == variant.display_name and p.note != self.DEMO_IMAGE_MARK):
                    photo.write({'note': self.DEMO_IMAGE_MARK,
                                 'image_1920': self._i360_demo_image(self._i360_demo_colour(variant))})
        for number in ('TSNDM000000001002', 'TSNDM000000002003'):
            lot = self.env['stock.lot'].sudo().with_context(lang='en_US').search([('name', '=', number)], limit=1)
            if not lot:
                continue
            colour = self._i360_demo_colour(lot.product_id)
            views = {f'{lot.name} front': ('side', exterior, True), f'{lot.name} interior': ('interior', interior, False)}
            existing = Photo.search([('lot_id', '=', lot.id)])
            for name, (view, photo_type, main) in views.items():
                photo = existing.filtered(lambda p: p.name == name)[:1]
                if not photo:
                    Photo.create({'lot_id': lot.id, 'photo_type_id': photo_type.id, 'is_main': main, 'name': name,
                                  'note': self.DEMO_IMAGE_MARK, 'image_1920': self._i360_demo_image(colour, view)})
                elif photo.note != self.DEMO_IMAGE_MARK:
                    photo.write({'note': self.DEMO_IMAGE_MARK, 'image_1920': self._i360_demo_image(colour, view)})

    def _i360_demo_hold_reasons(self):
        """Demo vehicles on hold get a synthetic reason instead of 'not recorded'."""
        if 'i360_vm_hold_type' not in self.env['stock.lot']._fields:
            return
        for number, (hold_type, reason) in self.DEMO_HOLD_REASONS.items():
            lot = self.env['stock.lot'].sudo().search([('name', '=', number), ('commercial_state', '=', 'on_hold')])
            if lot and (not lot.i360_vm_hold_reason or lot.i360_vm_hold_reason.startswith('Reason not recorded')):
                lot.write({'i360_vm_hold_type': hold_type, 'i360_vm_hold_reason': reason,
                           'i360_vm_hold_date': lot.i360_vm_hold_date or lot.write_date})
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
