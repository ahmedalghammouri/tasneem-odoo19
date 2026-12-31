from odoo import _, api, fields, models

from .res_company import HR_USER


class VehicleDashboard(models.AbstractModel):
    _inherit = 'industry360.vehicle.dashboard'

    @api.model
    def _i360_sections(self):
        sections = super()._i360_sections()
        if self.env.user.has_group(HR_USER):
            sections.append(('hr', _('HR')))
        return sections

    @api.model
    def _i360_section_hr(self, ctx):
        ids = ctx['companies'].ids
        today = fields.Date.to_string(fields.Date.context_today(self))
        company = [('company_id', 'in', ids)]
        employees = company
        leaves = [('employee_company_id', 'in', ids), ('state', '=', 'validate'), ('date_from', '<=', today + ' 23:59:59'),
                  ('date_to', '>=', today + ' 00:00:00')]
        leaves_waiting = [('employee_company_id', 'in', ids), ('state', 'in', ('confirm', 'validate1'))]
        waiting = company + [('state', '=', 'requested')]
        expired, soon = (company + [('employee_id.active', '=', True), ('state', '=', s)] for s in ('expired', 'soon'))
        leavers = company + [('state', 'in', ('draft', 'clearance', 'review', 'approved'))]
        overdue = leavers + [('due_date', '<', today)]

        def count(model, domain):
            return self.env[model].search_count(domain)

        expired_count = count('industry360.hr.document', expired)
        tiles = [
            self._i360_tile('employees', _('Employees'), count('hr.employee', employees), 'hr.employee', employees,
                            icon='fa-users'),
            self._i360_tile('on_leave', _('On leave today'), count('hr.leave', leaves), 'hr.leave', leaves,
                            icon='fa-plane'),
            self._i360_tile('leave_waiting', _('Leave to approve'), count('hr.leave', leaves_waiting), 'hr.leave',
                            leaves_waiting, icon='fa-hourglass-half', alert=count('hr.leave', leaves_waiting)),
            self._i360_tile('correction_waiting', _('Attendance corrections to approve'),
                            count('industry360.attendance.correction', waiting), 'industry360.attendance.correction',
                            waiting, icon='fa-clock-o', alert=count('industry360.attendance.correction', waiting)),
            self._i360_tile('doc_expired', _('Expired documents'), expired_count, 'industry360.hr.document', expired,
                            icon='fa-id-card', alert=expired_count),
            self._i360_tile('doc_soon', _('Documents expiring soon'), count('industry360.hr.document', soon),
                            'industry360.hr.document', soon, icon='fa-id-card-o'),
            self._i360_tile('vacancies', _('Vacancies to approve'), count('industry360.vacancy.request', waiting),
                            'industry360.vacancy.request', waiting, icon='fa-user-plus',
                            alert=count('industry360.vacancy.request', waiting)),
        ]
        if self.env['industry360.hr.offboarding'].has_access('read'):  # HR managers only
            overdue_count = count('industry360.hr.offboarding', overdue)
            tiles += [
                self._i360_tile('leavers', _('Settlements in progress'), count('industry360.hr.offboarding', leavers),
                                'industry360.hr.offboarding', leavers, icon='fa-sign-out'),
                self._i360_tile('settlement_overdue', _('Settlements past the legal date'), overdue_count,
                                'industry360.hr.offboarding', overdue, icon='fa-exclamation-triangle',
                                alert=overdue_count),
            ]
        departments = [
            (department.display_name, [number], number, employees + [('department_id', '=', department.id)])
            for department, number in sorted(self.env['hr.employee']._read_group(employees, ['department_id'], ['__count']),
                                             key=lambda row: -row[1])]
        kinds = [(kind.display_name, [number], number, soon + [('type_id', '=', kind.id)])
                 for kind, number in self.env['industry360.hr.document']._read_group(soon, ['type_id'], ['__count'])]
        return {'tiles': tiles, 'tables': [
            self._i360_table('departments', _('Employees by department'), [_('Employees')], departments, 'hr.employee'),
            self._i360_table('documents', _('Documents expiring soon by type'), [_('Documents')], kinds,
                             'industry360.hr.document')]}
