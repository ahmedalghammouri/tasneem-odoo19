from dateutil.relativedelta import relativedelta

from odoo import _, api, fields, models
from odoo.exceptions import AccessError, UserError

from odoo.tools.translate import LazyTranslate

from .res_company import FINANCE_MANAGER_GROUP

_lt = LazyTranslate('odoo.addons.industry360_finance_hr')
# Seeded tasks, draft, to be confirmed by the accountant: (code, name, required). Names are written in every
# installed language.
SEED_TASKS = [
    ('bank_reconciliation', _lt('Bank reconciliation of every branch bank journal'), True),
    ('deposits', _lt('Open deposits and deposits needing a decision reviewed'), True),
    ('landed_costs', _lt('Landed costs posted for every received VIN'), True),
    ('in_transit', _lt('Vehicles in transit between branches reviewed'), True),
    ('vin_valuation', _lt('VIN valuation agreed with the stock account'), True),
    ('prepayments', _lt('Open supplier prepayments reviewed'), True),
    ('payroll', _lt('Payroll posted'), True),
    ('vat', _lt('VAT return draft prepared'), True),
    ('lock_date', _lt('Lock date set'), False),
]
LIVE_LABELS = {
    'bank_reconciliation': _lt('unreconciled bank lines'),
    'deposits': _lt('open deposits'),
    'in_transit': _lt('VINs in transit'),
    'landed_costs': _lt('received VINs without landed cost'),
    'prepayments': _lt('open supplier prepayments'),
    'vin_valuation': _lt('difference between VIN valuation and the stock account'),
}


class MonthClose(models.Model):
    _name = 'industry360.month.close'
    _description = 'Month-end Close Checklist'
    _inherit = ['mail.thread']
    _order = 'date_from desc, company_id'
    _check_company_auto = True

    name = fields.Char(compute='_compute_name', store=True)
    company_id = fields.Many2one('res.company', string='Company', required=True, index=True,
                                 default=lambda self: self.env.company)
    date_from = fields.Date(string='Month', required=True,
                            default=lambda self: fields.Date.context_today(self).replace(day=1) - relativedelta(months=1))
    date_to = fields.Date(string='Month End', compute='_compute_name', store=True)
    state = fields.Selection([('open', 'Open'), ('closed', 'Closed')], default='open', required=True, readonly=True,
                             tracking=True)
    task_ids = fields.One2many('industry360.month.close.task', 'close_id', string='Tasks')
    closed_by_id = fields.Many2one('res.users', string='Closed by', readonly=True)
    closed_on = fields.Datetime(string='Closed on', readonly=True)
    open_required = fields.Integer(string='Required Tasks Open', compute='_compute_open_required')

    _month_unique = models.Constraint('UNIQUE(company_id, date_from)', 'There is already a checklist for this month.')

    @api.depends('date_from', 'company_id')
    def _compute_name(self):
        for close in self:
            start = close.date_from.replace(day=1) if close.date_from else False
            close.date_to = start + relativedelta(months=1, days=-1) if start else False
            close.name = '%s %s' % (close.company_id.name or '', start.strftime('%m/%Y') if start else '')

    def _compute_open_required(self):
        for close in self:
            close.open_required = len(close.task_ids.filtered(lambda t: t.required and not t.done))

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('date_from'):
                vals['date_from'] = fields.Date.to_date(vals['date_from']).replace(day=1)
            vals.setdefault('task_ids', [(0, 0, {'code': code, 'name': name._translate('en_US'), 'required': required,
                                                 'sequence': i})
                                         for i, (code, name, required) in enumerate(SEED_TASKS)])
        closes = super(MonthClose, self.with_context(lang='en_US')).create(vals_list)
        seeds = {code: name for code, name, _required in SEED_TASKS}
        langs = [code for code, _name in self.env['res.lang'].get_installed() if code != 'en_US']
        for task in closes.task_ids.filtered(lambda t: t.code in seeds):
            task.with_context(i360_close_task=True).update_field_translations(
                'name', {lang: seeds[task.code]._translate(lang) for lang in langs})
        return closes.with_env(self.env)

    def action_close_month(self):
        if not self.env.user.has_group(FINANCE_MANAGER_GROUP):
            raise AccessError(_('Only the finance manager can close a month.'))
        for close in self:
            if close.state != 'open':
                raise UserError(_('%s is already closed.', close.name))
            open_tasks = close.task_ids.filtered(lambda t: t.required and not t.done)
            if open_tasks:
                raise UserError(_('The month cannot be closed while required tasks are open:\n%s',
                                  '\n'.join('- %s' % t.name for t in open_tasks)))
            company = close.company_id
            if not company.fiscalyear_lock_date or company.fiscalyear_lock_date < close.date_to:
                company.sudo().write({'fiscalyear_lock_date': close.date_to})
            close.task_ids.filtered(lambda t: t.code == 'lock_date' and not t.done).with_context(
                i360_close_task=True).write({'done': True, 'done_by_id': self.env.user.id, 'done_on': fields.Datetime.now()})
            close.write({'state': 'closed', 'closed_by_id': self.env.user.id, 'closed_on': fields.Datetime.now()})
            close.message_post(body=_('Month closed by %(user)s; lock date set to %(date)s.', user=self.env.user.name,
                                      date=close.date_to.strftime('%d/%m/%Y')))
        return True


