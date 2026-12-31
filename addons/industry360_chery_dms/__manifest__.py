{
    'name': 'Industry360: Chery DMS Integration ',
    'version': '19.0.1.0.0',
    'summary': 'Receives maintenance and spare parts invoices, parts quantities, maintenance order references, customers '
               'and vehicles from the DMS, with a queue, exceptions, reconciliation and a simulator. No network calls yet.',
    'description': """
Vehicles run in Odoo; maintenance and spare parts run in the Chery DMS (Final Blueprint, section 04).

- IF-04 Customer-paid invoices, credit notes and debit notes: received once, checked against the DMS totals, posted as the
  legal invoice. No stock move and no cost entry.
- IF-02 Parts quantities: Odoo's quantity is set equal to the DMS in a locked location per DMS warehouse, with a daily
  reconciliation. Nobody buys, sells or moves these parts in Odoo.
- IF-03 Read-only maintenance order references, with the closed orders whose invoice is missing.
- IF-01 and IF-05 Customers and vehicles received from the DMS, matched before anything is created.
- Queue with retries, exceptions with a responsible person, log and a simulator for test databases.

The connection to Chery itself (addresses, authentication, field names) is not built: their API documentation and sandbox
have not been received. See docs/DMS_MESSAGES.md and docs/DMS_INTEGRATION_PENDING.md.
""",
    'category': 'Industries',
    'author': 'Industry360',
    'license': 'Other proprietary',
    'depends': ['industry360_automotive', 'industry360_vehicle_management', 'industry360_vehicle_crm'],
    'data': [
        'security/dms_rules.xml',
        'security/ir.model.access.csv',
        'data/dms_data.xml',
        'views/dms_views.xml',
        'views/dms_message_views.xml',
        'views/dms_record_views.xml',
    ],
    'installable': True,
    'application': False,
}
