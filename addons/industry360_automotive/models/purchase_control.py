"""T-221 shipment details and vehicles on the way; T-223 approval of vendor bill differences."""
from odoo import _, api, fields, models
from odoo.exceptions import AccessError, UserError
from odoo.tools import float_compare

VARIANCE_CTX = 'i360_variance_engine'


class PurchaseOrder(models.Model):
    _inherit = 'purchase.order'

    i360_has_vehicle = fields.Boolean(compute='_compute_i360_has_vehicle', store=True, string='Vehicle Purchase')
    i360_bill_of_lading = fields.Char(string='Bill of Lading', copy=False, tracking=True)
    i360_vessel = fields.Char(string='Vessel / Voyage', copy=False, tracking=True)
    i360_container = fields.Char(string='Container Numbers', copy=False, tracking=True)
    i360_port = fields.Char(string='Arrival Port', copy=False, tracking=True)
    i360_shipped_on = fields.Date(string='Shipped On', copy=False, tracking=True)
    i360_eta = fields.Date(string='Expected at Port', copy=False, tracking=True)

    @api.depends('order_line.product_id.is_vehicle')
    def _compute_i360_has_vehicle(self):
        for order in self:
            order.i360_has_vehicle = any(order.order_line.product_id.mapped('is_vehicle'))


class PurchaseOrderLine(models.Model):
    _inherit = 'purchase.order.line'

    i360_qty_on_the_way = fields.Float(
        string='On the Way', compute='_compute_i360_qty_on_the_way', store=True, digits='Product Unit',
        help='Vehicles ordered on a confirmed purchase order and not received yet.')
    i360_bill_of_lading = fields.Char(related='order_id.i360_bill_of_lading', store=True)
    i360_vessel = fields.Char(related='order_id.i360_vessel', store=True)
    i360_container = fields.Char(related='order_id.i360_container')
    i360_eta = fields.Date(related='order_id.i360_eta', store=True)

    @api.depends('product_id.is_vehicle', 'product_qty', 'qty_received', 'state')
    def _compute_i360_qty_on_the_way(self):
        for line in self:
            confirmed = line.product_id.is_vehicle and line.state in ('purchase', 'done')
            line.i360_qty_on_the_way = max(line.product_qty - line.qty_received, 0.0) if confirmed else 0.0


class AccountMove(models.Model):
    _inherit = 'account.move'

    i360_variance_note = fields.Text(string='Differences from the Purchase Order',
                                     compute='_compute_i360_variance')
    i360_variance_open = fields.Boolean(compute='_compute_i360_variance')
    i360_variance_key = fields.Text(readonly=True, copy=False)
    i360_variance_approver_id = fields.Many2one('res.users', string='Differences Approved by', readonly=True,
                                                copy=False, tracking=True)
    i360_variance_approved_on = fields.Datetime(string='Differences Approved on', readonly=True, copy=False)

    def _i360_bill_variances(self):
        """Price or quantity differences between a vendor bill and its purchase order, one text per line."""
        self.ensure_one()
        if self.move_type != 'in_invoice' or not self.company_id.i360_bill_variance_check:
            return []
        result = []
        for line in self.invoice_line_ids.filtered(lambda l: l.purchase_line_id and l.display_type == 'product'):
            po_line = line.purchase_line_id
            name = line.product_id.display_name or line.name or po_line.name
            if line.quantity and po_line.product_qty and line.currency_id == po_line.currency_id \
                    and line.product_uom_id == po_line.product_uom_id:
                billed = line.price_subtotal / line.quantity
                ordered = po_line.price_subtotal / po_line.product_qty
                if not line.currency_id.is_zero(billed - ordered):
                    result.append(_('%(item)s: billed at %(billed)s, ordered at %(ordered)s.', item=name,
                                    billed=line.currency_id.format(billed), ordered=line.currency_id.format(ordered)))
            on_receipt = po_line.product_id.purchase_method == 'receive'
            allowed = po_line.qty_received if on_receipt else po_line.product_qty
            if float_compare(po_line.qty_invoiced, allowed, precision_digits=2) > 0:
                text = _('%(item)s: %(billed)s billed in total, %(allowed)s received.') if on_receipt \
                    else _('%(item)s: %(billed)s billed in total, %(allowed)s ordered.')
                result.append(text % {'item': name, 'billed': po_line.qty_invoiced, 'allowed': allowed})
        return result

    @api.depends('invoice_line_ids.price_subtotal', 'invoice_line_ids.quantity', 'invoice_line_ids.purchase_line_id',
                 'i360_variance_key', 'state')
    def _compute_i360_variance(self):
        for move in self:
            text = '\n'.join(move.sudo()._i360_bill_variances()) if move.state == 'draft' else ''
            move.i360_variance_note = text or (move.i360_variance_key if move.state == 'posted' else False)
            move.i360_variance_open = bool(text) and text != move.i360_variance_key

    def write(self, vals):
        if {'i360_variance_key', 'i360_variance_approver_id', 'i360_variance_approved_on'} & set(vals) \
                and not self.env.context.get(VARIANCE_CTX):
            raise UserError(_('Use "Approve Differences" to record the approval.'))
        return super().write(vals)

    def action_i360_approve_variance(self):
        if not self.env.user.has_group('purchase.group_purchase_manager'):
            raise AccessError(_('Only a purchase manager can approve the differences of a vendor bill.'))
        for move in self.filtered(lambda m: m.state == 'draft'):
            text = '\n'.join(move.sudo()._i360_bill_variances())
            if not text:
                continue
            move.sudo().with_context(**{VARIANCE_CTX: True}).write({
                'i360_variance_key': text, 'i360_variance_approver_id': self.env.uid,
                'i360_variance_approved_on': fields.Datetime.now()})
            move.sudo().message_post(body=_('Differences approved by %(user)s: %(text)s', user=self.env.user.name,
                                            text=text))
        return True

    def _post(self, soft=True):
        if not self.env.su:  # bills created by the inter-branch rules are posted by the system
            for move in self:
                text = '\n'.join(move.sudo()._i360_bill_variances())
                if text and text != move.i360_variance_key:
                    raise UserError(_(
                        'Bill %(bill)s differs from its purchase order. A purchase manager must approve the '
                        'differences before it is posted:\n%(text)s', bill=move.ref or move.display_name, text=text))
        return super()._post(soft=soft)


class SaleOrder(models.Model):
    _inherit = 'sale.order'

    def _create_invoices(self, grouped=False, final=False, date=None):
        # T-207: the Bank PO number must be known before a financed sale is invoiced.
        for order in self.filtered('company_id.i360_bank_po_required'):
            financing = order.i360_financing_ids.filtered(lambda f: f.state != 'rejected')
            if financing and not order.bank_po_number:
                raise UserError(_(
                    'Order %(order)s is financed by %(bank)s: enter the Bank PO number on the financing record '
                    'before invoicing.', order=order.name, bank=financing[:1].provider_id.name))
        return super()._create_invoices(grouped=grouped, final=final, date=date)
