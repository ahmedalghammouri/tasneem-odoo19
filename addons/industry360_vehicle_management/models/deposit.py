"""Vehicle deposits (العربون) as their own document over standard accounting documents.

Mode A (advance): the receipt is an inbound customer payment (no VAT) applied to the
order's invoice by reconciliation. Mode B (down-payment invoice): the receipt is Odoo's
standard fixed down-payment invoice (order taxes, branch journal) paid by the payment;
the final invoice deducts it through the standard down-payment line.
Refunds and retentions create DRAFT documents for the accountant; nothing is posted here
except the receipt itself.
"""
from datetime import timedelta

from odoo import SUPERUSER_ID, Command, _, api, fields, models
from odoo.exceptions import AccessError, UserError, ValidationError

from odoo.tools.translate import LazyGettext, LazyTranslate

from odoo.addons.industry360_automotive.models.stock_lot import MANAGER_GROUP

_lt = LazyTranslate(__name__)
T_DECISION_SUMMARY = _lt('Deposit decision needed')
T_DECISION_NOTE = _lt('%(why)s Decide for deposit %(deposit)s (%(amount)s): extend the reservation, transfer, refund or retain.')
T_EXCESS_SUMMARY = _lt('Deposit excess: refund or apply')
T_EXCESS_NOTE = _lt('Deposit %(deposit)s exceeds the invoice: %(amount)s remain open. Refund the excess or apply it.')
T_EXPIRING_SUMMARY = _lt('Reservation with deposit expires soon')
T_EXPIRING_NOTE = _lt('Reservation %(res)s expires on %(date)s and has deposit %(deposit)s: extend it, or decide on the deposit.')
T_WHY_CANCELLED = _lt('The order was cancelled.')
T_WHY_CANCELLED_BEFORE = _lt('The order was cancelled before v0.6.0.')
T_WHY_EXPIRED = _lt('The reservation expired and the vehicle is available again.')
T_WHY_REVERSED = _lt('The order invoice was reversed by credit note %(note)s.')
T_RECEIVED = _lt('Deposit received by %(user)s (%(mode)s).')

CASHIER_GROUP = 'industry360_vehicle_management.group_vehicle_cashier'
ACCOUNTANT_GROUP = 'account.group_account_invoice'
DEPOSIT_CTX = 'i360_vm_deposit_engine'  # set only by the deposit's own methods

DEPOSIT_STATES = [
    ('draft', 'Draft'),
    ('received', 'Received'),
    ('partial', 'Partially Applied'),
    ('applied', 'Applied'),
    ('decision', 'Decision Needed'),
    ('refund_approved', 'Refund Approved'),
    ('refunded', 'Refunded'),
    ('retain_approved', 'Retain Approved'),
    ('retained', 'Retained'),
    ('transferred', 'Transferred'),
    ('cancelled', 'Cancelled'),
]
OPEN_STATES = ('received', 'partial')
PAYMENT_METHODS = [
    ('cash', 'Cash'),
    ('card', 'Card / mada'),
    ('transfer', 'Bank Transfer'),
    ('cheque', 'Cheque'),
]
MODES = [
    ('advance', 'Advance payment (no VAT)'),
    ('downpayment', 'Down-payment tax invoice'),
]
PROTECTED_FIELDS = {'sale_order_id', 'reservation_id', 'partner_id', 'company_id', 'amount', 'journal_id',
                    'payment_id', 'invoice_id', 'mode'}


class ResCompany(models.Model):
    _inherit = 'res.company'

    i360_dep_mode = fields.Selection(
        MODES, string='Deposit Accounting', default='advance', required=True,
        help='Pending the accountant\'s decision (FR-06).')
    i360_dep_required = fields.Boolean(string='Deposit Required to Reserve')
    i360_dep_min_amount = fields.Monetary(string='Minimum Deposit', currency_field='currency_id')
    i360_dep_retained_account_id = fields.Many2one(
        'account.account', string='Retained Deposits Account',
        help='Income account for retained deposits. Pending the accountant\'s decision (FR-06).')


class ResConfigSettings(models.TransientModel):
    _inherit = 'res.config.settings'

    i360_dep_mode = fields.Selection(related='company_id.i360_dep_mode', readonly=False)
    i360_dep_required = fields.Boolean(related='company_id.i360_dep_required', readonly=False)
    i360_dep_min_amount = fields.Monetary(related='company_id.i360_dep_min_amount', readonly=False)
    i360_dep_retained_account_id = fields.Many2one(related='company_id.i360_dep_retained_account_id', readonly=False)


