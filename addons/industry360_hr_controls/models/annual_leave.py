from dateutil.relativedelta import relativedelta

from odoo import _, api, fields, models


class HrLeaveAllocation(models.Model):
    _inherit = 'hr.leave.allocation'

    @api.model
    def _cron_i360_annual_leave(self):
        """HR-05: a new employee gets the annual leave accrual (21 days, 30 after five years) without a manual step.
        People hired more than a year ago come with their opening balance, entered by HR."""
        plan = self.env.ref('industry360_hr_controls.accrual_annual_leave', raise_if_not_found=False)
        if not plan or not plan.active:
            return False
        kind = plan.time_off_type_id
        since = fields.Date.context_today(self) - relativedelta(years=1)
        for employee in self.env['hr.employee'].search([('company_id.partner_id.country_id.code', '=', 'SA')]):
            start = employee._i360_service_start()
            if not start or start < since or start > fields.Date.context_today(self) or employee.departure_date:
                continue
            if self.search_count([('employee_id', '=', employee.id), ('holiday_status_id', '=', kind.id)], limit=1):
                continue
            allocation = self.create({
                'name': _('Annual leave'), 'employee_id': employee.id, 'holiday_status_id': kind.id,
                'allocation_type': 'accrual', 'accrual_plan_id': plan.id, 'date_from': start, 'lastcall': start,
                'number_of_days': 0})
            if allocation.state == 'confirm':
                allocation._action_validate()
        return True
