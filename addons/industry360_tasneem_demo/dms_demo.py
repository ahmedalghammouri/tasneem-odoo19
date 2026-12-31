"""SYNTHETIC DMS demo data: the simulator sends maintenance visits, parts sales and exceptions to both branches.
Runs once; it never breaks an installation or an upgrade."""
import logging

from odoo import api, models

_logger = logging.getLogger(__name__)


class ResCompanyDms(models.Model):
    _inherit = 'res.company'

    @api.model
    def _i360_demo_dms(self):
        Message = self.env['industry360.dms.message'].sudo()
        if Message.search_count([('simulated', '=', True)], limit=1):
            return True
        try:
            with self.env.cr.savepoint():
                system, simulator = self.env.ref('base.group_system'), self.env.ref('industry360_chery_dms.group_dms_simulator')
                system.sudo().write({'implied_ids': [(4, simulator.id)]})
                for xmlid in ('company_branch_khobar', 'company_branch_ahsa'):
                    company = self.env.ref('industry360_tasneem_setup.%s' % xmlid)
                    Simulator = self.env['industry360.dms.simulator'].sudo().with_context(
                        allowed_company_ids=company.ids).with_company(company)
                    for scenario in ('balance', 'visit', 'visit', 'parts_sale', 'credit', 'wrong_total', 'unknown_customer', 'warranty'):
                        Simulator.create({'company_id': company.id, 'scenario': scenario})._run()
        except Exception:  # noqa: BLE001 - demo data only
            _logger.exception('The DMS demo data was not created')
        return True