class VehicleDeposit(models.Model):
    _name = 'industry360.vehicle.deposit'
    _description = 'Vehicle Deposit'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _order = 'date desc, id desc'
    _check_company_auto = True

    name = fields.Char(string='Number', default='/', readonly=True, copy=False, index=True)
    sale_order_id = fields.Many2one(
        'sale.order', string='Sales Order', required=True, tracking=True, index=True, check_company=True,
        domain="[('state', '!=', 'cancel')]")
    partner_id = fields.Many2one('res.partner', string='Customer', required=True, tracking=True,
                                 compute='_compute_from_order', store=True, readonly=False, precompute=True)
    company_id = fields.Many2one('res.company', string='Branch', required=True, index=True,
                                 compute='_compute_from_order', store=True, readonly=False, precompute=True)
    reservation_id = fields.Many2one(
        'industry360.vehicle.reservation', string='Reservation', tracking=True,
        domain="[('sale_order_id', '=', sale_order_id)]",
        compute='_compute_from_order', store=True, readonly=False, precompute=True)
    lot_id = fields.Many2one('stock.lot', string='VIN', related='reservation_id.lot_id', store=True)
    currency_id = fields.Many2one(related='company_id.currency_id')
    amount = fields.Monetary(string='Amount', required=True, tracking=True)
    payment_method = fields.Selection(PAYMENT_METHODS, string='Payment Method', required=True, default='cash')
    journal_id = fields.Many2one(
        'account.journal', string='Journal', required=True, check_company=True,
        domain="[('type', 'in', ('bank', 'cash')), ('company_id', '=', company_id)]",
        compute='_compute_journal_id', store=True, readonly=False, precompute=True)
    reference = fields.Char(string='Reference', help='Card slip, transfer or cheque number.')
    received_by_id = fields.Many2one('res.users', string='Received by', default=lambda self: self.env.user)
    user_id = fields.Many2one('res.users', string='Salesperson', related='sale_order_id.user_id', store=True)
    date = fields.Date(string='Date', required=True, default=fields.Date.context_today)
    note = fields.Text(string='Notes')
    state = fields.Selection(DEPOSIT_STATES, string='Status', default='draft', required=True,
                             readonly=True, copy=False, tracking=True, index=True)
    mode = fields.Selection(MODES, string='Accounting', readonly=True, copy=False)
    payment_id = fields.Many2one('account.payment', string='Payment', readonly=True, copy=False)
    invoice_id = fields.Many2one('account.move', string='Down-payment Invoice', readonly=True, copy=False)
    move_ids = fields.Many2many('account.move', compute='_compute_move_ids', string='Journal Entries')
    amount_applied = fields.Monetary(string='Applied', readonly=True, copy=False)
    amount_refunded = fields.Monetary(string='Refunded', readonly=True, copy=False)
    amount_retained = fields.Monetary(string='Retained', readonly=True, copy=False)
    amount_open = fields.Monetary(string='Open', readonly=True, copy=False)
    # decision (refund / retain), approved by a Vehicle Manager
    decision_type = fields.Selection([('refund', 'Refund'), ('retain', 'Retain')], string='Decision',
                                     readonly=True, copy=False, tracking=True)
    decision_amount = fields.Monetary(string='Decision Amount', readonly=True, copy=False)
    decision_reason = fields.Text(string='Decision Reason', readonly=True, copy=False)
    decision_user_id = fields.Many2one('res.users', string='Approved by', readonly=True, copy=False)
    decision_date = fields.Datetime(string='Approved on', readonly=True, copy=False)
    refund_payment_id = fields.Many2one('account.payment', string='Refund Payment', readonly=True, copy=False)
    refund_credit_note_id = fields.Many2one('account.move', string='Refund Credit Note', readonly=True, copy=False)
    retain_move_id = fields.Many2one('account.move', string='Retention Entry', readonly=True, copy=False)
    transferred_to_id = fields.Many2one('industry360.vehicle.deposit', string='Transferred to', readonly=True, copy=False)
    transferred_from_id = fields.Many2one('industry360.vehicle.deposit', string='Transferred from', readonly=True, copy=False)
    reservation_expiry = fields.Datetime(related='reservation_id.date_expiry', string='Reservation Valid Until')

    _positive_amount = models.Constraint('CHECK(amount > 0)', 'The deposit amount must be positive.')

    # ------------------------------------------------------------------
    # Computes and constraints
    # ------------------------------------------------------------------
    @api.depends('sale_order_id')
    def _compute_from_order(self):
        for deposit in self:
            order = deposit.sale_order_id
            if not order:
                continue
            deposit.company_id = order.company_id
            deposit.partner_id = order.partner_invoice_id.commercial_partner_id or order.partner_id
            if not deposit.reservation_id or deposit.reservation_id.sale_order_id != order:
                reservations = order.i360_reservation_ids.sorted('id', reverse=True)
                # the live reservation, else the latest one (kept as history once the order is cancelled)
                deposit.reservation_id = reservations.filtered(lambda r: r.state in ('active', 'converted'))[:1] \
                    or reservations[:1]

    @api.depends('company_id', 'payment_method')
    def _compute_journal_id(self):
        for deposit in self:
            if deposit.journal_id and deposit.journal_id.company_id == deposit.company_id:
                continue
            types = ('cash', 'bank') if deposit.payment_method == 'cash' else ('bank', 'cash')
            journal = self.env['account.journal']
            for journal_type in types:
                journal = self.env['account.journal'].search([
                    ('company_id', '=', deposit.company_id.id), ('type', '=', journal_type)],
                    order='sequence, id', limit=1)
                if journal:
                    break
            deposit.journal_id = journal

    def _compute_move_ids(self):
        for deposit in self:
            deposit.move_ids = (deposit.payment_id.move_id | deposit.invoice_id | deposit.refund_payment_id.move_id
                                | deposit.refund_credit_note_id | deposit.retain_move_id)

    @api.constrains('company_id', 'sale_order_id', 'journal_id')
    def _check_branch(self):
        for deposit in self:
            if deposit.sale_order_id.company_id != deposit.company_id:
                raise ValidationError(_(
                    'Deposit %(deposit)s: the branch must be the branch of order %(order)s (%(company)s).',
                    deposit=deposit.name, order=deposit.sale_order_id.name,
                    company=deposit.sale_order_id.company_id.name))
            if deposit.journal_id.company_id != deposit.company_id:
                raise ValidationError(_(
                    'Deposit %(deposit)s: journal %(journal)s belongs to another branch. Use a cash or bank '
                    'journal of %(company)s.', deposit=deposit.name, journal=deposit.journal_id.display_name,
                    company=deposit.company_id.name))

    # ------------------------------------------------------------------
    # CRUD
    # ------------------------------------------------------------------
    @api.model
    def _i360_sequence(self, company):
        Sequence = self.env['ir.sequence'].sudo()
        sequence = Sequence.search([('code', '=', 'industry360.vehicle.deposit'), ('company_id', '=', company.id)],
                                   limit=1)
        if not sequence:
            warehouse = self.env['stock.warehouse'].sudo().search([('company_id', '=', company.id)], order='id', limit=1)
            code = (warehouse.code or str(company.id)).upper()
            sequence = Sequence.create({
                'name': f'Vehicle Deposits {company.name}', 'code': 'industry360.vehicle.deposit',
                'company_id': company.id, 'prefix': f'DEP/{code}/%(range_year)s/', 'padding': 4,
                'use_date_range': True,
            })
        return sequence

    @api.model_create_multi
    def create(self, vals_list):
        deposits = super().create(vals_list)
        for deposit in deposits:
            if deposit.name == '/':
                deposit.name = self._i360_sequence(deposit.company_id).with_company(deposit.company_id).next_by_id(
                    deposit.date)
        if not self.env.context.get(DEPOSIT_CTX) and any(d.state != 'draft' for d in deposits):
            raise UserError(_('A deposit is always created as a draft.'))
        return deposits

    def write(self, vals):
        if not self.env.context.get(DEPOSIT_CTX):
            if 'state' in vals:
                raise UserError(_('The status of a deposit changes only through its buttons.'))
            if PROTECTED_FIELDS & set(vals) and any(d.state != 'draft' for d in self):
                raise UserError(_(
                    'A received deposit cannot be moved to another order, vehicle, customer or amount. '
                    'Use "Transfer Deposit" (approved by a Vehicle Manager).'))
        return super().write(vals)

    @api.ondelete(at_uninstall=False)
    def _unlink_only_draft(self):
        if any(d.state not in ('draft', 'cancelled') for d in self):
            raise UserError(_('Only draft or cancelled deposits can be deleted.'))

    def _i360_write(self, vals):
        return self.sudo().with_context(**{DEPOSIT_CTX: True}).write(vals)

    # ------------------------------------------------------------------
    # Rights helpers
    # ------------------------------------------------------------------
    def _i360_check_cashier(self):
        user = self.env.user
        if not (self.env.su or user.has_group(CASHIER_GROUP) or user.has_group(ACCOUNTANT_GROUP)):
            raise AccessError(_('Only a Vehicle Cashier or an accountant can confirm the receipt of a deposit.'))

    def _i360_check_manager(self):
        if not (self.env.su or self.env.user.has_group(MANAGER_GROUP)):
            raise AccessError(_('Only a Vehicle Manager can approve this.'))
        self.check_access('read')

    # ------------------------------------------------------------------
    # Receipt
    # ------------------------------------------------------------------
    def action_confirm_receipt(self):
        self._i360_check_cashier()
        user = self.env.user
        for deposit in self:
            deposit.check_access('write')
            deposit = deposit.sudo()
            if deposit.state != 'draft':
                raise UserError(_('Deposit %s is already received.', deposit.name))
            if deposit.sale_order_id.state == 'cancel':
                raise UserError(_('Order %s is cancelled.', deposit.sale_order_id.name))
            deposit._check_branch()
            mode = deposit.company_id.i360_dep_mode or 'advance'
            if mode == 'downpayment':
                invoice, payment = deposit._i360_receive_as_down_payment_invoice()
            else:
                invoice, payment = self.env['account.move'], deposit._i360_receive_as_advance()
            deposit._i360_write({
                'state': 'received', 'mode': mode, 'payment_id': payment.id, 'invoice_id': invoice.id,
                'received_by_id': user.id, 'amount_open': deposit.amount,
            })
            deposit._i360_post(T_RECEIVED, user=user.name, mode=dict(deposit._fields['mode']._description_selection(
                deposit.with_context(lang=self.env.user.lang).env))[mode])
        self.sudo()._i360_refresh()
        return True

    def _i360_payment_vals(self, payment_type='inbound', amount=None, memo=None):
        self.ensure_one()
        return {
            'payment_type': payment_type, 'partner_type': 'customer', 'partner_id': self.partner_id.id,
            'amount': amount or self.amount, 'journal_id': self.journal_id.id, 'date': self.date,
            'currency_id': self.currency_id.id,
            'memo': memo or _('Deposit %(deposit)s %(order)s', deposit=self.name, order=self.sale_order_id.name),
            'i360_sale_order_id': self.sale_order_id.id, 'i360_reservation_id': self.reservation_id.id,
            'i360_vm_deposit_id': self.id,
        }

    def _i360_receive_as_advance(self):
        self.ensure_one()
        Payment = self.env['account.payment'].sudo().with_company(self.company_id).with_context(
            force_payment_move=True, **{DEPOSIT_CTX: True})
        payment = Payment.create(self._i360_payment_vals())
        payment.action_post()
        return payment

    def _i360_receive_as_down_payment_invoice(self):
        self.ensure_one()
        # the standard wizard posts in the order's chatter as the current user: run it as the system
        order = self.sale_order_id.with_user(SUPERUSER_ID).with_company(self.company_id)
        wizard = self.env['sale.advance.payment.inv'].with_user(SUPERUSER_ID).with_company(self.company_id).with_context(
            active_ids=order.ids, active_model='sale.order').create({
                'advance_payment_method': 'fixed', 'fixed_amount': self.amount,
                'sale_order_ids': [Command.set(order.ids)]})
        invoice = wizard._create_invoices(order)
        invoice.write({'invoice_date': self.date, 'ref': self.name})
        invoice.action_post()
        register = self.env['account.payment.register'].sudo().with_company(self.company_id).with_context(
            active_model='account.move', active_ids=invoice.ids, **{DEPOSIT_CTX: True}).create({
                'journal_id': self.journal_id.id, 'amount': self.amount, 'payment_date': self.date,
                'communication': _('Deposit %s', self.name)})
        payment = register._create_payments().sudo()
        payment.with_context(**{DEPOSIT_CTX: True}).write({
            'i360_vm_deposit_id': self.id, 'i360_sale_order_id': order.id,
            'i360_reservation_id': self.reservation_id.id})
        return invoice, payment

    # ------------------------------------------------------------------
    # Application to invoices and state
    # ------------------------------------------------------------------
    def _i360_receivable_line(self):
        self.ensure_one()
        return self.payment_id.move_id.line_ids.filtered(
            lambda l: l.account_id.account_type == 'asset_receivable')[:1]

    def _i360_compute_amounts(self):
        """(applied, refunded, retained) from the accounting documents."""
        self.ensure_one()
        applied = refunded = retained = 0.0
        if self.mode == 'downpayment' and self.invoice_id:
            dp_lines = self.invoice_id.invoice_line_ids.sale_line_ids.filtered('is_downpayment')
            finals = dp_lines.invoice_lines.filtered(
                lambda l: l.move_id != self.invoice_id and l.move_id.state == 'posted'
                and l.move_id.move_type == 'out_invoice')
            applied = sum(-line.price_total for line in finals)
            if self.refund_credit_note_id.state == 'posted' and self.refund_payment_id.state in ('in_process', 'paid'):
                refunded = self.refund_payment_id.amount
            if self.retain_move_id.state == 'posted':
                retained = self.decision_amount
        else:
            line = self._i360_receivable_line()
            for partial in line.matched_debit_ids:
                debit_move = partial.debit_move_id.move_id
                if debit_move.move_type == 'out_invoice':
                    applied += partial.amount
                elif self.refund_payment_id and debit_move == self.refund_payment_id.move_id:
                    refunded += partial.amount
                elif self.retain_move_id and debit_move == self.retain_move_id:
                    retained += partial.amount
        return applied, refunded, retained

    def _i360_refresh(self):
        """Recompute applied/open amounts and the status from the accounting documents."""
        for deposit in self.filtered(lambda d: d.state not in ('draft', 'cancelled', 'transferred')):
            applied, refunded, retained = deposit._i360_compute_amounts()
            open_amount = max(deposit.amount - applied - refunded - retained, 0.0)
            vals = {'amount_applied': applied, 'amount_refunded': refunded, 'amount_retained': retained,
                    'amount_open': open_amount}
            state = deposit.state
            if state in ('received', 'partial', 'applied'):
                state = 'applied' if open_amount <= 0.005 else ('partial' if applied else 'received')
            elif state == 'refund_approved' and refunded:
                state = 'refunded' if open_amount <= 0.005 else 'decision'
            elif state == 'retain_approved' and retained:
                state = 'retained' if open_amount <= 0.005 else 'decision'
            vals['state'] = state
            deposit._i360_write(vals)
        return True

    def _i360_after_invoice(self, invoices):
        """Called when an order invoice is posted: refresh, and flag an excess the invoices left open."""
        self._i360_refresh()
        for deposit in self.filtered(lambda d: d.state == 'partial'):
            paid = all(inv.payment_state in ('paid', 'in_payment') for inv in invoices)
            if paid and deposit.amount_open > 0:
                deposit._i360_activity(T_EXCESS_SUMMARY, T_EXCESS_NOTE, deposit=deposit.name,
                                       amount=deposit._i360_fmt(deposit.amount_open))

    def _i360_fmt(self, amount):
        return f'{amount:,.2f} {self.currency_id.symbol or ""}'.strip()

    # ------------------------------------------------------------------
    # Activities and messages in the reader's language
    # ------------------------------------------------------------------
    @api.model
    def _i360_tr(self, text, lang, **params):
        """Translate a lazy term (and lazy parameters) into ``lang``."""
        lang = lang or 'en_US'
        if isinstance(text, LazyGettext):
            text = text._translate(lang)
        params = {key: (value._translate(lang) if isinstance(value, LazyGettext) else value)
                  for key, value in params.items()}
        return text % params if params else text

    def _i360_branch_manager(self):
        self.ensure_one()
        return self.env['industry360.receipt.defect.wizard']._i360_branch_manager(self.company_id)

    def _i360_activity(self, summary, note, **params):
        """One activity per assignee (salesperson and branch manager), in the assignee's language."""
        for deposit in self:
            users = (deposit.user_id | deposit._i360_branch_manager()).filtered(lambda u: u and not u.share)
            for user in users:
                text = self._i360_tr(summary, user.lang)
                if deposit.activity_ids.filtered(lambda a: a.user_id == user and a.summary == text):
                    continue
                deposit.sudo().activity_schedule('mail.mail_activity_data_todo', user_id=user.id, summary=text,
                                                 note=self._i360_tr(note, user.lang, **params))

    @api.model
    def _i360_received_term(self):
        return T_RECEIVED

    @api.model
    def _i360_cancelled_term(self):
        return T_WHY_CANCELLED

    def _i360_post(self, message, **params):
        """Chatter message in the acting user's language."""
        for record in self:
            record.message_post(body=self._i360_tr(message, self.env.user.lang, **params))

    def _i360_needs_decision(self, why, **why_params):
        deposits = self.filtered(lambda d: d.state in OPEN_STATES)
        deposits._i360_write({'state': 'decision'})
        for deposit in deposits:
            lang = self.env.user.lang
            deposit.message_post(body=self._i360_tr(why, lang, **why_params))
            for user in (deposit.user_id | deposit._i360_branch_manager()).filtered(lambda u: u and not u.share):
                reason = self._i360_tr(why, user.lang, **why_params)
                deposit._i360_activity_for(user, T_DECISION_SUMMARY, T_DECISION_NOTE, why=reason,
                                           deposit=deposit.name, amount=deposit._i360_fmt(deposit.amount_open))
        return deposits

    def _i360_activity_for(self, user, summary, note, **params):
        self.ensure_one()
        text = self._i360_tr(summary, user.lang)
        if not self.activity_ids.filtered(lambda a: a.user_id == user and a.summary == text):
            self.sudo().activity_schedule('mail.mail_activity_data_todo', user_id=user.id, summary=text,
                                          note=self._i360_tr(note, user.lang, **params))

    # ------------------------------------------------------------------
    # Decisions (Vehicle Manager)
    # ------------------------------------------------------------------
    def action_open_decision(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window', 'name': _('Deposit Decision'),
            'res_model': 'industry360.deposit.decision.wizard', 'view_mode': 'form', 'target': 'new',
            'context': {'default_deposit_id': self.id, 'default_amount': self.amount_open},
        }

    def action_open_transfer(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window', 'name': _('Transfer Deposit'),
            'res_model': 'industry360.deposit.transfer.wizard', 'view_mode': 'form', 'target': 'new',
            'context': {'default_deposit_id': self.id},
        }

    def action_back_to_open(self):
        """The decision is to keep the deposit for the order (for example the reservation was extended)."""
        self._i360_check_manager()
        for deposit in self.filtered(lambda d: d.state == 'decision'):
            if deposit.sale_order_id.state == 'cancel':
                raise UserError(_('Order %s is cancelled: refund, retain or transfer the deposit.',
                                  deposit.sale_order_id.name))
            deposit = deposit.sudo()
            deposit._i360_write({'state': 'received'})
            deposit._i360_refresh()
            deposit.message_post(body=_('Kept for the order by %s.', self.env.user.name))
        return True

    def _i360_approve(self, decision, amount, reason):
        self._i360_check_manager()
        self.ensure_one()
        reason = (reason or '').strip()
        if not reason:
            raise UserError(_('Give the reason for the decision.'))
        if self.state not in ('decision', 'received', 'partial'):
            raise UserError(_('Deposit %s has no open amount to decide on.', self.name))
        self.sudo()._i360_refresh()
        if amount <= 0 or amount > self.amount_open + 0.005:
            raise UserError(_('The amount must be between 0 and the open amount %s.', self._i360_fmt(self.amount_open)))
        deposit = self.sudo()
        if decision == 'retain':
            account = deposit.company_id.i360_dep_retained_account_id
            if not account:
                raise UserError(_(
                    'Set the "Retained Deposits Account" in Vehicle Management settings for %s before retaining '
                    'a deposit (pending the accountant\'s decision, FR-06).', deposit.company_id.name))
            move = deposit._i360_draft_retention(amount, account, reason)
            vals = {'state': 'retain_approved', 'retain_move_id': move.id}
        else:
            credit_note, payment = deposit._i360_draft_refund(amount, reason)
            vals = {'state': 'refund_approved', 'refund_payment_id': payment.id,
                    'refund_credit_note_id': credit_note.id}
        vals.update({'decision_type': decision, 'decision_amount': amount, 'decision_reason': reason,
                     'decision_user_id': self.env.user.id, 'decision_date': fields.Datetime.now()})
        deposit._i360_write(vals)
        deposit.message_post(body=_(
            '%(decision)s of %(amount)s approved by %(user)s: %(reason)s. Draft accounting document(s) were '
            'prepared for the accountant to post.', decision=dict(self._fields['decision_type'].selection)[decision],
            amount=deposit._i360_fmt(amount), user=self.env.user.name, reason=reason))
        deposit.activity_ids.action_feedback(
            feedback=_('Decision approved.'))
        return True

    def _i360_draft_refund(self, amount, reason):
        self.ensure_one()
        credit_note = self.env['account.move']
        if self.mode == 'downpayment' and self.invoice_id:
            reversal = self.env['account.move.reversal'].with_company(self.company_id).with_context(
                active_model='account.move', active_ids=self.invoice_id.ids).create({
                    'reason': _('Deposit refund %(deposit)s: %(reason)s', deposit=self.name, reason=reason),
                    'journal_id': self.invoice_id.journal_id.id})
            action = reversal.refund_moves()
            credit_note = self.env['account.move'].browse(action.get('res_id')) or reversal.new_move_ids
            if amount < self.amount:
                ratio = amount / self.amount
                for line in credit_note.invoice_line_ids:
                    line.price_unit = line.price_unit * ratio
        Payment = self.env['account.payment'].with_company(self.company_id).with_context(force_payment_move=True)
        payment = Payment.create(self._i360_payment_vals(
            'outbound', amount, _('Refund of deposit %s', self.name)))
        payment.with_context(**{DEPOSIT_CTX: True}).write({'i360_vm_refund_deposit_id': self.id})
        return credit_note, payment

    def _i360_draft_retention(self, amount, account, reason):
        self.ensure_one()
        if self.mode == 'downpayment' and self.invoice_id:
            source_line = self.invoice_id.invoice_line_ids[:1]
            debit_account, partner = source_line.account_id, self.partner_id
        else:
            debit_account, partner = self._i360_receivable_line().account_id, self.partner_id
        misc = self.env['account.journal'].search([('company_id', '=', self.company_id.id), ('type', '=', 'general')],
                                                  order='sequence, id', limit=1)
        label = _('Retained deposit %(deposit)s: %(reason)s', deposit=self.name, reason=reason)
        return self.env['account.move'].with_company(self.company_id).create({
            'move_type': 'entry', 'journal_id': misc.id, 'date': fields.Date.context_today(self), 'ref': label,
            'i360_vm_retain_deposit_id': self.id,
            'line_ids': [
                Command.create({'account_id': debit_account.id, 'partner_id': partner.id, 'name': label,
                                'debit': amount, 'credit': 0.0}),
                Command.create({'account_id': account.id, 'partner_id': partner.id, 'name': label,
                                'debit': 0.0, 'credit': amount}),
            ],
        })

    def _i360_on_refund_posted(self):
        """The accountant posted the refund documents: reconcile and refresh."""
        for deposit in self:
            payment_line = deposit.refund_payment_id.move_id.line_ids.filtered(
                lambda l: l.account_id.account_type == 'asset_receivable' and not l.reconciled)
            if deposit.mode == 'downpayment' and deposit.refund_credit_note_id.state == 'posted':
                credit_line = deposit.refund_credit_note_id.line_ids.filtered(
                    lambda l: l.account_id.account_type == 'asset_receivable' and not l.reconciled)
            else:
                credit_line = deposit._i360_receivable_line().filtered(lambda l: not l.reconciled)
            if payment_line and credit_line:
                (payment_line | credit_line).reconcile()
        self._i360_refresh()

    def _i360_on_retention_posted(self):
        for deposit in self:
            if deposit.mode != 'downpayment':
                debit = deposit.retain_move_id.line_ids.filtered(
                    lambda l: l.account_id.account_type == 'asset_receivable' and not l.reconciled)
                credit = deposit._i360_receivable_line().filtered(lambda l: not l.reconciled)
                if debit and credit:
                    (debit | credit).reconcile()
        self._i360_refresh()

    # ------------------------------------------------------------------
    # Transfer to another order or vehicle (same customer, same branch)
    # ------------------------------------------------------------------
    def _i360_transfer(self, target_order, reason):
        self._i360_check_manager()
        self.ensure_one()
        reason = (reason or '').strip()
        if not reason:
            raise UserError(_('Give the reason for the transfer.'))
        if self.state not in ('received', 'partial', 'decision') or self.amount_applied:
            raise UserError(_('Only a received deposit that is not yet applied to an invoice can be transferred.'))
        if target_order == self.sale_order_id or target_order.state == 'cancel':
            raise UserError(_('Choose another order that is not cancelled.'))
        if target_order.company_id != self.company_id:
            raise UserError(_('A deposit can only move to an order of the same branch.'))
        if target_order.partner_id.commercial_partner_id != self.partner_id.commercial_partner_id:
            raise UserError(_('A deposit can only move to an order of the same customer.'))
        deposit = self.sudo()
        new = deposit.with_context(**{DEPOSIT_CTX: True}).create({
            'sale_order_id': target_order.id, 'partner_id': deposit.partner_id.id, 'company_id': deposit.company_id.id,
            'amount': deposit.amount, 'payment_method': deposit.payment_method, 'journal_id': deposit.journal_id.id,
            'reference': deposit.reference, 'received_by_id': deposit.received_by_id.id, 'date': deposit.date,
            'note': deposit.note, 'state': 'received', 'mode': deposit.mode, 'payment_id': deposit.payment_id.id,
            'transferred_from_id': deposit.id, 'amount_open': deposit.amount,
        })
        payment = deposit.payment_id.with_context(**{DEPOSIT_CTX: True})
        if deposit.mode == 'downpayment' and deposit.invoice_id:
            # credit note on the old down-payment invoice, new down-payment invoice paid by the same payment
            receivable = payment.move_id.line_ids.filtered(lambda l: l.account_id.account_type == 'asset_receivable')
            receivable.remove_move_reconcile()
            deposit.invoice_id._reverse_moves(
                [{'ref': _('Deposit transfer %s', deposit.name)}], cancel=True)
            wizard = self.env['sale.advance.payment.inv'].with_user(SUPERUSER_ID).with_company(deposit.company_id).with_context(
                active_ids=target_order.ids, active_model='sale.order').create({
                    'advance_payment_method': 'fixed', 'fixed_amount': deposit.amount,
                    'sale_order_ids': [Command.set(target_order.ids)]})
            invoice = wizard._create_invoices(target_order.with_user(SUPERUSER_ID))
            invoice.write({'ref': new.name})
            invoice.action_post()
            line = invoice.line_ids.filtered(lambda l: l.account_id.account_type == 'asset_receivable')
            (line | receivable.filtered(lambda l: not l.reconciled)).reconcile()
            new._i360_write({'invoice_id': invoice.id})
        payment.write({'i360_vm_deposit_id': new.id, 'i360_sale_order_id': target_order.id,
                       'i360_reservation_id': new.reservation_id.id})
        deposit._i360_write({'state': 'transferred', 'transferred_to_id': new.id, 'amount_open': 0.0})
        body = _('Deposit %(old)s (%(amount)s) transferred from %(source)s to %(target)s by %(user)s: %(reason)s',
                 old=deposit.name, amount=deposit._i360_fmt(deposit.amount), source=deposit.sale_order_id.name,
                 target=target_order.name, user=self.env.user.name, reason=reason)
        for record in (deposit, new, deposit.sale_order_id, target_order):
            record.message_post(body=body)
        new._i360_refresh()
        return new

    # ------------------------------------------------------------------
    # Misc
    # ------------------------------------------------------------------
    def action_cancel(self):
        for deposit in self:
            if deposit.state != 'draft':
                raise UserError(_('Only a draft deposit can be cancelled.'))
        self._i360_write({'state': 'cancelled'})
        return True

    def action_print_receipt(self):
        return self.env.ref('industry360_vehicle_management.action_report_vehicle_deposit').report_action(self)

    def _i360_amount_in_words(self, lang=None):
        self.ensure_one()
        return self.currency_id.with_context(lang=lang or self.partner_id.lang or self.env.lang).amount_to_text(
            self.amount)

    @api.model
    def _i360_migrate_payments(self):
        """Upgrade step: deposit payments made before v0.6.0 become deposit documents."""
        payments = self.env['account.payment'].sudo().search([
            ('i360_sale_order_id', '!=', False), ('i360_vm_deposit_id', '=', False),
            ('i360_vm_refund_deposit_id', '=', False), ('payment_type', '=', 'inbound'),
            ('state', 'in', ('in_process', 'paid'))])
        for payment in payments:
            order = payment.i360_sale_order_id
            if payment.company_id != order.company_id:
                continue  # wrong branch: left as a payment and reported (see demo data fix)
            deposit = self.sudo().with_context(**{DEPOSIT_CTX: True}).create({
                'sale_order_id': order.id, 'partner_id': payment.partner_id.id, 'company_id': payment.company_id.id,
                'reservation_id': payment.i360_reservation_id.id, 'amount': payment.amount,
                'payment_method': 'cash' if payment.journal_id.type == 'cash' else 'transfer',
                'journal_id': payment.journal_id.id, 'date': payment.date, 'state': 'received', 'mode': 'advance',
                'payment_id': payment.id, 'received_by_id': payment.create_uid.id, 'amount_open': payment.amount,
                'note': _('Migrated from payment %s (before v0.6.0).', payment.name),
            })
            payment.with_context(**{DEPOSIT_CTX: True}).write({'i360_vm_deposit_id': deposit.id})
            deposit._i360_refresh()
            if order.state == 'cancel':
                deposit._i360_needs_decision(T_WHY_CANCELLED_BEFORE)
        return True

    # ------------------------------------------------------------------
    # Cron: one day before a reservation with a deposit expires
    # ------------------------------------------------------------------
    @api.model
    def _i360_warn_expiring_reservations(self):
        soon = fields.Datetime.now() + timedelta(days=1)
        reservations = self.env['industry360.vehicle.reservation'].sudo().search([
            ('state', '=', 'active'), ('date_expiry', '<=', soon), ('sale_order_id', '!=', False)])
        deposits = self.sudo().search([('sale_order_id', 'in', reservations.sale_order_id.ids),
                                       ('state', 'in', OPEN_STATES)])
        for deposit in deposits:
            reservation = reservations.filtered(lambda r: r.sale_order_id == deposit.sale_order_id)[:1]
            deposit._i360_activity(T_EXPIRING_SUMMARY, T_EXPIRING_NOTE, res=reservation.name,
                                   date=reservation.date_expiry.strftime('%d/%m/%Y %H:%M'), deposit=deposit.name)
        return True


