import base64
import csv
import io
from datetime import datetime

import pytz

from odoo import _, fields, models
from odoo.exceptions import AccessError, UserError

from ..models.res_company import HR_USER

FORMATS = ('%Y-%m-%d %H:%M:%S', '%Y-%m-%d %H:%M', '%d/%m/%Y %H:%M:%S', '%d/%m/%Y %H:%M')


class HrReasonWizard(models.TransientModel):
    _name = 'industry360.hr.reason.wizard'
    _description = 'Reason'

    res_model = fields.Char(required=True)
    res_id = fields.Integer(required=True)
    reason = fields.Char(required=True)

    def action_confirm(self):
        self.ensure_one()
        if self.res_model != 'industry360.payroll.input':
            raise UserError(_('Nothing to do.'))
        self.env[self.res_model].browse(self.res_id).action_reopen(self.reason)
        return {'type': 'ir.actions.act_window_close'}


class AttendanceImport(models.TransientModel):
    """HR-04 / D-15: the file of the current attendance source. Reads everything first; imports only a clean file."""
    _name = 'industry360.attendance.import'
    _description = 'Import Attendance File'

    file = fields.Binary(string='File (CSV)', required=True)
    file_name = fields.Char()
    company_id = fields.Many2one('res.company', required=True, default=lambda self: self.env.company)
    result = fields.Text(readonly=True)

    def _parse(self, text, tz):
        for fmt in FORMATS:
            try:
                return tz.localize(datetime.strptime(text.strip(), fmt)).astimezone(pytz.utc).replace(tzinfo=None)
            except ValueError:
                continue
        return None

    def action_import(self):
        self.ensure_one()
        if not self.env.user.has_group(HR_USER):
            raise AccessError(_('HR imports the attendance.'))
        try:
            text = base64.b64decode(self.file).decode('utf-8-sig')
        except UnicodeDecodeError:
            raise UserError(_('Save the file as CSV UTF-8.')) from None
        sample = text.splitlines()[0] if text else ''
        rows = list(csv.reader(io.StringIO(text), delimiter=';' if sample.count(';') > sample.count(',') else ','))
        errors, values, skipped = [], [], 0
        Employee, Attendance = self.env['hr.employee'].sudo(), self.env['hr.attendance'].sudo()
        employees = {}
        for number, row in enumerate(rows, 1):
            if not any(cell.strip() for cell in row):
                continue
            if number == 1 and not any(char.isdigit() for char in ''.join(row[1:])):
                continue  # header
            if len(row) < 3:
                errors.append(_('Line %s: write the badge ID, the check in and the check out.', number))
                continue
            badge = row[0].strip()
            if badge not in employees:
                employees[badge] = Employee.search([('barcode', '=', badge),
                                                    ('company_id', '=', self.company_id.id)], limit=1)
            employee = employees[badge]
            if not employee:
                errors.append(_('Line %(line)s: no employee with badge ID %(badge)s.', line=number, badge=badge))
                continue
            tz = pytz.timezone(employee.tz or 'Asia/Riyadh')
            check_in = self._parse(row[1], tz)
            check_out = self._parse(row[2], tz) if row[2].strip() else False
            if check_in is None or check_out is None or (check_out and check_out <= check_in):
                errors.append(_('Line %s: the times are not valid (2026-01-31 08:00).', number))
                continue
            if Attendance.search_count([('employee_id', '=', employee.id), ('check_in', '=', check_in)], limit=1):
                skipped += 1
                continue
            values.append({'employee_id': employee.id, 'check_in': check_in, 'check_out': check_out})
        if errors:
            raise UserError(_('Nothing was imported. Correct the file:\n%s', '\n'.join(errors[:30])))
        for vals in sorted(values, key=lambda v: (v['employee_id'], v['check_in'])):
            Attendance.create(vals)
        self.result = _('%(new)s attendances imported, %(old)s already recorded.', new=len(values), old=skipped)
        return {'type': 'ir.actions.act_window', 'res_model': self._name, 'res_id': self.id, 'view_mode': 'form',
                'target': 'new'}
