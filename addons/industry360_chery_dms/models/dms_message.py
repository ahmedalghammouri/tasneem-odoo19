"""The queue between Odoo and the Chery DMS (T-301).

Any transport (webhook, polling or the simulator) hands over a message with ``_i360_receive``. Each message is
processed once, inside its own savepoint:

- ``DmsHold``: something a person or a later message must settle. The message waits in the exception list.
- ``DmsReject`` / ``DmsIgnore``: nothing to do, the reason is kept.
- any other error: retried with a growing delay, then escalated.
"""
import json
import logging
from datetime import timedelta

from odoo import _, api, fields, models
from odoo.exceptions import AccessError, UserError, ValidationError

from .dms_records import ENGINE_CTX, ENGINE_TOKEN

_logger = logging.getLogger(__name__)

RETRY_MINUTES = (5, 30, 120, 480)
MESSAGE_TYPES = [
    ('customer', 'Customer (IF-01)'),
    ('stock', 'Part Quantity (IF-02)'),
    ('stock_balance', 'Daily Parts Balance (IF-02)'),
    ('order', 'Maintenance Order (IF-03)'),
    ('invoice', 'Invoice or Credit Note (IF-04)'),
    ('vehicle', 'Vehicle (IF-05)'),
]
HOLD_CODES = [
    ('customer', 'Unknown customer'), ('customer_many', 'Several customers match'), ('vehicle', 'Unknown VIN'),
    ('order', 'Unknown order'), ('original', 'Original invoice not found'), ('warehouse', 'Unknown warehouse or branch'),
    ('status', 'Unknown status code'), ('totals', 'Totals differ'), ('setup', 'Setting missing'),
    ('data', 'Incomplete or wrong data'),
]
# Which held messages can go on once a message of this type is processed.
RELEASES = {'customer': ('customer', 'customer_many'), 'vehicle': ('vehicle',), 'order': ('order',), 'invoice': ('original',)}
# Who settles the exceptions of each type (company setting).
RESPONSIBLE = {'customer': 'i360_dms_finance_user_id', 'invoice': 'i360_dms_finance_user_id',
               'stock': 'i360_dms_parts_user_id', 'stock_balance': 'i360_dms_parts_user_id',
               'order': 'i360_dms_support_user_id', 'vehicle': 'i360_dms_support_user_id'}
OPERATORS = ('base.group_system', 'industry360_automotive.group_vehicle_manager', 'account.group_account_manager')


class DmsHold(Exception):
    def __init__(self, code, message):
        super().__init__(message)
        self.code = code


class DmsReject(Exception):
    pass


class DmsIgnore(Exception):
    pass