class AccountPayment(models.Model):
    _inherit = 'account.payment'

    i360_vm_deposit_id = fields.Many2one('industry360.vehicle.deposit', string='Vehicle Deposit', copy=False,
                                         index='btree_not_null')
    i360_vm_refund_deposit_id = fields.Many2one('industry360.vehicle.deposit', string='Refund of Deposit',
                                                copy=False, index='btree_not_null')

    def write(self, vals):
        if not self.env.context.get(DEPOSIT_CTX) and {'i360_sale_order_id', 'i360_reservation_id',
                                                      'i360_vm_deposit_id'} & set(vals):
            if self.filtered(lambda p: p.i360_vm_deposit_id and p.i360_vm_deposit_id.state != 'draft'):
                raise UserError(_('This payment belongs to a received deposit: use "Transfer Deposit".'))
        return super().write(vals)

    def action_post(self):
        res = super().action_post()
        self.i360_vm_refund_deposit_id.sudo()._i360_on_refund_posted()
        return res


class AccountMove(models.Model):
    _inherit = 'account.move'

    i360_vm_retain_deposit_id = fields.Many2one('industry360.vehicle.deposit', string='Retained Deposit',
                                                copy=False, index='btree_not_null')
    i360_vm_deposit_excess = fields.Monetary(compute='_compute_i360_vm_deposit_excess',
                                             string='Open Deposits after this Invoice')

    def _i360_orders(self):
        return self.line_ids.sale_line_ids.order_id

    @api.depends('payment_state', 'state')
    def _compute_i360_vm_deposit_excess(self):
        Deposit = self.env['industry360.vehicle.deposit'].sudo()
        for move in self:
            excess = 0.0
            if move.move_type == 'out_invoice' and move.state == 'posted' and move.payment_state in ('paid', 'in_payment'):
                excess = sum(Deposit.search([('sale_order_id', 'in', move._i360_orders().ids),
                                             ('state', '=', 'partial')]).mapped('amount_open'))
            move.i360_vm_deposit_excess = excess

    def _i360_is_down_payment_invoice(self):
        self.ensure_one()
        sale_lines = self.invoice_line_ids.sale_line_ids
        return bool(sale_lines) and all(sale_lines.mapped('is_downpayment')) and all(
            line.price_subtotal > 0 for line in self.invoice_line_ids)

    def _i360_apply_deposits(self):
        """Mode A deposits (and payments from before v0.6.0) are applied by reconciliation.
        Down-payment invoices themselves are never used to absorb other deposits."""
        for move in self.filtered(lambda m: m.move_type == 'out_invoice' and m.state == 'posted'):
            if move._i360_is_down_payment_invoice():
                continue
            orders = move._i360_orders()
            payments = orders.i360_deposit_ids.filtered(
                lambda p: p.state in ('in_process', 'paid') and p.move_id and p.payment_type == 'inbound'
                and (not p.i360_vm_deposit_id or (p.i360_vm_deposit_id.mode == 'advance'
                                                  and p.i360_vm_deposit_id.state in OPEN_STATES)))
            for payment in payments:
                if move.payment_state in ('paid', 'in_payment', 'reversed'):
                    break
                lines = payment.move_id.line_ids.filtered(
                    lambda l: l.account_id == payment.destination_account_id
                    and l.account_id in move.line_ids.account_id and not l.reconciled and l.balance < 0)
                for line in lines:
                    move.js_assign_outstanding_line(line.id)

    def _post(self, soft=True):
        posted = super()._post(soft=soft)
        Deposit = self.env['industry360.vehicle.deposit'].sudo()
        invoices = posted.filtered(lambda m: m.move_type in ('out_invoice', 'out_refund'))
        if invoices:
            deposits = Deposit.search([('sale_order_id', 'in', invoices._i360_orders().ids),
                                       ('state', 'not in', ('draft', 'cancelled', 'transferred'))])
            deposits._i360_after_invoice(invoices.filtered(lambda m: m.move_type == 'out_invoice'))
            # a credit note reversing the order's invoices returns the deposit to a decision
            for refund in invoices.filtered(lambda m: m.move_type == 'out_refund' and m.reversed_entry_id):
                if refund.reversed_entry_id._i360_is_down_payment_invoice():
                    continue
                affected = deposits.filtered(lambda d: d.sale_order_id in refund._i360_orders()
                                             and d.state in ('applied', 'partial'))
                affected._i360_write({'state': 'received'})
                affected._i360_needs_decision(T_WHY_REVERSED, note=refund.name)
        posted.i360_vm_retain_deposit_id._i360_on_retention_posted()
        refunds = posted.filtered(lambda m: m.move_type == 'out_refund')
        Deposit.search([('refund_credit_note_id', 'in', refunds.ids)])._i360_on_refund_posted() if refunds else None
        return posted


