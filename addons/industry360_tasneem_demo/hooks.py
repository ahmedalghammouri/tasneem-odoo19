"""SYNTHETIC demo data for Tasneem Co. Never install in production."""
import base64
import logging

from odoo import Command, fields

_logger = logging.getLogger(__name__)

S = 'industry360_tasneem_setup'
FAKE_PDF = base64.b64encode(b'%PDF-1.4\n% SYNTHETIC DEMO DOCUMENT - NOT A REAL APPROVAL LETTER\n%%EOF\n')
FAKE_SIGNATURE = base64.b64encode(
    b'\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x06\x00\x00\x00\x1f\x15\xc4\x89'
    b'\x00\x00\x00\rIDATx\x9cc\xf8\x0f\x00\x00\x01\x01\x00\x05\x18\xd8N\x00\x00\x00\x00IEND\xaeB`\x82')


def vin(number):
    """Fake but valid-format VIN: 'TSNDM' + 12 digits (no I, O, Q)."""
    return f'TSNDM{number:012d}'


class Demo:
    def __init__(self, env):
        self.main = env.ref('base.main_company')
        self.khb = env.ref(f'{S}.company_branch_khobar')
        self.ahs = env.ref(f'{S}.company_branch_ahsa')
        companies = self.main | self.khb | self.ahs
        self.env = env(context=dict(env.context, allowed_company_ids=companies.ids, skip_sms=True))
        self.wh_khb = self.env.ref(f'{S}.warehouse_khb')
        self.wh_ahs = self.env.ref(f'{S}.warehouse_ahs')
        self.suv = self.env.ref(f'{S}.product_sample_suv_a').product_variant_ids
        self.sedan = self.env.ref(f'{S}.product_sample_sedan_b').product_variant_ids
        self.pickup = self.env.ref(f'{S}.product_sample_pickup_c').product_variant_ids
        self.bank_journal = self.env['account.journal'].search(
            [('type', '=', 'bank'), ('company_id', '=', self.main.id)], limit=1)

    # -- master data ----------------------------------------------------
    def partners(self):
        Partner = self.env['res.partner']
        country = self.env.ref('base.sa')
        self.suppliers = Partner.create([
            {'name': 'Demo Vehicle Distributor A (synthetic)', 'is_company': True, 'country_id': country.id},
            {'name': 'Demo Vehicle Distributor B (synthetic)', 'is_company': True, 'country_id': country.id},
        ])
        self.freight = Partner.create({'name': 'Demo Freight Forwarder (synthetic)', 'is_company': True})
        self.bank = Partner.create({'name': 'Demo Finance Bank (synthetic)', 'is_company': True,
                                    'country_id': country.id})
        self.customers = Partner.create([
            {'name': f'Demo Customer {i:02d} (synthetic)', 'country_id': country.id,
             'city': 'Al Khobar' if i % 2 else 'Al Ahsa', 'phone': f'+966 50 000 00{i:02d}'}
            for i in range(1, 7)
        ])
        self.lc_product = self.env['product.product'].create({
            'name': 'Demo Freight and Clearance', 'type': 'service', 'landed_cost_ok': True})

    # -- purchasing -----------------------------------------------------
    def receive(self, company, warehouse, supplier, lines):
        """lines: list of (variant, vin, price). One PO line per vehicle."""
        po = self.env['purchase.order'].with_company(company).create({
            'partner_id': supplier.id, 'company_id': company.id,
            'picking_type_id': warehouse.in_type_id.id,
            'order_line': [Command.create({'product_id': variant.id, 'product_qty': 1, 'price_unit': price})
                           for variant, _vin, price in lines],
        })
        po.button_confirm()
        if po.state == 'to approve':
            po.button_approve()
        picking = po.picking_ids
        for move, (_variant, number, _price) in zip(picking.move_ids, lines):
            move.move_line_ids.unlink()
            self.env['stock.move.line'].with_company(company).create({
                'move_id': move.id, 'picking_id': picking.id, 'product_id': move.product_id.id,
                'product_uom_id': move.product_uom.id, 'location_id': move.location_id.id,
                'location_dest_id': move.location_dest_id.id, 'lot_name': number, 'quantity': 1})
        picking.move_ids.picked = True
        picking.with_company(company).button_validate()
        lots = self.env['stock.lot'].search([('name', 'in', [n for _v, n, _p in lines])])
        lots.filtered('i360_inspection_pending')._i360_record_receipt_inspection('passed', 'Synthetic: no defects')
        return po, picking, lots

    def landed_cost(self, company, picking, amount):
        cost = self.env['stock.landed.cost'].with_company(company).create({
            'company_id': company.id,
            'picking_ids': [Command.set(picking.ids)],
            'cost_lines': [Command.create({'product_id': self.lc_product.id, 'name': 'Freight and clearance',
                                           'price_unit': amount, 'split_method': 'equal'})],
        })
        cost.compute_landed_cost()
        cost.button_validate()
        return cost

    # -- selling --------------------------------------------------------
    def quotation(self, company, warehouse, customer, lot, price):
        order = self.env['sale.order'].with_company(company).create({
            'partner_id': customer.id, 'company_id': company.id, 'warehouse_id': warehouse.id,
            'order_line': [Command.create({'product_id': lot.product_id.id, 'product_uom_qty': 1,
                                           'price_unit': price})],
        })
        self.env['industry360.reserve.vin.wizard'].with_company(company).create(
            {'sale_line_id': order.order_line.id, 'lot_id': lot.id}).action_confirm()
        return order

    def deposit(self, order, amount):
        payment = self.env['account.payment'].with_company(order.company_id).with_context(
            force_payment_move=True).create({
                'payment_type': 'inbound', 'partner_type': 'customer',
                'partner_id': order.partner_id.id, 'amount': amount,
                'journal_id': self.bank_journal.id, 'memo': f'Deposit {order.name}',
                'i360_sale_order_id': order.id,
                'i360_reservation_id': order.i360_reservation_ids[:1].id,
            })
        payment.action_post()
        return payment

    def demo_sales_journal(self):
        """ZATCA is not onboarded in development (no CSID, no VAT number), and l10n_sa_edi refuses
        to post invoices in a ZATCA journal until it is. Demo customer invoices therefore go to a
        separate sales journal without e-invoicing, clearly marked as synthetic."""
        Journal = self.env['account.journal']
        journal = Journal.search([('code', '=', 'DEMO'), ('company_id', '=', self.main.id)], limit=1)
        if not journal:
            template = Journal.search([('type', '=', 'sale'), ('company_id', '=', self.main.id)], limit=1)
            journal = Journal.create({
                'name': 'DEMO Sales - not sent to ZATCA (synthetic)', 'code': 'DEMO', 'type': 'sale',
                'company_id': self.main.id, 'default_account_id': template.default_account_id.id,
            })
        if 'edi_format_ids' in journal._fields:
            journal.edi_format_ids = [Command.clear()]
        return journal

    def invoice(self, order):
        invoice = order._create_invoices()
        invoice.journal_id = self.demo_sales_journal()
        invoice.action_post()
        return invoice

    def pay_balance(self, invoice):
        if invoice.amount_residual:
            self.env['account.payment.register'].with_context(
                active_model='account.move', active_ids=invoice.ids, force_payment_move=True,
            ).create({'journal_id': self.bank_journal.id})._create_payments()

    def pdi(self, lot):
        pdi = self.env['industry360.vehicle.pdi'].create({
            'lot_id': lot.id, 'template_id': self.env.ref('industry360_automotive.pdi_template_standard').id})
        pdi.action_start()
        pdi.line_ids.write({'result': 'ok'})
        pdi.action_pass()
        return pdi

    def ready(self, lot):
        self.complete_checklists(lot._i360_sale_reservation().sale_order_id)
        errors = lot._i360_handover_gate_errors()
        if errors:
            # In development ZATCA is not onboarded, so cleared invoices cannot exist.
            lot.action_i360_ready_for_handover(
                override_reason='DEMO: ' + '; '.join(errors))
        else:
            lot.action_i360_ready_for_handover()
        return errors

    def handover(self, lot, recipient, capacity='customer'):
        handover = self.env['industry360.vehicle.handover'].create({
            'lot_id': lot.id, 'scanned_vin': lot.name, 'recipient_name': recipient,
            'recipient_id_number': '1000000000 (synthetic)', 'capacity': capacity, 'odometer': 15,
            'keys_count': 2, 'accessories': 'Floor mats, first aid kit (synthetic)',
            'doc_registration': True, 'doc_plates': True, 'doc_warranty_booklet': True,
            'doc_owner_manual': True, 'doc_tax_invoice': True,
            'employee_signature': FAKE_SIGNATURE, 'customer_signature': FAKE_SIGNATURE,
        })
        self.complete_checklists(handover.sale_order_id)
        handover.action_validate()
        return handover

    def complete_checklists(self, order):
        """With the Deals module, the deal's document and handover items are completed (synthetic evidence)."""
        if not order or 'i360_checklist_line_ids' not in order._fields:
            return
        order._i360_checklist_generate()
        attachment = self.env['ir.attachment'].sudo().create({
            'name': 'synthetic-evidence.pdf', 'datas': FAKE_PDF, 'mimetype': 'application/pdf'})
        for line in order.sudo().i360_checklist_line_ids.filtered(lambda l: l.applicable and not l.done):
            if line.attachment_required:
                line.attachment_ids = [Command.link(attachment.id)]
            line.action_mark_done()

    def customer_return(self, picking, lot):
        wizard = self.env['stock.return.picking'].with_context(
            active_id=picking.id, active_model='stock.picking').create({'picking_id': picking.id})
        wizard.product_return_moves.quantity = 1
        return_picking = wizard._create_return()
        move = return_picking.move_ids
        if not move.move_line_ids:
            self.env['stock.move.line'].create({
                'move_id': move.id, 'picking_id': return_picking.id, 'product_id': lot.product_id.id,
                'product_uom_id': move.product_uom.id, 'location_id': move.location_id.id,
                'location_dest_id': move.location_dest_id.id, 'lot_id': lot.id, 'quantity': 1})
        move.move_line_ids.write({'lot_id': lot.id, 'quantity': 1})
        move.picked = True
        return_picking.button_validate()
        return return_picking

    # -- scenario -------------------------------------------------------
    def run(self):
        # The vehicle products must carry the company's default sales tax before any demo
        # order is created, or the order lines are created without VAT (v0.6.2).
        self.env['product.template']._i360_assign_default_taxes()
        self.env['product.template'].invalidate_model(['taxes_id', 'supplier_taxes_id'])
        self.partners()
        # PO 1: Al Khobar, 6 vehicles, one landed cost on the receipt.
        _po1, receipt1, lots_khb = self.receive(self.khb, self.wh_khb, self.suppliers[0], [
            (self.suv[0], vin(1001), 95000.0), (self.suv[1], vin(1002), 95000.0),
            (self.suv[6], vin(1003), 99000.0), (self.sedan[0], vin(1004), 68000.0),
            (self.sedan[2], vin(1005), 69500.0), (self.pickup[0], vin(1006), 82000.0),
        ])
        self.landed_cost(self.khb, receipt1, 6000.0)
        # PO 2: Al Ahsa, 4 vehicles.
        _po2, _receipt2, lots_ahs = self.receive(self.ahs, self.wh_ahs, self.suppliers[1], [
            (self.suv[3], vin(2001), 96000.0), (self.sedan[1], vin(2002), 68000.0),
            (self.sedan[5], vin(2003), 70500.0), (self.pickup[1], vin(2004), 82500.0),
        ])
        lot = {l.name: l for l in lots_khb | lots_ahs}

        # Cycle 1: cash sale at Al Khobar (reservation, deposit, invoice, PDI, handover).
        order1 = self.quotation(self.khb, self.wh_khb, self.customers[0], lot[vin(1001)], 120000.0)
        self.deposit(order1, 10000.0)
        order1.action_confirm()
        invoice1 = self.invoice(order1)
        self.pay_balance(invoice1)
        self.pdi(lot[vin(1001)])
        self.ready(lot[vin(1001)])
        handover1 = self.handover(lot[vin(1001)], 'Demo Customer 01 (synthetic)')

        # Cycle 2: financed sale at Al Ahsa (Bank PO, released financing).
        order2 = self.quotation(self.ahs, self.wh_ahs, self.customers[1], lot[vin(2001)], 121000.0)
        financing = self.env['industry360.vehicle.financing'].create({
            'sale_order_id': order2.id, 'provider_id': self.bank.id,
            'application_number': 'DEMO-APP-0001', 'customer_down_payment': 21000.0,
            'bank_po_number': 'DEMO-BPO-0001',
        })
        self.deposit(order2, 21000.0)
        financing.action_submit()
        financing.approved_amount = 100000.0
        financing.action_approve()
        financing.write({'approval_letter': FAKE_PDF, 'approval_letter_filename': 'demo_approval_letter.pdf'})
        financing.action_release()
        order2.action_confirm()
        self.invoice(order2)
        self.pdi(lot[vin(2001)])
        self.ready(lot[vin(2001)])
        self.handover(lot[vin(2001)], 'Agent of Demo Customer 02 (synthetic)', capacity='agent')

        # Cycle 3: cancellation with a deposit decision at Al Khobar.
        order3 = self.quotation(self.khb, self.wh_khb, self.customers[2], lot[vin(1004)], 85000.0)
        self.deposit(order3, 5000.0)
        order3.write({'i360_cancel_reason': 'Customer changed their mind (synthetic)', 'deposit_decision': 'refund'})
        order3.action_i360_approve_deposit_decision()
        order3.action_cancel()

        # A quotation with an active reservation, still open.
        self.quotation(self.ahs, self.wh_ahs, self.customers[3], lot[vin(2002)], 86000.0)

        # Return after handover: cycle 1's vehicle comes back and goes On Hold.
        self.customer_return(handover1.picking_id, lot[vin(1001)])

        # Inter-branch transfer at cost, received and sold at Al Ahsa (cost and COGS follow the VIN).
        _t_order, _t_delivery, t_receipt = lot[vin(1003)].action_i360_transfer_to_branch(self.ahs)
        t_receipt.button_validate()
        order4 = self.quotation(self.ahs, self.wh_ahs, self.customers[4], lot[vin(1003)], 126000.0)
        order4.action_confirm()
        invoice4 = self.invoice(order4)
        self.pay_balance(invoice4)
        self.pdi(lot[vin(1003)])
        self.ready(lot[vin(1003)])
        self.handover(lot[vin(1003)], 'Demo Customer 05 (synthetic)')

        # A second inter-branch transfer, left in transit (Al Khobar -> Al Ahsa).
        lot[vin(1006)].action_i360_transfer_to_branch(self.ahs)

        # A vehicle on hold for damage.
        lot[vin(1005)]._i360_set_commercial_state('on_hold')
        _logger.info('Tasneem synthetic demo data created.')


def _run_demo(env):
    Demo(env).run()
    env['res.company']._i360_demo_manual_extras()


def post_init_hook(env):
    # When the setup module is installed in the same run, the Saudi chart of accounts (and with
    # it the default sales tax and the journals) is only loaded once the registry is ready (see
    # industry360_tasneem_setup._load_saudi_chart). The demo must run after it, or its orders are
    # created without VAT and its landed costs without a journal.
    pending = getattr(env.registry, '_auto_install_template', None)
    if pending:
        def chart_then_demo(env):
            pending(env)
            _run_demo(env)
        env.registry._auto_install_template = chart_then_demo
    else:
        _run_demo(env)
