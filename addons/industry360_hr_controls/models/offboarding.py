from dateutil.relativedelta import relativedelta

from odoo import _, api, fields, models
from odoo.exceptions import AccessError, UserError

from odoo.tools.translate import LazyTranslate

from .res_company import HR_MANAGER

CTX = 'i360_offboarding_engine'
_lt = LazyTranslate('odoo.addons.industry360_hr_controls')
REASONS = [
    ('employer', 'Ended by the Employer'), ('contract_end', 'End of the Contract Term'),
    ('mutual', 'Agreement of Both Parties'), ('resignation', 'Resignation (Article 85)'),
    ('worker_81', 'Left for a Reason of Article 81'), ('family', 'Marriage or Birth (Article 87)'),
    ('force_majeure', 'Force Majeure (Article 87)'), ('retirement', 'Retirement'),
    ('death', 'Death or Total Disability'), ('article_80', 'Dismissal under Article 80'),
    ('probation', 'During Probation')]
TASKS = [
    ('handover', _lt('Work and files handed over')), ('vehicle', _lt('Company vehicle and keys returned')),
    ('it', _lt('Laptop, phone and SIM returned')), ('custody', _lt('Cash custody and advances settled')),
    ('access', _lt('System access removed')), ('medical', _lt('Medical insurance cancelled')),
    ('gosi', _lt('Removed from GOSI and Qiwa')), ('documents', _lt('Service certificate delivered'))]


def service_years(start, end):
    """Years of service including the last day; months and days count pro rata (Article 84)."""
    if not start or not end or end < start:
        return 0.0
    delta = relativedelta(end + relativedelta(days=1), start)
    return delta.years + (delta.months + delta.days / 30.0) / 12.0


def end_of_service_award(wage, years, reason):
    """Saudi labour law: half a month for each of the first five years, then a month (Article 84).
    Resignation: nothing under two years, a third up to five, two thirds under ten, then in full (Article 85)."""
    if years <= 0 or reason in ('article_80', 'probation'):
        return 0.0
    full = wage * (min(years, 5.0) * 0.5 + max(years - 5.0, 0.0))
    if reason != 'resignation':
        return full
    return 0.0 if years < 2 else full / 3 if years <= 5 else full * 2 / 3 if years < 10 else full


