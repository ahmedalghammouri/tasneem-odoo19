"""SYNTHETIC extras for the user manual screens. Idempotent, runs on install and upgrade."""
from odoo import Command, api, models

S = 'industry360_tasneem_setup'

LEADS = [
    # (name, contact, stage xmlid, team xmlid)
    ('Sample SUV A enquiry (synthetic)', 'Lead Contact 01 (synthetic)', 'crm.stage_lead1', f'{S}.crm_team_khobar'),
    ('Fleet of two pickups (synthetic)', 'Lead Contact 02 (synthetic)', 'crm.stage_lead2', f'{S}.crm_team_ahsa'),
    ('Sedan B test drive (synthetic)', 'Lead Contact 03 (synthetic)', f'{S}.crm_stage_test_drive', f'{S}.crm_team_khobar'),
    ('Sample SUV A quotation (synthetic)', 'Lead Contact 04 (synthetic)', 'crm.stage_lead3', f'{S}.crm_team_ahsa'),
    ('Pickup C bank financing (synthetic)', 'Lead Contact 05 (synthetic)', f'{S}.crm_stage_financing_deposit', f'{S}.crm_team_khobar'),
]


class ResCompany(models.Model):
    _inherit = 'res.company'

    @api.model
    def _i360_demo_manual_extras(self):
        demo_receipt = self.env['stock.picking'].sudo().search([
            ('partner_id.name', '=', 'Demo Vehicle Distributor A (synthetic)'),
            ('picking_type_code', '=', 'incoming'), ('state', '=', 'done')], order='id', limit=1)
        if not demo_receipt:
            return True  # demo flow not run yet: the post-init hook calls this again
        self._i360_demo_brand()
        self._i360_demo_leads()
        self._i360_demo_draft_landed_cost(demo_receipt)
        return True

    def _i360_demo_brand(self):
        if 'industry360.vehicle.brand' not in self.env:
            return
        Brand = self.env['industry360.vehicle.brand'].sudo()
        if not Brand.search_count([('name', '=', 'Sample Brand (synthetic)')]):
            Brand.create({'name': 'Sample Brand (synthetic)', 'dms_owns_sales': False})

    def _i360_demo_leads(self):
        if 'crm.lead' not in self.env:
            return
        Lead = self.env['crm.lead'].sudo()
        for name, contact, stage, team in LEADS:
            if Lead.with_context(active_test=False).search_count([('name', '=', name)]):
                continue
            team = self.env.ref(team)
            Lead.with_company(team.company_id).create({
                'name': name, 'contact_name': contact, 'type': 'opportunity',
                'stage_id': self.env.ref(stage).id, 'team_id': team.id,
                'company_id': team.company_id.id, 'user_id': False,
                'phone': '+966 55 000 0000', 'expected_revenue': 0.0,
            })

    def _i360_demo_draft_landed_cost(self, receipt):
        LandedCost = self.env['stock.landed.cost'].sudo()
        if LandedCost.search_count([('state', '=', 'draft'), ('picking_ids', 'in', receipt.ids)]):
            return
        product = self.env['product.product'].sudo().search(
            [('name', '=', 'Demo Freight and Clearance')], limit=1)
        lot = receipt.move_line_ids.lot_id.filtered(lambda l: l.commercial_state == 'available')[:1] \
            or receipt.move_line_ids.lot_id[:1]
        if not product or not lot:
            return
        company = receipt.company_id
        LandedCost.with_company(company).create({
            'company_id': company.id,
            'picking_ids': [Command.set(receipt.ids)],
            'i360_lot_ids': [Command.set(lot.ids)],
            'cost_lines': [Command.create({'product_id': product.id, 'name': 'Late customs fee (synthetic)',
                                           'price_unit': 750.0, 'split_method': 'equal'})],
        })
