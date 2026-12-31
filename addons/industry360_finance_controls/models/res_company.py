from odoo import _, fields, models
from odoo.exceptions import AccessError, UserError

FINANCE_MANAGER_GROUP = 'account.group_account_manager'
LOCK_FIELDS = ('fiscalyear_lock_date', 'tax_lock_date', 'sale_lock_date', 'purchase_lock_date', 'hard_lock_date')


class ResCompany(models.Model):
    _inherit = 'res.company'

    i360_payment_approval = fields.Boolean(
        string='Payments Need a Second Person',
        help='Vendor payments and customer refunds are prepared by one person and approved by another.')
    i360_credit_note_approval = fields.Boolean(
        string='Credit Notes Need a Second Person',
        help='A customer credit note refers to its invoice and is approved by a second person, unless it carries out an '
             'approved vehicle return, cancellation or deposit refund.')
    i360_entry_approval = fields.Boolean(
        string='Manual Entries Need a Second Person',
        help='A journal entry written by hand is approved by a second person before it is posted.')

    def write(self, vals):
        """Every change of a lock date is logged; moving one back needs a reason (T-231)."""
        changed = [name for name in LOCK_FIELDS if name in vals]
        if not changed:
            return super().write(vals)
        reason = (self.env.context.get('i360_lock_reason') or '').strip()
        rows = []
        for company in self:
            for name in changed:
                old, new = company[name], fields.Date.to_date(vals[name])
                if old == new:
                    continue
                backwards = bool(old) and (not new or new < old)
                if backwards and not reason:
                    raise UserError(_('Reopening a period needs a reason. Use Accounting > Lock or Reopen a Period.'))
                if self.env.uid != 1 and not self.env.user.has_group(FINANCE_MANAGER_GROUP):
                    raise AccessError(_('Only the finance manager can lock or reopen a period.'))
                rows.append({'company_id': company.id, 'lock_field': name, 'old_date': old, 'new_date': new,
                             'reason': reason or _('Locked without a note'), 'user_id': self.env.uid,
                             'action': 'reopen' if backwards else 'lock'})
        res = super().write(vals)
        self.env['industry360.period.lock.log'].sudo().create(rows)
        return res


class ResConfigSettings(models.TransientModel):
    _inherit = 'res.config.settings'

    i360_payment_approval = fields.Boolean(related='company_id.i360_payment_approval', readonly=False)
    i360_credit_note_approval = fields.Boolean(related='company_id.i360_credit_note_approval', readonly=False)
    i360_entry_approval = fields.Boolean(related='company_id.i360_entry_approval', readonly=False)
