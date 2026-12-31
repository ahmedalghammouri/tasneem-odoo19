from datetime import timedelta

from odoo import _, api, fields, models
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tools.translate import LazyTranslate

from odoo.addons.industry360_automotive.models.stock_lot import VIN_PATTERN, normalize_vin

from .i18n import T_TRADEIN_NOTE, T_TRADEIN_SUMMARY, activity_for, money
from .res_company import EVALUATOR_GROUP, GM_GROUP, MANAGER_GROUP

TRADEIN_STATES = [
    ('draft', 'Draft'),
    ('evaluated', 'Evaluated'),
    ('approved', 'Approved'),
    ('accepted', 'Accepted by Customer'),
    ('received', 'Received'),
    ('rejected', 'Rejected'),
    ('expired', 'Expired'),
]
_lt = LazyTranslate('odoo.addons.industry360_vehicle_deals')
DEFAULT_ITEMS = (_lt('Exterior body and paint'), _lt('Interior and seats'), _lt('Engine and gearbox'),
                 _lt('Tyres and brakes'), _lt('Electrical and air conditioning'), _lt('Service history and documents'))
VALUE_FIELDS = {'offered_value', 'odometer', 'vin', 'make', 'model', 'year', 'colour'}
STATE_CTX = 'i360_tradein_state'


