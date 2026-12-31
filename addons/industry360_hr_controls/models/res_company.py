from dateutil.relativedelta import relativedelta

from odoo import fields, models

HR_USER = 'hr.group_hr_user'
HR_MANAGER = 'hr.group_hr_manager'


class ResCompany(models.Model):
    _inherit = 'res.company'

    i360_payroll_cutoff_day = fields.Integer(
        string='Payroll Cut-off Day', default=25,
        help='Attendance, overtime and corrections up to this day are paid in the month; later ones move to the next '
             'month. 0 uses the calendar month.')
    i360_late_grace = fields.Integer(string='Lateness Tolerance (minutes)', default=15)
    i360_vacancy_approval = fields.Boolean(
        string='Hire on Approved Vacancies Only', default=True,
        help='A candidate becomes an employee only while the position has an approved vacancy.')

    _i360_cutoff_range = models.Constraint('CHECK(i360_payroll_cutoff_day BETWEEN 0 AND 28)',
                                           'The cut-off day is between 0 and 28.')

    def _i360_payroll_period(self, month):
        """(first day, last day) of the attendance paid in the month."""
        self.ensure_one()
        start = month.replace(day=1)
        if not self.i360_payroll_cutoff_day:
            return start, start + relativedelta(months=1, days=-1)
        end = start.replace(day=self.i360_payroll_cutoff_day)
        return end + relativedelta(months=-1, days=1), end


class ResConfigSettings(models.TransientModel):
    _inherit = 'res.config.settings'

    i360_payroll_cutoff_day = fields.Integer(related='company_id.i360_payroll_cutoff_day', readonly=False)
    i360_late_grace = fields.Integer(related='company_id.i360_late_grace', readonly=False)
    i360_vacancy_approval = fields.Boolean(related='company_id.i360_vacancy_approval', readonly=False)


class HrEmployee(models.Model):
    _inherit = 'hr.employee'

    i360_document_ids = fields.One2many('industry360.hr.document', 'employee_id', string='Documents',
                                        groups='hr.group_hr_user')
    i360_document_count = fields.Integer(compute='_compute_i360_document_count', groups='hr.group_hr_user')

    def _compute_i360_document_count(self):
        for employee in self:
            employee.i360_document_count = len(employee.i360_document_ids)

    def action_i360_documents(self):
        self.ensure_one()
        return {'type': 'ir.actions.act_window', 'name': self.env._('Documents'), 'view_mode': 'list,form',
                'res_model': 'industry360.hr.document', 'domain': [('employee_id', '=', self.id)],
                'context': {'default_employee_id': self.id}}

    def _i360_can_approve_for(self):
        """The direct manager of the employee, or an HR officer; never the employee."""
        self.ensure_one()
        employee, user = self.sudo(), self.env.user
        if employee.user_id == user:
            return False
        return user.has_group(HR_USER) or employee.parent_id.user_id == user or \
            employee.attendance_manager_id == user

    def _i360_service_start(self):
        self.ensure_one()
        dates = self.sudo().version_ids.filtered('contract_date_start').mapped('contract_date_start')
        return min(dates) if dates else False

    def _i360_actual_wage(self, date=None):
        """Last actual wage: basic salary plus the fixed allowances of the contract (Saudi labour law, Article 2)."""
        self.ensure_one()
        version = self.sudo()._get_version(date) if date else self.sudo().version_id
        allowances = ('l10n_sa_housing_allowance', 'l10n_sa_transportation_allowance', 'l10n_sa_other_allowances')
        return version.wage + sum(version[name] for name in allowances if name in version._fields)
