from odoo import _, models

GROUP = 'industry360_finance_controls.group_payment_approver'


class AccountPayment(models.Model):
    _name = 'account.payment'
    _inherit = ['account.payment', 'industry360.finance.approval.mixin']

    def _i360_fin_group(self):
        return GROUP

    def _i360_fin_needs_approval(self):
        """Money leaving the company (supplier payments and customer refunds). Automatic jobs (OdooBot) and deposit
        refunds, already decided by a Vehicle Manager, are not asked twice."""
        self.ensure_one()
        return (self.payment_type == 'outbound' and self.company_id.sudo().i360_payment_approval
                and self.env.uid != 1 and not self.i360_vm_refund_deposit_id)

    def _i360_fin_current_key(self):
        self.ensure_one()
        return '|'.join(str(v) for v in (
            '%.2f' % self.amount, self.currency_id.id, self.partner_id.id, self.journal_id.id,
            self.partner_bank_id.id, self.payment_method_line_id.id))

    def _i360_fin_amount(self):
        return '%s, %s' % (self.currency_id.format(self.amount), self.partner_id.display_name or '-')

    def _i360_fin_after_approval(self):
        """Approving is the last step: the payment is confirmed and settles the bills it was prepared for."""
        for payment in self.filtered(lambda p: p._i360_fin_is_draft()):
            payment.action_post()
            payable = payment.move_id.line_ids.filtered(
                lambda l: l.account_id.account_type in ('asset_receivable', 'liability_payable') and not l.reconciled)
            for account in payable.account_id:
                bills = payment.invoice_ids.line_ids.filtered(
                    lambda l: l.account_id == account and not l.reconciled and l.parent_state == 'posted')
                if bills:
                    (payable.filtered(lambda l: l.account_id == account) | bills).reconcile()

    def action_post(self):
        self._i360_fin_check()
        return super().action_post()

    def write(self, vals):
        waiting = self.filtered(lambda p: p.i360_fin_state in ('requested', 'approved') and p._i360_fin_is_draft())
        keys = {p: p._i360_fin_current_key() for p in waiting}
        res = super().write(vals)
        for payment, key in keys.items():
            if payment._i360_fin_is_draft() and payment._i360_fin_current_key() != key:
                payment._i360_fin_write({'i360_fin_state': 'none', 'i360_fin_key': False})
                payment._i360_fin_close_activities()
                payment.sudo().message_post(body=_('The payment changed: it needs the approval again.'))
        return res


class AccountPaymentRegister(models.TransientModel):
    _inherit = 'account.payment.register'

    def _post_payments(self, to_process, edit_mode=False):
        """From a bill, "Pay" prepares the payment; it stays a draft until it is approved."""
        held = [v for v in to_process if v['payment']._i360_fin_needs_approval()]
        if held:
            for vals in held:
                # The wizard may mark a payment "in process" while its entry is still a draft.
                vals['payment']._i360_fin_write({'state': 'draft'})
                vals['payment'].action_i360_fin_request()
            to_process = [v for v in to_process if v not in held]
            if not to_process:
                return None
        return super()._post_payments(to_process, edit_mode=edit_mode)

