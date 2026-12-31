{
    'name': 'Industry360: Tasneem Co. Standard Values',
    'version': '19.0.1.0.1',
    'summary': 'The adopted standard for approvals, limits, deposits, bank rules, lead sources, working hours and leave',
    'description': """
Standard values of Tasneem Co.
==============================
The company adopted the standard: the value the Blueprint proposes, the Odoo standard, or the published Saudi rule.
Each value is applied once, only where nothing was set, and stays editable in the settings. A value changed later is
never overwritten by an update. The full list with its sources: docs/STANDARD_VALUES.md.
The social marketing apps are installed so that the company can connect its own accounts.
""",
    'category': 'Industries',
    'author': 'Industry360',
    'license': 'Other proprietary',
    'depends': [
        'industry360_tasneem_setup',
        'industry360_finance_controls',
        'industry360_hr_controls',
        # Enterprise: messages of the social platforms become leads.
        'social_crm', 'social_facebook', 'social_instagram', 'social_linkedin', 'social_twitter', 'social_youtube',
    ],
    'data': [
        'security/roles.xml',
        'data/standards_data.xml',
        'views/hr_leave_type_views.xml',
        'data/apply.xml',
    ],
    'installable': True,
    'application': False,
}