class DmsMessage(models.Model):
    _name = 'industry360.dms.message'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _description = 'Chery DMS Message'
    _order = 'id desc'
    _rec_name = 'external_ref'

    external_ref = fields.Char(string='Message Reference', required=True, readonly=True)
    message_type = fields.Selection(MESSAGE_TYPES, string='Type', required=True, readonly=True, index=True)
    record_key = fields.Char(string='DMS Number', readonly=True, index=True)
    company_id = fields.Many2one('res.company', string='Branch', readonly=True, index=True)
    payload = fields.Text(readonly=True)
    simulated = fields.Boolean(readonly=True)
    state = fields.Selection([
        ('pending', 'Waiting'), ('retry', 'Will Be Retried'), ('held', 'Exception'), ('failed', 'Failed'),
        ('done', 'Processed'), ('rejected', 'Rejected'), ('ignored', 'Not Needed'), ('superseded', 'Replaced')],
        string='Status', default='pending', required=True, readonly=True, index=True, tracking=True)
    hold_code = fields.Selection(HOLD_CODES, string='Exception Reason', readonly=True, index=True)
    error = fields.Text(string='Details', readonly=True)
    attempts = fields.Integer(readonly=True)
    next_try = fields.Datetime(readonly=True)
    repeat_count = fields.Integer(string='Times Repeated', readonly=True)
    date_done = fields.Datetime(string='Processed on', readonly=True)
    res_model = fields.Char(readonly=True)
    res_id = fields.Many2oneReference(model_field='res_model', readonly=True)
    record_name = fields.Char(string='Record', readonly=True)

    _ref_unique = models.Constraint('UNIQUE(message_type, external_ref)', 'This DMS message was already received.')

    # -- receive -------------------------------------------------------------------------------
    @api.model
    def _i360_receive(self, message_type, payload, external_ref, simulated=False):
        """Queue one DMS message. The same reference twice is counted and changes nothing."""
        self = self.sudo()
        if message_type not in dict(MESSAGE_TYPES):
            raise ValidationError(_('Unknown DMS message type: %s', message_type))
        if not external_ref:
            raise ValidationError(_('A DMS message needs its unique reference.'))
        known = self.search([('message_type', '=', message_type), ('external_ref', '=', external_ref)])
        if known:
            known.repeat_count += 1
            self.env['industry360.dms.sync.log']._i360_log(
                'dms_to_odoo', known, 'success', _('Message %s was received again and not processed twice.', external_ref))
            return known
        company = self._i360_branch(payload)
        if company and not company.i360_dms_integration_enabled:
            raise UserError(_('The DMS integration is switched off for %s.', company.name))
        message = self.create({
            'message_type': message_type, 'external_ref': external_ref, 'simulated': simulated,
            'record_key': self._i360_record_key(message_type, payload), 'company_id': company.id,
            'payload': json.dumps(payload, ensure_ascii=False, indent=1, sort_keys=True)})
        # A corrected message takes the place of the one that is still waiting.
        if message.record_key and message_type != 'stock_balance':
            older = self.search([('id', '<', message.id), ('message_type', '=', message_type), ('company_id', '=', company.id),
                                 ('record_key', '=', message.record_key), ('state', 'in', ('held', 'failed'))])
            older._i360_close('superseded', _('Replaced by message %s.', external_ref))
        return message

    @api.model
    def _i360_branch(self, payload):
        """The branch of a message, from its branch code or its warehouse."""
        code = str(payload.get('branch') or '').strip()
        if code:
            return self.env['res.company'].sudo().search([('i360_dms_branch_code', '=', code)], limit=1)
        warehouse = str(payload.get('warehouse') or '').strip()
        if warehouse:
            return self.env['industry360.dms.warehouse'].sudo().search([('code', '=', warehouse)], limit=1).company_id
        return self.env['res.company']

    @api.model
    def _i360_record_key(self, message_type, payload):
        if message_type == 'stock':
            return '%s/%s' % (payload.get('warehouse'), payload.get('part_no'))
        field = {'customer': 'dms_customer_id', 'order': 'order_no', 'invoice': 'invoice_no', 'vehicle': 'vin',
                 'stock_balance': 'warehouse'}[message_type]
        return str(payload.get(field) or '') or False

    def _i360_payload(self):
        self.ensure_one()
        return json.loads(self.payload)

    # -- process -------------------------------------------------------------------------------
    def _i360_process(self):
        for message in self.sudo().sorted('id'):
            if message.state not in ('pending', 'retry', 'held', 'failed'):
                continue
            released = self.browse()
            try:
                with self.env.cr.savepoint():
                    engine = message.with_context(**{
                        ENGINE_CTX: ENGINE_TOKEN, 'lang': message._i360_responsible().lang or 'en_US'})
                    record = getattr(engine, '_i360_handle_%s' % message.message_type)(message._i360_payload())
                    self.env.flush_all()
                message._i360_close('done', record=record)
                released = self.sudo().search([('state', '=', 'held'), ('hold_code', 'in', RELEASES.get(message.message_type, ()))])
            except DmsHold as hold:
                message._i360_hold(hold.code, str(hold))
            except DmsReject as reason:
                message._i360_close('rejected', str(reason))
            except DmsIgnore as reason:
                message._i360_close('ignored', str(reason))
            except (UserError, ValidationError, AccessError) as error:
                # Odoo itself refused (locked period, missing account...): a person has to settle it.
                message._i360_hold('data', str(error))
            except Exception as error:  # noqa: BLE001 - one bad message must not stop the queue
                _logger.warning('DMS message %s failed', message.external_ref, exc_info=True)
                message._i360_retry(error)
            if released:
                released._i360_process()
        return True

    def _i360_retry(self, error):
        self.ensure_one()
        attempts = self.attempts + 1
        text = '%s: %s' % (type(error).__name__, str(error)[:500])
        if attempts > len(RETRY_MINUTES):
            self.write({'state': 'failed', 'attempts': attempts, 'next_try': False, 'error': text, 'hold_code': False})
            self._i360_alert()
        else:
            self.write({'state': 'retry', 'attempts': attempts, 'error': text, 'hold_code': False,
                        'next_try': fields.Datetime.now() + timedelta(minutes=RETRY_MINUTES[attempts - 1])})
        self._i360_log('error', text)

    def _i360_hold(self, code, text):
        self.ensure_one()
        changed = (self.state, self.hold_code, self.error) != ('held', code, text)
        self.write({'state': 'held', 'hold_code': code, 'error': text, 'next_try': False})
        if changed:
            self._i360_log('error', text)
            self._i360_alert()

    def _i360_close(self, state, text=False, record=None):
        for message in self:
            message.write({
                'state': state, 'error': text, 'hold_code': False, 'next_try': False, 'date_done': fields.Datetime.now(),
                'res_model': record._name if record else False, 'res_id': record.id if record else False,
                'record_name': record.display_name if record else False})
            message.activity_ids.unlink()
            message._i360_log('success' if state == 'done' else 'error' if state == 'rejected' else 'pending', text)

    def _i360_log(self, status, text):
        self.env['industry360.dms.sync.log']._i360_log(
            'dms_to_odoo', self, status, '%s %s. %s' % (self.message_type, self.record_key or '', text or ''))

    def _i360_responsible(self):
        self.ensure_one()
        company = self.company_id or self.env.company
        return company.sudo()[RESPONSIBLE[self.message_type]] or self.env.ref('base.user_admin', raise_if_not_found=False) \
            or self.env['res.users']

    def _i360_alert(self):
        """One To-Do for the person responsible for this kind of message."""
        self.ensure_one()
        user = self._i360_responsible()
        if user and user.active and not self.activity_ids:
            env = self.with_context(lang=user.lang)
            self.activity_schedule('mail.mail_activity_data_todo', user_id=user.id,
                                   summary=env.env._('Settle the DMS exception %s', self.record_key or self.external_ref),
                                   note=self.error)

    @api.model
    def _cron_process(self, limit=500):
        messages = self.sudo().search([
            '|', ('state', '=', 'pending'), '&', ('state', '=', 'retry'), ('next_try', '<=', fields.Datetime.now())],
            order='id', limit=limit)
        for message in messages:
            message._i360_process()
            if self.env.context.get('cron_id'):
                self.env['ir.cron']._commit_progress(1)

    # -- buttons -------------------------------------------------------------------------------
    def _i360_check_operator(self):
        if not self.env.su and not any(self.env.user.has_group(group) for group in OPERATORS):
            raise AccessError(_('Only a manager of vehicles, finance or the system can settle DMS messages.'))

    def action_process(self):
        self._i360_check_operator()
        self.check_access('read')
        self._i360_process()
        return True

    def action_ignore(self):
        self._i360_check_operator()
        self.check_access('read')
        for message in self.sudo():
            if message.state not in ('held', 'failed'):
                raise UserError(_('Only an exception or a failed message can be set aside.'))
            message._i360_close('ignored', _('Set aside by %(user)s. It was: %(error)s', user=self.env.user.name,
                                             error=message.error))
        return True

    def action_open_record(self):
        self.ensure_one()
        if not self.res_model or not self.res_id:
            raise UserError(_('This message has no record in Odoo.'))
        return {'type': 'ir.actions.act_window', 'res_model': self.res_model, 'res_id': self.res_id, 'view_mode': 'form'}