class HrOffboarding(models.Model):
    """PAY-04: notice, clearance and the final settlement of an employee who leaves."""
    _name = 'industry360.hr.offboarding'
    _description = 'Offboarding and Final Settlement'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _order = 'last_day desc, id desc'
    _check_company_auto = True

    name = fields.Char(string='Reference', default='/', readonly=True, copy=False)
    employee_id = fields.Many2one('hr.employee', required=True, index=True, check_company=True)
    company_id = fields.Many2one(related='employee_id.company_id', store=True, index=True)
    currency_id = fields.Many2one(related='company_id.currency_id')
    reason = fields.Selection(REASONS, required=True, tracking=True)
    note = fields.Text(string='Details')
    notice_date = fields.Date(string='Notice Date', required=True, default=fields.Date.context_today)
    last_day = fields.Date(string='Last Working Day', required=True, tracking=True)
    notice_warning = fields.Char(compute='_compute_notice')
    task_ids = fields.One2many('industry360.hr.offboarding.task', 'offboarding_id', string='Clearance')
    # Figures: calculated until the settlement is approved.
    service_start = fields.Date(string='Service Start', compute='_compute_figures', store=True)
    years = fields.Float(string='Years of Service', digits=(16, 4), compute='_compute_figures', store=True)
    wage = fields.Monetary(string='Actual Wage', compute='_compute_figures', store=True,
                           help='Basic salary and fixed allowances of the last contract.')
    award = fields.Monetary(string='End-of-Service Award', compute='_compute_figures', store=True)
    leave_days = fields.Float(string='Unused Annual Leave (days)',
                              help='Read from Time Off when the clearance starts.')
    leave_amount = fields.Monetary(string='Leave Payout', compute='_compute_figures', store=True)
    addition = fields.Monetary(string='Other Additions')
    deduction = fields.Monetary(string='Deductions', help='Advances, loans and custody still owed by the employee.')
    adjustment_note = fields.Char(string='Reason of Additions and Deductions')
    total = fields.Monetary(string='Settlement', compute='_compute_figures', store=True,
                            help='Paid with the last salary, which is calculated up to the last working day.')
    due_date = fields.Date(string='Pay before', compute='_compute_figures', store=True,
                           help='Article 88: within a week when the employer ends the contract, two weeks when the '
                                'employee does.')
    reviewed_by_id = fields.Many2one('res.users', string='Reviewed by', readonly=True, copy=False)
    approved_by_id = fields.Many2one('res.users', string='Approved by', readonly=True, copy=False)
    approved_on = fields.Datetime(readonly=True, copy=False)
    payment_reference = fields.Char(string='Payment Reference', copy=False)
    state = fields.Selection([('draft', 'Draft'), ('clearance', 'Clearance'), ('review', 'Settlement Review'),
                              ('approved', 'Approved'), ('done', 'Paid'), ('cancel', 'Cancelled')],
                             default='draft', readonly=True, copy=False, tracking=True, index=True)

    _last_day = models.Constraint('CHECK(last_day >= notice_date OR reason IN (\'death\', \'force_majeure\'))',
                                  'The last working day is on or after the notice date.')
    _positive = models.Constraint('CHECK(COALESCE(addition, 0) >= 0 AND COALESCE(deduction, 0) >= 0 AND '
                                  'COALESCE(leave_days, 0) >= 0)', 'Write additions, deductions and leave as positive numbers.')
    _adjusted = models.Constraint(
        "CHECK((COALESCE(addition, 0) = 0 AND COALESCE(deduction, 0) = 0) OR COALESCE(adjustment_note, '') <> '')",
        'Give the reason of the additions and deductions.')

    @api.depends('employee_id', 'last_day', 'reason', 'addition', 'deduction', 'leave_days')
    def _compute_figures(self):
        for record in self:
            if record.state in ('approved', 'done') and record.service_start:
                continue
            employee = record.employee_id.sudo()
            start = employee._i360_service_start() if employee else False
            years = service_years(start, record.last_day)
            wage = employee._i360_actual_wage(record.last_day) if employee and record.last_day else 0.0
            record.service_start, record.years, record.wage = start, years, wage
            record.award = end_of_service_award(wage, years, record.reason)
            record.leave_amount = wage / 30 * record.leave_days
            record.total = record.award + record.leave_amount + record.addition - record.deduction
            by_worker = record.reason in ('resignation', 'worker_81', 'family')
            record.due_date = record.last_day + relativedelta(days=14 if by_worker else 7) if record.last_day else False

    @api.depends('notice_date', 'last_day', 'reason')
    def _compute_notice(self):
        for record in self:
            days = {'employer': 60, 'resignation': 30}.get(record.reason, 0)
            given = (record.last_day - record.notice_date).days if record.last_day and record.notice_date else 0
            record.notice_warning = _('Notice is %(given)s days; the law asks for %(days)s, or pay in lieu (Article 76).',
                                      given=given, days=days) if record.last_day and given < days else False

    def _leave_balance(self):
        """Unused annual leave on the last day, as recorded by Time Off."""
        self.ensure_one()
        kind = self.env.ref('hr_holidays.leave_type_paid_time_off', raise_if_not_found=False)
        if not kind:
            return 0.0
        data = kind.sudo().get_allocation_data(self.employee_id.sudo(), self.last_day)
        rows = data.get(self.employee_id) or []
        return max(0.0, sum(row[1].get('virtual_remaining_leaves', 0.0) for row in rows))

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            vals.update(name=self.env['ir.sequence'].next_by_code('industry360.hr.offboarding') or '/', state='draft')
        return super().create(vals_list)

    def write(self, vals):
        if not self.env.context.get(CTX):
            if {'state', 'reviewed_by_id', 'approved_by_id', 'approved_on'} & set(vals):
                raise UserError(_('Use the buttons.'))
            fixed = {'employee_id', 'reason', 'last_day', 'notice_date', 'leave_days', 'addition', 'deduction',
                     'adjustment_note'}
            if fixed & set(vals) and self.filtered(lambda r: r.state in ('approved', 'done', 'cancel')):
                raise UserError(_('An approved settlement does not change.'))
        return super().write(vals)

    def _set(self, **vals):
        return self.with_context(**{CTX: True}).write(vals)

    def action_start(self):
        for record in self.filtered(lambda r: r.state == 'draft'):
            if not record.employee_id._i360_service_start():
                raise UserError(_('%s has no contract start date: the settlement cannot be calculated.',
                                  record.employee_id.name))
            if not record.task_ids:
                tasks = self.env['industry360.hr.offboarding.task'].with_context(lang='en_US').create([
                    {'offboarding_id': record.id, 'code': code, 'sequence': i, 'name': name._translate('en_US')}
                    for i, (code, name) in enumerate(TASKS)])
                names = dict(TASKS)
                langs = [code for code, _name in self.env['res.lang'].get_installed() if code != 'en_US']
                for task in tasks:
                    task.update_field_translations(
                        'name', {lang: names[task.code]._translate(lang) for lang in langs})
            record._set(state='clearance', leave_days=record._leave_balance())
        return True

    def action_review(self):
        for record in self.filtered(lambda r: r.state == 'clearance'):
            left = record.task_ids.filtered(lambda t: not t.done)
            if left:
                raise UserError(_('Finish the clearance first:\n%s', '\n'.join('- %s' % t.name for t in left)))
            record._set(state='review', reviewed_by_id=self.env.uid)
        return True

    def action_approve(self):
        if not self.env.user.has_group(HR_MANAGER):
            raise AccessError(_('Only the HR manager approves a settlement.'))
        for record in self:
            if record.state != 'review':
                raise UserError(_('%s is not in review.', record.name))
            if self.env.user in (record.reviewed_by_id, record.employee_id.user_id):
                raise UserError(_('The settlement is approved by a second person, not by the one who reviewed it.'))
            record._set(state='approved', approved_by_id=self.env.uid, approved_on=fields.Datetime.now())
            # sudo: the last day is written on the current contract version of the employee.
            record.employee_id.sudo().version_id.write({
                'departure_date': record.last_day, 'contract_date_end': record.last_day,
                'departure_description': dict(self._fields['reason']._description_selection(self.env))[record.reason]})
        return True

    def action_paid(self):
        for record in self:
            if record.state != 'approved':
                raise UserError(_('%s is not approved.', record.name))
            if not record.payment_reference:
                raise UserError(_('Write the payment reference.'))
            record._set(state='done')
        return True

    def action_back(self):
        for record in self.filtered(lambda r: r.state == 'review'):
            record._set(state='clearance', reviewed_by_id=False)
        return True

    def action_cancel(self):
        if not self.env.user.has_group(HR_MANAGER):
            raise AccessError(_('Only the HR manager cancels a settlement.'))
        for record in self:
            if record.state == 'done':
                raise UserError(_('%s is already paid.', record.name))
            if record.state == 'approved':
                record.employee_id.sudo().version_id.write({'departure_date': False, 'contract_date_end': False})
            record._set(state='cancel')
        return True


