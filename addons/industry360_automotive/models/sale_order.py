from odoo import _, api, fields, models
from odoo.exceptions import AccessError, UserError

from .stock_lot import MANAGER_GROUP

DECISION_CTX = 'i360_deposit_decision'
DEPOSIT_STATES = ('in_process', 'paid')


class SaleOrder(models.Model):
    _inherit = 'sale.order'

    i360_has_vehicle = fields.Boolean(
        string='Has Vehicles', compute='_compute_i360_has_vehicle', store=True)
    standalone_channel = fields.Boolean(
        string='Standalone Sales Channel', copy=False, tracking=True,
        help='Set by a Vehicle Manager to allow confirming a vehicle sale in Odoo '
             'when vehicle sales are normally owned by the DMS.')
    i360_reservation_ids = fields.One2many(
        'industry360.vehicle.reservation', 'sale_order_id', string='Vehicle Reservations')
    i360_deposit_ids = fields.One2many(
        'account.payment', 'i360_sale_order_id', string='Deposits')
    i360_deposit_total = fields.Monetary(
        string='Deposits Received', compute='_compute_i360_deposit_total', currency_field='currency_id')
    i360_financing_ids = fields.One2many(
        'industry360.vehicle.financing', 'sale_order_id', string='Financing')
    bank_po_number = fields.Char(
        string='Bank PO Number', compute='_compute_bank_po_number', store=True, index=True)
    i360_internal_transfer = fields.Boolean(
        string='Internal Vehicle Transfer', copy=False, readonly=True,
        help='Sale to another company/branch of the group at cost, used to move a vehicle '
             'between branches. Excluded from the margin by VIN report.')
    i360_cancel_reason = fields.Text(string='Cancellation Reason', copy=False, tracking=True)
    deposit_decision = fields.Selection(
        [('refund', 'Refund'), ('retain', 'Retain')], string='Deposit Decision',
        copy=False, tracking=True)
    deposit_decision_approver_id = fields.Many2one(
        'res.users', string='Deposit Decision Approved By', copy=False, readonly=True, tracking=True)
    deposit_decision_date = fields.Datetime(string='Deposit Decision Date', copy=False, readonly=True)

    @api.depends('order_line.product_id.is_vehicle')
    def _compute_i360_has_vehicle(self):
        for order in self:
            order.i360_has_vehicle = any(order.order_line.product_id.mapped('is_vehicle'))

    @api.depends('i360_deposit_ids.amount', 'i360_deposit_ids.state')
    def _compute_i360_deposit_total(self):
        for order in self:
            order.i360_deposit_total = sum(
                order.i360_deposit_ids.filtered(lambda p: p.state in DEPOSIT_STATES).mapped('amount'))

    @api.depends('i360_financing_ids.bank_po_number', 'i360_financing_ids.state')
    def _compute_bank_po_number(self):
        for order in self:
            financing = order.i360_financing_ids.filtered(lambda f: f.state != 'rejected' and f.bank_po_number)
            order.bank_po_number = financing[:1].bank_po_number or False

    # ------------------------------------------------------------------
    # Guards
    # ------------------------------------------------------------------
    @api.model
    def _i360_is_manager(self):
        return self.env.su or self.env.user.has_group(MANAGER_GROUP)

    @api.model_create_multi
    def create(self, vals_list):
        if any(vals.get('standalone_channel') for vals in vals_list) and not self._i360_is_manager():
            raise AccessError(_('Only a Vehicle Manager can mark an order as a standalone sales channel.'))
        return super().create(vals_list)

    def write(self, vals):
        if 'standalone_channel' in vals and not self._i360_is_manager():
            raise AccessError(_('Only a Vehicle Manager can mark an order as a standalone sales channel.'))
        if {'deposit_decision_approver_id', 'deposit_decision_date'} & set(vals) \
                and not self.env.context.get(DECISION_CTX):
            raise UserError(_('Use "Approve Deposit Decision" to record the approver.'))
        if 'deposit_decision' in vals and not self.env.context.get(DECISION_CTX):
            # Changing the decision invalidates a previous approval.
            vals = dict(vals, deposit_decision_approver_id=False, deposit_decision_date=False)
            return super(SaleOrder, self.with_context(**{DECISION_CTX: True})).write(vals)
        return super().write(vals)

    # ------------------------------------------------------------------
    # Confirmation
    # ------------------------------------------------------------------
    def _i360_vehicle_lines(self):
        return self.order_line.filtered(lambda l: not l.display_type and l.product_id.is_vehicle)

    def _i360_confirmation_errors(self):
        self.ensure_one()
        vehicle_lines = self._i360_vehicle_lines()
        if not vehicle_lines:
            return False
        if self.company_id.dms_owns_vehicle_sales and not self.standalone_channel:
            return _(
                'Vehicle sales of %(company)s are handled in the DMS. A Vehicle Manager must mark '
                'order %(order)s as a standalone sales channel before it can be confirmed in Odoo.',
                company=self.company_id.name, order=self.name)
        for line in vehicle_lines:
            active = line.i360_reservation_ids.filtered(lambda r: r.state == 'active')
            qty = line.product_uom_qty
            if qty != int(qty) or len(active) != int(qty):
                return _(
                    'Line "%(product)s" needs one active VIN reservation per vehicle '
                    '(%(needed)s needed, %(found)s active). Use "Reserve VIN" on the line.',
                    product=line.product_id.display_name, needed=qty, found=len(active))
        return False

    def action_confirm(self):
        for order in self:
            error = order._i360_confirmation_errors()
            if error:
                raise UserError(error)
        res = super().action_confirm()
        # The sale now owns the vehicles: reservations stop expiring.
        self.i360_reservation_ids.filtered(lambda r: r.state == 'active')._i360_set_state('converted')
        return res

    # ------------------------------------------------------------------
    # Cancellation
    # ------------------------------------------------------------------
    def _i360_posted_deposits(self):
        # sudo: the person cancelling the deal may have no access to payments.
        return self.sudo().i360_deposit_ids.filtered(lambda p: p.state in DEPOSIT_STATES)

    def _action_cancel(self):
        to_release = {}
        for order in self:
            invoices = order.invoice_ids.filtered(
                lambda m: m.state == 'posted' and m.move_type == 'out_invoice')
            if order.i360_has_vehicle and invoices.filtered(lambda m: m.payment_state != 'reversed'):
                raise UserError(_(
                    'Order %s has a posted invoice. Issue a credit note that fully reverses it '
                    'before cancelling the order.', order.name))
            reservations = order.i360_reservation_ids.filtered(
                lambda r: r.state in ('draft', 'active', 'converted'))
            if not reservations and not order._i360_posted_deposits():
                continue
            reason = (order.i360_cancel_reason or '').strip()
            if not reason:
                raise UserError(_('Please enter a cancellation reason on order %s.', order.name))
            if order._i360_posted_deposits() and not (
                    order.deposit_decision and order.deposit_decision_approver_id):
                raise UserError(_(
                    'Order %s has deposits: choose Refund or Retain and have a Vehicle Manager '
                    'approve the decision before cancelling.', order.name))
            to_release[order] = (reservations, reason)
        res = super()._action_cancel()
        for reservations, reason in to_release.values():
            reservations.action_cancel(reason=reason)
        return res

    def action_i360_approve_deposit_decision(self):
        if not self.env.user.has_group(MANAGER_GROUP):
            raise AccessError(_('Only a Vehicle Manager can approve a deposit decision.'))
        for order in self:
            if not order.deposit_decision:
                raise UserError(_('Choose Refund or Retain first.'))
        self.with_context(**{DECISION_CTX: True}).write({
            'deposit_decision_approver_id': self.env.user.id,
            'deposit_decision_date': fields.Datetime.now(),
        })
        for order in self:
            order.message_post(body=_(
                'Deposit decision "%(decision)s" approved by %(user)s. No payment was created; '
                'the refund, if any, is processed by Accounting.',
                decision=dict(order._fields['deposit_decision']._description_selection(self.env))[order.deposit_decision],
                user=self.env.user.name))
        return True

    # ------------------------------------------------------------------
    # Deposits and invoicing
    # ------------------------------------------------------------------
    def action_i360_register_deposit(self):
        self.ensure_one()
        reservation = self.i360_reservation_ids.filtered(lambda r: r.state in ('active', 'converted'))[:1]
        # The order's own company (branch) bank journal first, then its cash journal.
        journal = self.env['account.journal'].search([
            ('company_id', '=', self.company_id.id), ('type', 'in', ('bank', 'cash'))],
            order='type, sequence, id', limit=1)
        return {
            'type': 'ir.actions.act_window',
            'name': _('Register Deposit'),
            'res_model': 'account.payment',
            'view_mode': 'form',
            'target': 'new',
            'context': {
                'default_payment_type': 'inbound',
                'default_partner_type': 'customer',
                'default_partner_id': self.partner_invoice_id.commercial_partner_id.id,
                'default_company_id': self.company_id.id,
                'default_currency_id': self.currency_id.id,
                'default_memo': _('Deposit %s', self.name),
                'default_i360_sale_order_id': self.id,
                'default_i360_reservation_id': reservation.id,
                'default_journal_id': journal.id,
                # Deposits must create a journal entry so they sit on the customer account as an advance.
                'force_payment_move': True,
            },
        }

    def action_i360_view_deposits(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': _('Deposits'),
            'res_model': 'account.payment',
            'view_mode': 'list,form',
            'domain': [('i360_sale_order_id', '=', self.id)],
            'context': {'default_i360_sale_order_id': self.id, 'force_payment_move': True},
        }

    def action_i360_view_financing(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': _('Financing'),
            'res_model': 'industry360.vehicle.financing',
            'view_mode': 'list,form',
            'domain': [('sale_order_id', '=', self.id)],
            'context': {'default_sale_order_id': self.id},
        }

    def _prepare_invoice(self):
        vals = super()._prepare_invoice()
        if self.bank_po_number:
            vals['bank_po_number'] = self.bank_po_number
        provider = self._i360_invoice_provider() if self.env.context.get('i360_final_invoice') else False
        if provider:
            vals['partner_id'] = provider.id
        return vals

    def _i360_invoice_provider(self):
        """D-04: the finance provider when the approval names it as the party to invoice."""
        self.ensure_one()
        return self.env['industry360.vehicle.financing'].sudo().search([
            ('sale_order_id', '=', self.id), ('state', 'in', ('approved', 'released')),
            ('i360_invoice_to', '=', 'provider')], limit=1).provider_id

    def _create_invoices(self, grouped=False, final=False, date=None):
        # Not used by down-payment invoices: a deposit is always invoiced to the customer who paid it.
        for order in self:
            provider = order._i360_invoice_provider()
            if not provider:
                continue
            taken = order.order_line.filtered('is_downpayment').invoice_lines.move_id.filtered(
                lambda m: m.state == 'posted' and m.move_type == 'out_invoice'
                and m.payment_state != 'reversed' and m.commercial_partner_id != provider.commercial_partner_id)
            if taken:
                raise UserError(_(
                    'The invoice goes to %(provider)s, but the deposit was invoiced to the customer (%(invoice)s). '
                    'Refund the deposit first, then create the invoice.', provider=provider.name,
                    invoice=', '.join(taken.mapped('name'))))
        return super(SaleOrder, self.with_context(i360_final_invoice=True))._create_invoices(
            grouped=grouped, final=final, date=date)


