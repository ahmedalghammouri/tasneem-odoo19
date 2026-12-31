from odoo import api, fields, models

ACCOUNTANT_GROUP = 'account.group_account_invoice'
FINANCE_MANAGER_GROUP = 'account.group_account_manager'


class ResCompany(models.Model):
    _inherit = 'res.company'

    i360_company_use_asset_model_id = fields.Many2one(
        'account.asset', string='Company-use Vehicle Asset Model',
        domain="[('state', '=', 'model'), ('company_id', '=', id)]",
        help='Asset model of the vehicles moved to company use. While empty, "Move to Company Use" is refused.')

    @api.model
    def _i360_standard_steps(self):
        return [*super()._i360_standard_steps(), 'company_use_asset']

    def _i360_std_company_use_asset(self):
        """FIN-08: motor vehicles, straight line over five years (accounts of the Saudi chart)."""
        for company in self.filtered(lambda c: not c.i360_company_use_asset_model_id):
            accounts = [company._i360_std_account(code) for code in ('106004', '106009', '400066')]
            journal = self.env['account.journal'].search(
                [('company_id', 'parent_of', company.id), ('type', '=', 'general')], limit=1)
            if not all(accounts) or not journal:
                return False
            company.i360_company_use_asset_model_id = self.env['account.asset'].with_company(company).create({
                'name': 'Motor Vehicles, five years', 'state': 'model', 'company_id': company.id,
                'method': 'linear', 'method_number': 5, 'method_period': '12', 'account_asset_id': accounts[0].id,
                'account_depreciation_id': accounts[1].id, 'account_depreciation_expense_id': accounts[2].id,
                'journal_id': journal.id})
        return True


class ResConfigSettings(models.TransientModel):
    _inherit = 'res.config.settings'

    i360_company_use_asset_model_id = fields.Many2one(
        related='company_id.i360_company_use_asset_model_id', readonly=False,
        domain="[('state', '=', 'model'), ('company_id', '=', company_id)]")


class StockWarehouse(models.Model):
    _inherit = 'stock.warehouse'

    i360_company_use_location_id = fields.Many2one(
        'stock.location', string='Company Use Location', check_company=True,
        help='Vehicles in company use: outside the saleable stock of the branch.')

    @api.model
    def _i360_fin_fill_company_use_locations(self):
        Location = self.env['stock.location'].sudo()
        for warehouse in self.sudo().search([('i360_company_use_location_id', '=', False)]):
            location = Location.search([('location_id', '=', warehouse.view_location_id.id),
                                        ('name', '=', 'Company Use')], limit=1) or Location.create({
                'name': 'Company Use', 'location_id': warehouse.view_location_id.id, 'usage': 'internal',
                'company_id': warehouse.company_id.id})
            warehouse.i360_company_use_location_id = location
        return True

    @api.model_create_multi
    def create(self, vals_list):
        warehouses = super().create(vals_list)
        self._i360_fin_fill_company_use_locations()
        return warehouses
