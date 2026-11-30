{
    'name': 'Industry360: Chery DMS Integration (skeleton)',
    'version': '19.0.0.1.0',
    'summary': 'Placeholders for a future Chery DMS integration: settings, reference fields, '
               'field mapping, sync log and a disabled adapter. Makes no network calls.',
    'description': """
Skeleton only. No connector is implemented: the Chery DMS API specification, sandbox,
authentication method and field list have not been received yet
(see docs/DMS_INTEGRATION_PENDING.md).

- Company switch "DMS integration" (off by default).
- Brands with a "sales owned by DMS" flag (decision S-01): customer sales of those
  brands' vehicles cannot be confirmed in Odoo; purchases, stock, inter-branch transfers
  and service keep working.
- Reference fields (DMS vehicle ID on the VIN, DMS order reference on sales), read-only.
- Empty field mapping table and a sync log.
- Adapter whose methods raise "DMS integration not configured". Nothing calls it on a schedule.
""",
    'category': 'Industries',
    'author': 'Industry360',
    'license': 'Other proprietary',
    'depends': ['industry360_automotive', 'industry360_vehicle_management'],
    'data': [
        'security/ir.model.access.csv',
        'views/dms_views.xml',
    ],
    'installable': True,
    'application': False,
}