class HrOffboardingTask(models.Model):
    _name = 'industry360.hr.offboarding.task'
    _description = 'Clearance Task'
    _order = 'offboarding_id, sequence, id'

    offboarding_id = fields.Many2one('industry360.hr.offboarding', required=True, ondelete='cascade', index=True)
    company_id = fields.Many2one(related='offboarding_id.company_id', store=True)
    sequence = fields.Integer(default=10)
    code = fields.Char(readonly=True)
    name = fields.Char(string='Task', required=True, translate=True)
    done = fields.Boolean(readonly=True)
    done_by_id = fields.Many2one('res.users', string='Done by', readonly=True)
    done_on = fields.Datetime(string='Done on', readonly=True)
    note = fields.Char()

    def write(self, vals):
        if {'done', 'done_by_id', 'done_on'} & set(vals) and not self.env.context.get(CTX):
            raise UserError(_('Use the Done button.'))
        if self.offboarding_id.filtered(lambda o: o.state not in ('draft', 'clearance')):
            raise UserError(_('The clearance is finished.'))
        return super().write(vals)

    def action_done(self):
        for task in self.filtered(lambda t: not t.done):
            user = task.offboarding_id.employee_id.user_id
            if task.code == 'access' and user and user.active and user != self.env.user:
                if not self.env.user.has_group(HR_MANAGER):
                    raise AccessError(_('Only the HR manager removes the access of an employee.'))
                user.sudo().active = False
            task.with_context(**{CTX: True}).write(
                {'done': True, 'done_by_id': self.env.uid, 'done_on': fields.Datetime.now()})
        return True
