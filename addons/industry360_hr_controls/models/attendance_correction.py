from datetime import timedelta

import pytz

from odoo import _, api, fields, models
from odoo.exceptions import AccessError, UserError, ValidationError

from .res_company import HR_USER

CTX = 'i360_correction_engine'


class AttendanceCorrection(models.Model):
    """HR-04: a missed or wrong punch is asked by the employee and approved by the manager."""
    _name = 'industry360.attendance.correction'
    _description = 'Attendance Correction'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _order = 'id desc'

    employee_id = fields.Many2one('hr.employee', required=True, index=True,
                                  default=lambda self: self.env.user.employee_id)
    company_id = fields.Many2one(related='employee_id.company_id', store=True, index=True)
    attendance_id = fields.Many2one('hr.attendance', string='Attendance to Correct',
                                    domain="[('employee_id', '=', employee_id)]",
                                    help='Leave empty when nothing was recorded on that day.')
    check_in = fields.Datetime(required=True)
    check_out = fields.Datetime(required=True)
    reason = fields.Char(required=True)
    approver_id = fields.Many2one('res.users', string='Decided by', readonly=True, copy=False)
    decided_on = fields.Datetime(readonly=True, copy=False)
    decision_note = fields.Char(string='Decision Note', copy=False)
    can_decide = fields.Boolean(compute='_compute_can_decide')
    state = fields.Selection([('draft', 'Draft'), ('requested', 'Waiting for Approval'), ('approved', 'Approved'),
                              ('rejected', 'Rejected')], default='draft', readonly=True, copy=False, tracking=True,
                             index=True)

    @api.depends('employee_id', 'check_in')
    def _compute_display_name(self):
        for correction in self:
            correction.display_name = '%s %s' % (correction.employee_id.sudo().name or '',
                                                 correction.check_in.strftime('%d/%m/%Y') if correction.check_in else '')

    def _compute_can_decide(self):
        for correction in self:
            correction.can_decide = correction.state == 'requested' and correction.employee_id._i360_can_approve_for()

    @api.constrains('check_in', 'check_out')
    def _check_times(self):
        for correction in self:
            if correction.check_out <= correction.check_in or \
                    correction.check_out - correction.check_in > timedelta(hours=24):
                raise ValidationError(_('The check out is after the check in, within 24 hours.'))
            if correction.check_out > fields.Datetime.now():
                raise ValidationError(_('A correction is for a time that has passed.'))

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            vals['state'] = 'draft'
        records = super().create(vals_list)
        records._check_owner()
        return records

    def write(self, vals):
        if not self.env.context.get(CTX):
            if {'state', 'approver_id', 'decided_on'} & set(vals):
                raise UserError(_('Use the approval buttons.'))
            if {'employee_id', 'attendance_id', 'check_in', 'check_out'} & set(vals) and \
                    self.filtered(lambda c: c.state not in ('draft', 'rejected')):
                raise UserError(_('A request that was sent does not change.'))
        return super().write(vals)

    def _set(self, **vals):
        return self.sudo().with_context(**{CTX: True}).write(vals)

    def _check_owner(self):
        for correction in self:
            if correction.employee_id.sudo().user_id != self.env.user and not self.env.su and \
                    not correction.employee_id._i360_can_approve_for():
                raise AccessError(_('Ask for a correction of your own attendance or of your team.'))

    def action_request(self):
        self._check_owner()
        for correction in self.filtered(lambda c: c.state in ('draft', 'rejected')):
            correction.employee_id.sudo()._i360_check_period_open(correction._days())
            correction._set(state='requested', approver_id=False, decided_on=False)
            employee = correction.employee_id.sudo()
            manager = employee.attendance_manager_id or employee.parent_id.user_id
            if manager and manager != self.env.user:
                correction.sudo().activity_schedule('mail.mail_activity_data_todo', user_id=manager.id,
                                                    summary=correction.display_name, note=correction.reason)
        return True

    def _days(self):
        self.ensure_one()
        tz = pytz.timezone(self.employee_id.sudo().tz or 'Asia/Riyadh')
        days = {pytz.utc.localize(self.check_in).astimezone(tz).date()}
        if self.attendance_id:
            days.add(self.attendance_id.sudo().date)
        return days

    def _decide(self, state):
        for correction in self:
            if correction.state != 'requested':
                raise UserError(_('%s is not waiting for an approval.', correction.display_name))
            if not correction.employee_id._i360_can_approve_for():
                raise AccessError(_('The manager of the employee or HR decides, never the employee.'))
            if state == 'rejected' and not correction.decision_note:
                raise UserError(_('Write the reason in the decision note.'))
            if state == 'approved':
                correction._apply()
            correction._set(state=state, approver_id=self.env.uid, decided_on=fields.Datetime.now())
            correction.sudo().activity_ids.unlink()
        return True

    def _apply(self):
        self.ensure_one()
        vals = {'check_in': self.check_in, 'check_out': self.check_out}
        attendance = self.sudo().attendance_id
        if attendance:
            attendance.write(vals)
        else:
            attendance = self.env['hr.attendance'].sudo().create(dict(vals, employee_id=self.employee_id.id))
            self._set(attendance_id=attendance.id)
        attendance.message_post(body=_('Corrected on the request of %(employee)s, approved by %(user)s: %(reason)s',
                                       employee=self.employee_id.sudo().name, user=self.env.user.name,
                                       reason=self.reason))

    def action_approve(self):
        return self._decide('approved')

    def action_reject(self):
        return self._decide('rejected')


class HrEmployee(models.Model):
    _inherit = 'hr.employee'

    def _i360_check_period_open(self, days):
        """Refuse to touch the attendance of a period whose payroll inputs are closed."""
        for employee in self:
            for day in days:
                line = self.env['industry360.payroll.input.line'].sudo().search(
                    [('employee_id', '=', employee.id), ('sheet_id.state', '=', 'closed'),
                     ('sheet_id.period_from', '<=', day), ('sheet_id.period_to', '>=', day)], limit=1)
                if line:
                    raise UserError(_('The payroll inputs of %(period)s are closed. Record a difference as an '
                                      'adjustment in the next month.', period=line.sheet_id.display_name))


class HrAttendance(models.Model):
    _inherit = 'hr.attendance'

    @api.model_create_multi
    def create(self, vals_list):
        records = super().create(vals_list)
        for attendance in records:
            attendance.employee_id._i360_check_period_open({attendance.date})
        return records

    def write(self, vals):
        times = {'check_in', 'check_out', 'employee_id'} & set(vals)
        if times:
            for attendance in self:
                attendance.employee_id._i360_check_period_open({attendance.date})
        res = super().write(vals)
        if times:
            for attendance in self:
                attendance.employee_id._i360_check_period_open({attendance.date})
        return res

    @api.ondelete(at_uninstall=False)
    def _i360_unlink_open_period(self):
        for attendance in self:
            attendance.employee_id._i360_check_period_open({attendance.date})


class HrAttendanceOvertimeLine(models.Model):
    _inherit = 'hr.attendance.overtime.line'

    def write(self, vals):
        if {'status', 'manual_duration'} & set(vals):
            for line in self:
                line.employee_id._i360_check_period_open({line.date})
                if line.employee_id.sudo().user_id == self.env.user and not self.env.su and \
                        vals.get('status') == 'approved' and not self.env.user.has_group(HR_USER):
                    raise AccessError(_('Nobody approves their own overtime.'))
        return super().write(vals)
