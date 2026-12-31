{
    'name': 'Vehicle Management',
    'version': '19.0.1.1.0',
    'summary': 'Dealer app over VIN-tracked vehicles: kanban with photos, vehicle form, photo gallery, receipt defects',
    'description': """
Vehicle Management (Arabic: إدارة السيارات)
==========================================
A user interface over the existing VIN core: every vehicle is the stock.lot of a
serial-tracked vehicle product. No second vehicle table; costing, accounting,
ZATCA and the VIN controls stay as built in industry360_automotive.

Phase 1: the app and its menus, vehicles kanban/list/pivot/graph, a vehicle form
with a lifecycle stage, a photo gallery (VIN and specification photos), receiving
vehicles with defects (INV-02) and manager-only reservation extension (RES-02).
""",
    'category': 'Inventory/Vehicles',
    'author': 'Industry360',
    'license': 'Other proprietary',
    'depends': [
        'industry360_automotive',
        'industry360_automotive_service',
        'industry360_automotive_reports',
        'sale_management',
    ],
    'data': [
        'security/vehicle_management_security.xml',
        'security/ir.model.access.csv',
        'data/vehicle_photo_type_data.xml',
        'data/vehicle_management_data.xml',
        'data/deposit_data.xml',
        'views/vehicle_photo_views.xml',
        'views/stock_lot_views.xml',
        'views/product_views.xml',
        'views/stock_picking_views.xml',
        'views/deposit_views.xml',
        'views/res_config_settings_views.xml',
        'wizard/vehicle_hold_wizard_views.xml',
        'wizard/receipt_inspection_wizard_views.xml',
        'wizard/receipt_defect_wizard_views.xml',
        'report/sale_report_templates.xml',
        'report/deposit_reports.xml',
        'views/vehicle_management_menus.xml',
    ],
    'assets': {
        'web.assets_backend': [
            'industry360_vehicle_management/static/src/photo_gallery/*',
        ],
    },
    'installable': True,
    'application': True,
}
