{
    'name': 'Vehicle Management: Test Drives and Overview',
    'version': '19.0.1.3.1',
    'summary': 'Test drives without overlap, vehicle interest on leads, app overview, interactive stock ageing',
    'description': """
Vehicle Management Phase 3 (Arabic: إدارة السيارات)
====================================================
- CRM-02: demo cars and test drives (Booked, Out, Returned, Cancelled, No-show) with a row lock
  on the car against overlapping bookings, licence check, printed form, follow-up on return.
- CRM-01: vehicle interest, payment preference, budget, trade-in and preferred branch on leads,
  with Book Test Drive, New Deal (VIN suggestions) and Trade-in Evaluation.
- Overview home screen (OWL) with figures from one server method.
- Sales, Leads and Stock dashboards with branch and period filters, monthly sales targets.
- Overdue follow-ups escalated to the branch's Vehicle Manager; first response time of leads.
- Interactive stock ageing by branch, model, spec and configurable age buckets.
""",
    'category': 'Inventory/Vehicles',
    'author': 'Industry360',
    'license': 'Other proprietary',
    'depends': ['industry360_vehicle_deals', 'crm', 'sale_crm'],
    'data': [
        'security/crm_security.xml',
        'security/ir.model.access.csv',
        'data/crm_data.xml',
        'views/test_drive_views.xml',
        'views/crm_lead_views.xml',
        'views/stock_lot_views.xml',
        'views/res_config_settings_views.xml',
        'views/overview_views.xml',
        'views/dashboard_views.xml',
        'wizard/new_deal_wizard_views.xml',
        'report/test_drive_report.xml',
        'views/crm_menus.xml',
    ],
    'assets': {
        'web.assets_backend': [
            'industry360_vehicle_crm/static/src/dashboard/*',
        ],
        'web.assets_web_dark': [
            'industry360_vehicle_crm/static/src/dashboard_dark/*',
        ],
    },
    'post_init_hook': 'post_init_hook',
    'installable': True,
    'application': False,
}
