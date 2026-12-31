from odoo import SUPERUSER_ID, api


def migrate(cr, version):
    env = api.Environment(cr, SUPERUSER_ID, {})
    env['res.company']._i360_enable_pricelists()
    # Quotations already given to customers get their first version.
    env['sale.order'].search([('state', '=', 'sent')])._i360_needs_controls()._i360_snapshot_version()
