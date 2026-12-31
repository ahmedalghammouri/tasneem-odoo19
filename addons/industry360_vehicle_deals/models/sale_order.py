import base64

from odoo import _, api, fields, models
from odoo.exceptions import AccessError, UserError
from odoo.tools.misc import file_path
from odoo.tools import float_compare, float_is_zero
from odoo.tools.sql import column_exists

from .i18n import T_DISC_NOTE, T_DISC_SUMMARY, activity_for, money, selection_label
from .res_company import GM_GROUP, MANAGER_GROUP

DEAL_STAGES = [
    ('quotation', 'Quotation'),
    ('reserved', 'Reserved'),
    ('deposit', 'Deposit Received'),
    ('financing', 'Financing Approved'),
    ('invoiced', 'Invoiced'),
    ('ready', 'Ready for Handover'),
    ('delivered', 'Delivered'),
    ('cancel', 'Cancelled'),
]
DISC_STATES = [('none', 'Not Requested'), ('requested', 'Requested'), ('approved', 'Approved'),
               ('rejected', 'Rejected')]
LEVELS = [('none', 'Salesperson'), ('manager', 'Vehicle Manager'), ('gm', 'General Manager')]
LEVEL_RANK = {'none': 0, 'manager': 1, 'gm': 2}
DISC_CTX = 'i360_disc_engine'