class MonthCloseTask(models.Model):
    _name = 'industry360.month.close.task'
    _description = 'Month-end Close Task'
    _order = 'close_id, sequence, id'

    close_id = fields.Many2one('industry360.month.close', required=True, ondelete='cascade', index=True)
    company_id = fields.Many2one(related='close_id.company_id', store=True)
    sequence = fields.Integer(default=10)
    code = fields.Char(readonly=True)
    name = fields.Char(string='Task', required=True, translate=True)
    required = fields.Boolean(string='Required', default=True)
    responsible_id = fields.Many2one('res.users', string='Responsible')
    done = fields.Boolean(string='Done', readonly=True)
    done_by_id = fields.Many2one('res.users', string='Done by', readonly=True)
    done_on = fields.Datetime(string='Done on', readonly=True)
    attachment_ids = fields.Many2many('ir.attachment', 'i360_close_task_attachment_rel', 'task_id', 'attachment_id',
                                      string='Evidence')
    note = fields.Char(string='Note')
    live_count = fields.Float(string='Live Figure', compute='_compute_live')
    live_label = fields.Char(string='Live Figure Means', compute='_compute_live')

    def write(self, vals):
        if {'done', 'done_by_id', 'done_on'} & set(vals) and not self.env.context.get('i360_close_task'):
            raise UserError(_('Use the Done button.'))
        if self.close_id.filtered(lambda c: c.state == 'closed') and not self.env.context.get('i360_close_task'):
            raise UserError(_('The month is closed.'))
        return super().write(vals)

    def action_done(self):
        self.with_context(i360_close_task=True).write(
            {'done': True, 'done_by_id': self.env.user.id, 'done_on': fields.Datetime.now()})
        return True

    def action_undo(self):
        self.with_context(i360_close_task=True).write({'done': False, 'done_by_id': False, 'done_on': False})
        return True

    # ------------------------------------------------------------------
    # Live figures, each with the list it comes from
    # ------------------------------------------------------------------
    def _i360_live(self):
        """(value, label, model, domain) for the task, or None where Odoo cannot count."""
        self.ensure_one()
        close, company = self.close_id, self.company_id
        companies = company | company.child_ids
        if self.code == 'bank_reconciliation':
            domain = [('company_id', 'in', companies.ids), ('is_reconciled', '=', False),
                      ('date', '<=', close.date_to)]
            return self.env['account.bank.statement.line'].search_count(domain), _('unreconciled bank lines'), \
                'account.bank.statement.line', domain
        if self.code == 'deposits':
            domain = [('company_id', 'in', companies.ids), ('state', 'in', ('received', 'partial', 'decision'))]
            return self.env['industry360.vehicle.deposit'].search_count(domain), _('open deposits'), \
                'industry360.vehicle.deposit', domain
        if self.code == 'in_transit':
            domain = [('is_vehicle', '=', True), ('i360_vm_location_id.usage', '=', 'transit')]
            return self.env['stock.lot'].search_count(domain), _('VINs in transit'), 'stock.lot', domain
        if self.code == 'landed_costs':
            pickings = self._i360_receipts_without_landed_cost()
            domain = [('id', 'in', pickings.ids)]
            return len(pickings.move_line_ids.lot_id), _('received VINs without landed cost'), 'stock.picking', domain
        if self.code == 'prepayments':
            payments = self.env['account.payment'].search([
                ('company_id', 'in', companies.ids), ('i360_purchase_order_id', '!=', False),
                ('state', 'in', ('in_process', 'paid'))]).filtered('i360_prepayment_open')
            return len(payments), _('open supplier prepayments'), 'account.payment', [('id', 'in', payments.ids)]
        if self.code == 'vin_valuation':
            value, balance = self._i360_vin_valuation(companies)
            return value - balance, _('difference between VIN valuation and the stock account'), 'stock.lot', \
                [('is_vehicle', '=', True), ('i360_vm_company_id', 'in', companies.ids)]
        return None

    def _i360_receipts_without_landed_cost(self):
        close = self.close_id
        companies = self.company_id | self.company_id.child_ids
        receipts = self.env['stock.picking'].sudo().search([
            ('company_id', 'in', companies.ids), ('picking_type_code', '=', 'incoming'), ('state', '=', 'done'),
            ('date_done', '>=', fields.Datetime.to_datetime(close.date_from)),
            ('date_done', '<', fields.Datetime.to_datetime(close.date_to + relativedelta(days=1))),
            ('move_ids.product_id.is_vehicle', '=', True), ('location_id.usage', '=', 'supplier')])
        costed = self.env['stock.landed.cost'].sudo().search([('picking_ids', 'in', receipts.ids), ('state', '=', 'done')])
        return receipts - costed.picking_ids

    def _i360_vin_valuation(self, companies):
        Lot = self.env['stock.lot'].sudo()
        value = 0.0
        accounts = self.env['account.account']
        for company in companies:
            lots = Lot.search([('is_vehicle', '=', True), ('i360_vm_company_id', '=', company.id)])
            lots_c = lots.with_company(company)
            value += sum(lots_c.filtered(lambda l: l.product_id.lot_valuated).mapped('total_value'))
            accounts |= lots_c.product_id.categ_id.with_company(company).mapped('property_stock_valuation_account_id')
        if not accounts:
            return value, 0.0
        lines = self.env['account.move.line'].sudo()._read_group(
            [('account_id', 'in', accounts.ids), ('company_id', 'in', companies.ids), ('parent_state', '=', 'posted'),
             ('date', '<=', self.close_id.date_to)], [], ['balance:sum'])
        return value, lines[0][0] or 0.0

    def _compute_live(self):
        for task in self:
            # Counts read across the branches of the checklist; the lists open with the user's own rights.
            live = task.sudo()._i360_live() if task.close_id else None
            task.live_count = live[0] if live else 0.0
            task.live_label = live[1] if live else False

    def action_open_live(self):
        self.ensure_one()
        live = self._i360_live()
        if not live:
            raise UserError(_('Odoo cannot count this task.'))
        return {'type': 'ir.actions.act_window', 'name': self.name, 'res_model': live[2], 'domain': live[3],
                'view_mode': 'list,form'}
