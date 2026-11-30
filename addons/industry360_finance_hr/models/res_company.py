from odoo import api, fields, models

ACCOUNTANT_GROUP = 'account.group_account_invoice'
FINANCE_MANAGER_GROUP = 'account.group_account_manager'


class ResCompany(models.Model):
    _inherit = 'res.company'

    i360_company_use_asset_model_id = fields.Many2one(
        'account.asset', string='Company-use Vehicle Asset Model',
        domain="[('state', '=', 'model'), ('company_id', '=', id)]",
        help='Pending the accountant (FIN-08): the asset model used for vehicles moved to company use. '
             'While empty, "Move to Company Use" is refused.')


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
