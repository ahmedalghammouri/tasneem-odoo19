"""T-210: a delivered vehicle only comes back through an approved return request; an exchange is a return
plus a new deal of the same customer."""
from odoo import Command, _, api, fields, models
from odoo.exceptions import AccessError, UserError

from .i18n import _lt, activity_for
from .res_company import MANAGER_GROUP

RETURN_CTX = 'i360_return_engine'
T_RETURN_SUMMARY = _lt('Approve return %(ref)s')
T_RETURN_NOTE = _lt('Vehicle %(vin)s, order %(order)s. Reason: %(reason)s')
STATES = [('draft', 'Draft'), ('requested', 'Waiting for Approval'), ('approved', 'Approved'),
          ('done', 'Closed'), ('rejected', 'Rejected')]


class VehicleReturn(models.Model):
    _name = 'industry360.vehicle.return'
    _description = 'Vehicle Return Request'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _order = 'id desc'

    name = fields.Char(string='Reference', readonly=True, copy=False, default='/')
    sale_order_id = fields.Many2one('sale.order', string='Sales Order', required=True, index=True, tracking=True,
                                    domain="[('i360_deal_stage', '=', 'delivered')]")
    company_id = fields.Many2one(related='sale_order_id.company_id', store=True, index=True, string='Branch')
    partner_id = fields.Many2one(related='sale_order_id.partner_id', store=True, string='Customer')
    available_lot_ids = fields.Many2many('stock.lot', compute='_compute_available_lot_ids')
    lot_id = fields.Many2one('stock.lot', string='Vehicle (VIN)', required=True, index=True, tracking=True,
                             domain="[('id', 'in', available_lot_ids)]")
    return_type = fields.Selection([('refund', 'Return and Refund'), ('exchange', 'Exchange for Another Vehicle')],
                                   string='Type', required=True, default='refund', tracking=True)
    reason = fields.Text(string='Reason', required=True, tracking=True)
    state = fields.Selection(STATES, string='Status', default='draft', required=True, readonly=True, copy=False,
                             tracking=True, index=True)
    user_id = fields.Many2one('res.users', string='Requested by', readonly=True, default=lambda self: self.env.user)
    approver_id = fields.Many2one('res.users', string='Decided by', readonly=True, copy=False, tracking=True)
    decided_on = fields.Datetime(string='Decided on', readonly=True, copy=False)
    decision_note = fields.Text(string='Decision Note', readonly=True, copy=False)
    invoice_ids = fields.Many2many('account.move', string='Invoices', compute='_compute_documents')
    credit_note_ids = fields.Many2many('account.move', string='Credit Notes', compute='_compute_documents')
    picking_id = fields.Many2one('stock.picking', string='Return Receipt', readonly=True, copy=False)
    received = fields.Boolean(string='Vehicle Received', compute='_compute_documents')
    exchange_order_ids = fields.One2many('sale.order', 'i360_return_id', string='New Deal')

    @api.depends('sale_order_id')
    def _compute_available_lot_ids(self):
        for request in self:
            request.available_lot_ids = request.sale_order_id._i360_deal_lots().filtered(
                lambda l: l.commercial_state == 'delivered') if request.sale_order_id else False

    @api.depends('sale_order_id.invoice_ids.state', 'picking_id.state')
    def _compute_documents(self):
        for request in self:
            moves = request.sudo().sale_order_id.invoice_ids.filtered(lambda m: m.state == 'posted')
            request.invoice_ids = moves.filtered(lambda m: m.move_type == 'out_invoice')
            request.credit_note_ids = moves.filtered(lambda m: m.move_type == 'out_refund')
            request.received = request.sudo().picking_id.state == 'done'

    @api.onchange('sale_order_id')
    def _onchange_sale_order(self):
        if self.lot_id not in self.available_lot_ids:
            self.lot_id = self.available_lot_ids[:1] if len(self.available_lot_ids) == 1 else False

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('state', 'draft') != 'draft':
                raise UserError(_('A return request starts as a draft.'))
            vals['name'] = self.env['ir.sequence'].next_by_code('industry360.vehicle.return') or '/'
        return super().create(vals_list)

    def write(self, vals):
        if not self.env.context.get(RETURN_CTX):
            if {'state', 'approver_id', 'decided_on', 'decision_note', 'picking_id'} & set(vals):
                raise UserError(_('Use the buttons of the return request to change its status.'))
            if {'sale_order_id', 'lot_id', 'return_type', 'reason'} & set(vals) \
                    and self.filtered(lambda r: r.state != 'draft'):
                raise UserError(_('A submitted return request cannot be changed.'))
        return super().write(vals)

    @api.ondelete(at_uninstall=False)
    def _unlink_only_draft(self):
        if self.filtered(lambda r: r.state != 'draft'):
            raise UserError(_('Only a draft return request can be deleted.'))

    def _set(self, vals):
        return self.sudo().with_context(**{RETURN_CTX: True}).write(vals)

    def _require(self, state):
        for request in self:
            if request.state != state:
                raise UserError(_('This action is not possible in the current status.'))

    def _require_manager(self):
        if not self.env.su and not self.env.user.has_group(MANAGER_GROUP):
            raise AccessError(_('Only a Vehicle Manager can decide a return request.'))

    def action_request(self):
        self._require('draft')
        for request in self:
            if request.lot_id.commercial_state != 'delivered' \
                    or request.lot_id not in request.sale_order_id._i360_deal_lots():
                raise UserError(_('Vehicle %(vin)s was not delivered on order %(order)s.', vin=request.lot_id.name,
                                  order=request.sale_order_id.name))
            other = self.sudo().search([('id', '!=', request.id), ('lot_id', '=', request.lot_id.id),
                                        ('state', 'in', ('requested', 'approved'))], limit=1)
            if other:
                raise UserError(_('Vehicle %(vin)s already has the open return request %(ref)s.',
                                  vin=request.lot_id.name, ref=other.name))
            request._set({'state': 'requested'})
            approver = request.sale_order_id._i360_disc_approvers('manager')[:1]
            if approver:
                activity_for(request, approver, T_RETURN_SUMMARY, T_RETURN_NOTE, ref=request.name,
                             vin=request.lot_id.name, order=request.sale_order_id.name, reason=request.reason)
        return True

    def action_approve(self):
        self._require_manager()
        self._require('requested')
        for request in self:
            picking = request._create_return_picking()
            request._set({'state': 'approved', 'approver_id': self.env.uid, 'decided_on': fields.Datetime.now(),
                          'picking_id': picking.id})
            request.sudo().activity_feedback(['mail.mail_activity_data_todo'])
            request.message_post(body=_('Return approved by %(user)s. Receipt to validate: %(picking)s.',
                                        user=self.env.user.name, picking=picking.name))
        return True

    def action_reject(self, reason):
        self._require_manager()
        self._require('requested')
        reason = (reason or '').strip()
        if not reason:
            raise UserError(_('Please give a reason.'))
        self._set({'state': 'rejected', 'approver_id': self.env.uid, 'decided_on': fields.Datetime.now(),
                   'decision_note': reason})
        self.sudo().activity_feedback(['mail.mail_activity_data_todo'], feedback=reason)
        return True

    def action_open_reject(self):
        self.ensure_one()
        return {'type': 'ir.actions.act_window', 'name': _('Reject Return'),
                'res_model': 'industry360.deal.reason.wizard', 'view_mode': 'form', 'target': 'new',
                'context': {'default_res_model': self._name, 'default_res_id': self.id,
                            'default_operation': 'return_reject'}}

    def _create_return_picking(self):
        """The standard stock return of this one vehicle, ready for the warehouse to validate."""
        self.ensure_one()
        env = self.sudo().with_company(self.company_id).env
        line = env['stock.move.line'].search([
            ('lot_id', '=', self.lot_id.id), ('state', '=', 'done'), ('location_dest_id.usage', '=', 'customer'),
            ('picking_id.sale_id', '=', self.sale_order_id.id)], order='date desc, id desc', limit=1)
        if not line:
            raise UserError(_('No delivery of vehicle %s was found.', self.lot_id.name))
        wizard = env['stock.return.picking'].with_context(
            active_id=line.picking_id.id, active_model='stock.picking').create({'picking_id': line.picking_id.id})
        wizard.product_return_moves.quantity = 0
        wizard.product_return_moves.filtered(lambda m: m.move_id == line.move_id).quantity = 1
        picking = wizard._create_return()
        move = picking.move_ids.filtered(lambda m: m.product_id == self.lot_id.product_id)[:1]
        inspection = picking.picking_type_id.warehouse_id.i360_return_location_id
        if inspection:
            picking.location_dest_id = inspection
            move.location_dest_id = inspection
            move.move_line_ids.location_dest_id = inspection
        if move.move_line_ids:
            move.move_line_ids.write({'lot_id': self.lot_id.id, 'quantity': 1})
        else:
            move.move_line_ids = [Command.create({
                'picking_id': picking.id, 'product_id': move.product_id.id, 'product_uom_id': move.product_uom.id,
                'location_id': move.location_id.id, 'location_dest_id': move.location_dest_id.id,
                'lot_id': self.lot_id.id, 'quantity': 1})]
        picking.origin = '%s - %s' % (self.name, self.sale_order_id.name)
        return self.env['stock.picking'].browse(picking.id)

    def action_open_picking(self):
        self.ensure_one()
        return {'type': 'ir.actions.act_window', 'res_model': 'stock.picking', 'res_id': self.picking_id.id,
                'view_mode': 'form', 'views': [(False, 'form')]}

    def action_credit_note(self):
        """The standard credit note wizard on the deal's invoice, with the return reason."""
        self.ensure_one()
        self._require('approved')
        invoices = self.invoice_ids.filtered(lambda m: m.payment_state != 'reversed')
        if not invoices:
            raise UserError(_('The order has no open invoice to reverse.'))
        action = self.env['ir.actions.act_window']._for_xml_id('account.action_view_account_move_reversal')
        action['context'] = {'active_model': 'account.move', 'active_ids': invoices.ids, 'active_id': invoices[:1].id,
                             'default_reason': '%s: %s' % (self.name, self.reason)}
        return action

    def action_new_deal(self):
        """Exchange: the new deal of the same customer; the credit note's balance pays its invoice."""
        self.ensure_one()
        self._require('approved')
        if self.return_type != 'exchange':
            raise UserError(_('Only an exchange opens a new deal.'))
        order = self.exchange_order_ids[:1] or self.env['sale.order'].with_company(self.company_id).create({
            'partner_id': self.partner_id.id, 'company_id': self.company_id.id,
            'warehouse_id': self.sale_order_id.warehouse_id.id, 'i360_return_id': self.id,
            'origin': '%s - %s' % (self.name, self.sale_order_id.name)})
        return {'type': 'ir.actions.act_window', 'res_model': 'sale.order', 'res_id': order.id, 'view_mode': 'form',
                'views': [(self.env.ref('industry360_vehicle_deals.view_vm_deal_form').id, 'form')]}

    def action_close(self):
        self._require('approved')
        for request in self:
            missing = []
            if not request.received:
                missing.append(_('the vehicle is not received yet'))
            if request.invoice_ids and not request.credit_note_ids:
                missing.append(_('no credit note is posted'))
            if request.return_type == 'exchange' and not request.exchange_order_ids:
                missing.append(_('the new deal is not created'))
            if missing:
                raise UserError(_('Return %(ref)s cannot be closed: %(missing)s.', ref=request.name,
                                  missing=', '.join(missing)))
        self._set({'state': 'done'})
        return True


