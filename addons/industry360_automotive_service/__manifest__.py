{
    'name': 'Industry360 Automotive: Repair and Helpdesk',
    'version': '19.0.0.1.0',
    'summary': 'Vehicle repair orders by VIN and branch, logistics and customer care tickets',
    'description': """
Repair orders for vehicles carry the VIN (the native lot field) and use the repair operation
type of the warehouse where the vehicle is. Repairs and Tickets smart buttons on the vehicle.

Spare parts: Odoo originates repair/work orders for the service agencies while the DMS executes
them and owns spare-parts quantities. Parts consumption on vehicle repair orders is therefore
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
        'data/helpdesk_data.xml',
        'views/service_views.xml',
    ],
    'post_init_hook': 'post_init_hook',
    'installable': True,
    'application': False,
}
