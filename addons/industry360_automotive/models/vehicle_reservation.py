import logging
from datetime import timedelta

import psycopg2.errors

from odoo import _, api, fields, models
from odoo.exceptions import UserError
from odoo.tools import SQL

_logger = logging.getLogger(__name__)

# Context key only set by this model's own workflow methods.
RESERVATION_ENGINE_CTX = 'i360_reservation_engine'

RESERVATION_STATES = [
    ('draft', 'Draft'),
    ('active', 'Active'),
    ('expired', 'Expired'),
    ('cancelled', 'Cancelled'),
    ('converted', 'Converted'),
]


class VehicleReservation(models.Model):
    _name = 'industry360.vehicle.reservation'
    _description = 'Vehicle Reservation'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _order = 'id desc'

    name = fields.Char(string='Reference', required=True, readonly=True, copy=False, default='/')
    lot_id = fields.Many2one(
        'stock.lot', string='Vehicle (VIN)', required=True, index=True, tracking=True,
        domain="[('is_vehicle', '=', True), ('commercial_state', '=', 'available')]",
        ondelete='restrict')
    product_id = fields.Many2one(related='lot_id.product_id', store=True, string='Vehicle Model')
    company_id = fields.Many2one(related='lot_id.company_id', store=True, string='Company', index=True)
    partner_id = fields.Many2one('res.partner', string='Customer', required=True, tracking=True)
    sale_order_id = fields.Many2one('sale.order', string='Sales Order', tracking=True, index='btree_not_null')
    sale_line_id = fields.Many2one(
        'sale.order.line', string='Sales Order Line', index='btree_not_null', ondelete='set null')
    user_id = fields.Many2one(
        'res.users', string='Salesperson', required=True, default=lambda self: self.env.user, tracking=True)
    date_expiry = fields.Datetime(
        string='Expires On', required=True, tracking=True,
        default=lambda self: self._default_date_expiry())
    deposit_ids = fields.One2many('account.payment', 'i360_reservation_id', string='Deposits')
    state = fields.Selection(
        RESERVATION_STATES, string='Status', default='draft', required=True,
        readonly=True, copy=False, index=True, tracking=True)
    cancel_reason = fields.Text(string='Cancellation Reason', copy=False, tracking=True)

    _one_active_per_lot = models.UniqueIndex(
        "(lot_id) WHERE state = 'active'",
        'This vehicle already has an active reservation.',
    )

    @api.model
    def _default_date_expiry(self):
        days = self.env.company.reservation_days or 3
        return fields.Datetime.now() + timedelta(days=days)

    # ------------------------------------------------------------------
    # CRUD guards: state only moves through the workflow methods below
    # ------------------------------------------------------------------
    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('name', '/') == '/':
                vals['name'] = self.env['ir.sequence'].next_by_code('industry360.vehicle.reservation') or '/'
        records = super().create(vals_list)
        if not self.env.context.get(RESERVATION_ENGINE_CTX) and any(r.state != 'draft' for r in records):
            raise UserError(_(
                'Reservations are always created as drafts. Use "Reserve" to activate them.'))
        return records

    def write(self, vals):
        if not self.env.context.get(RESERVATION_ENGINE_CTX):
            if 'state' in vals:
                raise UserError(_('The status of a reservation can only change through its buttons.'))
            if 'lot_id' in vals and any(r.state != 'draft' for r in self):
                raise UserError(_('The vehicle of a reservation cannot be changed once it is active.'))
        return super().write(vals)

    @api.ondelete(at_uninstall=False)
    def _unlink_only_draft(self):
        if any(r.state not in ('draft', 'cancelled') for r in self):
            raise UserError(_('Only draft or cancelled reservations can be deleted.'))

    def _i360_set_state(self, state, **extra):
        self.sudo().with_context(**{RESERVATION_ENGINE_CTX: True}).write(dict(extra, state=state))

    # ------------------------------------------------------------------
    # Workflow
    # ------------------------------------------------------------------
    def _i360_lock_lot(self, lot):
        """Lock the lot row so two salespeople cannot reserve it at the same time."""
        try:
            with self.env.cr.savepoint(flush=False):
                self.env.cr.execute(SQL(
                    "SELECT id FROM stock_lot WHERE id = %s FOR UPDATE NOWAIT", lot.id))
        except psycopg2.errors.LockNotAvailable:
            raise UserError(_(
                'Vehicle %s is being reserved by another user right now. Please try again.',
                lot.display_name)) from None
        # Read the committed status after taking the lock.
        lot.invalidate_recordset(['commercial_state'])

    def _i360_check_lot_location(self, lot):
        """A vehicle can only be reserved where it physically is.

        With an order: the vehicle must be in stock in the order's warehouse.
        Without an order: if the vehicle is in stock, it must be in a company the user
        currently works in (VINs have no company in a multi-branch setup).
        """
        quants = lot.sudo().quant_ids.filtered(lambda q: q.quantity > 0 and q.location_id.usage == 'internal')
        warehouse = self.sale_order_id.warehouse_id
        if warehouse:
            if not quants.filtered(lambda q: q.location_id.warehouse_id == warehouse):
                raise UserError(_(
                    'Vehicle %(vin)s is not in stock in warehouse %(warehouse)s of order %(order)s.',
                    vin=lot.name, warehouse=warehouse.name, order=self.sale_order_id.name))
        elif quants and not quants.filtered(lambda q: q.company_id in self.env.companies):
            raise UserError(_(
                'Vehicle %s is in stock in another company or branch.', lot.name))

    def action_reserve(self):
        for reservation in self:
            if reservation.state != 'draft':
                raise UserError(_('Only draft reservations can be activated.'))
            lot = reservation.lot_id.sudo()
            if not lot.is_vehicle:
                raise UserError(_('%s is not a vehicle.', lot.display_name))
            line = reservation.sale_line_id
            if line and line.product_id != lot.product_id:
                raise UserError(_(
                    'Vehicle %(vin)s is a %(lot_product)s, but the order line is for %(line_product)s.',
                    vin=lot.name, lot_product=lot.product_id.display_name,
                    line_product=line.product_id.display_name))
            reservation._i360_check_lot_location(lot)
            reservation._i360_lock_lot(lot)
            if lot.commercial_state != 'available':
                state_label = dict(lot._fields['commercial_state']._description_selection(self.env))
                raise UserError(_(
                    'Vehicle %(vin)s cannot be reserved: its status is %(state)s.',
                    vin=lot.name, state=state_label.get(lot.commercial_state)))
            if self.sudo().search_count([('lot_id', '=', lot.id), ('state', '=', 'active')]):
                raise UserError(_('Vehicle %s already has an active reservation.', lot.name))
            if reservation.date_expiry <= fields.Datetime.now():
                raise UserError(_('The expiry date of the reservation must be in the future.'))
            reservation._i360_set_state('active')
            lot._i360_set_commercial_state('reserved')
        return True

    def _i360_release_lot(self, allowed_states=('reserved', 'ready')):
        for reservation in self:
            lot = reservation.lot_id.sudo()
            if lot.commercial_state not in allowed_states:
                continue
            other_active = self.sudo().search_count([
                ('lot_id', '=', lot.id), ('state', '=', 'active'), ('id', '!=', reservation.id)])
            if not other_active:
                lot._i360_set_commercial_state('available')

    def action_cancel(self, reason=None):
        for reservation in self:
            cancel_reason = (reason or reservation.cancel_reason or '').strip()
            if not cancel_reason:
                raise UserError(_('Please give a reason to cancel the reservation.'))
            if reservation.state not in ('draft', 'active', 'converted'):
                raise UserError(_('Only draft, active or converted reservations can be cancelled.'))
            if reservation.state == 'converted' and reservation.lot_id.commercial_state == 'delivered':
                raise UserError(_('Vehicle %s has already been delivered.', reservation.lot_id.name))
            was_active = reservation.state in ('active', 'converted')
            reservation._i360_set_state('cancelled', cancel_reason=cancel_reason)
            if was_active:
                reservation._i360_release_lot()
        return True

    def action_open_cancel_wizard(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': _('Cancel Reservation'),
            'res_model': 'industry360.reservation.cancel.wizard',
            'view_mode': 'form',
            'target': 'new',
            'context': {'default_reservation_id': self.id},
        }

    def action_convert(self):
        for reservation in self:
            if reservation.state != 'active':
                raise UserError(_('Only active reservations can be converted.'))
            if not reservation.sale_order_id:
                raise UserError(_('Link a sales order before converting the reservation.'))
            reservation._i360_set_state('converted')
        return True

    @api.model
    def _cron_expire_reservations(self):
        """Expire active reservations past their expiry date.

        The vehicle is released only if it is still reserved; a vehicle in any
        other status (ready, delivered, ...) is left as it is. No refund or
        payment is created here.
        """
        expired = self.sudo().search([
            ('state', '=', 'active'), ('date_expiry', '<', fields.Datetime.now())])
        for reservation in expired:
            reservation._i360_set_state('expired')
            reservation._i360_release_lot(allowed_states=('reserved',))
        if expired:
            _logger.info('Expired %d vehicle reservation(s): %s', len(expired), expired.mapped('name'))
        return True