class SaleOrder(models.Model):
    _inherit = 'sale.order'

    # ------------------------------------------------------------------
    # Deal stage (computed from existing states; no stage table)
    # ------------------------------------------------------------------
    i360_deal_stage = fields.Selection(
        DEAL_STAGES, string='Deal Stage', compute='_compute_i360_deal_stage', store=True, index=True,
        group_expand='_i360_expand_deal_stages')
    i360_deal_stage_date = fields.Datetime(string='In Stage Since', compute='_compute_i360_deal_stage', store=True)
    i360_deal_days = fields.Integer(string='Days in Stage', compute='_compute_i360_deal_days')
    i360_deal_lot_id = fields.Many2one('stock.lot', string='Deal Vehicle', compute='_compute_i360_deal_lot')
    i360_deal_image = fields.Image(string='Vehicle Photo', compute='_compute_i360_deal_lot')
    i360_deal_spec = fields.Char(string='Model and Spec', compute='_compute_i360_deal_lot')
    i360_payment_type = fields.Selection([('cash', 'Cash'), ('finance', 'Finance')], string='Payment',
                                         compute='_compute_i360_payment_type', store=True)
    i360_dms_locked = fields.Boolean(compute='_compute_i360_dms_locked')
    i360_has_used_vehicle = fields.Boolean(compute='_compute_i360_has_used_vehicle', string='Sells a Used Car')
    i360_fr07_pending = fields.Boolean(compute='_compute_i360_has_used_vehicle')

    # ------------------------------------------------------------------
    # Price breakdown
    # ------------------------------------------------------------------
    i360_list_total = fields.Monetary(string='List Price Total', compute='_compute_i360_discount', store=True)
    i360_disc_amount = fields.Monetary(string='Discount (SR)', compute='_compute_i360_discount', store=True)
    i360_disc_pct = fields.Float(string='Discount (%)', compute='_compute_i360_discount', store=True,
                                 digits=(16, 2), aggregator='avg')
    i360_acc_total = fields.Monetary(string='Accessories (list price)', compute='_compute_i360_accessories')
    i360_acc_compl_amount = fields.Monetary(string='Complimentary Accessories', compute='_compute_i360_accessories')
    i360_tradein_ids = fields.One2many('industry360.vehicle.tradein', 'sale_order_id', string='Trade-ins')
    i360_tradein_allowance = fields.Monetary(string='Trade-in Allowance', compute='_compute_i360_breakdown')
    i360_financed_amount = fields.Monetary(string='Financed Amount (approved)', compute='_compute_i360_breakdown')
    i360_down_payment = fields.Monetary(string='Customer Down Payment', compute='_compute_i360_breakdown')
    i360_balance_due = fields.Monetary(string='Balance Due', compute='_compute_i360_breakdown')
    i360_bank_amount = fields.Monetary(string='Amount for the Bank', compute='_compute_i360_breakdown',
                                       help='Total minus deposits, trade-in allowance and customer down payment.')
    i360_finance_provider_id = fields.Many2one('res.partner', string='Finance Provider',
                                               compute='_compute_i360_breakdown')

    # ------------------------------------------------------------------
    # SAL-01 discount approval
    # ------------------------------------------------------------------
    i360_disc_level_required = fields.Selection(LEVELS, string='Approval Needed',
                                                compute='_compute_i360_disc_status')
    i360_disc_ok = fields.Boolean(string='Discount Covered', compute='_compute_i360_disc_status')
    i360_disc_state = fields.Selection(DISC_STATES, string='Discount Approval', default='none', copy=False,
                                       readonly=True, tracking=True)
    i360_disc_requested_by_id = fields.Many2one('res.users', string='Requested by', readonly=True, copy=False)
    i360_disc_requested_on = fields.Datetime(string='Requested on', readonly=True, copy=False)
    i360_disc_approver_id = fields.Many2one('res.users', string='Approver', readonly=True, copy=False,
                                            tracking=True)
    i360_disc_decided_on = fields.Datetime(string='Decided on', readonly=True, copy=False)
    i360_disc_approved_amount = fields.Monetary(string='Approved Discount (SR)', readonly=True, copy=False)
    i360_disc_approved_pct = fields.Float(string='Approved Discount (%)', readonly=True, copy=False,
                                          digits=(16, 2))
    i360_disc_approval_level = fields.Selection(LEVELS, string='Approved at Level', readonly=True, copy=False)
    i360_disc_reason = fields.Text(string='Approval Reason', readonly=True, copy=False)
    i360_disc_key = fields.Char(readonly=True, copy=False)

    # ------------------------------------------------------------------
    # Checklists (HND-01, HND-02, FNC-02)
    # ------------------------------------------------------------------
    i360_checklist_line_ids = fields.One2many('industry360.deal.checklist.line', 'order_id', string='Checklists')
    i360_doc_line_ids = fields.One2many('industry360.deal.checklist.line', 'order_id', string='Documents',
                                        domain=[('checklist_type', '=', 'documents'), ('applicable', '=', True)])
    i360_handover_line_ids = fields.One2many('industry360.deal.checklist.line', 'order_id',
                                             string='Handover Checklist', domain=[('checklist_type', '=', 'handover'), ('applicable', '=', True)])
    i360_docs_missing = fields.Integer(string='Required Documents Missing', compute='_compute_i360_checklists')
    i360_handover_missing = fields.Integer(string='Required Handover Items Missing',
                                           compute='_compute_i360_checklists')
    i360_docs_done = fields.Char(string='Documents Done', compute='_compute_i360_checklists')
    i360_handover_override_by_id = fields.Many2one('res.users', string='Handover Checklist Overridden by',
                                                   readonly=True, copy=False)
    i360_handover_override_reason = fields.Text(string='Override Reason', readonly=True, copy=False)
    i360_handover_override_on = fields.Datetime(string='Overridden on', readonly=True, copy=False)

    # ------------------------------------------------------------------
    # FNC-03 and blockers
    # ------------------------------------------------------------------
    i360_fnc_invoice_total = fields.Monetary(string='Invoice Total', compute='_compute_i360_fnc03')
    i360_fnc_parts_total = fields.Monetary(string='Covered by Financing, Deposits and Trade-in',
                                           compute='_compute_i360_fnc03')
    i360_fnc_difference = fields.Monetary(string='Difference', compute='_compute_i360_fnc03')
    i360_fnc_mismatch = fields.Boolean(string='Financing Mismatch', compute='_compute_i360_fnc03')
    i360_deal_blocked = fields.Boolean(string='Blocked', compute='_compute_i360_blockers')
    i360_deal_blockers = fields.Text(string='What Blocks the Next Step', compute='_compute_i360_blockers')
    i360_reservation_count = fields.Integer(compute='_compute_i360_deal_counts')
    i360_financing_count = fields.Integer(compute='_compute_i360_deal_counts')
    i360_tradein_count = fields.Integer(compute='_compute_i360_deal_counts')
    i360_handover_count = fields.Integer(compute='_compute_i360_deal_counts')

    # ==================================================================
    # Computes
    # ==================================================================
    @api.model
    def _i360_expand_deal_stages(self, stages, domain):
        return [key for key, _label in DEAL_STAGES if key != 'cancel']

    def _i360_posted_invoices(self):
        self.ensure_one()
        return self.order_line.invoice_lines.move_id.filtered(
            lambda m: m.move_type == 'out_invoice' and m.state == 'posted' and m.payment_state != 'reversed')

    def _i360_deal_lots(self):
        self.ensure_one()
        return self.i360_reservation_ids.filtered(lambda r: r.state in ('active', 'converted')).lot_id

    def _i360_deal_stage_value(self):
        self.ensure_one()
        if self.state == 'cancel':
            return 'cancel'
        lots = self._i360_deal_lots()
        if lots and all(lot.commercial_state == 'delivered' for lot in lots):
            return 'delivered'
        if lots and any(lot.commercial_state in ('ready', 'delivered') for lot in lots):
            return 'ready'
        if self._i360_posted_invoices():
            return 'invoiced'
        if self.i360_financing_ids.filtered(lambda f: f.state in ('approved', 'released')):
            return 'financing'
        if self.i360_vm_deposit_ids.filtered(lambda d: d.state not in ('draft', 'cancelled', 'transferred')):
            return 'deposit'
        if lots:
            return 'reserved'
        return 'quotation'

    @api.depends('state', 'i360_reservation_ids.state', 'i360_reservation_ids.lot_id.commercial_state',
                 'i360_vm_deposit_ids.state', 'i360_financing_ids.state',
                 'order_line.invoice_lines.move_id.state', 'order_line.invoice_lines.move_id.payment_state')
    def _compute_i360_deal_stage(self):
        # The previous stage and its date are read from the table, so the date only moves when
        # the stage really changes.
        old = {}
        ids = tuple(i for i in self._ids if isinstance(i, int))
        if ids and column_exists(self.env.cr, 'sale_order', 'i360_deal_stage_date'):
            self.env.cr.execute('SELECT id, i360_deal_stage, i360_deal_stage_date FROM sale_order WHERE id IN %s',
                                [ids])
            old = {row[0]: (row[1], row[2]) for row in self.env.cr.fetchall()}
        now = fields.Datetime.now()
        for order in self:
            stage = order._i360_deal_stage_value() if order.i360_has_vehicle else False
            previous_stage, previous_date = old.get(order._origin.id or order.id, (None, None))
            order.i360_deal_stage = stage
            order.i360_deal_stage_date = previous_date if (stage == previous_stage and previous_date) else now

    def _compute_i360_deal_days(self):
        now = fields.Datetime.now()
        for order in self:
            since = order.i360_deal_stage_date or order.create_date or now
            order.i360_deal_days = max((now - since).days, 0)

    @api.depends('i360_reservation_ids.state', 'i360_reservation_ids.lot_id', 'order_line.product_id')
    def _compute_i360_deal_lot(self):
        for order in self:
            lot = order._i360_deal_lots()[:1]
            vehicle_line = order.order_line.filtered(lambda l: l.product_id.is_vehicle)[:1]
            order.i360_deal_lot_id = lot
            # v0.8.1 fallback: vehicle photo, spec image, model image, then a neutral car silhouette.
            product = lot.product_id or vehicle_line.product_id
            order.i360_deal_image = (lot.i360_vm_image_512 if lot else False) or product.image_512 \
                or product.product_tmpl_id.image_512 or self._i360_silhouette()
            order.i360_deal_spec = (lot.product_id or vehicle_line.product_id).display_name or False

    @api.model
    def _i360_silhouette(self):
        with open(file_path('industry360_vehicle_deals/static/src/img/car_silhouette.png'), 'rb') as image:
            return base64.b64encode(image.read())

    @api.depends('i360_financing_ids.state')
    def _compute_i360_payment_type(self):
        for order in self:
            financed = order.i360_financing_ids.filtered(lambda f: f.state != 'rejected')
            order.i360_payment_type = 'finance' if financed else 'cash'

    @api.depends('company_id.dms_owns_vehicle_sales', 'standalone_channel', 'i360_has_vehicle')
    def _compute_i360_dms_locked(self):
        for order in self:
            order.i360_dms_locked = bool(order.i360_has_vehicle and order.company_id.dms_owns_vehicle_sales
                                         and not order.standalone_channel)

    @api.depends('order_line.product_id', 'company_id.i360_fr07_confirmed')
    def _compute_i360_has_used_vehicle(self):
        for order in self:
            used = any(order.order_line.product_id.product_tmpl_id.mapped('i360_is_used'))
            order.i360_has_used_vehicle = used
            order.i360_fr07_pending = used and not order.company_id.i360_fr07_confirmed

    def _i360_discount_lines(self):
        if self.i360_internal_transfer:
            # Inter-branch transfer at cost: not a customer deal, no discount.
            return self.order_line.browse()
        return self.order_line.filtered(
            lambda l: not l.display_type and not l.is_downpayment and l.product_id and l.i360_list_price_unit)

    @api.depends('order_line.i360_list_price_unit', 'order_line.product_uom_qty', 'order_line.price_subtotal',
                 'order_line.i360_acc_charge', 'order_line.display_type', 'order_line.is_downpayment',
                 'order_line.is_reward_line')
    def _compute_i360_discount(self):
        for order in self:
            list_total = disc = 0.0
            for line in order._i360_discount_lines():
                line_list = line.i360_list_price_unit * line.product_uom_qty
                list_total += line_list
                disc += max(line_list - line.price_subtotal, 0.0)
            # A manual discount on the whole order is a negative line without a list price: it counts too.
            # Promotions and coupons do not: their programs are approved when they are set up.
            manual = order.order_line.browse() if order.i360_internal_transfer else order.order_line.filtered(
                lambda l: not l.display_type and not l.is_downpayment and not l.is_reward_line
                and not l.i360_list_price_unit and l.price_subtotal < 0)
            disc -= sum(manual.mapped('price_subtotal'))
            currency = order.currency_id or order.company_id.currency_id
            order.i360_list_total = list_total
            order.i360_disc_amount = currency.round(disc) if currency else disc
            order.i360_disc_pct = round(100.0 * disc / list_total, 2) if list_total else 0.0

    @api.depends('order_line.i360_list_price_unit', 'order_line.product_uom_qty', 'order_line.i360_acc_charge')
    def _compute_i360_accessories(self):
        for order in self:
            lines = order._i360_discount_lines().filtered('i360_is_accessory')
            order.i360_acc_total = sum(l.i360_list_price_unit * l.product_uom_qty for l in lines)
            order.i360_acc_compl_amount = sum(l.i360_list_price_unit * l.product_uom_qty for l in lines
                                              if l.i360_acc_charge == 'complimentary')

    def _compute_i360_breakdown(self):
        for order in self:
            tradeins = order.i360_tradein_ids.filtered(lambda t: t.state in ('accepted', 'received'))
            financing = order._i360_financing()
            deposits = order.i360_vm_deposit_received
            allowance = sum(tradeins.mapped('approved_value'))
            order.i360_tradein_allowance = allowance
            order.i360_financed_amount = financing.approved_amount
            order.i360_down_payment = financing.customer_down_payment
            order.i360_finance_provider_id = financing.provider_id
            order.i360_balance_due = order.amount_total - deposits - allowance - financing.approved_amount
            order.i360_bank_amount = order.amount_total - deposits - allowance - financing.customer_down_payment

    @api.depends('i360_disc_amount', 'i360_disc_pct', 'i360_disc_state', 'i360_disc_key', 'i360_disc_approval_level')
    def _compute_i360_disc_status(self):
        for order in self:
            required = order._i360_disc_required_level()
            order.i360_disc_level_required = required
            order.i360_disc_ok = required == 'none' or (
                order.i360_disc_state == 'approved' and order.i360_disc_key == order._i360_disc_current_key()
                and LEVEL_RANK[order.i360_disc_approval_level or 'none'] >= LEVEL_RANK[required])

    def _compute_i360_checklists(self):
        for order in self:
            lines = order.i360_checklist_line_ids.filtered(lambda l: l.applicable)
            docs = lines.filtered(lambda l: l.checklist_type == 'documents')
            order.i360_docs_missing = len(docs.filtered(lambda l: l.required and not l.done))
            order.i360_handover_missing = len(lines.filtered(
                lambda l: l.checklist_type == 'handover' and l.required and not l.done))
            order.i360_docs_done = '%s / %s' % (len(docs.filtered('done')), len(docs))

    def _compute_i360_fnc03(self):
        for order in self:
            check = order._i360_fnc03()
            order.i360_fnc_invoice_total = check['invoice_total'] if check else 0.0
            order.i360_fnc_parts_total = check['parts_total'] if check else 0.0
            order.i360_fnc_difference = check['difference'] if check else 0.0
            order.i360_fnc_mismatch = bool(check and check['mismatch'])

    def _compute_i360_blockers(self):
        for order in self:
            reasons = order._i360_deal_blocker_reasons() if order.i360_has_vehicle and not order.i360_internal_transfer else []
            order.i360_deal_blocked = bool(reasons)
            order.i360_deal_blockers = '\n'.join(reasons)

    def _compute_i360_deal_counts(self):
        Handover = self.env['industry360.vehicle.handover']
        for order in self:
            order.i360_reservation_count = len(order.i360_reservation_ids)
            order.i360_financing_count = len(order.i360_financing_ids)
            order.i360_tradein_count = len(order.i360_tradein_ids)
            order.i360_handover_count = Handover.search_count([('sale_order_id', '=', order.id)]) if order.id else 0

    # ==================================================================
    # Blockers
    # ==================================================================
    def _i360_deal_blocker_reasons(self):
        self.ensure_one()
        reasons = []
        if self.state in ('draft', 'sent') and not self.i360_disc_ok:
            reasons.append(_('Discount approval pending (%(level)s).', level=self._i360_level_label(self.i360_disc_level_required)))
        stage = self.i360_deal_stage
        if self.state == 'sale' and stage not in ('ready', 'delivered', 'cancel'):
            if self.i360_docs_missing:
                reasons.append(_('%s required document(s) missing.', self.i360_docs_missing))
            if self.i360_fnc_mismatch:
                reasons.append(_('Financing does not match the invoice (difference %s).',
                                 self.currency_id.format(self.i360_fnc_difference)))
        if stage == 'ready' and self.i360_handover_missing and not self.i360_handover_override_by_id:
            reasons.append(_('%s required handover item(s) open.', self.i360_handover_missing))
        return reasons

    # ==================================================================
    # SAL-01 discount approval
    # ==================================================================
    def _i360_disc_current_key(self):
        self.ensure_one()
        parts = sorted('%s:%s:%s:%s:%s' % (l.product_id.id, l.product_uom_qty, l.price_unit, l.discount,
                                           l.i360_acc_charge or '') for l in self._i360_discount_lines())
        return '|'.join(parts) + '#%s' % self.i360_disc_amount

    def _i360_disc_required_level(self):
        self.ensure_one()
        currency = self.currency_id or self.company_id.currency_id
        disc, pct = self.i360_disc_amount, self.i360_disc_pct
        if not self.i360_has_vehicle or float_is_zero(disc, precision_rounding=currency.rounding):
            return 'none'
        company = self.company_id
        within_sales = (float_compare(pct, company.i360_disc_sales_pct, precision_digits=2) <= 0
                        and float_compare(disc, company.i360_disc_sales_amount, precision_rounding=currency.rounding) <= 0)
        if within_sales:
            return 'none'
        within_manager = ((not company.i360_disc_manager_pct
                           or float_compare(pct, company.i360_disc_manager_pct, precision_digits=2) <= 0)
                          and (not company.i360_disc_manager_amount
                               or float_compare(disc, company.i360_disc_manager_amount,
                                                precision_rounding=currency.rounding) <= 0))
        return 'manager' if within_manager else 'gm'

    def _i360_level_label(self, level):
        return dict(self._fields['i360_disc_level_required']._description_selection(self.env)).get(level, level)

    @api.model
    def _i360_user_disc_level(self, user=None):
        user = user or self.env.user
        if user.has_group(GM_GROUP):
            return 'gm'
        if user.has_group(MANAGER_GROUP):
            return 'manager'
        return 'none'

    def _i360_disc_set(self, vals):
        return self.with_context(**{DISC_CTX: True}).write(vals)

    def write(self, vals):
        protected = {'i360_disc_state', 'i360_disc_requested_by_id', 'i360_disc_requested_on', 'i360_disc_approver_id',
                     'i360_disc_decided_on', 'i360_disc_approved_amount', 'i360_disc_approved_pct',
                     'i360_disc_approval_level', 'i360_disc_reason', 'i360_disc_key',
                     'i360_handover_override_by_id', 'i360_handover_override_reason', 'i360_handover_override_on'}
        if protected & set(vals) and not self.env.context.get(DISC_CTX):
            raise UserError(_('Use the approval buttons to record a discount or override decision.'))
        return super().write(vals)

    def _i360_disc_check_reset(self):
        """Any change to price, discount or accessories after a request or an approval resets it."""
        for order in self.filtered(lambda o: o.i360_disc_state in ('requested', 'approved')):
            if order.i360_disc_key != order._i360_disc_current_key():
                order._i360_disc_set({'i360_disc_state': 'none', 'i360_disc_key': False,
                                      'i360_disc_approval_level': False})
                order.sudo().activity_unlink(['mail.mail_activity_data_todo'])
                order.message_post(body=_('Discount approval reset: the price, discount or accessories changed.'))

    def _i360_disc_approvers(self, level):
        group = self.env.ref(GM_GROUP if level == 'gm' else MANAGER_GROUP)
        return group.sudo().all_user_ids.filtered(
            lambda u: self.company_id in u.company_ids and u.active and not u.share and u.id != 1
            and u != self.env.user)

    def action_i360_request_discount_approval(self):
        for order in self:
            required = order._i360_disc_required_level()
            if required == 'none':
                raise UserError(_('The discount of %s is within your limit: no approval is needed.', order.name))
            if order.state not in ('draft', 'sent'):
                raise UserError(_('A discount can only be approved on a quotation.'))
            approvers = order._i360_disc_approvers(required)
            if not approvers:
                raise UserError(_('No %(level)s is set up for %(branch)s to approve this discount.',
                                  level=order._i360_level_label(required), branch=order.company_id.name))
            order._i360_disc_set({
                'i360_disc_state': 'requested', 'i360_disc_requested_by_id': self.env.user.id,
                'i360_disc_requested_on': fields.Datetime.now(), 'i360_disc_key': order._i360_disc_current_key(),
                'i360_disc_approver_id': False, 'i360_disc_decided_on': False, 'i360_disc_reason': False,
                'i360_disc_approval_level': False})
            # In the approver's language, amounts formatted in that language (v0.8.1).
            activity_for(order, approvers[:1], T_DISC_SUMMARY, T_DISC_NOTE, order=order.name,
                         amount=money(order.currency_id, order.i360_disc_amount), pct=order.i360_disc_pct,
                         list=money(order.currency_id, order.i360_list_total),
                         level=selection_label(order, 'i360_disc_level_required', required))
            order.message_post(body=_('Discount approval requested by %(user)s: %(amount)s (%(pct)s%%).',
                                      user=self.env.user.name, amount=order.currency_id.format(order.i360_disc_amount),
                                      pct=order.i360_disc_pct))
        return True

    def _i360_disc_decide(self, approve, reason):
        reason = (reason or '').strip()
        if not reason:
            raise UserError(_('Please give a reason.'))
        user_level = self._i360_user_disc_level()
        for order in self:
            required = order._i360_disc_required_level()
            if order.i360_disc_state != 'requested':
                raise UserError(_('No discount approval is pending on %s.', order.name))
            if order.i360_disc_key != order._i360_disc_current_key():
                order._i360_disc_check_reset()
                raise UserError(_('The deal changed after the request; request the approval again.'))
            if LEVEL_RANK[user_level] < max(LEVEL_RANK[required], 1):
                raise AccessError(_('This discount needs a %s.', order._i360_level_label(required)))
            order._i360_disc_set({
                'i360_disc_state': 'approved' if approve else 'rejected',
                'i360_disc_approver_id': self.env.user.id, 'i360_disc_decided_on': fields.Datetime.now(),
                'i360_disc_approved_amount': order.i360_disc_amount if approve else 0.0,
                'i360_disc_approved_pct': order.i360_disc_pct if approve else 0.0,
                'i360_disc_approval_level': user_level if approve else False,
                'i360_disc_reason': reason})
            order.sudo().activity_feedback(['mail.mail_activity_data_todo'], feedback=reason)
            order.message_post(body=(_('Discount %(amount)s (%(pct)s%%) approved by %(user)s: %(reason)s')
                                     if approve else _('Discount %(amount)s (%(pct)s%%) rejected by %(user)s: %(reason)s'))
                               % {'amount': order.currency_id.format(order.i360_disc_amount), 'pct': order.i360_disc_pct,
                                  'user': self.env.user.name, 'reason': reason})
        return True

    def action_i360_approve_discount(self, reason=None):
        return self._i360_disc_decide(True, reason or self.env.context.get('i360_reason'))

    def action_i360_reject_discount(self, reason=None):
        return self._i360_disc_decide(False, reason or self.env.context.get('i360_reason'))

    def _i360_disc_confirm_error(self):
        self.ensure_one()
        required = self._i360_disc_required_level()
        if required == 'none' or self.env.su:
            return False
        if LEVEL_RANK[self._i360_user_disc_level()] >= LEVEL_RANK[required]:
            return False
        self.invalidate_recordset(['i360_disc_ok'])
        if self.i360_disc_ok:
            return False
        return _('Deal %(order)s gives a discount of %(amount)s (%(pct)s%% of the list price), above your limit. '
                 'Request the approval of a %(level)s first.', order=self.name,
                 amount=self.currency_id.format(self.i360_disc_amount), pct=self.i360_disc_pct,
                 level=self._i360_level_label(required))

    def action_i360_open_reason_wizard(self):
        self.ensure_one()
        operation = self.env.context.get('i360_operation')
        names = {'disc_approve': _('Approve Discount'), 'disc_reject': _('Reject Discount'),
                 'handover_override': _('Override Handover Checklist'), 'deal_cancel': _('Cancel Deal'),
                 'cancel_reject': _('Reject Cancellation'), 'dup_allow': _('Allow a Second Quotation')}
        return {'type': 'ir.actions.act_window', 'name': names.get(operation, _('Reason')),
                'res_model': 'industry360.deal.reason.wizard', 'view_mode': 'form', 'target': 'new',
                'context': {'default_res_model': self._name, 'default_res_id': self.id,
                            'default_operation': operation}}

    # ==================================================================
    # Confirmation, checklists, accessories
    # ==================================================================
    @api.model_create_multi
    def create(self, vals_list):
        orders = super().create(vals_list)
        orders._i360_checklist_generate()
        return orders

    def action_confirm(self):
        for order in self:
            error = order._i360_disc_confirm_error()
            if error:
                raise UserError(error)
            # v0.8.1: a used car without a sale price cannot be sold until a Vehicle Manager sets one.
            unpriced = order.order_line.product_id.filtered(
                lambda p: p.product_tmpl_id.i360_is_used and not p.sudo().lst_price)
            if unpriced:
                raise UserError(_('Used car %s has no sale price yet. A Vehicle Manager must set it on the vehicle '
                                  'before the deal can be confirmed.', unpriced[0].display_name))
        res = super().action_confirm()
        self._i360_checklist_generate()
        return res

    def _i360_checklist_generate(self):
        Item = self.env['industry360.deal.checklist.template.item'].sudo()
        Line = self.env['industry360.deal.checklist.line'].sudo()
        for order in self.filtered(lambda o: o.i360_has_vehicle and not o.i360_internal_transfer):
            items = Item.search([
                ('active', '=', True), ('template_id.active', '=', True),
                '|', ('template_id.company_id', '=', False), ('template_id.company_id', '=', order.company_id.id)])
            missing = items - order.sudo().i360_checklist_line_ids.item_id
            if missing:
                Line.create([{'order_id': order.id, 'item_id': item.id} for item in missing])
        return True

    def action_i360_load_checklists(self):
        self._i360_checklist_generate()
        return True

    def _i360_fitted_accessory_lines(self):
        self.ensure_one()
        return self.order_line.filtered(
            lambda l: l.i360_is_accessory and l.i360_acc_fitting == 'fitted' and l.product_uom_qty > 0)

    def _i360_fill_fitted_accessories(self, lot):
        """On delivery, the deal's fitted accessories join the vehicle's fitted-accessories list."""
        self.ensure_one()
        Fitted = self.env['industry360.vehicle.fitted.accessory'].sudo()
        for line in self._i360_fitted_accessory_lines():
            if Fitted.search_count([('lot_id', '=', lot.id), ('sale_line_id', '=', line.id)]):
                continue
            accessory = line.product_id.product_tmpl_id.i360_accessory_id
            Fitted.create({'lot_id': lot.id, 'product_id': line.product_id.id, 'accessory_id': accessory.id,
                           'name': line.product_id.display_name, 'sale_line_id': line.id,
                           'charge': line.i360_acc_charge, 'source': 'deal'})
            if accessory:
                lot.sudo().i360_vm_accessory_ids = [(4, accessory.id)]
        return True

    def _i360_deal_handovers(self):
        self.ensure_one()
        return self.env['industry360.vehicle.handover'].search([('sale_order_id', '=', self.id)])

    # ==================================================================
    # Gates: ready for handover (documents, FNC-03) and delivery (handover checklist)
    # ==================================================================
    def _i360_fnc03(self):
        """FNC-03: provider approved amount + customer down payment + deposits + trade-in allowance
        must equal the invoice total (the order total before invoicing), to the halala."""
        self.ensure_one()
        financing = self._i360_financing()
        if not financing:
            return False
        invoices = self._i360_posted_invoices()
        invoice_total = sum(invoices.mapped('amount_total')) if invoices else self.amount_total
        deposits = self.i360_vm_deposit_received
        allowance = sum(self.i360_tradein_ids.filtered(lambda t: t.state in ('accepted', 'received'))
                        .mapped('approved_value'))
        parts = financing.approved_amount + financing.customer_down_payment + deposits + allowance
        currency = self.currency_id
        difference = currency.round(invoice_total - parts)
        return {'financing': financing, 'invoice_total': invoice_total, 'approved': financing.approved_amount,
                'down_payment': financing.customer_down_payment, 'deposits': deposits, 'tradein': allowance,
                'parts_total': parts, 'difference': difference,
                'mismatch': not currency.is_zero(difference)}

    def _i360_ready_gate_errors(self):
        """Extra conditions for Ready for Handover (on top of the Phase 0 gate)."""
        self.ensure_one()
        order = self.sudo()
        order._i360_checklist_generate()
        errors = []
        missing = order.i360_doc_line_ids.filtered(lambda l: l.applicable and l.required and not l.done)
        if missing:
            errors.append(_('Required documents missing: %s.', ', '.join(missing.mapped('name'))))
        check = order._i360_fnc03()
        if check and check['mismatch']:
            fmt = order.currency_id.format
            errors.append(_(
                'Financing does not match the invoice (FNC-03): invoice total %(total)s; approved amount '
                '%(approved)s + down payment %(down)s + deposits %(deposits)s + trade-in %(tradein)s = %(parts)s; '
                'difference %(diff)s.', total=fmt(check['invoice_total']), approved=fmt(check['approved']),
                down=fmt(check['down_payment']), deposits=fmt(check['deposits']), tradein=fmt(check['tradein']),
                parts=fmt(check['parts_total']), diff=fmt(check['difference'])))
        return errors

    def _i360_handover_gate_errors(self):
        self.ensure_one()
        order = self.sudo()
        order._i360_checklist_generate()
        if order.i360_handover_override_by_id:
            return []
        missing = order.i360_handover_line_ids.filtered(lambda l: l.applicable and l.required and not l.done)
        return [_('Required handover items not done: %s.', ', '.join(missing.mapped('name')))] if missing else []

    def action_i360_override_handover_checklist(self, reason=None):
        reason = (reason or self.env.context.get('i360_reason') or '').strip()
        if not self.env.user.has_group(MANAGER_GROUP):
            raise AccessError(_('Only a Vehicle Manager can override the handover checklist.'))
        if not reason:
            raise UserError(_('Please give a reason.'))
        for order in self:
            missing = order.i360_handover_line_ids.filtered(lambda l: l.applicable and l.required and not l.done)
            order._i360_disc_set({'i360_handover_override_by_id': self.env.user.id,
                                  'i360_handover_override_reason': reason,
                                  'i360_handover_override_on': fields.Datetime.now()})
            body = _('Handover checklist overridden by %(user)s. Reason: %(reason)s. Open items: %(items)s',
                     user=self.env.user.name, reason=reason, items=', '.join(missing.mapped('name')) or '-')
            order.message_post(body=body)
            for lot in order._i360_deal_lots():
                lot.sudo().message_post(body=body)
        return True

    # ==================================================================
    # Buttons
    # ==================================================================
    def _i360_check_not_dms(self):
        for order in self.filtered('i360_dms_locked'):
            raise UserError(_('Vehicle sales of %s are handled in the DMS.', order.company_id.name))

    def action_i360_deal_handover(self):
        """Opens the vehicle (Ready for Handover, handover) from the deal."""
        self.ensure_one()
        self._i360_check_not_dms()
        lot = self.i360_deal_lot_id
        if not lot:
            raise UserError(_('Reserve a VIN on the deal first.'))
        return {'type': 'ir.actions.act_window', 'res_model': 'stock.lot', 'res_id': lot.id, 'view_mode': 'form',
                'views': [(self.env.ref('industry360_vehicle_management.view_vm_vehicle_form').id, 'form')]}

    def _i360_list_action(self, name, model, domain, context=None):
        return {'type': 'ir.actions.act_window', 'name': name, 'res_model': model, 'view_mode': 'list,form',
                'domain': domain, 'context': context or {}}

    def action_i360_deal_reservations(self):
        self.ensure_one()
        return self._i360_list_action(_('Reservations'), 'industry360.vehicle.reservation',
                                      [('sale_order_id', '=', self.id)])

    def action_i360_deal_tradeins(self):
        self.ensure_one()
        return self._i360_list_action(_('Trade-ins'), 'industry360.vehicle.tradein', [('sale_order_id', '=', self.id)],
                                      {'default_sale_order_id': self.id, 'default_partner_id': self.partner_id.id,
                                       'default_company_id': self.company_id.id})

    def action_i360_deal_handovers(self):
        self.ensure_one()
        return self._i360_list_action(_('Handovers'), 'industry360.vehicle.handover', [('sale_order_id', '=', self.id)])

    def action_i360_deal_documents(self):
        self.ensure_one()
        self._i360_checklist_generate()
        return {'type': 'ir.actions.act_window', 'name': _('Documents and Handover Checklist'),
                'res_model': 'industry360.deal.checklist.line', 'view_mode': 'list',
                'domain': [('order_id', '=', self.id)], 'context': {'search_default_group_type': 1}}

    def action_i360_print_proforma(self):
        return self.env.ref('industry360_automotive_reports.action_report_vehicle_proforma').report_action(self)
