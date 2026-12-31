import psycopg2.errors

from odoo import _, api, fields, models
from odoo.exceptions import UserError, ValidationError
from odoo.tools import SQL
from odoo.tools.translate import LazyTranslate

from odoo.addons.industry360_vehicle_deals.models.i18n import activity_for

_lt = LazyTranslate('odoo.addons.industry360_vehicle_crm')
T_FOLLOW_SUMMARY = _lt('Follow up test drive %(ref)s')
T_FOLLOW_NOTE = _lt('Call %(customer)s about the test drive.')

STATES = [('booked', 'Booked'), ('out', 'Out'), ('returned', 'Returned'), ('cancelled', 'Cancelled'),
          ('no_show', 'No-show')]
FUEL = [('empty', 'Empty'), ('quarter', '1/4'), ('half', '1/2'), ('three_quarters', '3/4'), ('full', 'Full')]
OUTCOMES = [('quotation', 'Wants a Quotation'), ('interested', 'Interested, Call Back'),
            ('other_model', 'Prefers Another Model'), ('not_interested', 'Not Interested')]
ACTIVE_STATES = ('booked', 'out')
STATE_CTX = 'i360_test_drive_engine'


class TestDrive(models.Model):
    _name = 'industry360.test.drive'
    _description = 'Test Drive'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _order = 'date_start desc, id desc'
    _check_company_auto = True

    name = fields.Char(string='Reference', readonly=True, copy=False, default=lambda self: _('New'))
    company_id = fields.Many2one('res.company', string='Branch', required=True, index=True,
                                 default=lambda self: self.env.company)
    lot_id = fields.Many2one('stock.lot', string='Demo Car', required=True, index=True, tracking=True,
                             domain="[('i360_is_demo_car', '=', True)]")
    product_id = fields.Many2one(related='lot_id.product_id', string='Model and Spec')
    partner_id = fields.Many2one('res.partner', string='Customer', required=True, tracking=True)
    lead_id = fields.Many2one('crm.lead', string='Lead', index='btree_not_null', check_company=True)
    sale_order_id = fields.Many2one('sale.order', string='Deal', check_company=True)
    user_id = fields.Many2one('res.users', string='Salesperson', required=True, default=lambda self: self.env.user,
                              tracking=True)
    date_start = fields.Datetime(string='Start', required=True, tracking=True)
    date_end = fields.Datetime(string='End', required=True, tracking=True)
    licence_number = fields.Char(string='Driving Licence Number')
    licence_expiry = fields.Date(string='Licence Expiry')
    licence_attachment = fields.Binary(string='Licence Copy', attachment=True)
    licence_filename = fields.Char()
    odometer_out = fields.Integer(string='Odometer Out (km)')
    odometer_in = fields.Integer(string='Odometer In (km)')
    fuel_out = fields.Selection(FUEL, string='Fuel Out')
    fuel_in = fields.Selection(FUEL, string='Fuel In')
    outcome = fields.Selection(OUTCOMES, string='Outcome', tracking=True, copy=False, index=True,
                               help='What the customer decided after the drive; required to close it.')
    outcome_note = fields.Text(string='Customer Feedback', copy=False)
    damage_note = fields.Text(string='Damage Note')
    photo_ids = fields.One2many('industry360.vehicle.photo', 'i360_test_drive_id', string='Return Photos')
    customer_signature = fields.Binary(string='Customer Signature', copy=False)
    staff_signature = fields.Binary(string='Staff Signature', copy=False)
    out_on = fields.Datetime(string='Out at', readonly=True, copy=False)
    returned_on = fields.Datetime(string='Returned at', readonly=True, copy=False)
    state = fields.Selection(STATES, string='Status', default='booked', required=True, readonly=True, copy=False,
                             index=True, tracking=True)
    is_today = fields.Boolean(compute='_compute_is_today', search='_search_is_today', string='Today')

    @api.depends('name', 'product_id', 'partner_id')
    def _compute_display_name(self):
        # Calendar events show the model and the customer, not only the number (v0.8.1).
        for drive in self:
            parts = [drive.name, drive.product_id.product_tmpl_id.name, drive.partner_id.name]
            drive.display_name = ' · '.join(p for p in parts if p)

    @api.constrains('date_start', 'date_end')
    def _check_dates(self):
        for drive in self:
            if drive.date_end <= drive.date_start:
                raise ValidationError(_('The end of a test drive must be after its start.'))

    def _compute_is_today(self):
        today = fields.Date.context_today(self)
        for drive in self:
            drive.is_today = drive.date_start and fields.Datetime.context_timestamp(
                self, drive.date_start).date() == today

    def _search_is_today(self, operator, value):
        today = fields.Date.context_today(self)
        start = fields.Datetime.to_datetime(today)
        domain = [('date_start', '>=', start), ('date_start', '<', fields.Datetime.add(start, days=1))]
        return domain if (operator in ('=', '==') and value) or (operator == '!=' and not value) else ['!'] + domain

    # ------------------------------------------------------------------
    # Overlap guard (row lock on the car, as for reservations)
    # ------------------------------------------------------------------
    def _i360_lock_car(self, lot):
        try:
            with self.env.cr.savepoint(flush=False):
                self.env.cr.execute(SQL("SELECT id FROM stock_lot WHERE id = %s FOR UPDATE NOWAIT", lot.id))
        except psycopg2.errors.LockNotAvailable:
            raise UserError(_('Demo car %s is being booked by another user right now. Please try again.',
                              lot.display_name)) from None

    def _i360_check_overlap(self):
        for drive in self.filtered(lambda d: d.state in ACTIVE_STATES):
            drive._i360_lock_car(drive.lot_id)
            if not drive.lot_id.i360_is_demo_car:
                raise UserError(_('Vehicle %s is not a demo car.', drive.lot_id.name))
            clash = self.sudo().search([
                ('id', '!=', drive.id), ('lot_id', '=', drive.lot_id.id), ('state', 'in', ACTIVE_STATES),
                ('date_start', '<', drive.date_end), ('date_end', '>', drive.date_start)], limit=1)
            if clash:
                raise UserError(_(
                    'Demo car %(car)s is already booked from %(start)s to %(end)s (%(ref)s).', car=drive.lot_id.name,
                    start=fields.Datetime.context_timestamp(self, clash.date_start).strftime('%d/%m/%Y %H:%M'),
                    end=fields.Datetime.context_timestamp(self, clash.date_end).strftime('%d/%m/%Y %H:%M'),
                    ref=clash.name))

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('state', 'booked') != 'booked' and not self.env.context.get(STATE_CTX):
                raise UserError(_('A test drive starts as Booked.'))
            if not vals.get('name') or vals['name'] == _('New'):
                company = self.env['res.company'].browse(vals.get('company_id')) or self.env.company
                vals['name'] = self.env['ir.sequence'].with_company(company).next_by_code(
                    'industry360.test.drive') or _('New')
        # Lock the cars before inserting: the insert itself waits on a car locked by another booking.
        for lot in self.env['stock.lot'].browse({v['lot_id'] for v in vals_list if v.get('lot_id')}):
            self._i360_lock_car(lot)
        drives = super().create(vals_list)
        drives._i360_check_overlap()
        for drive in drives.filtered('lead_id'):
            drive.lead_id.message_post(body=_('Test drive %(ref)s booked with demo car %(car)s.',
                                              ref=drive.name, car=drive.lot_id.name))
        return drives

    def write(self, vals):
        if vals.get('lot_id'):
            self._i360_lock_car(self.env['stock.lot'].browse(vals['lot_id']))
        if not self.env.context.get(STATE_CTX):
            protected = {'state', 'out_on', 'returned_on'}
            if protected & set(vals):
                raise UserError(_('Use the test drive buttons to change its status.'))
            if self.filtered(lambda d: d.state in ('returned', 'cancelled', 'no_show')) and \
                    {'lot_id', 'date_start', 'date_end', 'partner_id'} & set(vals):
                raise UserError(_('A finished test drive cannot be changed.'))
        res = super().write(vals)
        if {'lot_id', 'date_start', 'date_end', 'state'} & set(vals):
            self._i360_check_overlap()
        return res

    def _i360_set(self, vals):
        return self.with_context(**{STATE_CTX: True}).write(vals)

    def _i360_require(self, states):
        for drive in self:
            if drive.state not in states:
                raise UserError(_('Test drive %(ref)s is %(state)s; this action is not possible.', ref=drive.name,
                                  state=dict(self._fields['state']._description_selection(self.env))[drive.state]))

    # ------------------------------------------------------------------
    # Workflow
    # ------------------------------------------------------------------
    def action_out(self):
        self._i360_require(('booked',))
        today = fields.Date.context_today(self)
        for drive in self:
            if not drive.licence_number or not drive.licence_expiry:
                raise UserError(_('Enter the driving licence number and expiry before the car goes out.'))
            if not drive.licence_attachment:
                raise UserError(_('Attach a copy of the driving licence before the car goes out.'))
            if drive.licence_expiry <= today:
                raise UserError(_('The driving licence of %s has expired: the car cannot go out.', drive.partner_id.name))
            drive._i360_lock_car(drive.lot_id)
            other = self.sudo().search([('id', '!=', drive.id), ('lot_id', '=', drive.lot_id.id), ('state', '=', 'out')],
                                       limit=1)
            if other:
                raise UserError(_('Demo car %(car)s is already out on test drive %(ref)s.', car=drive.lot_id.name,
                                  ref=other.name))
            drive._i360_set({'state': 'out', 'out_on': fields.Datetime.now()})
        return True

    def action_return(self):
        self._i360_require(('out',))
        for drive in self:
            if not drive.outcome:
                raise UserError(_('Record the outcome of test drive %s before closing it.', drive.name))
            if drive.odometer_in and drive.odometer_out and drive.odometer_in < drive.odometer_out:
                raise UserError(_('The odometer on return cannot be lower than when the car went out.'))
            drive._i360_set({'state': 'returned', 'returned_on': fields.Datetime.now()})
            # The follow-up is written in the salesperson's language (v0.8.1).
            activity_for(drive, drive.user_id, T_FOLLOW_SUMMARY, T_FOLLOW_NOTE, ref=drive.name,
                         customer=drive.partner_id.name)
            if drive.lead_id:
                drive.lead_id.message_post(body=_(
                    'Test drive %(ref)s returned: %(car)s, %(km)s km. Outcome: %(outcome)s. %(note)s', ref=drive.name,
                    car=drive.lot_id.name,
                    outcome=dict(self._fields['outcome']._description_selection(self.env))[drive.outcome],
                    km=max(drive.odometer_in - drive.odometer_out, 0), note=' '.join(filter(None, [drive.outcome_note, drive.damage_note]))))
                activity_for(drive.lead_id, drive.user_id, T_FOLLOW_SUMMARY, T_FOLLOW_NOTE, ref=drive.name,
                             customer=drive.partner_id.name)
        return True

    def action_cancel(self):
        self._i360_require(('booked',))
        self._i360_set({'state': 'cancelled'})
        return True

    def action_no_show(self):
        self._i360_require(('booked',))
        self._i360_set({'state': 'no_show'})
        return True

    def action_print(self):
        return self.env.ref('industry360_vehicle_crm.action_report_test_drive').report_action(self)


class VehiclePhoto(models.Model):
    _inherit = 'industry360.vehicle.photo'

    i360_test_drive_id = fields.Many2one('industry360.test.drive', string='Test Drive', index='btree_not_null',
                                         ondelete='set null')