class SaleOrderLine(models.Model):
    _inherit = 'sale.order.line'

    is_vehicle = fields.Boolean(related='product_id.is_vehicle', string='Is a Vehicle')
    i360_reservation_ids = fields.One2many(
        'industry360.vehicle.reservation', 'sale_line_id', string='VIN Reservations')
    i360_reserved_vins = fields.Char(string='Reserved VINs', compute='_compute_i360_reserved_vins')

    @api.depends('i360_reservation_ids.state', 'i360_reservation_ids.lot_id')
    def _compute_i360_reserved_vins(self):
        for line in self:
            reservations = line.i360_reservation_ids.filtered(lambda r: r.state in ('active', 'converted'))
            line.i360_reserved_vins = ', '.join(reservations.lot_id.mapped('name'))

    def action_i360_reserve_vin(self):
        self.ensure_one()
        if not self.product_id.is_vehicle:
            raise UserError(_('This line is not a vehicle.'))
        if self.order_id.state not in ('draft', 'sent'):
            raise UserError(_('VINs can only be reserved on quotations.'))
        return {
            'type': 'ir.actions.act_window',
            'name': _('Reserve VIN'),
            'res_model': 'industry360.reserve.vin.wizard',
            'view_mode': 'form',
            'target': 'new',
            'context': {'default_sale_line_id': self.id},
        }
