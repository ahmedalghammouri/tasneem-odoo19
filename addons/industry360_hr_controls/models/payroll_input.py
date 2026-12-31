from collections import defaultdict
from datetime import datetime, time, timedelta

import pytz

from odoo import _, api, fields, models
from odoo.exceptions import AccessError, UserError

from .res_company import HR_MANAGER, HR_USER

CTX = 'i360_payroll_input_engine'


class PayrollInput(models.Model):
    """PAY-01: the approved inputs of the month. The exceptions are explained, then the period is frozen; payslips
    read this sheet only."""
    _name = 'industry360.payroll.input'
    _description = 'Monthly Payroll Inputs'
    _inherit = ['mail.thread']
    _order = 'month desc, company_id'

    name = fields.Char(compute='_compute_period', store=True)
    company_id = fields.Many2one('res.company', required=True, default=lambda self: self.env.company, index=True)
    month = fields.Date(required=True, default=lambda self: fields.Date.context_today(self).replace(day=1))
    period_from = fields.Date(string='Attendance from', compute='_compute_period', store=True)
    period_to = fields.Date(string='Attendance to', compute='_compute_period', store=True)
    line_ids = fields.One2many('industry360.payroll.input.line', 'sheet_id')
    exception_count = fields.Integer(string='Exceptions to Explain', compute='_compute_exception_count')
    prepared_by_id = fields.Many2one('res.users', string='Prepared by', readonly=True, copy=False)
    closed_by_id = fields.Many2one('res.users', string='Closed by', readonly=True, copy=False)
    closed_on = fields.Datetime(readonly=True, copy=False)
    state = fields.Selection([('draft', 'Open'), ('review', 'In Review'), ('closed', 'Closed')], default='draft',
                             readonly=True, copy=False, tracking=True, index=True)

    _month_unique = models.Constraint('UNIQUE(company_id, month)', 'There is already a sheet for this month.')

    @api.depends('month', 'company_id', 'company_id.i360_payroll_cutoff_day')
    def _compute_period(self):
        for sheet in self:
            if sheet.state == 'closed' and sheet.period_from:
                continue  # a later change of the cut-off day does not move a closed period
            if not sheet.month or not sheet.company_id:
                sheet.update({'name': False, 'period_from': False, 'period_to': False})
                continue
            start, end = sheet.company_id._i360_payroll_period(sheet.month)
            sheet.update({'name': '%s %s' % (sheet.company_id.name, sheet.month.strftime('%m/%Y')),
                          'period_from': start, 'period_to': end})

    def _compute_exception_count(self):
        for sheet in self:
            sheet.exception_count = len(sheet.line_ids.filtered(lambda l: l.exceptions and not l.note))

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('month'):
                vals['month'] = fields.Date.to_date(vals['month']).replace(day=1)
            vals['state'] = 'draft'
        return super().create(vals_list)

    def write(self, vals):
        if not self.env.context.get(CTX):
            if {'state', 'prepared_by_id', 'closed_by_id', 'closed_on'} & set(vals):
                raise UserError(_('Use the buttons.'))
            if {'month', 'company_id'} & set(vals):
                raise UserError(_('Make a new sheet for another month or branch.'))
        return super().write(vals)

    @api.ondelete(at_uninstall=False)
    def _unlink_open(self):
        if self.filtered(lambda s: s.state == 'closed'):
            raise UserError(_('A closed sheet is kept.'))

    def _set(self, **vals):
        return self.with_context(**{CTX: True}).write(vals)

    def action_load(self):
        """Read attendance, approved overtime and leave of the period; notes and adjustments are kept."""
        for sheet in self:
            if sheet.state == 'closed':
                raise UserError(_('%s is closed.', sheet.name))
            employees = self.env['hr.employee'].with_context(active_test=False).search(
                [('company_id', '=', sheet.company_id.id)]).filtered(lambda e: sheet._employed(e))
            existing = {line.employee_id: line for line in sheet.line_ids}
            for employee, line in existing.items():
                if employee not in employees:
                    line.unlink()
            for employee in employees:
                vals = sheet._figures(employee)
                if employee in existing:
                    existing[employee].write(vals)
                else:
                    self.env['industry360.payroll.input.line'].create(
                        dict(vals, sheet_id=sheet.id, employee_id=employee.id))
            sheet._set(prepared_by_id=self.env.uid, state='review')
        return True

    def _employed(self, employee):
        """In service on at least one day of the attendance period."""
        employee = employee.sudo()
        start = employee._i360_service_start()
        end = employee.departure_date or employee.version_id.contract_date_end
        if not employee.active and not employee.departure_date:
            return False
        return (not start or start <= self.period_to) and (not end or end >= self.period_from)

    def _figures(self, employee):
        self.ensure_one()
        employee = employee.sudo()
        tz = pytz.timezone(employee.tz or 'Asia/Riyadh')
        first = max(filter(None, (self.period_from, employee._i360_service_start())))
        last = min(filter(None, (self.period_to, employee.departure_date, fields.Date.context_today(self))))
        start = tz.localize(datetime.combine(first, time.min))
        stop = tz.localize(datetime.combine(last, time.max))
        attendances = self.env['hr.attendance'].sudo().search(
            [('employee_id', '=', employee.id), ('date', '>=', self.period_from), ('date', '<=', self.period_to)])
        by_day = defaultdict(lambda: self.env['hr.attendance'])
        for attendance in attendances:
            by_day[attendance.date] |= attendance
        absent, late = 0.0, 0.0
        calendar = employee.resource_calendar_id
        if calendar and attendances and start <= stop:
            planned = {}
            for begin, _end, _rec in calendar._work_intervals_batch(
                    start, stop, resources=employee.resource_id)[employee.resource_id.id]:
                planned.setdefault(begin.date(), begin)
            grace = timedelta(minutes=self.company_id.i360_late_grace)
            for day, begin in planned.items():
                if not by_day[day]:
                    absent += 1
                    continue
                arrived = pytz.utc.localize(min(by_day[day].mapped('check_in'))).astimezone(tz)
                if arrived > begin + grace:
                    late += (arrived - begin).total_seconds() / 3600
        Leave = self.env['hr.leave'].sudo()
        period = [('employee_id', '=', employee.id), ('request_date_from', '<=', self.period_to),
                  ('request_date_to', '>=', self.period_from)]
        unpaid = sum(Leave.search(period + [('state', '=', 'validate'), ('holiday_status_id.unpaid', '=', True)])
                     .mapped('number_of_days'))
        waiting = Leave.search_count(period + [('state', 'in', ('confirm', 'validate1'))])
        exceptions = []
        if not attendances:
            exceptions.append(_('no attendance recorded'))
        if absent:
            exceptions.append(_('one day without attendance or leave') if absent == 1
                              else _('%s days without attendance or leave', int(absent)))
        if attendances.filtered(lambda a: not a.check_out):
            exceptions.append(_('missing check out'))
        if waiting:
            exceptions.append(_('leave waiting for approval'))
        if self.env['industry360.attendance.correction'].sudo().search_count(
                [('employee_id', '=', employee.id), ('state', '=', 'requested'),
                 ('check_in', '>=', self.period_from), ('check_in', '<', self.period_to + timedelta(days=1))]):
            exceptions.append(_('correction waiting for approval'))
        if attendances.filtered(lambda a: a.overtime_status == 'to_approve'):
            exceptions.append(_('overtime waiting for approval'))
        service = employee._i360_service_start()
        if service and self.period_from <= service <= self.period_to:
            exceptions.append(_('joined on %s', service.strftime('%d/%m/%Y')))
        if employee.departure_date and self.period_from <= employee.departure_date <= self.period_to:
            exceptions.append(_('left on %s', employee.departure_date.strftime('%d/%m/%Y')))
        if employee.version_ids.filtered(
                lambda v: v.date_version != service and self.period_from <= v.date_version <= self.period_to):
            exceptions.append(_('contract or salary changed'))
        if not service:
            exceptions.append(_('no contract start date'))
        return {'overtime_hours': sum(attendances.mapped('validated_overtime_hours')), 'absent_days': absent,
                'late_hours': late, 'unpaid_leave_days': unpaid, 'exceptions': ' · '.join(exceptions) or False}

    def action_close(self):
        if not self.env.user.has_group(HR_MANAGER):
            raise AccessError(_('Only the HR manager closes the payroll inputs.'))
        for sheet in self:
            if sheet.state != 'review':
                raise UserError(_('Load the figures of %s first.', sheet.name))
            sheet.action_load()  # what is closed is what is recorded now
            open_lines = sheet.line_ids.filtered(lambda l: l.exceptions and not l.note)
            if open_lines:
                raise UserError(_('Write a note on every exception before closing:\n%s', '\n'.join(
                    '- %s: %s' % (line.employee_id.name, line.exceptions) for line in open_lines)))
            sheet._set(state='closed', closed_by_id=self.env.uid, closed_on=fields.Datetime.now())
        return True

    def _i360_can_reopen(self):
        """Hook: refuse when payslips already use the sheet."""
        return True

    def action_reopen(self, reason=None):
        reason = (reason or self.env.context.get('i360_reason') or '').strip()
        if not self.env.user.has_group(HR_MANAGER):
            raise AccessError(_('Only the HR manager reopens the payroll inputs.'))
        if not reason:
            return {'type': 'ir.actions.act_window', 'name': _('Reopen'), 'view_mode': 'form', 'target': 'new',
                    'res_model': 'industry360.hr.reason.wizard',
                    'context': {'default_res_model': self._name, 'default_res_id': self.id}}
        for sheet in self.filtered(lambda s: s.state == 'closed'):
            sheet._i360_can_reopen()
            sheet._set(state='review', closed_by_id=False, closed_on=False)
            sheet.message_post(body=_('Reopened by %(user)s: %(reason)s', user=self.env.user.name, reason=reason))
        return True