class SaleOrder(models.Model):
    _inherit = 'sale.order'

    i360_vm_deposit_ids = fields.One2many('industry360.vehicle.deposit', 'sale_order_id', string='Vehicle Deposits')
    i360_vm_deposit_count = fields.Integer(compute='_compute_i360_vm_deposits')
    i360_vm_deposit_open = fields.Monetary(compute='_compute_i360_vm_deposits', string='Open Deposits',
                                           currency_field='currency_id')
    i360_vm_deposit_received = fields.Monetary(compute='_compute_i360_vm_deposits', string='Deposits Received',
                                               currency_field='currency_id')

    @api.depends('i360_vm_deposit_ids.state', 'i360_vm_deposit_ids.amount_open')
    def _compute_i360_vm_deposits(self):
        for order in self:
            deposits = order.i360_vm_deposit_ids.filtered(lambda d: d.state not in ('draft', 'cancelled', 'transferred'))
            order.i360_vm_deposit_count = len(order.i360_vm_deposit_ids)
            order.i360_vm_deposit_open = sum(deposits.filtered(lambda d: d.state in OPEN_STATES + ('decision',)).mapped('amount_open'))
            order.i360_vm_deposit_received = sum(deposits.mapped('amount'))

    def _i360_posted_deposits(self):
        # Payments of deposit documents follow the deposit's own decision flow.
        return super()._i360_posted_deposits().filtered(lambda p: not p.i360_vm_deposit_id)

    def _i360_pro_forma_deposits(self):
        self.ensure_one()
        return self.i360_vm_deposit_ids.filtered(lambda d: d.state in ('received', 'partial', 'applied', 'decision'))

    def action_i360_register_deposit(self):
        """Opens a draft deposit document for this order (salesperson); the cashier confirms the receipt."""
        action = super().action_i360_register_deposit()
        context = dict(action['context'], default_sale_order_id=self.id,
                       default_reservation_id=action['context'].get('default_i360_reservation_id'))
        return dict(action, res_model='industry360.vehicle.deposit', context=context)

    def action_i360_vm_deposits(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window', 'name': _('Deposits'), 'res_model': 'industry360.vehicle.deposit',
            'view_mode': 'list,form', 'domain': [('sale_order_id', '=', self.id)],
            'context': {'default_sale_order_id': self.id},
        }

    def _action_cancel(self):
        open_deposits = self.i360_vm_deposit_ids.filtered(lambda d: d.state in OPEN_STATES)
        for order in self:
            if order.i360_vm_deposit_ids.filtered(lambda d: d.state in OPEN_STATES) and not (
                    order.i360_cancel_reason or '').strip():
                raise UserError(_('Please enter a cancellation reason on order %s.', order.name))
        res = super()._action_cancel()
        open_deposits.sudo()._i360_needs_decision(T_WHY_CANCELLED)
        return res


