import base64

from odoo import Command
from odoo.tests import tagged

from odoo.addons.industry360_automotive.tests.common import make_vin
from odoo.addons.industry360_automotive.tests.test_handover_cost import Industry360DealCase

R = 'industry360_automotive_reports'
LANGS = ('en_US', 'ar_001')
TITLES = {
    'report_vehicle_quotation': ('Vehicle Quotation', 'عرض سعر سيارة'),
    'report_sales_agreement': ('Vehicle Sales Agreement', 'اتفاقية بيع سيارة'),
    'report_vehicle_proforma': ('Pro Forma', 'فاتورة مبدئية'),
    'report_deposit_receipt': ('Deposit Receipt', 'إيصال عربون'),
    'report_vin_receipt': ('Vehicle Receipt', 'استلام سيارة'),
    'report_pdi_sheet': ('Pre-Delivery Inspection', 'فحص ما قبل التسليم'),
    'report_handover_record': ('Vehicle Handover Record', 'محضر تسليم سيارة'),
    'report_bank_deals': ('Bank Deals', 'صفقات البنوك'),
    'report_stock_aging': ('Stock Aging by VIN', 'أعمار المخزون حسب رقم الهيكل'),
    'report_vin_margin': ('Margin by VIN', 'الهامش حسب رقم الهيكل'),
}