class PayrollInputLine(models.Model):
    _name = 'industry360.payroll.input.line'
    _description = 'Payroll Inputs of an Employee'
    _order = 'sheet_id, employee_id'

    sheet_id = fields.Many2one('industry360.payroll.input', required=True, ondelete='cascade', index=True)
    company_id = fields.Many2one(related='sheet_id.company_id', store=True)
    state = fields.Selection(related='sheet_id.state')
    employee_id = fields.Many2one('hr.employee', required=True, index=True)
    department_id = fields.Many2one(related='employee_id.department_id')
    overtime_hours = fields.Float(string='Approved Overtime (hours)', readonly=True)
    absent_days = fields.Float(string='Absent (days)', readonly=True)
    late_hours = fields.Float(string='Late (hours)', readonly=True)
    unpaid_leave_days = fields.Float(string='Unpaid Leave (days)', readonly=True)
    excused_days = fields.Float(string='Excused Absence (days)', help='Absent days that are paid after all.')
    waive_late = fields.Boolean(string='Do Not Deduct Lateness')
    adjustment = fields.Monetary(string='Adjustment', help='Arrears or a correction of an earlier month: positive adds '
                                                           'to the salary, negative deducts.')
    adjustment_reason = fields.Char(string='Reason of the Adjustment')
    currency_id = fields.Many2one(related='company_id.currency_id')
    exceptions = fields.Char(readonly=True)
    note = fields.Char(string='Explanation')

    _employee_unique = models.Constraint('UNIQUE(sheet_id, employee_id)', 'One line per employee.')
    _adjustment_reason = models.Constraint(
        "CHECK(COALESCE(adjustment, 0) = 0 OR COALESCE(adjustment_reason, '') <> '')",
        'An adjustment needs a reason.')

    def _check_open(self):
        if self.sheet_id.filtered(lambda s: s.state == 'closed'):
            raise UserError(_('The payroll inputs are closed.'))

    @api.model_create_multi
    def create(self, vals_list):
        lines = super().create(vals_list)
        lines._check_open()
        return lines

    def write(self, vals):
        self._check_open()
        if not self.env.user.has_group(HR_USER) and not self.env.su:
            raise AccessError(_('HR prepares the payroll inputs.'))
        return super().write(vals)

    def unlink(self):
        self._check_open()
        return super().unlink()

    def _deduction(self):
        """Pay of the unworked time: a day is 1/30 of the actual wage, an hour 1/8 of a day."""
        self.ensure_one()
        day = self.employee_id._i360_actual_wage(self.sheet_id.period_to) / 30
        hours = 0.0 if self.waive_late else self.late_hours
        return max(0.0, self.absent_days - self.excused_days) * day + hours * day / 8
