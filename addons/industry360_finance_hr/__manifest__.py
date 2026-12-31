{
    'name': 'Vehicle Management: Finance and HR Gaps',
    'version': '19.0.1.2.1',
    'summary': 'Supplier prepayments, company-use vehicles, month-end close, recruitment and appraisals, '
               'sales commission input',
    'description': """
Vehicle Management Phase 4
==========================
- PUR-04: supplier prepayment on the vehicle purchase order, reconciled with the vendor bill.
- FIN-08: Move to Company Use (draft asset at cost, straight line over five years) and Return to Stock for Sale.
- FIN-10: month-end close checklist with live figures; prepared by one person, closed by another, reopened with a
  reason; Close Month sets the lock date.
- HR-02 Recruitment and HR-06 Appraisals installed.
- PAY-01 to PAY-05: payslips read the closed monthly inputs, award and unused leave of the approved settlement, GOSI
  ceiling and new-system rates, sales commission, variance between months, validation by a second person.
Standard values are applied by industry360_tasneem_standards and stay editable.
""",
    'category': 'Accounting',
    'author': 'Industry360',
    'license': 'Other proprietary',
    # The two installed modules stay direct dependencies: -u walks installed modules only, and without them an update
    # of an older database would never reach this module nor install its new dependencies.
    'depends': ['industry360_vehicle_deals', 'industry360_tasneem_setup', 'industry360_tasneem_standards', 'purchase', 'account_asset', 'hr_recruitment', 'hr_appraisal',
                'l10n_sa_hr_payroll'],
    'data': [
        'security/finance_hr_security.xml',
        'security/ir.model.access.csv',
        'data/finance_hr_data.xml',
        'views/purchase_views.xml',
        'views/company_use_views.xml',
        'views/month_close_views.xml',
        'views/commission_views.xml',
        'views/payroll_views.xml',
        'views/res_config_settings_views.xml',
        'wizard/finance_wizard_views.xml',
        'views/finance_hr_menus.xml',
        'data/apply.xml',
    ],
    'post_init_hook': 'post_init_hook',
    'installable': True,
    'application': False,
}
