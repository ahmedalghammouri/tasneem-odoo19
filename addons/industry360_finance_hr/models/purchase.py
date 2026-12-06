from odoo import _, api, fields, models
from odoo.exceptions import AccessError, UserError

from .res_company import ACCOUNTANT_GROUP


class PurchaseOrder(models.Model):
    _inherit = 'purchase.order'

    i360_prepayment_ids = fields.One2many('account.payment', 'i360_purchase_order_id', string='Supplier Prepayments')
    i360_prepaid = fields.Monetary(string='Prepaid', compute='_compute_i360_prepaid', currency_field='currency_id')
    i360_prepaid_open = fields.Monetary(string='Prepayment not yet applied', compute='_compute_i360_prepaid',
                                        currency_field='currency_id')
    i360_balance = fields.Monetary(string='Balance after Prepayments', compute='_compute_i360_prepaid',
                                   currency_field='currency_id')
    i360_prepayment_count = fields.Integer(compute='_compute_i360_prepaid')

    @api.depends('i360_prepayment_ids.state', 'i360_prepayment_ids.amount', 'amount_total')
    def _compute_i360_prepaid(self):
        for order in self:
            payments = order.i360_prepayment_ids.filtered(lambda p: p.state in ('in_process', 'paid'))
            order.i360_prepaid = sum(payments.mapped('amount'))
            order.i360_prepaid_open = sum(payments.mapped('i360_prepayment_open'))
            order.i360_balance = order.amount_total - order.i360_prepaid
            order.i360_prepayment_count = len(order.i360_prepayment_ids)

    def action_i360_register_prepayment(self):
        """A purchase user prepares a draft outbound vendor payment linked to the PO, in the company's own bank
        journal; an accountant posts it. Odoo's own payment; no new accounting treatment."""
        self.ensure_one()
        if self.state not in ('purchase', 'done'):
            raise UserError(_('Confirm the purchase order before registering a supplier prepayment.'))
        journal = self.env['account.journal'].sudo().search(
            [('company_id', '=', self.company_id.id), ('type', '=', 'bank')], order='sequence, id', limit=1)
        if not journal:
            raise UserError(_('Branch %s has no bank journal.', self.company_id.name))
        # The payment must carry a journal entry (as deposits do) so it can be reconciled with the bill.
        payment = self.env['account.payment'].sudo().with_company(self.company_id).with_context(
            force_payment_move=True).create({
            'payment_type': 'outbound', 'partner_type': 'supplier', 'partner_id': self.partner_id.id,
            'amount': max(self.amount_total - self.i360_prepaid, 0.0), 'currency_id': self.currency_id.id,
            'journal_id': journal.id, 'company_id': self.company_id.id, 'i360_purchase_order_id': self.id,
            'memo': _('Prepayment %s', self.name)})
        return {'type': 'ir.actions.act_window', 'name': _('Supplier Prepayment'), 'res_model': 'account.payment',
                'res_id': payment.id, 'view_mode': 'form', 'target': 'current',
                'context': {'force_payment_move': True}}

    def action_i360_view_prepayments(self):
        self.ensure_one()
        return {'type': 'ir.actions.act_window', 'name': _('Supplier Prepayments'), 'res_model': 'account.payment',
                'view_mode': 'list,form', 'domain': [('i360_purchase_order_id', '=', self.id)]}


class AccountPayment(models.Model):
    _inherit = 'account.payment'

    i360_purchase_order_id = fields.Many2one('purchase.order', string='Purchase Order (prepayment)',
                                             index='btree_not_null', copy=False, check_company=True)
    i360_prepayment_open = fields.Monetary(string='Not yet applied', compute='_compute_i360_prepayment_open',
                                           currency_field='currency_id')
    i360_prepayment_age = fields.Integer(string='Age (days)', compute='_compute_i360_prepayment_open')

    def write(self, vals):
        # Keep the journal entry in step when the draft amount is edited.
        if self.filtered('i360_purchase_order_id'):
            self = self.with_context(force_payment_move=True)
        return super(AccountPayment, self).write(vals)

    def _compute_i360_prepayment_open(self):
        today = fields.Date.context_today(self)
        for payment in self:
            lines = payment.move_id.line_ids.filtered(lambda l: l.account_id.account_type == 'liability_payable')
            payment.i360_prepayment_open = abs(sum(lines.mapped('amount_residual_currency'))) if lines else 0.0
            payment.i360_prepayment_age = (today - payment.date).days if payment.date else 0

    def action_post(self):
        prepayments = self.filtered('i360_purchase_order_id')
        if prepayments and not self.env.su and not self.env.user.has_group(ACCOUNTANT_GROUP):
            raise AccessError(_('Only an accountant can post a supplier prepayment.'))
        res = super(AccountPayment, self.with_context(force_payment_move=True) if prepayments else self).action_post()
        # A bill already posted for the PO takes the prepayment at once.
        for payment in prepayments:
            bills = payment.i360_purchase_order_id.invoice_ids.filtered(
                lambda m: m.move_type == 'in_invoice' and m.state == 'posted' and m.payment_state not in ('paid', 'in_payment'))
            bills._i360_apply_prepayments()
        return res


class AccountMove(models.Model):
    _inherit = 'account.move'

    def _i360_apply_prepayments(self):
        """PUR-04: posted prepayments of the bill's purchase orders are reconciled with the bill, as deposits are
        applied to customer invoices; a partial bill takes only what it needs, the rest stays open."""
        for bill in self.filtered(lambda m: m.move_type == 'in_invoice' and m.state == 'posted'):
            orders = bill.invoice_line_ids.purchase_line_id.order_id
            payments = orders.i360_prepayment_ids.filtered(lambda p: p.state in ('in_process', 'paid') and p.move_id)
            for payment in payments.sorted('date'):
                if bill.payment_state in ('paid', 'in_payment', 'reversed'):
                    break
                lines = payment.move_id.line_ids.filtered(
                    lambda l: l.account_id.account_type == 'liability_payable' and not l.reconciled and l.balance > 0
                    and l.account_id in bill.line_ids.account_id)
                for line in lines:
                    bill.js_assign_outstanding_line(line.id)
        return True

    def _post(self, soft=True):
        posted = super()._post(soft=soft)
        bills = posted.filtered(lambda m: m.move_type == 'in_invoice')
        if bills:
            bills.sudo()._i360_apply_prepayments()
        return posted
