{
    'name': 'Industry360 Automotive: Printed Documents (AR/EN)',
    'version': '19.0.1.0.0',
    'summary': 'Vehicle quotation, sales agreement, pro forma, deposit and VIN receipts, PDI, handover '
               'and management reports in Arabic and English',
    'description': """
Each customer document prints in the partner's language (Arabic right-to-left or English)
through Odoo's standard translations (i18n/ar.po). Arabic text uses the Tajawal font
shipped with Odoo (web/static/fonts/google/Tajawal, SIL Open Font License).
The tax invoice stays on Odoo's native Saudi layout (l10n_sa, ZATCA QR).
""",
    'category': 'Industries',
    'author': 'Industry360',
    'license': 'Other proprietary',
    'depends': ['industry360_automotive', 'industry360_tasneem_setup'],
    'data': [
        'report/report_layout.xml',
        'report/sale_documents.xml',
        'report/payment_receipt.xml',
        'report/vehicle_documents.xml',
        'report/management_reports.xml',
        'report/report_actions.xml',
    ],
    'assets': {
        'web.report_assets_common': [
            'industry360_automotive_reports/static/src/scss/i360_reports.scss',
        ],
    },
    'installable': True,
    'application': False,
}