@tagged('post_install', '-at_install', 'industry360')
class TestReports(Industry360DealCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env['res.lang']._activate_lang('ar_001')
        # A full deal: receipt, deposit, financing with Bank PO, invoice, PDI, handover.
        cls.receipt, lots = cls._receive_cls([(make_vin(97001), 70000.0), (make_vin(97002), 72000.0)])
        cls.lot = lots[make_vin(97001)]
        cls.stock_lot = lots[make_vin(97002)]

    @classmethod
    def _receive_cls(cls, vin_prices):
        # Class-level receipt helper (the parent helper is an instance method using assertions).
        lines = [Command.create({'product_id': cls.vehicle.id, 'product_qty': 1, 'price_unit': price})
                 for _vin, price in vin_prices]
        po = cls.env['purchase.order'].create({'partner_id': cls.supplier.id, 'order_line': lines})
        po.button_confirm()
        picking = po.picking_ids
        for move, (vin, _price) in zip(picking.move_ids, vin_prices):
            move.move_line_ids.unlink()
            cls.env['stock.move.line'].create({
                'move_id': move.id, 'picking_id': picking.id, 'product_id': cls.vehicle.id,
                'product_uom_id': move.product_uom.id, 'location_id': move.location_id.id,
                'location_dest_id': move.location_dest_id.id, 'lot_name': vin, 'quantity': 1})
        picking.move_ids.picked = True
        picking.button_validate()
        lots = cls.env['stock.lot'].search([('name', 'in', [v for v, _p in vin_prices])])
        return picking, {lot.name: lot for lot in lots}

    def _deal(self):
        order = self.env['sale.order'].create({
            'partner_id': self.customer.id,
            'order_line': [Command.create({'product_id': self.vehicle.id, 'product_uom_qty': 1,
                                           'price_unit': 100000.0})],
        })
        self.env['industry360.reserve.vin.wizard'].create(
            {'sale_line_id': order.order_line.id, 'lot_id': self.lot.id}).action_confirm()
        deposit = self.env['account.payment'].with_context(force_payment_move=True).create({
            'payment_type': 'inbound', 'partner_type': 'customer', 'partner_id': self.customer.id,
            'amount': 10000.0, 'journal_id': self.bank_journal.id,
            'i360_sale_order_id': order.id, 'i360_reservation_id': order.i360_reservation_ids.id,
        })
        deposit.action_post()
        financing = self.env['industry360.vehicle.financing'].create({
            'sale_order_id': order.id, 'provider_id': self.finance_bank.id,
            'application_number': 'APP-RPT-1', 'approved_amount': 80000.0,
            'customer_down_payment': 20000.0, 'bank_po_number': 'BPO-RPT-0001'})
        return order, deposit, financing

    def _render(self, report, records, lang):
        records.mapped('partner_id').write({'lang': lang}) if 'partner_id' in records else None
        html, _type = self.env['ir.actions.report'].with_context(lang=lang)._render_qweb_html(
            f'{R}.{report}', records.ids)
        html = html.decode()
        title_en, title_ar = TITLES[report]
        self.assertIn(title_ar if lang == 'ar_001' else title_en, html, f'{report} in {lang}')
        if lang == 'ar_001':
            self.assertIn('dir="rtl"', html, f'{report} prints right-to-left in Arabic')
        return html

    def test_rpt_01_quotation(self):
        """RPT-01: vehicle quotation with reserved VIN, VAT line and reservation expiry."""
        order, _deposit, _fin = self._deal()
        for lang in LANGS:
            html = self._render('report_vehicle_quotation', order, lang)
            self.assertIn(self.lot.name, html)
            self.assertIn('ضريبة القيمة المضافة' if lang == 'ar_001' else 'VAT', html)
            self.assertIn('السيارة محجوزة حتى' if lang == 'ar_001' else 'Vehicle reserved until', html)

    def test_rpt_02_sales_agreement(self):
        """RPT-02: sales agreement with deposit, financing, Bank PO and the legal placeholder in both languages."""
        order, _deposit, _fin = self._deal()
        order.action_confirm()
        for lang in LANGS:
            html = self._render('report_sales_agreement', order, lang)
            self.assertIn(self.lot.name, html)
            self.assertIn('BPO-RPT-0001', html)
            self.assertIn('Terms to be provided by Tasneem legal', html)
            self.assertIn('الشروط والأحكام تقدمها الإدارة القانونية لشركة تسنيم', html)
            self.assertIn('10,000.00', html)

    def test_rpt_03_proforma(self):
        """RPT-03: pro forma labelled 'not a tax invoice', no ZATCA QR code."""
        order, _deposit, _fin = self._deal()
        for lang in LANGS:
            html = self._render('report_vehicle_proforma', order, lang)
            self.assertIn('هذه ليست فاتورة ضريبية' if lang == 'ar_001' else 'This is not a tax invoice', html)
            self.assertIn(self.lot.name, html)
            for marker in ('/report/barcode', 'qr_code', 'l10n_sa_qr', 'type=qr'):
                self.assertNotIn(marker, html.lower(), 'no QR code on the pro forma')

    def test_rpt_03b_header_follows_document_language(self):
        """RPT-03b (v0.6.2): printed by an English user for an Arabic customer, the whole page, company
        header and footer included, is right-to-left, in the HTML preview and in the PDF pages."""
        order, _deposit, _fin = self._deal()
        order.partner_id.lang = 'ar_001'
        reports = self.env['ir.actions.report'].with_context(lang='en_US')
        html = reports._render_qweb_html(f'{R}.report_vehicle_proforma', order.ids)[0]
        self.assertRegex(html.decode()[:3000], r'<body[^>]*dir="rtl"')
        report = reports._get_report(f'{R}.report_vehicle_proforma')
        bodies, _ids, header, footer, _args = report._prepare_html(html, report_model=report.model)
        for part in (bodies[0], header, footer):
            self.assertRegex(str(part), r'<body[^>]*dir="rtl"')
        order.partner_id.lang = 'en_US'
        html = reports._render_qweb_html(f'{R}.report_vehicle_proforma', order.ids)[0]
        _bodies, _ids, header, _footer, _args = report._prepare_html(html, report_model=report.model)
        self.assertRegex(str(header), r'<body[^>]*dir="ltr"')

    def test_rpt_04_deposit_receipt(self):
        """RPT-04: deposit receipt with amount, order, VIN and payment method."""
        order, deposit, _fin = self._deal()
        for lang in LANGS:
            html = self._render('report_deposit_receipt', deposit, lang)
            self.assertIn(self.lot.name, html)
            self.assertIn(order.name, html)
            self.assertIn('10,000.00', html)
            self.assertIn(deposit.journal_id.with_context(lang=lang).name, html)  # journal names are translated

    def test_rpt_05_vin_receipt(self):
        """RPT-05: one receipt page per VIN with model, location and condition."""
        for lang in LANGS:
            html = self._render('report_vin_receipt', self.receipt, lang)
            self.assertIn(self.lot.name, html)
            self.assertIn(self.stock_lot.name, html)
            self.assertIn(self.receipt.move_line_ids[0].location_dest_id.complete_name, html)

    def test_rpt_06_pdi_sheet(self):
        """RPT-06: PDI sheet with checklist lines, result and inspector."""
        pdi = self._passed_pdi(self.lot)
        for lang in LANGS:
            html = self._render('report_pdi_sheet', pdi, lang)
            self.assertIn(self.lot.name, html)
            self.assertIn(pdi.inspector_id.name, html)
            self.assertEqual(html.count('<tr') >= len(pdi.line_ids), True)

    def test_rpt_07_handover_record(self):
        """RPT-07: handover record with VIN, odometer, documents, keys and both signatures."""
        order, _deposit, _fin = self._deal()
        order.action_confirm()
        invoice = order._create_invoices()
        invoice.action_post()
        self.assertIn(self.lot.name, invoice.invoice_line_ids.name, 'VIN in the invoice line description')
        self._pay(invoice)
        self._passed_pdi(self.lot)
        # The financing of this synthetic deal does not add up to the invoice (FNC-03 when the Deals
        # module is installed): a manager override keeps the test on the printed record.
        self.lot.action_i360_ready_for_handover(override_reason='Synthetic: report test')
        handover = self._handover(self.lot, self.lot.name)
        handover.action_validate()
        for lang in LANGS:
            html = self._render('report_handover_record', handover, lang)
            self.assertIn(self.lot.name, html)
            self.assertIn('Synthetic Recipient', html)
            self.assertIn('data:image', html, 'signatures are printed')

    def test_rpt_08_bank_deals(self):
        """RPT-08: bank deals by bank with Bank PO, status and amounts."""
        _order, _deposit, financing = self._deal()
        for lang in LANGS:
            html = self._render('report_bank_deals', financing, lang)
            self.assertIn('BPO-RPT-0001', html)
            self.assertIn(self.finance_bank.name, html)
            self.assertIn('80,000.00', html)

    def test_rpt_09_stock_aging(self):
        """RPT-09: stock aging by VIN with branch, location, bucket and cost."""
        lots = self.lot | self.stock_lot
        for lang in LANGS:
            html = self._render('report_stock_aging', lots, lang)
            self.assertIn(self.stock_lot.name, html)
            self.assertIn('0-30', html)
            self.assertIn('72,000.00', html)

    def test_rpt_10_vin_margin(self):
        """RPT-10: margin by VIN as a printable PDF of the margin view."""
        order, _deposit, _fin = self._deal()
        order.action_confirm()
        order._create_invoices().action_post()
        self._deliver(order, self.lot)
        self.env.invalidate_all()
        rows = self.env['industry360.vin.margin.report'].search([('lot_id', '=', self.lot.id)])
        self.assertTrue(rows)
        for lang in LANGS:
            html = self._render('report_vin_margin', rows, lang)
            self.assertIn(self.lot.name, html)
            self.assertIn('30,000.00', html)
