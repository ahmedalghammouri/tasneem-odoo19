{
    'name': 'Vehicle Management: HR Controls',
    'version': '19.0.1.0.0',
    'summary': 'Document expiry, vacancy approval, attendance corrections, payroll cut-off, offboarding and settlement',
    'description': """
HR controls (Saudi labour law defaults, editable)
=================================================
- HR-01: employee documents with alerts before they expire.
- HR-02: vacancy request approved by a second person; a candidate is hired against an approved vacancy.
- HR-04: missed-punch corrections approved by the manager; attendance file import; monthly cut-off.
- HR-05: annual leave of 21 days, 30 days after five years, accrued monthly.
- PAY-01: monthly payroll inputs with the exceptions list; once closed, the period is frozen.
- PAY-04: offboarding with clearance tasks, end-of-service award (Articles 80, 84, 85, 87), leave payout and
  settlement statement.
- HR section of the dashboard.
""",
    'category': 'Human Resources',
    'author': 'Industry360',
    'license': 'Other proprietary',
    'depends': ['industry360_vehicle_management', 'industry360_vehicle_crm', 'hr_recruitment', 'hr_attendance',
                'hr_holidays_attendance', 'hr_expense'],
    'data': [
        'security/hr_controls_security.xml',
        'security/ir.model.access.csv',
        'data/hr_controls_data.xml',
        'report/settlement_report.xml',
        'views/hr_document_views.xml',
        'views/vacancy_views.xml',
        'views/attendance_views.xml',
        'views/payroll_input_views.xml',
        'views/offboarding_views.xml',
        'views/res_config_settings_views.xml',
        'wizard/hr_wizard_views.xml',
        'views/hr_controls_menus.xml',
    ],
    'installable': True,
    'application': False,
}