class VehicleReservation(models.Model):
    _inherit = 'industry360.vehicle.reservation'

    def action_reserve(self):
        for reservation in self:
            order = reservation.sale_order_id
            company = order.company_id or reservation.company_id
            if order and company.i360_dep_required:
                received = sum(order.sudo().i360_vm_deposit_ids.filtered(
                    lambda d: d.state in ('received', 'partial', 'applied')).mapped('amount'))
                minimum = company.i360_dep_min_amount or 0.0
                if received <= 0 or received < minimum:
                    raise UserError(_(
                        'A received deposit of at least %(minimum)s is required before reserving a vehicle '
                        '(received: %(received)s).', minimum=f'{minimum:,.2f}', received=f'{received:,.2f}'))
        return super().action_reserve()

    def _i360_set_state(self, state, **extra):
        res = super()._i360_set_state(state, **extra)
        if state == 'expired':
            deposits = self.env['industry360.vehicle.deposit'].sudo().search([
                ('sale_order_id', 'in', self.sale_order_id.ids), ('state', 'in', OPEN_STATES)])
            deposits._i360_needs_decision(T_WHY_EXPIRED)
        return res

    @api.model
    def _cron_expire_reservations(self):
        self.env['industry360.vehicle.deposit']._i360_warn_expiring_reservations()
        return super()._cron_expire_reservations()


class StockLot(models.Model):
    _inherit = 'stock.lot'

    i360_vm_deposit_count = fields.Integer(compute='_compute_i360_vm_deposit_info')
    i360_vm_deposit_open = fields.Monetary(compute='_compute_i360_vm_deposit_info', string='Open Deposits',
                                           currency_field='i360_vm_currency_id')

    def _compute_i360_vm_deposit_info(self):
        Deposit = self.env['industry360.vehicle.deposit']
        for lot in self:
            deposits = Deposit.search([('lot_id', '=', lot._origin.id)]) if lot._origin.id else Deposit
            lot.i360_vm_deposit_count = len(deposits)
            lot.i360_vm_deposit_open = sum(deposits.filtered(
                lambda d: d.state in OPEN_STATES + ('decision',)).mapped('amount_open'))

    def action_i360_vm_deposits(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window', 'name': _('Deposits'), 'res_model': 'industry360.vehicle.deposit',
            'view_mode': 'list,form', 'domain': [('lot_id', '=', self.id)],
        }
