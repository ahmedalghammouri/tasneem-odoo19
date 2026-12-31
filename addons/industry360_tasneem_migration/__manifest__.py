{
    'name': 'Industry360: Tasneem Co. Migration Toolkit',
    'version': '19.0.1.0.0',
    'summary': 'Opening vehicles, partners, employees and balances from CSV files, checked before anything is kept',
    'description': """
CSV templates and their bilingual column guide are in docs/migration/.
The "Import Opening VINs" wizard validates VIN format and global uniqueness, variant,
branch and location in a dry run, then creates the lots and applies the opening stock at
the given cost through Odoo's standard inventory adjustment (stock.quant inventory mode).
Vehicle Managers only.

"Import Opening Data" (administrators) loads customers, vendors, employees and the opening balances, and prepares one
draft opening entry per branch. Never load real client data in development or tests.
""",
    'category': 'Industries',
    'author': 'Industry360',
    'license': 'Other proprietary',
    'depends': ['industry360_automotive', 'industry360_vehicle_management', 'hr', 'account'],
    'data': [
        'security/ir.model.access.csv',
        'wizard/import_opening_vins_views.xml',
        'wizard/import_data_views.xml',
    ],
    'installable': True,
    'application': False,
}
