{
    'name': 'Industry360: Tasneem Co. Synthetic Demo Data',
    'version': '19.0.1.1.0',
    'summary': 'SYNTHETIC demo data for development and training. NEVER install in production.',
    'description': """
Synthetic data only: fictitious customers, suppliers, finance bank and fake VINs.

Creates two purchase orders (about 10 vehicles over both branches, one landed cost),
a cash sale, a financed sale, a cancellation with a deposit decision, a customer
return to On Hold and one inter-branch transfer.

Do not install this module in a production database.
""",
    'category': 'Hidden',
    'author': 'Industry360',
    'license': 'Other proprietary',
    'depends': ['industry360_tasneem_setup', 'sale_management', 'crm', 'industry360_vehicle_management', 'industry360_vehicle_deals', 'industry360_vehicle_crm', 'industry360_finance_hr', 'industry360_chery_dms'],
    'data': ['data/manual_extras.xml'],
    'post_init_hook': 'post_init_hook',
    'installable': True,
    'application': False,
}
