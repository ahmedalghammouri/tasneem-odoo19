{
    'name': 'Industry360 Automotive: Repair and Helpdesk',
    'version': '19.0.0.2.0',
    'summary': 'Vehicle repair orders by VIN and branch, logistics and customer care tickets',
    'description': """
Repair orders for vehicles carry the VIN (the native lot field) and use the repair operation
type of the warehouse where the vehicle is. Repairs and Tickets smart buttons on the vehicle.

Since 2026-12-31 repairs and spare parts run in the DMS: vehicle repair orders in Odoo and the
Repairs app are off, behind the setting "Vehicle Repairs in Odoo".

Spare parts: the DMS owns spare-parts quantities. Parts consumption on vehicle repair orders is therefore
OFF by default (company setting) until the DMS decision; no DMS calls are made.

Helpdesk: teams Logistics - Al Khobar and Logistics - Al Ahsa (in their branch companies, when
the Tasneem setup is installed) and Customer Care at the parent, with Odoo's default stages.
Tickets have an optional VIN and sales order.
""",
    'category': 'Industries',
    'author': 'Industry360',
    'license': 'Other proprietary',
    'depends': ['industry360_automotive', 'repair', 'helpdesk'],
    'data': [
        'security/service_security.xml',
        'data/helpdesk_data.xml',
        'views/service_views.xml',
    ],
    'post_init_hook': 'post_init_hook',
    'installable': True,
    'application': False,
}