class VehicleTradein(models.Model):
    _name = 'industry360.vehicle.tradein'
    _description = 'Trade-in Vehicle'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _order = 'id desc'
    _check_company_auto = True

    name = fields.Char(string='Reference', readonly=True, copy=False, default=lambda self: _('New'))
    company_id = fields.Many2one('res.company', string='Branch', required=True, index=True,
                                 default=lambda self: self.env.company)
    currency_id = fields.Many2one(related='company_id.currency_id')
    partner_id = fields.Many2one('res.partner', string='Customer', required=True, tracking=True)
    sale_order_id = fields.Many2one('sale.order', string='Deal', tracking=True, check_company=True,
                                    domain="[('partner_id', '=', partner_id), ('state', '!=', 'cancel')]")
    make = fields.Char(string='Make', required=True, tracking=True)
    model = fields.Char(string='Model', required=True, tracking=True)
    year = fields.Integer(string='Year', tracking=True)
    colour = fields.Char(string='Colour')
    vin = fields.Char(string='VIN', tracking=True)
    odometer = fields.Integer(string='Odometer (km)', tracking=True)
    istimara_number = fields.Char(string='Istimara Number')
    condition_line_ids = fields.One2many(
        'industry360.vehicle.tradein.condition', 'tradein_id', string='Condition Checklist',
        default=lambda self: self.env['industry360.vehicle.tradein.condition']._i360_default_lines())
    evaluator_id = fields.Many2one('res.users', string='Evaluator', readonly=True, tracking=True)
    evaluation_date = fields.Datetime(string='Evaluated on', readonly=True)
    offered_value = fields.Monetary(string='Offered Value', tracking=True)
    approved_value = fields.Monetary(string='Approved Value', readonly=True, tracking=True, copy=False)
    validity_date = fields.Date(string='Offer Valid until', tracking=True)
    needs_gm = fields.Boolean(string='General Manager Approval Needed', compute='_compute_needs_gm')
    manager_approved_by_id = fields.Many2one('res.users', string='Approved by (Manager)', readonly=True, copy=False)
    gm_approved_by_id = fields.Many2one('res.users', string='Approved by (General Manager)', readonly=True,
                                        copy=False)
    approval_date = fields.Datetime(string='Approved on', readonly=True, copy=False)
    reject_reason = fields.Text(string='Rejection Reason', readonly=True, copy=False)
    state = fields.Selection(TRADEIN_STATES, string='Status', default='draft', required=True, readonly=True,
                             copy=False, index=True, tracking=True)
    lot_id = fields.Many2one('stock.lot', string='Used Vehicle (VIN)', readonly=True, copy=False)
    picking_id = fields.Many2one('stock.picking', string='Intake Receipt', readonly=True, copy=False)
    bill_id = fields.Many2one('account.move', string='Vendor Bill (draft)', readonly=True, copy=False)
    note = fields.Text(string='Notes')

    @api.depends('offered_value', 'company_id.i360_tradein_gm_threshold')
    def _compute_needs_gm(self):
        for tradein in self:
            threshold = tradein.company_id.i360_tradein_gm_threshold
            tradein.needs_gm = bool(threshold) and tradein.offered_value > threshold

    @api.constrains('vin')
    def _check_vin(self):
        for tradein in self.filtered('vin'):
            if not VIN_PATTERN.match(normalize_vin(tradein.vin)):
                raise ValidationError(_(
                    'Invalid VIN "%(vin)s": a VIN has exactly 17 characters, using digits and capital '
                    'letters except I, O and Q.', vin=tradein.vin))

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('vin'):
                vals['vin'] = normalize_vin(vals['vin'])
            if vals.get('state', 'draft') != 'draft' and not self.env.context.get(STATE_CTX):
                raise UserError(_('A trade-in starts as a draft.'))
            if not vals.get('name') or vals['name'] == _('New'):
                company = self.env['res.company'].browse(vals.get('company_id')) or self.env.company
                vals['name'] = self.env['ir.sequence'].with_company(company).next_by_code(
                    'industry360.vehicle.tradein') or _('New')
        return super().create(vals_list)

    def write(self, vals):
        if vals.get('vin'):
            vals = dict(vals, vin=normalize_vin(vals['vin']))
        if not self.env.context.get(STATE_CTX):
            protected = {'state', 'approved_value', 'evaluator_id', 'evaluation_date', 'manager_approved_by_id',
                         'gm_approved_by_id', 'approval_date', 'reject_reason', 'lot_id', 'picking_id', 'bill_id'}
            if protected & set(vals):
                raise UserError(_('Use the trade-in buttons to change its status.'))
            if VALUE_FIELDS & set(vals) and self.filtered(lambda t: t.state not in ('draft', 'evaluated')):
                raise UserError(_('The vehicle details and the value of a trade-in can only change before it is '
                                  'approved. Reject it and start a new evaluation instead.'))
        res = super().write(vals)
        if VALUE_FIELDS & set(vals) and not self.env.context.get(STATE_CTX):
            # A new value needs a new evaluation.
            self.filtered(lambda t: t.state == 'evaluated')._i360_set({'state': 'draft'})
        return res

    def _i360_set(self, vals):
        return self.with_context(**{STATE_CTX: True}).write(vals)

    def _i360_require(self, states):
        for tradein in self:
            if tradein.state not in states:
                raise UserError(_('Trade-in %(name)s is %(state)s; this action is not possible.',
                                  name=tradein.name,
                                  state=dict(self._fields['state']._description_selection(self.env))[tradein.state]))

    # ------------------------------------------------------------------
    # Workflow
    # ------------------------------------------------------------------
    def action_evaluate(self):
        if not self.env.user.has_group(EVALUATOR_GROUP):
            raise AccessError(_('Only a Used Car Evaluator can evaluate a trade-in.'))
        self._i360_require(('draft',))
        for tradein in self:
            if tradein.offered_value <= 0:
                raise UserError(_('Enter the offered value before completing the evaluation.'))
            tradein._i360_set({
                'state': 'evaluated', 'evaluator_id': self.env.user.id, 'evaluation_date': fields.Datetime.now(),
                'validity_date': tradein.validity_date or fields.Date.context_today(self) + timedelta(
                    days=tradein.company_id.i360_tradein_validity_days),
            })
            tradein._i360_request_approval()
        return True

    def _i360_request_approval(self):
        self.ensure_one()
        group = self.env.ref(MANAGER_GROUP)
        users = group.sudo().all_user_ids.filtered(
            lambda u: self.company_id in u.company_ids and u.active and not u.share and u.id != 1)
        if users:
            activity_for(self, users[:1], T_TRADEIN_SUMMARY, T_TRADEIN_NOTE, name=self.name, make=self.make,
                         model=self.model, value=money(self.currency_id, self.offered_value))

    def action_approve(self):
        self._i360_require(('evaluated',))
        user = self.env.user
        for tradein in self:
            if tradein.validity_date and tradein.validity_date < fields.Date.context_today(self):
                raise UserError(_('The offer of trade-in %s has expired.', tradein.name))
            if not user.has_group(MANAGER_GROUP):
                raise AccessError(_('Only a Vehicle Manager can approve a trade-in.'))
            vals = {}
            if not tradein.manager_approved_by_id:
                vals['manager_approved_by_id'] = user.id
            if tradein.needs_gm:
                if user.has_group(GM_GROUP):
                    vals['gm_approved_by_id'] = user.id
                elif not tradein.gm_approved_by_id:
                    tradein._i360_set(vals)
                    tradein.message_post(body=_(
                        'Approved by %(user)s. The value is above %(threshold)s: a General Manager must also '
                        'approve.', user=user.name, threshold=tradein.currency_id.format(tradein.company_id.i360_tradein_gm_threshold)))
                    continue
            vals.update({'state': 'approved', 'approved_value': tradein.offered_value,
                         'approval_date': fields.Datetime.now()})
            tradein._i360_set(vals)
            tradein.activity_feedback(['mail.mail_activity_data_todo'], feedback=_('Approved by %s', user.name))
        return True

    def action_accept(self):
        """The customer accepts the approved value: it becomes the allowance on the deal."""
        self._i360_require(('approved',))
        for tradein in self:
            if tradein.validity_date and tradein.validity_date < fields.Date.context_today(self):
                raise UserError(_('The offer of trade-in %s has expired.', tradein.name))
            if not tradein.sale_order_id:
                raise UserError(_('Link the trade-in to the customer deal first.'))
        self._i360_set({'state': 'accepted'})
        return True

    def action_reject(self, reason=None):
        self._i360_require(('draft', 'evaluated', 'approved', 'accepted'))
        reason = (reason or self.env.context.get('i360_reason') or '').strip()
        if not reason:
            raise UserError(_('Please give a reason.'))
        self._i360_set({'state': 'rejected', 'reject_reason': reason})
        for tradein in self:
            tradein.message_post(body=_('Rejected by %(user)s: %(reason)s', user=self.env.user.name, reason=reason))
        return True

    def action_reset_to_draft(self):
        self._i360_require(('rejected', 'expired'))
        self._i360_set({'state': 'draft', 'approved_value': 0.0, 'manager_approved_by_id': False,
                        'gm_approved_by_id': False, 'approval_date': False, 'reject_reason': False,
                        'validity_date': False})
        return True

    @api.model
    def _cron_expire(self):
        expired = self.search([('state', 'in', ('evaluated', 'approved')),
                               ('validity_date', '<', fields.Date.context_today(self))])
        expired._i360_set({'state': 'expired'})
        return True

    # ------------------------------------------------------------------
    # Intake into used stock (the bill is prepared in draft)
    # ------------------------------------------------------------------
    def _i360_used_product(self):
        """A serial-tracked used-vehicle variant in the Used Vehicles category, one per make,
        model and year. Created as superuser: the intake is a controlled server action."""
        self.ensure_one()
        Template = self.env['product.template'].sudo().with_context(active_test=False)
        category = self.env.ref('industry360_vehicle_deals.product_category_used_vehicles')
        name = ' '.join(p for p in (_('Used'), self.make, self.model, str(self.year or '')) if p).strip()
        template = Template.search([('i360_is_used', '=', True), ('name', '=', name)], limit=1)
        if not template:
            template = Template.create({
                'name': name, 'type': 'consu', 'is_storable': True, 'tracking': 'serial',
                'is_vehicle': True, 'i360_is_used': True, 'categ_id': category.id, 'sale_ok': True,
                'purchase_ok': False, 'list_price': 0.0, 'taxes_id': [(5, 0, 0)], 'supplier_taxes_id': [(5, 0, 0)],
                'lot_valuated': True, 'company_id': False,
            })
        return template.product_variant_id

    def action_receive(self):
        """Received: the used vehicle enters the branch Used Cars location at the approved value,
        and a draft vendor bill without taxes is prepared for the allowance. Nothing is posted."""
        self._i360_require(('accepted',))
        if not (self.env.user.has_group(MANAGER_GROUP) or self.env.user.has_group('stock.group_stock_user')):
            raise AccessError(_('Only a Vehicle Manager or a stock user can receive a trade-in.'))
        for tradein in self:
            if not tradein.vin:
                raise UserError(_('Enter the VIN of the trade-in vehicle before receiving it.'))
            warehouse = (tradein.sale_order_id.warehouse_id
                         or self.env['stock.warehouse'].search([('company_id', '=', tradein.company_id.id)], limit=1))
            location = warehouse.i360_used_location_id
            if not location:
                raise UserError(_('Warehouse %s has no Used Cars location.', warehouse.name))
            product = tradein._i360_used_product()
            company = tradein.company_id
            Lot = self.env['stock.lot'].sudo().with_company(company)
            Lot._i360_check_vins_free([tradein.vin])
            lot = Lot.create({'name': tradein.vin, 'product_id': product.id, 'condition': 'used',
                              'odometer': tradein.odometer, 'model_year': tradein.year})
            picking_type = warehouse.in_type_id
            picking = self.env['stock.picking'].sudo().with_company(company).create({
                'picking_type_id': picking_type.id, 'partner_id': tradein.partner_id.id,
                'location_id': self.env.ref('stock.stock_location_customers').id,
                'location_dest_id': location.id, 'origin': tradein.name,
                'move_ids': [(0, 0, {
                    'product_id': product.id, 'product_uom_qty': 1, 'product_uom': product.uom_id.id,
                    'location_id': self.env.ref('stock.stock_location_customers').id,
                    'location_dest_id': location.id, 'price_unit': tradein.approved_value,
                    'description_picking': tradein.name, 'company_id': company.id,
                })],
            })
            picking.action_confirm()
            move = picking.move_ids
            move.move_line_ids.unlink()
            self.env['stock.move.line'].sudo().create({
                'move_id': move.id, 'picking_id': picking.id, 'product_id': product.id,
                'product_uom_id': move.product_uom.id, 'location_id': move.location_id.id,
                'location_dest_id': location.id, 'lot_id': lot.id, 'quantity': 1})
            move.picked = True
            picking.with_context(skip_backorder=True, skip_sms=True).button_validate()
            # Odoo 19 values a receipt from a customer at the product cost; the trade-in enters at its
            # approved value through Odoo's own manual move value (product.value).
            move.sudo().value_manual = tradein.approved_value
            lot._i360_set_commercial_state('available')
            stock_account = product.with_company(company).valuation == 'real_time' and \
                product.product_tmpl_id.with_company(company).get_product_accounts().get('stock_valuation')
            bill = self.env['account.move'].sudo().with_company(company).create({
                'move_type': 'in_invoice', 'partner_id': tradein.partner_id.id, 'company_id': company.id,
                'ref': tradein.name, 'invoice_origin': tradein.sale_order_id.name or tradein.name,
                'narration': _('Trade-in allowance: no input VAT on a car bought from an individual.'),
                'invoice_line_ids': [(0, 0, {
                    'name': _('Trade-in %(name)s: %(make)s %(model)s, VIN %(vin)s', name=tradein.name,
                              make=tradein.make, model=tradein.model, vin=tradein.vin),
                    'quantity': 1, 'price_unit': tradein.approved_value, 'tax_ids': [(5, 0, 0)],
                    # The car is stock until it is sold: its cost reaches the cost of sales with that invoice.
                    **({'account_id': stock_account.id} if stock_account else {}),
                })],
            })
            tradein._i360_set({'state': 'received', 'lot_id': lot.id, 'picking_id': picking.id, 'bill_id': bill.id})
            tradein.message_post(body=_(
                'Received into %(location)s at %(value)s; draft vendor bill %(bill)s prepared (not posted).',
                location=location.display_name, value=tradein.currency_id.format(tradein.approved_value),
                bill=bill.display_name))
        return True

    def action_view_lot(self):
        self.ensure_one()
        return {'type': 'ir.actions.act_window', 'res_model': 'stock.lot', 'res_id': self.lot_id.id,
                'view_mode': 'form', 'views': [(self.env.ref('industry360_vehicle_management.view_vm_vehicle_form').id,
                                                'form')]}

    def action_view_bill(self):
        self.ensure_one()
        return {'type': 'ir.actions.act_window', 'res_model': 'account.move', 'res_id': self.bill_id.id,
                'view_mode': 'form'}

    def action_open_reject_wizard(self):
        return {'type': 'ir.actions.act_window', 'name': _('Reject Trade-in'),
                'res_model': 'industry360.deal.reason.wizard', 'view_mode': 'form', 'target': 'new',
                'context': {'default_res_model': self._name, 'default_res_id': self.id,
                            'default_operation': 'tradein_reject'}}


