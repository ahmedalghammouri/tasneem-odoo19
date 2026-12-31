from odoo import _, api, fields, models
from odoo.exceptions import UserError

OPERATIONS = [
    ('disc_approve', 'Approve Discount'),
    ('disc_reject', 'Reject Discount'),
    ('handover_override', 'Override Handover Checklist'),
    ('tradein_reject', 'Reject Trade-in'),
    ('deal_cancel', 'Cancel Deal'),
    ('cancel_reject', 'Reject Cancellation'),
    ('dup_allow', 'Allow a Second Quotation'),
    ('return_reject', 'Reject Return'),
]


class DealReasonWizard(models.TransientModel):
    _name = 'industry360.deal.reason.wizard'
    _description = 'Deal Decision with a Reason'

    res_model = fields.Char(required=True)
    res_id = fields.Integer(required=True)
    operation = fields.Selection(OPERATIONS, required=True)
    reason = fields.Text(string='Reason', required=True)
    summary = fields.Text(string='Summary', compute='_compute_summary')

    @api.depends('res_model', 'res_id', 'operation')
    def _compute_summary(self):
        for wizard in self:
            record = wizard._record()
            summary = ''
            if wizard.res_model == 'sale.order' and record:
                fmt = record.currency_id.format
                if wizard.operation in ('disc_approve', 'disc_reject'):
                    summary = _('Discount %(amount)s (%(pct)s%%) of list price %(list)s. Approval needed: %(level)s.',
                                amount=fmt(record.i360_disc_amount), pct=record.i360_disc_pct,
                                list=fmt(record.i360_list_total),
                                level=dict(record._fields['i360_disc_level_required']._description_selection(
                                    self.env)).get(record.i360_disc_level_required, ''))
                elif wizard.operation == 'handover_override':
                    summary = '\n'.join(record._i360_handover_gate_errors()) or _('Nothing is open.')
            wizard.summary = summary

    def _record(self):
        self.ensure_one()
        if not self.res_model or not self.res_id:
            return False
        return self.env[self.res_model].browse(self.res_id).exists()

    def action_confirm(self):
        self.ensure_one()
        record = self._record()
        if not record:
            raise UserError(_('The record no longer exists.'))
        operation = self.operation
        if operation == 'disc_approve':
            record.action_i360_approve_discount(self.reason)
        elif operation == 'disc_reject':
            record.action_i360_reject_discount(self.reason)
        elif operation == 'handover_override':
            record.action_i360_override_handover_checklist(self.reason)
        elif operation in ('tradein_reject', 'return_reject'):
            record.action_reject(self.reason)
        elif operation == 'deal_cancel':
            record.action_i360_cancel_deal(self.reason)
        elif operation == 'cancel_reject':
            record.action_i360_reject_cancel(self.reason)
        elif operation == 'dup_allow':
            record.action_i360_allow_second_quotation(self.reason)
        return {'type': 'ir.actions.act_window_close'}