class SaleOrder(models.Model):
    _inherit = 'sale.order'

    i360_return_id = fields.Many2one('industry360.vehicle.return', string='Exchange from Return', copy=False,
                                     index='btree_not_null', readonly=True)
    i360_vehicle_return_ids = fields.One2many('industry360.vehicle.return', 'sale_order_id', string='Returns')
    i360_vehicle_return_count = fields.Integer(compute='_compute_i360_vehicle_return_count')

    def _compute_i360_vehicle_return_count(self):
        for order in self:
            order.i360_vehicle_return_count = len(order.i360_vehicle_return_ids)

    def action_i360_request_return(self):
        self.ensure_one()
        lots = self._i360_deal_lots().filtered(lambda l: l.commercial_state == 'delivered')
        if not lots:
            raise UserError(_('No vehicle of this deal is with the customer.'))
        return {'type': 'ir.actions.act_window', 'name': _('Return Request'),
                'res_model': 'industry360.vehicle.return', 'view_mode': 'form', 'target': 'current',
                'context': {'default_sale_order_id': self.id, 'default_lot_id': lots.id if len(lots) == 1 else False}}

    def action_i360_view_returns(self):
        self.ensure_one()
        return self._i360_list_action(_('Returns'), 'industry360.vehicle.return', [('sale_order_id', '=', self.id)])


class StockWarehouse(models.Model):
    _inherit = 'stock.warehouse'

    i360_return_location_id = fields.Many2one(
        'stock.location', string='Location of Returned Vehicles', check_company=True,
        domain="[('usage', '=', 'internal'), ('warehouse_id', '=', id)]",
        help='A vehicle returned by its customer is received here and stays on hold until a new inspection passes. '
             'Empty = the main stock location.')


class StockMove(models.Model):
    _inherit = 'stock.move'

    def _action_done(self, cancel_backorder=False):
        if not self.env.su:
            lots = self.filtered(lambda m: m.location_id.usage == 'customer'
                                 and m.location_dest_id.usage == 'internal').move_line_ids.filtered(
                lambda l: l.quantity and l.lot_id.is_vehicle).lot_id
            approved = self.env['industry360.vehicle.return'].sudo().search(
                [('lot_id', 'in', lots.ids), ('state', '=', 'approved')]).lot_id
            for lot in lots - approved:
                raise UserError(_('Vehicle %s cannot be received from the customer without an approved return '
                                  'request.', lot.name))
        return super()._action_done(cancel_backorder=cancel_backorder)
