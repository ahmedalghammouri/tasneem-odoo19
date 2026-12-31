from odoo import _, api, fields, models
from odoo.exceptions import ValidationError


class HrLeaveType(models.Model):
    _inherit = 'hr.leave.type'

    i360_max_days = fields.Integer(
        string='Longest Leave (calendar days)',
        help='The days the Saudi labour law or the company allows for one leave. 0 = no limit.')


class HrLeave(models.Model):
    _inherit = 'hr.leave'

    @api.constrains('holiday_status_id', 'request_date_from', 'request_date_to')
    def _check_i360_max_days(self):
        for leave in self:
            limit = leave.holiday_status_id.i360_max_days
            if limit and leave.request_date_from and leave.request_date_to and \
                    (leave.request_date_to - leave.request_date_from).days + 1 > limit:
                raise ValidationError(_('%(type)s is %(days)s calendar days at most.',
                                        type=leave.holiday_status_id.name, days=limit))