class VehicleTradeinCondition(models.Model):
    _name = 'industry360.vehicle.tradein.condition'
    _description = 'Trade-in Condition Item'
    _order = 'sequence, id'

    tradein_id = fields.Many2one('industry360.vehicle.tradein', required=True, ondelete='cascade', index=True)
    sequence = fields.Integer(default=10)
    name = fields.Char(string='Item', required=True, translate=True)
    result = fields.Selection([('ok', 'OK'), ('issue', 'Issue')], string='Result', default='ok', required=True)
    note = fields.Char(string='Note')
    attachment_ids = fields.Many2many('ir.attachment', 'i360_tradein_condition_attachment_rel', 'line_id',
                                      'attachment_id', string='Photos')

    def write(self, vals):
        if self.tradein_id.filtered(lambda t: t.state not in ('draft', 'evaluated')) \
                and not self.env.context.get('i360_condition_translation'):
            raise UserError(_('The condition checklist can only change before the trade-in is approved.'))
        return super().write(vals)

    @api.model
    def _i360_default_lines(self):
        """The seeded condition items, in every installed language (v0.8.1: the name is translatable)."""
        return [(0, 0, {'sequence': i, 'name': term._translate('en_US')}) for i, term in enumerate(DEFAULT_ITEMS)]

    @api.model_create_multi
    def create(self, vals_list):
        lines = super().create(vals_list)
        seeds = {term._translate('en_US'): term for term in DEFAULT_ITEMS}
        langs = [code for code, _name in self.env['res.lang'].get_installed() if code != 'en_US']
        for line in lines:
            term = seeds.get(line.with_context(lang='en_US').name)
            if term:
                line.with_context(i360_condition_translation=True).update_field_translations(
                    'name', {code: term._translate(code) for code in langs})
        return lines
