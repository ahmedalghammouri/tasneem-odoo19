"""Two-person approval shared by payments, customer credit notes and manual journal entries (T-231, T-232).

The preparer asks for approval, another user holding the approver group decides. The approval covers what was
approved: when the amount, partner, bank or accounts change afterwards, it no longer counts.
"""
from odoo import _, fields, models
from odoo.exceptions import AccessError, UserError

from odoo.tools.translate import LazyTranslate

from odoo.addons.industry360_vehicle_deals.models.i18n import activity_for

_lt = LazyTranslate('odoo.addons.industry360_finance_controls')

APPROVAL_CTX = 'i360_finance_approval'
STATES = [('none', 'Not Requested'), ('requested', 'Waiting for Approval'), ('approved', 'Approved'),
          ('rejected', 'Rejected')]
T_SUMMARY = _lt('Approve %(document)s')
T_NOTE = _lt('Prepared by %(who)s: %(document)s, %(amount)s.')


class FinanceApprovalMixin(models.AbstractModel):
    _name = 'industry360.finance.approval.mixin'
    _description = 'Two-person Finance Approval'

    i360_fin_state = fields.Selection(STATES, string='Finance Approval', default='none', readonly=True, copy=False,
                                      index=True)
    i360_fin_requested_by_id = fields.Many2one('res.users', string='Approval Requested by', readonly=True, copy=False)
    i360_fin_requested_on = fields.Datetime(string='Approval Requested on', readonly=True, copy=False)
    i360_fin_approver_id = fields.Many2one('res.users', string='Decided by', readonly=True, copy=False)
    i360_fin_decided_on = fields.Datetime(string='Decided on', readonly=True, copy=False)
    i360_fin_reason = fields.Char(string='Rejection Reason', readonly=True, copy=False)
    i360_fin_key = fields.Char(readonly=True, copy=False)
    i360_fin_required = fields.Boolean(string='Approval Needed', compute='_compute_i360_fin_required')
    i360_fin_can_decide = fields.Boolean(compute='_compute_i360_fin_required')

    # -- to implement ---------------------------------------------------------------------------
    def _i360_fin_needs_approval(self):
        """True when this document may not be posted without an approval."""
        return False

    def _i360_fin_group(self):
        raise NotImplementedError

    def _i360_fin_current_key(self):
        raise NotImplementedError

    def _i360_fin_amount(self):
        raise NotImplementedError

    def _i360_fin_is_draft(self):
        self.ensure_one()
        return self.state == 'draft'

    # -- engine -----------------------------------------------------------------------------------
    def _compute_i360_fin_required(self):
        user = self.env.user
        for record in self:
            record.i360_fin_required = record._i360_fin_is_draft() and record._i360_fin_needs_approval()
            record.i360_fin_can_decide = (record.i360_fin_state == 'requested' and user.has_group(record._i360_fin_group())
                                          and user not in record._i360_fin_preparers())

    def _i360_fin_preparers(self):
        """Who prepared or asked: none of them can approve."""
        self.ensure_one()
        return (self.i360_fin_requested_by_id | self.create_uid).filtered(lambda u: u.id != 1)

    def _i360_fin_covered(self):
        self.ensure_one()
        return self.i360_fin_state == 'approved' and self.i360_fin_key == self._i360_fin_current_key()

    def _i360_fin_write(self, vals):
        return self.sudo().with_context(**{APPROVAL_CTX: True}).write(vals)

    def write(self, vals):
        if not self.env.context.get(APPROVAL_CTX) and any(
                key.startswith('i360_fin_') and key in self._fields for key in vals):
            raise UserError(_('Use the approval buttons.'))
        return super().write(vals)

    def _i360_fin_check(self):
        """Refuse to post what needs an approval and has none that covers its current content."""
        for record in self:
            if not record._i360_fin_needs_approval() or record._i360_fin_covered():
                continue
            if record.i360_fin_state == 'approved':
                record._i360_fin_write({'i360_fin_state': 'none', 'i360_fin_key': False})
            raise UserError(_('%(document)s needs the approval of a second person before it is posted. '
                              'Use "Request Approval".', document=record.display_name))

    def _i360_fin_approvers(self):
        self.ensure_one()
        return self.env.ref(self._i360_fin_group()).sudo().all_user_ids.filtered(
            lambda u: u.active and not u.share and u.id != 1 and self.company_id in u.company_ids
            and u not in self._i360_fin_preparers() and u != self.env.user)

    def action_i360_fin_request(self):
        for record in self:
            if not record._i360_fin_is_draft() or not record._i360_fin_needs_approval():
                raise UserError(_('%s does not need an approval.', record.display_name))
            if record.i360_fin_state == 'requested' and record.i360_fin_key == record._i360_fin_current_key():
                continue
            record._i360_fin_write({
                'i360_fin_state': 'requested', 'i360_fin_requested_by_id': self.env.user.id,
                'i360_fin_requested_on': fields.Datetime.now(), 'i360_fin_approver_id': False,
                'i360_fin_decided_on': False, 'i360_fin_reason': False,
                'i360_fin_key': record._i360_fin_current_key()})
            approver = record._i360_fin_approvers()[:1]
            if approver:
                activity_for(record.sudo(), approver, T_SUMMARY, T_NOTE, document=record.display_name,
                             who=self.env.user.name, amount=record._i360_fin_amount())
            record.sudo().message_post(body=_('Approval requested by %(user)s: %(amount)s.', user=self.env.user.name,
                                              amount=record._i360_fin_amount()))
        return True

    def _i360_fin_check_decider(self):
        self.ensure_one()
        user = self.env.user
        if not user.has_group(self._i360_fin_group()):
            raise AccessError(_('You are not allowed to approve this document.'))
        if self.i360_fin_state != 'requested':
            raise UserError(_('%s is not waiting for an approval.', self.display_name))
        if user in self._i360_fin_preparers():
            raise UserError(_('The person who prepared %s cannot approve it.', self.display_name))

    def _i360_fin_after_approval(self):
        """What happens once approved: nothing by default, the preparer or the approver posts it."""

    def action_i360_fin_approve(self):
        for record in self:
            record._i360_fin_check_decider()
            if record.i360_fin_key != record._i360_fin_current_key():
                raise UserError(_('%s changed after the request. Ask for the approval again.', record.display_name))
            record._i360_fin_write({'i360_fin_state': 'approved', 'i360_fin_approver_id': self.env.user.id,
                                    'i360_fin_decided_on': fields.Datetime.now()})
            record._i360_fin_close_activities()
            record.sudo().message_post(body=_('Approved by %(user)s: %(amount)s.', user=self.env.user.name,
                                              amount=record._i360_fin_amount()))
            record._i360_fin_after_approval()
        return True

    def action_i360_fin_reject(self, reason=None):
        reason = (reason or '').strip()
        if not reason:
            return {'type': 'ir.actions.act_window', 'name': _('Reject'), 'view_mode': 'form', 'target': 'new',
                    'res_model': 'industry360.finance.reject.wizard',
                    'context': {'default_res_model': self._name, 'default_res_ids': ','.join(map(str, self.ids))}}
        for record in self:
            record._i360_fin_check_decider()
            record._i360_fin_write({'i360_fin_state': 'rejected', 'i360_fin_approver_id': self.env.user.id,
                                    'i360_fin_decided_on': fields.Datetime.now(), 'i360_fin_reason': reason})
            record._i360_fin_close_activities()
            record.sudo().message_post(body=_('Rejected by %(user)s: %(reason)s', user=self.env.user.name,
                                              reason=reason))
        return True

    def _i360_fin_close_activities(self):
        approvers = self.env.ref(self._i360_fin_group()).sudo().all_user_ids
        self.sudo().activity_ids.filtered(lambda a: a.user_id in approvers and a.automated).unlink()


class FinanceRejectWizard(models.TransientModel):
    _name = 'industry360.finance.reject.wizard'
    _description = 'Reject a Finance Document'

    res_model = fields.Char(required=True)
    res_ids = fields.Char(required=True)
    reason = fields.Char(string='Reason', required=True)

    def action_confirm(self):
        self.ensure_one()
        if self.res_model not in ('account.payment', 'account.move'):
            raise UserError(_('Nothing to reject.'))
        self.env[self.res_model].browse([int(i) for i in self.res_ids.split(',')]).action_i360_fin_reject(self.reason)
        return {'type': 'ir.actions.act_window_close'}
