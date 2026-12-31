from odoo import _, api, fields, models
from odoo.exceptions import UserError, ValidationError

FINANCING_CTX = 'i360_financing_engine'

FINANCING_STATES = [
    ('draft', 'Draft'),
    ('submitted', 'Submitted'),
    ('approved', 'Approved'),
    ('rejected', 'Rejected'),
    ('released', 'Released'),
]


class VehicleFinancing(models.Model):
    _name = 'industry360.vehicle.financing'
    _description = 'Vehicle Financing'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _order = 'id desc'
    _rec_name = 'application_number'

    sale_order_id = fields.Many2one(
        'sale.order', string='Sales Order', required=True, index=True, ondelete='restrict', tracking=True)
    company_id = fields.Many2one(related='sale_order_id.company_id', store=True, index=True, string='Company')
    partner_id = fields.Many2one(related='sale_order_id.partner_id', string='Customer')
    currency_id = fields.Many2one(related='sale_order_id.currency_id', string='Currency')
    provider_id = fields.Many2one('res.partner', string='Finance Provider', required=True, tracking=True)
    application_number = fields.Char(string='Application Number', required=True, tracking=True)
    approved_amount = fields.Monetary(string='Approved Amount', currency_field='currency_id', tracking=True)
    customer_down_payment = fields.Monetary(
        string='Customer Down Payment', currency_field='currency_id', tracking=True)
    approval_letter = fields.Binary(string='Approval Letter', attachment=True, copy=False)
    approval_letter_filename = fields.Char(string='Approval Letter File Name', copy=False)
    state = fields.Selection(
        FINANCING_STATES, string='Status', default='draft', required=True,
        readonly=True, copy=False, index=True, tracking=True)
    bank_po_number = fields.Char(string='Bank PO Number', copy=False, index=True, tracking=True)
    purchase_order_id = fields.Many2one(
        'purchase.order', string='Vehicle Purchase Order', index='btree_not_null',
        help='Purchase order of the vehicle for this deal; it receives the Bank PO number.')

    i360_invoice_to = fields.Selection(
        [('customer', 'Customer'), ('provider', 'Finance Provider')], string='Invoice to', default='customer',
        required=True, tracking=True,
        help='The party named in the finance approval (D-04). The final invoice is issued to it; the vehicle is still '
             'delivered to the customer.')

    # T-207: what happened to the invoice of each bank deal
    i360_invoice_names = fields.Char(string='Invoice', compute='_compute_i360_collection')
    i360_invoiced_amount = fields.Monetary(string='Invoiced', compute='_compute_i360_collection')
    i360_residual_amount = fields.Monetary(string='Still to Collect', compute='_compute_i360_collection')
    i360_collection_state = fields.Selection(
        [('not_invoiced', 'Not Invoiced'), ('open', 'Not Collected'), ('partial', 'Partly Collected'),
         ('paid', 'Collected'), ('reversed', 'Reversed')], string='Collection', compute='_compute_i360_collection')

    @api.depends('sale_order_id.invoice_ids.payment_state', 'sale_order_id.invoice_ids.state',
                 'sale_order_id.invoice_ids.amount_residual')
    def _compute_i360_collection(self):
        for financing in self:
            posted = financing.sudo().sale_order_id.invoice_ids.filtered(
                lambda m: m.move_type == 'out_invoice' and m.state == 'posted')
            invoices = posted.filtered(lambda m: m.payment_state != 'reversed')
            total, residual = sum(invoices.mapped('amount_total')), sum(invoices.mapped('amount_residual'))
            currency = financing.currency_id or self.env.company.currency_id
            if not invoices:
                state = 'reversed' if posted else 'not_invoiced'
            elif currency.is_zero(residual):
                state = 'paid'
            else:
                state = 'partial' if currency.compare_amounts(residual, total) < 0 else 'open'
            financing.i360_invoice_names = ', '.join((invoices or posted).mapped('name')) or False
            financing.i360_invoiced_amount = total
            financing.i360_residual_amount = residual
            financing.i360_collection_state = state

    _bank_po_unique = models.UniqueIndex(
        '(company_id, bank_po_number) WHERE bank_po_number IS NOT NULL',
        'This Bank PO number is already used on another deal of this company.',
    )

    # ------------------------------------------------------------------
    # Bank PO number
    # ------------------------------------------------------------------
    @api.model
    def _i360_clean_po(self, value):
        value = (value or '').strip()
        return value or False

    def _i360_check_bank_po_free(self, company_id, number):
        if not number:
            return
        clash = self.sudo().search([
            ('company_id', '=', company_id), ('bank_po_number', '=', number), ('id', 'not in', self.ids)], limit=1)
        if clash:
            raise ValidationError(_(
                'Bank PO number %(number)s is already used on deal %(order)s (application %(app)s) '
                'in this company.',
                number=number, order=clash.sale_order_id.name, app=clash.application_number))

    @api.model_create_multi
    def create(self, vals_list):
        seen = set()
        for vals in vals_list:
            if 'state' in vals and vals['state'] != 'draft' and not self.env.context.get(FINANCING_CTX):
                raise UserError(_('Financing records are created as drafts.'))
            if 'bank_po_number' in vals:
                vals['bank_po_number'] = self._i360_clean_po(vals['bank_po_number'])
            number = vals.get('bank_po_number')
            if number:
                company_id = self.env['sale.order'].browse(vals.get('sale_order_id')).company_id.id
                if (company_id, number) in seen:
                    raise ValidationError(_('Bank PO number %s is used twice.', number))
                seen.add((company_id, number))
                self._i360_check_bank_po_free(company_id, number)
        records = super().create(vals_list)
        records.filtered('bank_po_number')._i360_propagate_bank_po()
        return records

    def write(self, vals):
        if 'state' in vals and not self.env.context.get(FINANCING_CTX):
            raise UserError(_('The financing status changes through its buttons only.'))
        if 'i360_invoice_to' in vals and any(
                f.i360_invoice_to != vals['i360_invoice_to'] and f.i360_collection_state not in ('not_invoiced', 'reversed')
                for f in self):
            raise UserError(_('The deal is already invoiced: the invoiced party changes only through a credit note.'))
        if 'bank_po_number' in vals:
            vals = dict(vals, bank_po_number=self._i360_clean_po(vals['bank_po_number']))
            if vals['bank_po_number']:
                if len(self) > 1:
                    raise ValidationError(_('A Bank PO number belongs to one deal only.'))
                self._i360_check_bank_po_free(self.company_id.id, vals['bank_po_number'])
        res = super().write(vals)
        if {'bank_po_number', 'purchase_order_id', 'sale_order_id'} & set(vals):
            self._i360_propagate_bank_po()
        return res

    def _i360_propagate_bank_po(self):
        """Copy the Bank PO number to the deal's documents as a plain reference."""
        for financing in self:
            number = financing.bank_po_number or False
            invoices = financing.sale_order_id.invoice_ids.filtered(lambda m: m.state != 'cancel')
            purchase = financing.purchase_order_id
            if purchase:
                purchase.sudo().bank_po_number = number
                invoices |= purchase.invoice_ids.filtered(lambda m: m.state != 'cancel')
            invoices.sudo().filtered(lambda m: m.bank_po_number != number).write({'bank_po_number': number})

    # ------------------------------------------------------------------
    # Workflow
    # ------------------------------------------------------------------
    def _i360_set_state(self, state):
        self.with_context(**{FINANCING_CTX: True}).write({'state': state})

    def _i360_require(self, states):
        for financing in self:
            if financing.state not in states:
                raise UserError(_('This action is not possible in the current status.'))

    def action_submit(self):
        self._i360_require(('draft',))
        self._i360_set_state('submitted')

    def action_approve(self):
        self._i360_require(('submitted',))
        for financing in self:
            if financing.approved_amount <= 0:
                raise UserError(_('Enter the approved amount before approving.'))
        self._i360_set_state('approved')

    def action_reject(self):
        self._i360_require(('draft', 'submitted', 'approved'))
        self._i360_set_state('rejected')

    def action_release(self):
        self._i360_require(('approved',))
        for financing in self:
            if not financing.approval_letter:
                raise UserError(_('Attach the approval letter before releasing the financing.'))
        self._i360_set_state('released')

    def action_reset_to_draft(self):
        self._i360_require(('rejected',))
        self._i360_set_state('draft')
