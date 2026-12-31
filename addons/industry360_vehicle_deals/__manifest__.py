{
    'name': 'Vehicle Management: Deals',
    'version': '19.0.1.1.0',
    'summary': 'Deals pipeline, discount approval, accessories, document and handover checklists, '
               'trade-ins and financing match for the Vehicle Management app',
    'description': """
Vehicle Management Phase 2 (Arabic: إدارة السيارات)
====================================================
Native-first: a deal is a sale.order with a vehicle line, a vehicle is a stock.lot.

- Deals screen: stages computed from the existing states, cards with the vehicle photo,
  a deal form with the price breakdown, a pipeline report.
- SAL-01 discount approval with per-company limits and a General Manager level.
- Accessories: fitted or loose, paid or complimentary; fitted accessories fill the
  vehicle's fitted-accessories list on delivery.
- Document and handover checklists (HND-01, HND-02, FNC-02, PDI-01) and handover dealer fields.
- Final Blueprint controls: quotation versions, one open quotation per customer and vehicle, locked price
  after confirmation, cancellation and return requests with approval, price lists, coupons and promotions.
- Trade-ins and used cars (accounting FR-07 pending the accountant).
- FNC-03: financing matched to the invoice; financed amount on the bank pro forma.
""",
    'category': 'Inventory/Vehicles',
    'author': 'Industry360',
    'license': 'Other proprietary',
    'depends': ['industry360_vehicle_management', 'account', 'sale_loyalty'],
    'data': [
        'security/deals_security.xml',
        'security/ir.model.access.csv',
        'data/deals_data.xml',
        'views/sale_order_views.xml',
        'views/deal_control_views.xml',
        'views/vin_margin_views.xml',
        'views/checklist_views.xml',
        'views/tradein_views.xml',
        'views/accessory_views.xml',
        'views/handover_views.xml',
        'views/res_config_settings_views.xml',
        'wizard/deal_wizard_views.xml',
        'report/deal_reports.xml',
        'views/deals_menus.xml',
    ],
    'post_init_hook': 'post_init_hook',
    'installable': True,
    'application': False,
}
