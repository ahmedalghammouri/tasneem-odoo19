{
    'name': 'Vehicle Management: Finance and HR Gaps',
    'version': '19.0.1.1.0',
    'summary': 'Supplier prepayments, company-use vehicles, month-end close, recruitment and appraisals, '
               'sales commission input',
    'description': """
Vehicle Management Phase 4
==========================
- PUR-04: supplier prepayment on the vehicle purchase order, reconciled with the vendor bill.
- FIN-08: Move to Company Use (draft asset at cost; refused until the accountant sets the asset model)
  and Return to Stock for Sale.
- FIN-10: month-end close checklist with live figures; Close Month sets the lock date.
- HR-02 Recruitment and HR-06 Appraisals installed.
- PAY-05: "Sales Commission" payslip input type on the Saudi structure, and a report of delivered deals.
Every account, asset model and value stays empty, pending the accountant.
""",
    'category': 'Accounting',
    'author': 'Industry360',
    'license': 'Other proprietary',
    'depends': ['industry360_finance_controls', 'industry360_hr_controls', 'purchase', 'account_asset', 'hr_recruitment', 'hr_appraisal',
                'l10n_sa_hr_payroll'],
    'data': [
        'security/finance_hr_security.xml',
        'security/ir.model.access.csv',
        'data/finance_hr_data.xml',
        'views/purchase_views.xml',
        'views/company_use_views.xml',
        'views/month_close_views.xml',
        'views/commission_views.xml',
        'views/res_config_settings_views.xml',
        'wizard/finance_wizard_views.xml',
        'views/finance_hr_menus.xml',
    ],
    'post_init_hook': 'post_init_hook',
    'installable': True,
    'application': False,
}
