from datetime import timedelta

from odoo import api, fields, models
from odoo.tools.translate import LazyTranslate

from odoo.addons.industry360_vehicle_deals.models.i18n import activity_for

_lt = LazyTranslate('odoo.addons.industry360_vehicle_crm')
T_ESC_SUMMARY = _lt('Overdue follow-up: %(ref)s')
T_ESC_NOTE = _lt('"%(what)s" of %(seller)s was due on %(due)s and is still open.')
T_ACTIVITY = _lt('Follow-up')
ESCALATED_MODELS = ('crm.lead', 'sale.order', 'industry360.test.drive')


class MailActivity(models.Model):
    _inherit = 'mail.activity'

    i360_escalated_on = fields.Datetime(string='Escalated on', readonly=True, copy=False)
    i360_is_escalation = fields.Boolean(string='Is an Escalation', readonly=True, copy=False)

    def _action_done(self, feedback=False, attachment_ids=None):
        # A follow-up that is done on a lead is a response to the customer.
        leads = self.filtered(lambda a: a.res_model == 'crm.lead' and not a.i360_is_escalation).mapped('res_id')
        res = super()._action_done(feedback=feedback, attachment_ids=attachment_ids)
        self.env['crm.lead'].browse(leads).exists()._i360_mark_response()
        return res

    @api.model
    def _i360_escalation_open(self, record):
        """Only customers still being followed up: a won, lost or closed record is not escalated."""
        if record._name == 'crm.lead':
            return record.active and record.won_status == 'pending'
        if record._name == 'sale.order':
            return record.i360_has_vehicle and not record.i360_internal_transfer and record.state in ('draft', 'sent')
        return record.state == 'returned'

    @api.model
    def _i360_escalation_company(self, record):
        if record._name == 'crm.lead':
            return record.i360_branch_id or record.company_id or record.user_id.company_id
        return record.company_id

    @api.model
    def _cron_i360_escalate_overdue(self):
        """T-213: a follow-up that is overdue longer than the branch allows goes to the branch's Vehicle Manager,
        once per follow-up. The salesperson keeps the original activity."""
        today = fields.Date.today()
        now = fields.Datetime.now()
        overdue = self.sudo().search([
            ('res_model', 'in', ESCALATED_MODELS), ('date_deadline', '<', today), ('user_id', '!=', False),
            ('i360_escalated_on', '=', False), ('i360_is_escalation', '=', False)], order='date_deadline, id')
        for activity in overdue:
            record = self.env[activity.res_model].sudo().browse(activity.res_id).exists()
            if not record or not self._i360_escalation_open(record):
                continue
            company = self._i360_escalation_company(record)
            days = company.i360_escalation_days
            if not company or days < 1 or activity.date_deadline > today - timedelta(days=days):
                continue
            manager = self.env['stock.lot'].sudo()._i360_branch_manager(company)
            if not manager or manager == activity.user_id:
                continue
            what = activity.summary or activity.activity_type_id.name
            created = activity_for(
                record, manager, T_ESC_SUMMARY, T_ESC_NOTE, ref=record.display_name, what=what or T_ACTIVITY,
                seller=activity.user_id.name, due=fields.Date.to_string(activity.date_deadline))
            if created:
                created.i360_is_escalation = True
            activity.i360_escalated_on = now
        return True


class CrmLead(models.Model):
    _inherit = 'crm.lead'

    i360_first_response = fields.Datetime(
        string='First Response', readonly=True, copy=False,
        help='First message to the customer, completed follow-up, test drive or quotation after the lead arrived.')
    i360_response_hours = fields.Float(string='Response Time (hours)', compute='_compute_i360_response_hours',
                                       store=True, aggregator='avg')

    @api.depends('i360_first_response', 'create_date')
    def _compute_i360_response_hours(self):
        for lead in self:
            delta = (lead.i360_first_response - lead.create_date) if lead.i360_first_response and lead.create_date \
                else timedelta()
            lead.i360_response_hours = max(delta.total_seconds() / 3600.0, 0.0)

    def _i360_mark_response(self):
        leads = self.sudo().filtered(lambda l: not l.i360_first_response)
        if leads:
            leads.with_context(mail_notrack=True).i360_first_response = fields.Datetime.now()

    def _message_post_after_hook(self, message, msg_values):
        res = super()._message_post_after_hook(message, msg_values)
        # A message sent by staff to the customer; internal notes and incoming mails are not a response.
        if message.message_type in ('comment', 'email_outgoing') and not message.is_internal \
                and message.subtype_id == self.env.ref('mail.mt_comment') \
                and message.author_id.sudo().user_ids.filtered(lambda u: not u.share):
            self._i360_mark_response()
        return res


class TestDrive(models.Model):
    _inherit = 'industry360.test.drive'

    @api.model_create_multi
    def create(self, vals_list):
        drives = super().create(vals_list)
        drives.lead_id._i360_mark_response()
        return drives


class SaleOrder(models.Model):
    _inherit = 'sale.order'

    @api.model_create_multi
    def create(self, vals_list):
        orders = super().create(vals_list)
        orders.opportunity_id._i360_mark_response()
        return orders


class ResCompany(models.Model):
    _inherit = 'res.company'

    i360_escalation_days = fields.Integer(
        string='Escalate Overdue Follow-ups after (days)', default=1,
        help='An overdue follow-up on a lead, a vehicle quotation or a test drive goes to the Vehicle Manager of the '
             'branch after this many days. 0 switches it off.')


class ResConfigSettings(models.TransientModel):
    _inherit = 'res.config.settings'

    i360_escalation_days = fields.Integer(related='company_id.i360_escalation_days', readonly=False)
