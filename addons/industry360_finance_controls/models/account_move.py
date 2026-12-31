from odoo import _, models
from odoo.exceptions import UserError

GROUP = 'industry360_finance_controls.group_entry_approver'
# Entries written by another process have their own control: assets, payroll, tax closing, expenses, loans...
SYSTEM_LINKS = ('asset_id', 'payslip_ids', 'payslip_run_id', 'closing_return_id', 'statement_line_id', 'origin_payment_id',
                'tax_cash_basis_rec_id', 'expense_ids', 'loan_line_id', 'auto_post_origin_id', 'i360_vm_retain_deposit_id',
                'deferred_original_move_ids', 'stock_move_ids')


class AccountMove(models.Model):
    _name = 'account.move'
    _inherit = ['account.move', 'industry360.finance.approval.mixin']

    def _i360_fin_group(self):
        return GROUP

    def _i360_fin_current_key(self):
        self.ensure_one()
        lines = sorted('%s:%s:%.2f' % (l.account_id.id, l.partner_id.id, l.balance) for l in self.line_ids)
        return '|'.join([str(self.partner_id.id), str(self.date or ''), '%.2f' % self.amount_total] + lines)

    def _i360_fin_amount(self):
        return '%s, %s' % (self.currency_id.format(self.amount_total), self.partner_id.display_name or self.ref or '-')

    def _i360_is_customer_credit_note(self):
        """Credit notes of the company's own customers: not inter-branch, not received from DMS (already checked
        against the DMS totals)."""
        self.ensure_one()
        return (self.move_type == 'out_refund' and self.env.uid != 1
                and not ('i360_inter_branch' in self.journal_id._fields and self.journal_id.i360_inter_branch)
                and not ('i360_dms_invoice_no' in self._fields and self.i360_dms_invoice_no))

    def _i360_credit_note_decided(self):
        """The credit note carries out a decision already approved: deposit refund, vehicle return, cancellation."""
        self.ensure_one()
        if self.env['industry360.vehicle.deposit'].sudo().search_count(
                [('refund_credit_note_id', '=', self.id)], limit=1):
            return True
        orders = self.sudo().invoice_line_ids.sale_line_ids.order_id
        if not orders:
            return False
        if all(order.i360_cancel_state == 'approved' for order in orders):
            return True
        returned = self.env['industry360.vehicle.return'].sudo().search(
            [('sale_order_id', 'in', orders.ids), ('state', 'in', ('approved', 'done'))]).sale_order_id
        return returned == orders

    def _i360_is_manual_entry(self):
        self.ensure_one()
        return (self.move_type == 'entry' and self.journal_id.type == 'general' and self.env.uid != 1
                and not any(name in self._fields and self.sudo()[name] for name in SYSTEM_LINKS))

    def _i360_fin_needs_approval(self):
        self.ensure_one()
        company = self.company_id.sudo()
        if self.move_type == 'out_refund':
            return (company.i360_credit_note_approval and self._i360_is_customer_credit_note()
                    and not self._i360_credit_note_decided())
        return company.i360_entry_approval and self._i360_is_manual_entry()

    def _post(self, soft=True):
        for move in self.filtered(lambda m: m.move_type == 'out_refund' and m.company_id.sudo().i360_credit_note_approval):
            if move._i360_is_customer_credit_note() and not move.reversed_entry_id:
                raise UserError(_('A credit note always refers to its invoice. Open the invoice and use "Credit Note".'))
            move._i360_fin_check()
        return super()._post(soft=soft)

    def action_post(self):
        self.filtered(lambda m: m.move_type == 'entry')._i360_fin_check()
        return super().action_post()


class ValidateAccountMove(models.TransientModel):
    _inherit = 'validate.account.move'

    def validate_move(self):
        self.move_ids.filtered(lambda m: m.move_type == 'entry')._i360_fin_check()
        return super().validate_move()


class AccountMoveLine(models.Model):
    _inherit = 'account.move.line'

    def _i360_late_vin_cost(self, invoice):
        """A landed cost that arrived between the invoice and the delivery left the stock account with its own
        entry; the vehicle comes back at the full cost, so the credit note takes that part back too."""
        lots = self.sale_line_ids.i360_reservation_ids.lot_id
        stock = self.product_id.product_tmpl_id.with_company(self.company_id).get_product_accounts()['stock_valuation']
        entries = self.env['stock.landed.cost'].search([
            ('company_id', '=', self.company_id.id), ('i360_late_move_id', '>', invoice.id)]).i360_late_move_id
        late = entries.line_ids.filtered(
            lambda l: l.parent_state == 'posted' and l.credit and l.account_id == stock
            and any(l.name.endswith(lot.name) for lot in lots))
        return sum(late.mapped('credit')) / (len(lots) or 1)
