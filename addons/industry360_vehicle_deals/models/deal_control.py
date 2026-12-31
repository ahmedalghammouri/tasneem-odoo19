"""Final Blueprint controls on a deal: quotation versions and one open quotation per customer and vehicle (T-202),
price lock after confirmation (T-205), cancellation with a reason and approval (T-209)."""
from odoo import _, api, fields, models
from odoo.exceptions import AccessError, UserError

from .i18n import _lt, activity_for
from .res_company import MANAGER_GROUP

CONTROL_CTX = 'i360_deal_control'
VERSION_FIELDS = {'order_line', 'state', 'partner_id', 'validity_date', 'pricelist_id', 'payment_term_id'}
T_CANCEL_SUMMARY = _lt('Approve the cancellation of %(order)s')
T_CANCEL_NOTE = _lt('Requested by %(who)s. Reason: %(reason)s')


class QuotationVersion(models.Model):
    _name = 'industry360.quotation.version'
    _description = 'Issued Quotation Version'
    _order = 'order_id, number desc'
    _rec_name = 'display_name'

    order_id = fields.Many2one('sale.order', string='Quotation', required=True, readonly=True, index=True,
                               ondelete='cascade')
    company_id = fields.Many2one(related='order_id.company_id', store=True, index=True)
    number = fields.Integer(string='Version', required=True, readonly=True)
    date = fields.Datetime(string='Issued on', readonly=True, default=fields.Datetime.now)
    user_id = fields.Many2one('res.users', string='Issued by', readonly=True, default=lambda self: self.env.user)
    partner_id = fields.Many2one('res.partner', string='Customer', readonly=True)
    validity_date = fields.Date(string='Valid until', readonly=True)
    currency_id = fields.Many2one('res.currency', readonly=True)
    amount_untaxed = fields.Monetary(string='Untaxed Amount', readonly=True)
    amount_total = fields.Monetary(string='Total', readonly=True)
    disc_amount = fields.Monetary(string='Discount (SR)', readonly=True)
    key = fields.Text(readonly=True)
    line_ids = fields.One2many('industry360.quotation.version.line', 'version_id', string='Lines', readonly=True)

    @api.depends('order_id.name', 'number')
    def _compute_display_name(self):
        for version in self:
            version.display_name = '%s / V%s' % (version.order_id.name, version.number)


class QuotationVersionLine(models.Model):
    _name = 'industry360.quotation.version.line'
    _description = 'Issued Quotation Version Line'

    version_id = fields.Many2one('industry360.quotation.version', required=True, readonly=True, index=True,
                                 ondelete='cascade')
    currency_id = fields.Many2one(related='version_id.currency_id')
    name = fields.Text(string='Description', readonly=True)
    vin = fields.Char(string='VIN', readonly=True)
    quantity = fields.Float(string='Quantity', readonly=True)
    price_unit = fields.Float(string='Unit Price', readonly=True, digits='Product Price')
    discount = fields.Float(string='Disc. %', readonly=True)
    price_subtotal = fields.Monetary(string='Subtotal', readonly=True)


