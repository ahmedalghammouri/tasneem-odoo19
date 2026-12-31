from odoo import _, api, fields, models
from odoo.exceptions import AccessError, UserError

from .res_company import FINANCE_MANAGER_GROUP

LOCKS = [('fiscalyear_lock_date', 'All Entries'), ('tax_lock_date', 'Tax Return'), ('sale_lock_date', 'Sales'),
         ('purchase_lock_date', 'Purchases'), ('hard_lock_date', 'Final Lock (cannot be reopened)')]


class PeriodLockLog(models.Model):
    _name = 'industry360.period.lock.log'
    _description = 'Period Lock Log'
    _order = 'id desc'

    company_id = fields.Many2one('res.company', string='Company', required=True, readonly=True, index=True)
    lock_field = fields.Selection(LOCKS, string='Locked', required=True, readonly=True)
    action = fields.Selection([('lock', 'Locked'), ('reopen', 'Reopened'), ('exception', 'Temporary Exception')],
                              string='Action', required=True, readonly=True)
    old_date = fields.Date(string='Before', readonly=True)
    new_date = fields.Date(string='After', readonly=True)
    reason = fields.Char(string='Reason', required=True, readonly=True)
    user_id = fields.Many2one('res.users', string='By', required=True, readonly=True)

    def unlink(self):
        raise UserError(_('The period lock log cannot be deleted.'))


class AccountLockException(models.Model):
    _inherit = 'account.lock_exception'

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if not (vals.get('reason') or '').strip():
                raise UserError(_('An exception to a locked period needs a reason.'))
        records = super().create(vals_list)
        self.env['industry360.period.lock.log'].sudo().create([{
            'company_id': rec.company_id.id, 'lock_field': rec.lock_date_field, 'action': 'exception',
            'old_date': rec.company_id[rec.lock_date_field], 'new_date': rec.lock_date, 'reason': rec.reason,
            'user_id': self.env.uid} for rec in records if rec.lock_date_field])
        return records


class PeriodLockWizard(models.TransientModel):
    _name = 'industry360.period.lock.wizard'
    _description = 'Lock or Reopen a Period'

    company_id = fields.Many2one('res.company', string='Company', required=True, default=lambda self: self.env.company)
    lock_field = fields.Selection(LOCKS, string='What to Lock', required=True, default='fiscalyear_lock_date')
    current_date = fields.Date(string='Locked Until', compute='_compute_current_date')
    new_date = fields.Date(string='Lock Until', help='Nothing dated on or before this day can be posted or changed. '
                                                     'Empty: no lock.')
    reason = fields.Char(string='Reason', required=True)

    @api.depends('company_id', 'lock_field')
    def _compute_current_date(self):
        for wizard in self:
            wizard.current_date = wizard.company_id[wizard.lock_field] if wizard.lock_field else False

    def action_apply(self):
        self.ensure_one()
        if not self.env.user.has_group(FINANCE_MANAGER_GROUP):
            raise AccessError(_('Only the finance manager can lock or reopen a period.'))
        if not (self.reason or '').strip():
            raise UserError(_('Please give a reason.'))
        self.company_id.sudo().with_context(i360_lock_reason=self.reason).write({self.lock_field: self.new_date})
        return {'type': 'ir.actions.act_window_close'}
