from odoo import _, api, fields, models
from odoo.exceptions import UserError

from .stock_lot import normalize_vin

HANDOVER_CTX = 'i360_handover_engine'


class VehicleHandover(models.Model):
    _name = 'industry360.vehicle.handover'
    _description = 'Vehicle Handover'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _order = 'id desc'

    name = fields.Char(string='Reference', compute='_compute_name', store=True)
    lot_id = fields.Many2one(
        'stock.lot', string='Vehicle (VIN)', required=True, index=True, tracking=True,
        domain="[('is_vehicle', '=', True), ('commercial_state', '=', 'ready')]", ondelete='restrict')
    company_id = fields.Many2one(related='sale_order_id.company_id', store=True, string='Company')
    sale_order_id = fields.Many2one(
        'sale.order', string='Sales Order', compute='_compute_sale_order_id', store=True, readonly=False)
    partner_id = fields.Many2one(related='sale_order_id.partner_id', store=True, string='Customer')
    recipient_name = fields.Char(string='Received By')
    recipient_id_number = fields.Char(string='Recipient ID Number')
    capacity = fields.Selection(
        [('customer', 'Customer'), ('agent', 'Authorized Agent')], string='Capacity', default='customer')
    i360_appointment = fields.Datetime(
        string='Handover Appointment', copy=False, tracking=True,
        help='Agreed with the customer once the vehicle is ready; shown in the handover calendar.')
    i360_calendar_date = fields.Datetime(compute='_compute_i360_calendar_date', store=True, string='Calendar Date')
    handover_datetime = fields.Datetime(string='Handed Over On', readonly=True, copy=False)
    warehouse_id = fields.Many2one('stock.warehouse', string='Warehouse', compute='_compute_sale_order_id',
                                   store=True, readonly=False)
    odometer = fields.Integer(string='Odometer (km)')
    keys_count = fields.Integer(string='Keys Handed Over', default=2)
    accessories = fields.Text(string='Accessories')
    doc_registration = fields.Boolean(string='Registration')
    doc_plates = fields.Boolean(string='Plates')
    doc_warranty_booklet = fields.Boolean(string='Warranty Booklet')
    doc_owner_manual = fields.Boolean(string="Owner's Manual")
    doc_tax_invoice = fields.Boolean(string='Tax Invoice')
    doc_finance_documents = fields.Boolean(string='Finance Documents')
    user_id = fields.Many2one('res.users', string='Handed Over By', default=lambda self: self.env.user)
    employee_signature = fields.Binary(string='Employee Signature', copy=False)
    customer_signature = fields.Binary(string='Customer Signature', copy=False)
    scanned_vin = fields.Char(string='Scanned VIN', copy=False)
    picking_id = fields.Many2one('stock.picking', string='Delivery', readonly=True, copy=False)
    state = fields.Selection(
        [('draft', 'Draft'), ('done', 'Handed Over')], string='Status', default='draft',
        required=True, readonly=True, copy=False, tracking=True)

    @api.depends('i360_appointment', 'handover_datetime')
    def _compute_i360_calendar_date(self):
        for handover in self:
            handover.i360_calendar_date = handover.handover_datetime or handover.i360_appointment

    @api.depends('lot_id.name')
    def _compute_name(self):
        for handover in self:
            handover.name = _('Handover %s', handover.lot_id.name or '')

    @api.depends('lot_id')
    def _compute_sale_order_id(self):
        for handover in self:
            order = handover.lot_id._i360_sale_reservation().sale_order_id if handover.lot_id else False
            handover.sale_order_id = order
            handover.warehouse_id = order.warehouse_id if order else False

    def write(self, vals):
        if not self.env.context.get(HANDOVER_CTX):
            if 'state' in vals:
                raise UserError(_('Use "Validate Handover".'))
            if self.filtered(lambda h: h.state == 'done'):
                raise UserError(_('A completed handover cannot be changed.'))
        return super().write(vals)

    def _i360_delivery_move(self):
        self.ensure_one()
        reservation = self.lot_id._i360_sale_reservation()
        moves = self.sale_order_id.picking_ids.move_ids.filtered(
            lambda m: m.state not in ('done', 'cancel') and m.product_id == self.lot_id.product_id
            and m.location_dest_id.usage == 'customer')
        if reservation.sale_line_id:
            moves = moves.filtered(lambda m: m.sale_line_id == reservation.sale_line_id) or moves
        return moves[:1]

    def action_validate(self):
        self.ensure_one()
        lot = self.lot_id
        if self.state != 'draft':
            raise UserError(_('This handover is already done.'))
        if lot.commercial_state != 'ready':
            raise UserError(_('Vehicle %s is not Ready for Handover.', lot.name))
        scanned = normalize_vin(self.scanned_vin or '')
        if scanned != lot.vin:
            raise UserError(_(
                'The scanned VIN %(scanned)s does not match vehicle %(vin)s. Check the vehicle.',
                scanned=scanned or _('(empty)'), vin=lot.vin))
        missing = [label for label, value in (
            (_('recipient name'), self.recipient_name),
            (_('recipient ID number'), self.recipient_id_number),
            (_('employee signature'), self.employee_signature),
            (_('customer signature'), self.customer_signature),
        ) if not value]
        if missing:
            raise UserError(_('Please complete: %s.', ', '.join(missing)))

        move = self._i360_delivery_move()
        if not move:
            raise UserError(_('No open delivery for this vehicle on order %s.', self.sale_order_id.name))
        picking = move.picking_id.sudo()
        move = move.sudo()
        if not move.move_line_ids:
            picking.action_assign()
        line = move.move_line_ids.filtered(lambda ml: ml.lot_id == lot)[:1]
        if not line:
            line = move.move_line_ids[:1]
            if line:
                line.lot_id = lot
            else:
                line = self.env['stock.move.line'].sudo().create({
                    'move_id': move.id, 'picking_id': picking.id, 'product_id': lot.product_id.id,
                    'product_uom_id': move.product_uom.id, 'location_id': move.location_id.id,
                    'location_dest_id': move.location_dest_id.id, 'lot_id': lot.id, 'quantity': 1})
        line.quantity = 1
        (picking.move_line_ids - line).picked = False
        line.picked = True
        result = picking.with_context(skip_backorder=True, skip_sms=True).button_validate()
        if result is not True or move.state != 'done':
            raise UserError(_('The delivery %s could not be validated automatically.', picking.name))

        self.with_context(**{HANDOVER_CTX: True}).write({
            'state': 'done',
            'handover_datetime': fields.Datetime.now(),
            'picking_id': picking.id,
        })
        if self.odometer:
            lot.sudo().odometer = self.odometer
        lot.sudo().message_post(body=_(
            'Handed over to %(name)s (%(capacity)s, ID %(id_number)s) by %(user)s; delivery %(picking)s.',
            name=self.recipient_name,
            capacity=dict(self._fields['capacity']._description_selection(self.env)).get(self.capacity),
            id_number=self.recipient_id_number, user=self.env.user.name, picking=picking.name))
        return True


class HandoverOverrideWizard(models.TransientModel):
    _name = 'industry360.handover.override.wizard'
    _description = 'Override Handover Checks'

    lot_id = fields.Many2one('stock.lot', required=True, readonly=True)
    missing_checks = fields.Text(compute='_compute_missing_checks')
    reason = fields.Text(required=True)

    @api.depends('lot_id')
    def _compute_missing_checks(self):
        for wizard in self:
            wizard.missing_checks = '\n'.join(wizard.lot_id._i360_handover_gate_errors()) if wizard.lot_id else ''

    def action_confirm(self):
        self.ensure_one()
        self.lot_id.action_i360_ready_for_handover(override_reason=self.reason)
        return {'type': 'ir.actions.act_window_close'}