class SaleOrder(models.Model):
    _inherit = 'sale.order'

    # -- T-202
    i360_version_ids = fields.One2many('industry360.quotation.version', 'order_id', string='Quotation Versions',
                                       readonly=True, copy=False)
    i360_version = fields.Integer(string='Quotation Version', compute='_compute_i360_version')
    i360_same_quotation_id = fields.Many2one('sale.order', string='Open Quotation for the Same Vehicle',
                                             compute='_compute_i360_same_quotation')
    i360_dup_approver_id = fields.Many2one('res.users', string='Second Quotation Allowed by', readonly=True,
                                           copy=False, tracking=True)
    i360_dup_reason = fields.Text(string='Reason for a Second Quotation', readonly=True, copy=False)
    # -- T-209
    i360_cancel_state = fields.Selection(
        [('none', 'Not Requested'), ('requested', 'Requested'), ('approved', 'Approved'), ('rejected', 'Rejected')],
        string='Cancellation Approval', default='none', readonly=True, copy=False, tracking=True)
    i360_cancel_requested_by_id = fields.Many2one('res.users', string='Cancellation Requested by', readonly=True,
                                                  copy=False)
    i360_cancel_approver_id = fields.Many2one('res.users', string='Cancellation Decided by', readonly=True,
                                              copy=False, tracking=True)
    i360_cancel_decided_on = fields.Datetime(string='Cancellation Decided on', readonly=True, copy=False)
    i360_cancel_activity_id = fields.Many2one('mail.activity', readonly=True, copy=False, ondelete='set null')

    # ------------------------------------------------------------------
    # T-202: versions and one open quotation
    # ------------------------------------------------------------------
    @api.depends('i360_version_ids')
    def _compute_i360_version(self):
        for order in self:
            order.i360_version = max(order.sudo().i360_version_ids.mapped('number'), default=0)

    def _i360_find_same_quotation(self):
        """Another issued, still valid quotation of the same customer for the same vehicle specification."""
        self.ensure_one()
        products = self._i360_vehicle_lines().product_id
        if not products or not self.partner_id:
            return self.browse()
        today = fields.Date.context_today(self)
        return self.sudo().search([
            ('id', '!=', self._origin.id), ('state', '=', 'sent'), ('i360_internal_transfer', '=', False),
            ('partner_id.commercial_partner_id', '=', self.partner_id.commercial_partner_id.id),
            ('order_line.product_id', 'in', products.ids),
            '|', ('validity_date', '=', False), ('validity_date', '>=', today)], limit=1)

    @api.depends('partner_id', 'order_line.product_id', 'state', 'i360_dup_approver_id')
    def _compute_i360_same_quotation(self):
        for order in self:
            controlled = order.state == 'draft' and order._i360_needs_controls() and not order.i360_dup_approver_id
            order.i360_same_quotation_id = order._i360_find_same_quotation() if controlled else False

    def _i360_check_same_quotation(self):
        for order in self.filtered(lambda o: not o.i360_dup_approver_id):
            other = order._i360_find_same_quotation()
            if other:
                raise UserError(_(
                    '%(customer)s already has the open quotation %(other)s (%(branch)s) for this vehicle. Change that '
                    'quotation (a new version is kept), or ask a Vehicle Manager to allow a second one.',
                    customer=order.partner_id.commercial_partner_id.name, other=other.name,
                    branch=other.company_id.name))

    def action_i360_allow_second_quotation(self, reason):
        reason = (reason or '').strip()
        if not self._i360_is_manager():
            raise AccessError(_('Only a Vehicle Manager can allow a second quotation.'))
        if not reason:
            raise UserError(_('Please give a reason.'))
        self._i360_control_write({'i360_dup_approver_id': self.env.uid, 'i360_dup_reason': reason})
        return True

    def _i360_version_key(self):
        self.ensure_one()
        lines = ['%s|%s|%s|%s|%s|%s' % (l.product_id.id, l.product_uom_qty, l.price_unit, l.discount,
                                        l.i360_vin_id.id or l.i360_reserved_vins or '', l.price_subtotal)
                 for l in self.order_line.filtered(lambda l: not l.display_type and not l.is_downpayment)]
        return '\n'.join([str(self.partner_id.id), str(self.validity_date or ''), str(self.amount_total)] + sorted(lines))

    def _i360_snapshot_version(self):
        """Keep what the customer was given; a new version only when something changed."""
        Version = self.env['industry360.quotation.version'].sudo()
        for order in self:
            key = order._i360_version_key()
            last = Version.search([('order_id', '=', order.id)], order='number desc', limit=1)
            if last.key == key:
                continue
            version = Version.create({
                'order_id': order.id, 'number': (last.number or 0) + 1, 'user_id': self.env.uid,
                'partner_id': order.partner_id.id, 'validity_date': order.validity_date,
                'currency_id': order.currency_id.id, 'amount_untaxed': order.amount_untaxed,
                'amount_total': order.amount_total, 'disc_amount': order.i360_disc_amount, 'key': key,
                'line_ids': [fields.Command.create({
                    'name': line.name, 'vin': line.i360_vin_id.name or line.i360_reserved_vins,
                    'quantity': line.product_uom_qty, 'price_unit': line.price_unit, 'discount': line.discount,
                    'price_subtotal': line.price_subtotal,
                }) for line in order.order_line.filtered(lambda l: not l.display_type and not l.is_downpayment)]})
            if last:
                order.message_post(body=_(
                    'Quotation changed: version %(new)s, total %(total)s (version %(old)s: %(previous)s).',
                    new=version.number, total=order.currency_id.format(order.amount_total), old=last.number,
                    previous=order.currency_id.format(last.amount_total)))
        return True

    def _i360_on_quotation_issued(self):
        self._i360_check_same_quotation()
        res = super()._i360_on_quotation_issued()
        self._i360_snapshot_version()
        return res

    def action_quotation_send(self):
        self.filtered(lambda o: o.state == 'draft')._i360_needs_controls()._i360_check_same_quotation()
        return super().action_quotation_send()

    # ------------------------------------------------------------------
    # T-205: the price is final once the deal is confirmed
    # ------------------------------------------------------------------
    def _should_be_locked(self):
        return super()._should_be_locked() or bool(self._i360_needs_controls())

    # ------------------------------------------------------------------
    # Guards
    # ------------------------------------------------------------------
    def _i360_control_write(self, vals):
        return self.sudo().with_context(**{CONTROL_CTX: True}).write(vals)

    def write(self, vals):
        controlled = self.env.context.get(CONTROL_CTX)
        protected = {'i360_dup_approver_id', 'i360_dup_reason', 'i360_cancel_state', 'i360_cancel_requested_by_id',
                     'i360_cancel_approver_id', 'i360_cancel_decided_on', 'i360_cancel_activity_id'}
        if protected & set(vals) and not controlled:
            raise UserError(_('Use the approval buttons to record this decision.'))
        if 'locked' in vals and not vals['locked'] and not controlled and not self._i360_is_manager() \
                and self.filtered('locked')._i360_needs_controls():
            raise AccessError(_('Only a Vehicle Manager can unlock a confirmed vehicle deal.'))
        res = super().write(vals)
        if VERSION_FIELDS & set(vals) and vals.get('state') != 'sent':
            self.filtered(lambda o: o.state in ('sent', 'sale'))._i360_needs_controls()._i360_snapshot_version()
        return res

    # ------------------------------------------------------------------
    # T-209: cancellation
    # ------------------------------------------------------------------
    def _i360_never_issued(self):
        self.ensure_one()
        return self.state == 'draft' and not self.sudo().i360_version_ids

    def _i360_check_not_delivered(self):
        for order in self:
            if order._i360_vehicle_lines().filtered(lambda l: l.qty_delivered > 0):
                raise UserError(_('Order %s is delivered and cannot be cancelled. Use a return request.', order.name))

    def action_i360_cancel_deal(self, reason):
        """The Cancel button: a Vehicle Manager cancels at once, anybody else asks for the approval."""
        reason = (reason or '').strip()
        if not reason:
            raise UserError(_('Please give a reason.'))
        for order in self:
            if order.state == 'cancel':
                raise UserError(_('%s is already cancelled.', order.name))
            order._i360_check_not_delivered()
            order.i360_cancel_reason = reason
            if order._i360_is_manager() or order._i360_never_issued():
                order._i360_control_write({'i360_cancel_state': 'approved', 'i360_cancel_approver_id': self.env.uid,
                                           'i360_cancel_requested_by_id': self.env.uid,
                                           'i360_cancel_decided_on': fields.Datetime.now()})
                order.action_cancel()
                continue
            approver = order._i360_disc_approvers('manager')[:1]
            if not approver:
                raise UserError(_('No Vehicle Manager is set up for %s to approve the cancellation.',
                                  order.company_id.name))
            order.sudo().i360_cancel_activity_id.unlink()
            activity = activity_for(order, approver, T_CANCEL_SUMMARY, T_CANCEL_NOTE, order=order.name,
                                    who=self.env.user.name, reason=reason)
            order._i360_control_write({'i360_cancel_state': 'requested', 'i360_cancel_requested_by_id': self.env.uid,
                                       'i360_cancel_approver_id': False, 'i360_cancel_decided_on': False,
                                       'i360_cancel_activity_id': activity.id if activity else False})
            order.message_post(body=_('Cancellation requested by %(user)s: %(reason)s', user=self.env.user.name,
                                      reason=reason))
        return True

    def _i360_cancel_check_pending(self):
        if not self._i360_is_manager():
            raise AccessError(_('Only a Vehicle Manager can decide a cancellation.'))
        for order in self:
            if order.i360_cancel_state != 'requested':
                raise UserError(_('No cancellation is waiting for approval on %s.', order.name))

    def action_i360_approve_cancel(self):
        self._i360_cancel_check_pending()
        for order in self:
            order.sudo().i360_cancel_activity_id.action_feedback(feedback=_('Approved'))
            order._i360_control_write({'i360_cancel_state': 'approved', 'i360_cancel_approver_id': self.env.uid,
                                       'i360_cancel_decided_on': fields.Datetime.now()})
            order.action_cancel()
        return True

    def action_i360_reject_cancel(self, reason):
        self._i360_cancel_check_pending()
        reason = (reason or '').strip()
        if not reason:
            raise UserError(_('Please give a reason.'))
        for order in self:
            order.sudo().i360_cancel_activity_id.action_feedback(feedback=reason)
            order._i360_control_write({'i360_cancel_state': 'rejected', 'i360_cancel_approver_id': self.env.uid,
                                       'i360_cancel_decided_on': fields.Datetime.now()})
            order.message_post(body=_('Cancellation rejected by %(user)s: %(reason)s', user=self.env.user.name,
                                      reason=reason))
        return True

    def action_cancel(self):
        # A confirmed deal is locked (T-205); the cancellation checks below decide, not the lock.
        self._i360_needs_controls().filtered('locked')._i360_control_write({'locked': False})
        return super().action_cancel()

    def _action_cancel(self):
        orders = self._i360_needs_controls()
        orders._i360_check_not_delivered()
        if not self.env.su:
            for order in orders:
                if not (order.i360_cancel_reason or '').strip():
                    raise UserError(_('Please enter a cancellation reason on order %s.', order.name))
                if not (order._i360_is_manager() or order._i360_never_issued()
                        or order.i360_cancel_state == 'approved'):
                    raise UserError(_('Cancelling %s needs the approval of a Vehicle Manager: use "Cancel Deal" '
                                      'to request it.', order.name))
        return super()._action_cancel()

    def action_draft(self):
        reopened = self.filtered(lambda o: o.state == 'cancel')
        res = super().action_draft()
        reopened._i360_control_write({
            'i360_cancel_state': 'none', 'i360_cancel_requested_by_id': False, 'i360_cancel_approver_id': False,
            'i360_cancel_decided_on': False, 'i360_cancel_reason': False, 'i360_dup_approver_id': False,
            'i360_dup_reason': False})
        return res
