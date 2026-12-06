"""SYNTHETIC Phase 2 demo deals (discount approval, accessories, checklists, trade-ins, FNC-03).
Idempotent: runs once, marked by the client reference DEMO-DEAL-A. Nothing here is real data."""
import base64

from odoo import Command, api, fields, models

from .hooks import FAKE_PDF, Demo

ACCESSORIES = [
    # (name, list price, catalogue name)
    ('Window tinting (synthetic)', 1500.0, 'Window tinting'),
    ('Floor mats (synthetic)', 400.0, 'Floor mats'),
    ('Dash camera (synthetic)', 900.0, 'Dash camera'),
    ('Paint protection film (synthetic)', 3500.0, 'Paint protection film'),
]


class ResCompanyDeals(models.Model):
    _inherit = 'res.company'

    @api.model
    def _i360_demo_deals(self):
        if 'industry360.vehicle.tradein' not in self.env:
            return True
        SO = self.env['sale.order'].sudo()
        if SO.search_count([('client_order_ref', '=', 'DEMO-DEAL-A')]):
            return True
        if not SO.search_count([('partner_id.name', '=like', 'Demo Customer %')]):
            return True  # demo flow not run yet
        demo = Demo(self.env)
        env = demo.env
        Lot = env['stock.lot'].sudo().with_context(lang='en_US')
        lot = {l.name: l for l in Lot.search([('name', '=like', 'TSNDM%')])}
        customers = env['res.partner'].sudo().search([('name', '=like', 'Demo Customer %')], order='name')
        users = {u.login: u for u in env['res.users'].sudo().search([('login', 'like', 'demo.')])}
        admin = env.ref('base.user_admin')
        image = self._i360_demo_deals_image(env)

        # Accessories in the Vehicle Accessories category, linked to the catalogue.
        category = env.ref('industry360_vehicle_deals.product_category_accessories')
        catalogue = {a.name: a for a in env['industry360.vehicle.accessory'].sudo().search([])}
        acc = {}
        for name, price, cat_name in ACCESSORIES:
            product = env['product.product'].sudo().search([('name', '=', name)], limit=1)
            if not product:
                product = env['product.product'].sudo().create({
                    'name': name, 'type': 'consu', 'list_price': price, 'categ_id': category.id,
                    'i360_accessory_id': catalogue.get(cat_name, env['industry360.vehicle.accessory']).id,
                    'company_id': False})
            acc[name.split(' (')[0]] = product

        # Evaluator and salesperson roles for the demo people.
        evaluator_group = env.ref('industry360_vehicle_deals.group_used_car_evaluator')
        for user in [users[l] for l in ('demo.sales.khb', 'demo.sales.ahs') if l in users] + [admin]:
            user.sudo().write({'group_ids': [Command.link(evaluator_group.id)]})

        def vm_deposit(order, amount, cashier_login):
            cashier = users.get(cashier_login) or admin
            dep = env['industry360.vehicle.deposit'].sudo().with_company(order.company_id).create({
                'sale_order_id': order.id, 'amount': amount, 'payment_method': 'card',
                'reference': 'DEMO-SLIP-%s (synthetic)' % order.name, 'received_by_id': cashier.id})
            dep.with_user(cashier).with_context(allowed_company_ids=order.company_id.ids).action_confirm_receipt()
            return dep

        used = set()

        def pick(warehouse, vin):
            """The preferred VIN if it is available in that branch, else another available vehicle there (a fresh
            install leaves one demo vehicle in transit)."""
            def available(candidate):
                quants = candidate.quant_ids.filtered(
                    lambda q: q.quantity > 0 and q.location_id.usage == 'internal'
                    and q.location_id.warehouse_id == warehouse)
                return candidate.commercial_state == 'available' and quants and candidate.id not in used
            choice = lot.get(vin)
            if not (choice and available(choice)):
                choice = Lot.search([('is_vehicle', '=', True), ('commercial_state', '=', 'available')]) \
                    .filtered(available)[:1]
            used.add(choice.id)
            return choice

        def quote(company, warehouse, customer, vin, price, lines=(), ref=None, user=None):
            order = demo.quotation(company, warehouse, customer, pick(warehouse, vin), price)
            order.write({'client_order_ref': ref, 'user_id': (user or admin).id,
                         'order_line': [Command.create(dict(vals)) for vals in lines]})
            return order

        # A. Discount approval requested: price below list, paid fitted tint, complimentary mats, loose camera.
        deal_a = quote(demo.khb, demo.wh_khb, customers[5], 'TSNDM000000001002', 116000.0, [
            {'product_id': acc['Window tinting'].id, 'product_uom_qty': 1, 'i360_acc_fitting': 'fitted',
             'i360_acc_charge': 'paid'},
            {'product_id': acc['Floor mats'].id, 'product_uom_qty': 1, 'i360_acc_fitting': 'fitted',
             'i360_acc_charge': 'complimentary'},
            {'product_id': acc['Dash camera'].id, 'product_uom_qty': 1, 'i360_acc_fitting': 'loose',
             'i360_acc_charge': 'paid'},
        ], ref='DEMO-DEAL-A', user=users.get('demo.sales.khb'))
        deal_a.with_user(users.get('demo.sales.khb') or admin).with_context(allowed_company_ids=deal_a.company_id.ids).sudo().action_i360_request_discount_approval()
        vm_deposit(deal_a, 5000.0, 'demo.cashier.khb')

        # B. Discount approved by the General Manager (admin) with a reason; a trade-in received on it.
        deal_b = quote(demo.ahs, demo.wh_ahs, customers[2], 'TSNDM000000002003', 83500.0, [
            {'product_id': acc['Paint protection film'].id, 'product_uom_qty': 1, 'i360_acc_fitting': 'fitted',
             'i360_acc_charge': 'paid'},
        ], ref='DEMO-DEAL-B', user=users.get('demo.sales.ahs'))
        deal_b.with_user(users.get('demo.sales.ahs') or admin).with_context(allowed_company_ids=deal_b.company_id.ids).sudo().action_i360_request_discount_approval()
        deal_b.with_user(admin).action_i360_approve_discount('Synthetic: matching a competitor offer')
        tradein_b = self._i360_demo_tradein(env, deal_b, 'Toyota (synthetic)', 'Corolla', 2019, 'TSNDM000000009001',
                                            92000, 38000.0, users.get('demo.sales.ahs'), image)
        tradein_b.with_user(admin)._i360_set({'validity_date': fields.Date.context_today(self)})
        tradein_b.with_user(admin).action_approve()
        tradein_b.with_user(admin).action_accept()
        tradein_b.with_user(admin).action_receive()

        # A trade-in in evaluation on deal A.
        self._i360_demo_tradein(env, deal_a, 'Hyundai (synthetic)', 'Elantra', 2018, 'TSNDM000000009002', 121000,
                                29000.0, users.get('demo.sales.khb'), image, issue=True)

        # C. Cash deal at Al Khobar, invoiced and paid, PDI passed: two documents still missing.
        deal_c = quote(demo.khb, demo.wh_khb, customers[0], 'TSNDM000000001004', 85000.0, ref='DEMO-DEAL-C',
                       user=users.get('demo.sales.khb'))
        deal_c.with_user(admin).action_confirm()
        invoice_c = demo.invoice(deal_c)
        demo.pay_balance(invoice_c)
        demo.pdi(deal_c.i360_deal_lot_id)
        docs = deal_c.i360_doc_line_ids.filtered(lambda l: l.applicable)
        for line in docs[:2]:
            line.sudo().attachment_ids = [Command.link(self._i360_demo_attachment(env, line.name, FAKE_PDF,
                                                                                   'application/pdf').id)]
            line.sudo().with_user(users.get('demo.sales.khb') or admin).with_context(allowed_company_ids=deal_c.company_id.ids).action_mark_done()

        # D. Financed deal at Al Ahsa that does not add up (FNC-03), documents complete.
        deal_d = quote(demo.ahs, demo.wh_ahs, customers[3], 'TSNDM000000001006', 105000.0, ref='DEMO-DEAL-D',
                       user=users.get('demo.sales.ahs'))
        vm_deposit(deal_d, 10000.0, 'demo.cashier.ahs')
        financing = env['industry360.vehicle.financing'].sudo().create({
            'sale_order_id': deal_d.id, 'provider_id': demo.bank.id if hasattr(demo, 'bank') else
            env['res.partner'].sudo().search([('name', '=', 'Demo Finance Bank (synthetic)')], limit=1).id,
            'application_number': 'DEMO-APP-0004', 'bank_po_number': 'DEMO-BPO-0004',
            'approved_amount': 90000.0, 'customer_down_payment': 20000.0})
        financing.action_submit()
        financing.action_approve()
        deal_d.with_user(admin).action_confirm()
        demo.invoice(deal_d)
        demo.pdi(deal_d.i360_deal_lot_id)
        for line in deal_d.i360_doc_line_ids.filtered(lambda l: l.applicable):
            if line.attachment_required:
                line.sudo().attachment_ids = [Command.link(self._i360_demo_attachment(env, line.name, FAKE_PDF,
                                                                                       'application/pdf').id)]
            line.with_user(admin).action_mark_done()

        # Delivered financed deal S00008: dealer fields and a completed handover checklist with photos.
        order_8 = SO.search([('i360_has_vehicle', '=', True), ('state', '=', 'sale'),
                             ('i360_payment_type', '=', 'finance'), ('i360_deal_stage', '=', 'delivered')], limit=1)
        if order_8:
            order_8._i360_checklist_generate()
            for line in order_8.i360_handover_line_ids.filtered(lambda l: l.applicable):
                if line.attachment_required:
                    line.sudo().attachment_ids = [Command.link(self._i360_demo_attachment(
                        env, line.name + '.png', image, 'image/png').id)]
                line.sudo().with_user(users.get('demo.sales.ahs') or admin).with_context(allowed_company_ids=order_8.company_id.ids).action_mark_done()
            handover = env['industry360.vehicle.handover'].sudo().search([('sale_order_id', '=', order_8.id)], limit=1)
            insurer = env['res.partner'].sudo().search([('name', '=', 'Demo Insurer (synthetic)')], limit=1) or \
                env['res.partner'].sudo().create({'name': 'Demo Insurer (synthetic)', 'is_company': True})
            dealer = {'i360_plate': 'DMO 1234 (synthetic)', 'i360_istimara_number': 'IST-DEMO-0001',
                      'i360_istimara_expiry': fields.Date.add(fields.Date.context_today(self), years=1),
                      'i360_insurer_id': insurer.id, 'i360_policy_number': 'POL-DEMO-0001',
                      'i360_policy_expiry': fields.Date.add(fields.Date.context_today(self), years=1)}
            handover.with_context(i360_handover_engine=True).write(dealer)
            handover.lot_id.sudo().write(dict(dealer, i360_delivery_odometer=handover.odometer,
                                              i360_keys_delivered=handover.keys_count,
                                              i360_warranty_start=handover.handover_datetime.date()))
        # Checklists for every customer deal.
        SO.search([('i360_has_vehicle', '=', True), ('state', '!=', 'cancel')])._i360_checklist_generate()
        return True

    @api.model
    def _i360_demo_tradein(self, env, order, make, model, year, vin, odometer, value, user, image, issue=False):
        user = user or env.ref('base.user_admin')
        tradein = env['industry360.vehicle.tradein'].with_user(user).with_context(
            allowed_company_ids=order.company_id.ids).create({
            'partner_id': order.partner_id.id, 'sale_order_id': order.id, 'company_id': order.company_id.id,
            'make': make, 'model': model, 'year': year, 'colour': 'White', 'vin': vin, 'odometer': odometer,
            'istimara_number': 'IST-TI-%s (synthetic)' % vin[-4:], 'offered_value': value})
        for i, line in enumerate(tradein.sudo().condition_line_ids):
            line.attachment_ids = [Command.link(self._i360_demo_attachment(env, line.name + '.png', image,
                                                                           'image/png').id)]
            if issue and i == 0:
                line.write({'result': 'issue', 'note': 'Scratches on the rear bumper (synthetic)'})
        tradein.with_user(user).with_context(allowed_company_ids=order.company_id.ids).action_evaluate()
        return tradein

    @api.model
    def _i360_demo_attachment(self, env, name, datas, mimetype):
        return env['ir.attachment'].sudo().create({'name': name, 'datas': datas, 'mimetype': mimetype})

    @api.model
    def _i360_demo_deals_image(self, env):
        photo = env['industry360.vehicle.photo'].sudo().search([('image_512', '!=', False)], limit=1)
        return photo.image_512 or base64.b64encode(b'')
