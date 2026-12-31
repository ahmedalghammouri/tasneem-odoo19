from dateutil.relativedelta import relativedelta

from odoo import _, api, fields, models

from odoo.tools.translate import LazyTranslate

from odoo.addons.industry360_vehicle_deals.models.i18n import activity_for

from .res_company import HR_MANAGER

_lt = LazyTranslate('odoo.addons.industry360_hr_controls')
T_SUMMARY = _lt('%(document)s of %(employee)s expires on %(date)s')
T_NOTE = _lt('Renew it and record the new number and dates.')


class HrDocumentType(models.Model):
    _name = 'industry360.hr.document.type'
    _description = 'Employee Document Type'
    _order = 'sequence, id'

    name = fields.Char(required=True, translate=True)
    sequence = fields.Integer(default=10)
    alert_days = fields.Integer(string='Alert before Expiry (days)', default=60)
    mandatory = fields.Boolean(string='Required for Every Employee')
    active = fields.Boolean(default=True)


class HrDocument(models.Model):
    """HR-01: what must be renewed, with an alert to HR before it expires."""
    _name = 'industry360.hr.document'
    _description = 'Employee Document'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _order = 'expiry_date, id'
    _check_company_auto = True

    employee_id = fields.Many2one('hr.employee', required=True, index=True, ondelete='cascade', check_company=True)
    company_id = fields.Many2one(related='employee_id.company_id', store=True, index=True)
    type_id = fields.Many2one('industry360.hr.document.type', string='Document', required=True)
    name = fields.Char(string='Number', required=True, tracking=True)
    issue_date = fields.Date(string='Issued on', tracking=True)
    expiry_date = fields.Date(string='Expires on', tracking=True, index=True)
    attachment_ids = fields.Many2many('ir.attachment', 'i360_hr_document_attachment_rel', string='Copy')
    alerted_for = fields.Date(readonly=True, copy=False)
    state = fields.Selection([('valid', 'Valid'), ('soon', 'Expires Soon'), ('expired', 'Expired')],
                             string='Status', compute='_compute_state', search='_search_state')

    _dates = models.Constraint('CHECK(expiry_date IS NULL OR issue_date IS NULL OR expiry_date > issue_date)',
                               'The document expires after it is issued.')

    @api.depends('type_id', 'name', 'employee_id')
    def _compute_display_name(self):
        for document in self:
            document.display_name = '%s: %s (%s)' % (document.employee_id.name or '', document.type_id.name or '',
                                                     document.name or '')

    @api.depends('expiry_date', 'type_id.alert_days')
    def _compute_state(self):
        today = fields.Date.context_today(self)
        for document in self:
            left = (document.expiry_date - today).days if document.expiry_date else None
            document.state = 'valid' if left is None or left > document.type_id.alert_days else \
                'expired' if left < 0 else 'soon'

    def _search_state(self, operator, value):
        if operator != 'in':
            return NotImplemented
        today = fields.Date.context_today(self)
        ids = []
        for kind in self.env['industry360.hr.document.type'].with_context(active_test=False).search([]):
            limit = today + relativedelta(days=kind.alert_days)
            for state, domain in (
                    ('expired', [('expiry_date', '<', today)]),
                    ('soon', [('expiry_date', '>=', today), ('expiry_date', '<=', limit)]),
                    ('valid', ['|', ('expiry_date', '=', False), ('expiry_date', '>', limit)])):
                if state in value:
                    ids += self._search([('type_id', '=', kind.id)] + domain).get_result_ids()
        return [('id', 'in', ids)]

    def _i360_responsible(self):
        self.ensure_one()
        user = self.employee_id.sudo().hr_responsible_id
        if user and user.id != 1:
            return user
        return self.env.ref(HR_MANAGER).sudo().all_user_ids.filtered(
            lambda u: u.active and not u.share and u.id != 1 and self.company_id in u.company_ids)[:1]

    @api.model
    def _cron_i360_expiry_alerts(self):
        """One activity per document and expiry date; a renewed document is alerted again for its new date."""
        documents = self.search([('state', 'in', ['soon', 'expired']), ('employee_id.active', '=', True)])
        for document in documents.filtered(lambda d: d.alerted_for != d.expiry_date):
            user = document._i360_responsible()
            if not user:
                continue
            activity_for(document, user, T_SUMMARY, T_NOTE, document=document.type_id.name,
                         employee=document.employee_id.name, date=document.expiry_date.strftime('%d/%m/%Y'))
            document.alerted_for = document.expiry_date
        return True

    def write(self, vals):
        res = super().write(vals)
        if vals.get('expiry_date'):
            renewed = self.filtered(lambda d: d.alerted_for and d.state == 'valid')
            renewed.activity_feedback(['mail.mail_activity_data_todo'], feedback=_('Renewed'))
        return res
