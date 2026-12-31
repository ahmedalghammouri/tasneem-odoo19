from odoo import api, fields, models

ACCOUNTANT_GROUP = 'account.group_account_invoice'
FINANCE_MANAGER_GROUP = 'account.group_account_manager'


class ResCompany(models.Model):
    _inherit = 'res.company'

    i360_payroll_inputs_required = fields.Boolean(
        string='Payslips Need Closed Inputs',
        help='A payslip is computed only after the payroll inputs of its month are closed.')
    i360_payroll_second_person = fields.Boolean(
        string='Payslips Need a Second Person', help='Whoever computed a payslip does not validate it.')
    i360_company_use_asset_model_id = fields.Many2one(
        'account.asset', string='Company-use Vehicle Asset Model',
        domain="[('state', '=', 'model'), ('company_id', '=', id)]",
        help='Asset model of the vehicles moved to company use. While empty, "Move to Company Use" is refused.')

    @api.model
    def _i360_standard_steps(self):
        return [*super()._i360_standard_steps(), 'company_use_asset', 'payroll_controls', 'payroll_accounts']

    def _i360_std_payroll_controls(self):
        """T-247: payslips need the closed inputs of the month and a second person."""
        self.write({'i360_payroll_inputs_required': True, 'i360_payroll_second_person': True})
        annual = self.env.ref('hr_holidays.leave_type_paid_time_off', raise_if_not_found=False)
        if annual and 'l10n_sa_annual_leave_type_id' in self._fields:
            self.filtered(lambda c: not c.l10n_sa_annual_leave_type_id).write({'l10n_sa_annual_leave_type_id': annual.id})

    def _i360_std_payroll_accounts(self):
        """Our salary rules post to the salary account, unused leave to its provision. The company share of GOSI is a
        negative amount in Odoo's rule, so its two accounts are exchanged: expense debited, liability credited."""
        structure = self.env.ref('l10n_sa_hr_payroll.ksa_saudi_employee_payroll_structure')
        rules = {rule.code: rule for rule in structure.rule_ids}
        for company in self:
            basic = rules['BASIC'].with_company(company).account_debit
            if not basic:
                return False
            for code in ('I360OT', 'I360ABS', 'I360ADJ', 'I360COMM', 'I360LEAVE', 'I360SET'):
                rule = rules[code].with_company(company)
                if not rule.account_debit:
                    provision = rules['ANNUALP'].with_company(company).account_credit
                    rule.account_debit = provision if code == 'I360LEAVE' and provision else basic
            share = rules['GOSI_COMP'].with_company(company)
            if share.account_debit.internal_group == 'expense' and share.account_credit.internal_group == 'liability':
                share.write({'account_debit': share.account_credit.id, 'account_credit': share.account_debit.id})
        return True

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

    i360_payroll_inputs_required = fields.Boolean(related='company_id.i360_payroll_inputs_required', readonly=False)
    i360_payroll_second_person = fields.Boolean(related='company_id.i360_payroll_second_person', readonly=False)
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
