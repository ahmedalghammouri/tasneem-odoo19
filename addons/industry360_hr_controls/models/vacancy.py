from odoo import _, api, fields, models
from odoo.exceptions import AccessError, UserError

from odoo.tools.translate import LazyTranslate

from odoo.addons.industry360_vehicle_deals.models.i18n import activity_for

from .res_company import HR_MANAGER

_lt = LazyTranslate('odoo.addons.industry360_hr_controls')
T_SUMMARY = _lt('Approve the vacancy: %(job)s')
T_NOTE = _lt('%(count)s for %(department)s, asked by %(who)s. Reason: %(reason)s')
CTX = 'i360_vacancy_engine'


class VacancyRequest(models.Model):
    """HR-02: a position is opened after an approval, and filled only within the approved number."""
    _name = 'industry360.vacancy.request'
    _description = 'Vacancy Request'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _order = 'id desc'
    _check_company_auto = True

    name = fields.Char(string='Reference', default='/', readonly=True, copy=False)
    company_id = fields.Many2one('res.company', required=True, default=lambda self: self.env.company, index=True)
    department_id = fields.Many2one('hr.department', required=True, check_company=True)
    job_id = fields.Many2one('hr.job', string='Position', required=True, check_company=True)
    headcount = fields.Integer(string='People Needed', default=1, required=True)
    kind = fields.Selection([('new', 'New Position'), ('replacement', 'Replacement')], default='new', required=True)
    reason = fields.Text(required=True)
    expected_date = fields.Date(string='Needed by')
    requested_by_id = fields.Many2one('res.users', string='Requested by', readonly=True, copy=False,
                                      default=lambda self: self.env.user)
    approver_id = fields.Many2one('res.users', string='Decided by', readonly=True, copy=False)
    decided_on = fields.Datetime(readonly=True, copy=False)
    decision_note = fields.Char(string='Decision Note', copy=False)
    hired_ids = fields.One2many('hr.applicant', 'i360_vacancy_id', string='Hired', readonly=True)
    hired_count = fields.Integer(string='Hired Count', compute='_compute_hired_count', store=True)
    state = fields.Selection([('draft', 'Draft'), ('requested', 'Waiting for Approval'), ('approved', 'Approved'),
                              ('rejected', 'Rejected'), ('filled', 'Filled'), ('cancel', 'Cancelled')],
                             default='draft', readonly=True, copy=False, tracking=True, index=True)

    _headcount = models.Constraint('CHECK(headcount > 0)', 'Ask for at least one person.')

    @api.depends('hired_ids')
    def _compute_hired_count(self):
        for request in self:
            request.hired_count = len(request.hired_ids)

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            vals.update(name=self.env['ir.sequence'].next_by_code('industry360.vacancy.request') or '/',
                        state='draft', requested_by_id=self.env.uid)
        return super().create(vals_list)

    def write(self, vals):
        if not self.env.context.get(CTX):
            if {'state', 'approver_id', 'decided_on', 'requested_by_id'} & set(vals):
                raise UserError(_('Use the approval buttons.'))
            if {'job_id', 'department_id', 'headcount', 'company_id'} & set(vals) and \
                    self.filtered(lambda r: r.state not in ('draft', 'requested', 'rejected')):
                raise UserError(_('An approved vacancy does not change: cancel it and make a new request.'))
        return super().write(vals)

    def _set(self, **vals):
        return self.sudo().with_context(**{CTX: True}).write(vals)

    def action_request(self):
        for request in self.filtered(lambda r: r.state in ('draft', 'rejected')):
            request._set(state='requested', requested_by_id=self.env.uid, approver_id=False, decided_on=False)
            approver = self.env.ref(HR_MANAGER).sudo().all_user_ids.filtered(
                lambda u: u.active and not u.share and u.id != 1 and u != self.env.user
                and request.company_id in u.company_ids)[:1]
            if approver:
                activity_for(request.sudo(), approver, T_SUMMARY, T_NOTE, job=request.job_id.name,
                             count=request.headcount, department=request.department_id.name, who=self.env.user.name,
                             reason=request.reason)
        return True

    def _decide(self, state):
        if not self.env.user.has_group(HR_MANAGER):
            raise AccessError(_('Only the HR manager decides on vacancies.'))
        for request in self:
            if request.state != 'requested':
                raise UserError(_('%s is not waiting for an approval.', request.name))
            if self.env.user in (request.requested_by_id, request.create_uid):
                raise UserError(_('The person who asked for %s cannot approve it.', request.name))
            if state == 'rejected' and not request.decision_note:
                raise UserError(_('Write the reason in the decision note.'))
            request._set(state=state, approver_id=self.env.uid, decided_on=fields.Datetime.now())
            request.activity_ids.filtered('automated').unlink()
            if state == 'approved':
                job = request.job_id.sudo()
                job.write({'no_of_recruitment': job.no_of_recruitment + request.headcount, 'active': True})
        return True

    def action_approve(self):
        return self._decide('approved')

    def action_reject(self):
        return self._decide('rejected')

    def action_cancel(self):
        if not self.env.user.has_group(HR_MANAGER) and self.filtered(lambda r: r.requested_by_id != self.env.user):
            raise AccessError(_('Only the HR manager cancels the vacancy of another person.'))
        for request in self.filtered(lambda r: r.state not in ('filled', 'cancel')):
            if request.state == 'approved':
                job = request.job_id.sudo()
                left = request.headcount - request.hired_count
                job.no_of_recruitment = max(0, job.no_of_recruitment - left)
            request._set(state='cancel')
        return True


class HrApplicant(models.Model):
    _inherit = 'hr.applicant'

    i360_vacancy_id = fields.Many2one('industry360.vacancy.request', string='Approved Vacancy', readonly=True,
                                      copy=False, index='btree_not_null')

    def create_employee_from_applicant(self):
        self.ensure_one()
        company = self.company_id or self.job_id.company_id or self.env.company
        vacancy = self.i360_vacancy_id
        if not vacancy and company.sudo().i360_vacancy_approval:
            vacancy = self.env['industry360.vacancy.request'].sudo().search(
                [('job_id', '=', self.job_id.id), ('state', '=', 'approved'), ('company_id', '=', company.id)],
                order='id', limit=1) if self.job_id else vacancy
            if not vacancy:
                raise UserError(_('%s has no approved vacancy. Request one and get it approved before hiring.',
                                  self.job_id.name or _('This position')))
        action = super().create_employee_from_applicant()
        if vacancy and not self.i360_vacancy_id:
            self.sudo().i360_vacancy_id = vacancy.id
            if vacancy.hired_count >= vacancy.headcount:
                vacancy._set(state='filled')
        return action
