{
    'name': 'Vehicle Management: Finance Controls',
    'version': '19.0.1.0.0',
    'summary': 'Payment, credit note and journal entry approval, period lock with a reason, late landed costs, '
               'landed cost report and finance dashboards',
    'description': """
Finance controls of the Blueprint
=================================
- A vendor payment or a customer refund is prepared by one person and approved by another.
- A customer credit note references its invoice and is approved unless it comes from an approved return,
  cancellation or deposit decision.
- A manual journal entry is posted after a second person approved it.
- Only the finance manager locks or reopens a period, always with a reason that stays in a log.
- A landed cost that arrives after the vehicle was sold goes to the cost of sales of the same VIN.
- Landed cost of each shipment, its allocation to the vehicles and its reconciliation with the bills.
- Finance and Management dashboards.
- Everything is a setting per branch and off until it is switched on.
""",
    'category': 'Accounting',
    'author': 'Industry360',
    'license': 'Other proprietary',
    'depends': ['industry360_vehicle_crm', 'purchase_stock', 'stock_landed_costs', 'account_debit_note'],
    'data': [
        'security/finance_controls_security.xml',
        'security/ir.model.access.csv',
        'views/approval_views.xml',
        'views/period_lock_views.xml',
        'views/landed_cost_views.xml',
        'views/res_config_settings_views.xml',
        'views/finance_menus.xml',
    ],
    'installable': True,
    'application': False,
}
