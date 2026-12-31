from dateutil.relativedelta import relativedelta

from odoo import _, api, fields, models
from odoo.exceptions import AccessError, UserError

from odoo.tools.translate import LazyTranslate

from .res_company import FINANCE_MANAGER_GROUP

_lt = LazyTranslate('odoo.addons.industry360_finance_hr')
# Seeded tasks: (code, name, required). Names are written in every installed language.
SEED_TASKS = [
    ('bank_reconciliation', _lt('Bank reconciliation of every branch bank journal'), True),
    ('deposits', _lt('Open deposits and deposits needing a decision reviewed'), True),
    ('landed_costs', _lt('Landed costs posted for every received VIN'), True),
    ('in_transit', _lt('Vehicles in transit between branches reviewed'), True),
    ('vin_valuation', _lt('VIN valuation agreed with the stock account'), True),
    ('prepayments', _lt('Open supplier prepayments reviewed'), True),
    ('payroll', _lt('Payroll posted'), True),
    ('unbilled_costs', _lt('Landed costs without a vendor bill accrued'), True),
    ('accruals', _lt('Accruals and prepaid expenses posted'), True),
    ('depreciation', _lt('Depreciation posted, company-use vehicles included'), True),
    ('ageing', _lt('Customer and supplier ageing reviewed'), True),
    ('margin', _lt('Cost of sales and gross margin by VIN reviewed'), True),
    ('einvoices', _lt('E-invoices sent and rejected ones corrected'), True),
    ('draft_entries', _lt('Draft entries of the month posted or cancelled'), True),
    ('vat', _lt('VAT return draft prepared'), True),
    ('statements', _lt('Trial balance, profit and loss and balance sheet reviewed'), True),
    ('lock_date', _lt('Lock date set'), False),
]
LIVE_LABELS = {
    'bank_reconciliation': _lt('unreconciled bank lines'),
    'deposits': _lt('open deposits'),
    'in_transit': _lt('VINs in transit'),
    'landed_costs': _lt('received VINs without landed cost'),
    'prepayments': _lt('open supplier prepayments'),
    'vin_valuation': _lt('difference between VIN valuation and the stock account'),
    'payroll': _lt('payslips not validated'),
    'unbilled_costs': _lt('landed costs without a vendor bill'),
    'depreciation': _lt('depreciation entries not posted'),
    'ageing': _lt('overdue customer invoices'),
    'margin': _lt('vehicles sold without a cost or at a loss'),
    'einvoices': _lt('e-invoices waiting or rejected'),
    'draft_entries': _lt('draft entries'),
}


# A live figure that is not zero is explained in the note before the task is done.
EXPLAINED = ('bank_reconciliation', 'landed_costs', 'vin_valuation', 'unbilled_costs', 'depreciation', 'margin',
             'einvoices', 'draft_entries', 'payroll')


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
    state = fields.Selection([('open', 'Open'), ('review', 'In Review'), ('closed', 'Closed')], default='open', required=True, readonly=True,
                             tracking=True)
    task_ids = fields.One2many('industry360.month.close.task', 'close_id', string='Tasks')
    prepared_by_id = fields.Many2one('res.users', string='Prepared by', readonly=True, copy=False)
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

    def write(self, vals):
        if {'state', 'prepared_by_id', 'closed_by_id', 'closed_on'} & set(vals) and not self.env.context.get(
                'i360_close_task'):
            raise UserError(_('Use the buttons.'))
        return super().write(vals)

    def _i360_set(self, **vals):
        return self.with_context(i360_close_task=True).write(vals)

    def _i360_check_tasks(self):
        self.ensure_one()
        open_tasks = self.task_ids.filtered(lambda t: t.required and not t.done)
        if open_tasks:
            raise UserError(_('The month cannot be closed while required tasks are open:\n%s',
                              '\n'.join('- %s' % t.name for t in open_tasks)))

    def action_send_to_review(self):
        """The accountant hands the finished checklist to a second person."""
        for close in self:
            if close.state != 'open':
                raise UserError(_('%s is not open.', close.name))
            close._i360_check_tasks()
            close._i360_set(state='review', prepared_by_id=self.env.uid)
        return True

    def action_back_to_open(self):
        self.filtered(lambda c: c.state == 'review')._i360_set(state='open', prepared_by_id=False)
        return True

    def action_reopen_month(self, reason=None):
        """The latest closed month only, with a reason; the lock date goes back to the month before."""
        self.ensure_one()
        reason = (reason or '').strip()
        if not self.env.user.has_group(FINANCE_MANAGER_GROUP):
            raise AccessError(_('Only the finance manager can reopen a month.'))
        if self.state != 'closed':
            raise UserError(_('%s is not closed.', self.name))
        if not reason:
            return {'type': 'ir.actions.act_window', 'name': _('Reopen the Month'), 'view_mode': 'form', 'target': 'new',
                    'res_model': 'industry360.month.reopen.wizard', 'context': {'default_close_id': self.id}}
        if self.search_count([('company_id', '=', self.company_id.id), ('state', '=', 'closed'),
                              ('date_from', '>', self.date_from)], limit=1):
            raise UserError(_('A later month is closed: reopen that one first.'))
        company = self.company_id
        if company.fiscalyear_lock_date and company.fiscalyear_lock_date >= self.date_from:
            company.sudo().with_context(i360_lock_reason=reason).write(
                {'fiscalyear_lock_date': self.date_from + relativedelta(days=-1)})
        self.task_ids.filtered(lambda t: t.code == 'lock_date').with_context(i360_close_task=True).write(
            {'done': False, 'done_by_id': False, 'done_on': False})
        self._i360_set(state='open', closed_by_id=False, closed_on=False, prepared_by_id=False)
        self.message_post(body=_('Month reopened by %(user)s: %(reason)s', user=self.env.user.name, reason=reason))
        return True

    def action_close_month(self):
        if not self.env.user.has_group(FINANCE_MANAGER_GROUP):
            raise AccessError(_('Only the finance manager can close a month.'))
        for close in self:
            if close.state == 'closed':
                raise UserError(_('%s is already closed.', close.name))
            close._i360_check_tasks()
            if close.state != 'review':
                raise UserError(_('Send the checklist to review first.'))
            if close.prepared_by_id == self.env.user:
                raise UserError(_('The month is closed by a second person, not by the one who prepared it.'))
            company = close.company_id
            if not company.fiscalyear_lock_date or company.fiscalyear_lock_date < close.date_to:
                company.sudo().with_context(i360_lock_reason=_('Month-end close')).write({'fiscalyear_lock_date': close.date_to})
            close.task_ids.filtered(lambda t: t.code == 'lock_date' and not t.done).with_context(
                i360_close_task=True).write({'done': True, 'done_by_id': self.env.user.id, 'done_on': fields.Datetime.now()})
            close._i360_set(state='closed', closed_by_id=self.env.user.id, closed_on=fields.Datetime.now())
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
        if self.close_id.filtered(lambda c: c.state != 'open') and not self.env.context.get('i360_close_task'):
            raise UserError(_('The checklist is in review or closed.'))
        return super().write(vals)

    def action_done(self):
        if self.close_id.filtered(lambda c: c.state != 'open'):
            raise UserError(_('The checklist is in review or closed.'))
        for task in self.filtered(lambda t: t.code in EXPLAINED):
            if task.live_count and not (task.note or '').strip():
                raise UserError(_('%(task)s: %(count)s %(label)s. Correct them, or explain them in the note.',
                                  task=task.name, count=round(task.live_count, 2), label=task.live_label))
        self.with_context(i360_close_task=True).write(
            {'done': True, 'done_by_id': self.env.user.id, 'done_on': fields.Datetime.now()})
        return True

    def action_undo(self):
        if self.close_id.filtered(lambda c: c.state != 'open'):
            raise UserError(_('The checklist is in review or closed.'))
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
            unbilled, unreceived, undelivered, uninvoiced = self._i360_vin_timing(companies)
            difference = value - unbilled + unreceived - undelivered + uninvoiced - balance
            label = _('unexplained difference between VIN valuation and the stock account. Explained by timing: '
                      'received without a bill %(unbilled)s, billed and not received %(unreceived)s, invoiced and '
                      'not delivered %(undelivered)s, delivered without an invoice %(uninvoiced)s',
                      unbilled=f'{unbilled:,.2f}', unreceived=f'{unreceived:,.2f}',
                      undelivered=f'{undelivered:,.2f}', uninvoiced=f'{uninvoiced:,.2f}')
            return self.company_id.currency_id.round(difference), label, 'stock.lot', \
                [('is_vehicle', '=', True), ('i360_vm_company_id', 'in', companies.ids)]
        if self.code == 'payroll':
            domain = [('company_id', 'in', companies.ids), ('state', '=', 'draft'), ('date_to', '>=', close.date_from),
                      ('date_to', '<=', close.date_to)]
            return self.env['hr.payslip'].search_count(domain), _('payslips not validated'), 'hr.payslip', domain
        if self.code == 'unbilled_costs':
            domain = [('company_id', 'in', companies.ids), ('state', '=', 'done'), ('vendor_bill_id', '=', False),
                      ('date', '<=', close.date_to)]
            return self.env['stock.landed.cost'].search_count(domain), _('landed costs without a vendor bill'), \
                'stock.landed.cost', domain
        if self.code == 'depreciation':
            domain = [('company_id', 'in', companies.ids), ('state', '=', 'draft'), ('asset_id', '!=', False),
                      ('asset_id.state', '!=', 'draft'), ('date', '<=', close.date_to)]
            return self.env['account.move'].search_count(domain), _('depreciation entries not posted'), \
                'account.move', domain
        if self.code == 'ageing':
            domain = [('company_id', 'in', companies.ids), ('move_type', '=', 'out_invoice'), ('state', '=', 'posted'),
                      ('payment_state', 'in', ('not_paid', 'partial')), ('invoice_date_due', '<=', close.date_to)]
            return self.env['account.move'].search_count(domain), _('overdue customer invoices'), 'account.move', domain
        if self.code == 'margin':
            domain = [('company_id', 'in', companies.ids), ('invoice_date', '>=', close.date_from),
                      ('invoice_date', '<=', close.date_to), '|', ('cost', '=', 0), ('margin', '<', 0)]
            return self.env['industry360.vin.margin.report'].search_count(domain), \
                _('vehicles sold without a cost or at a loss'), 'industry360.vin.margin.report', domain
        if self.code == 'einvoices' and 'edi_state' in self.env['account.move']._fields:
            domain = [('company_id', 'in', companies.ids), ('state', '=', 'posted'), ('date', '<=', close.date_to),
                      ('move_type', 'in', ('out_invoice', 'out_refund')), '|', ('edi_state', '=', 'to_send'),
                      ('edi_document_ids.blocking_level', '=', 'error')]
            return self.env['account.move'].search_count(domain), _('e-invoices waiting or rejected'), \
                'account.move', domain
        if self.code == 'draft_entries':
            domain = [('company_id', 'in', companies.ids), ('state', '=', 'draft'), ('asset_id', '=', False),
                      ('date', '>=', close.date_from), ('date', '<=', close.date_to)]
            return self.env['account.move'].search_count(domain), _('draft entries'), 'account.move', domain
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

    def _i360_vin_timing(self, companies):
        """What may differ between the vehicles in stock and the stock account without any mistake.

        The bill debits the account and the invoice credits it; the receipt and the delivery move the vehicle. So
        the four gaps are: received and not billed, billed and not received (also a vehicle on its way from
        another branch), invoiced and not delivered, delivered and not invoiced.
        """
        unbilled = unreceived = undelivered = uninvoiced = 0.0
        today = fields.Date.context_today(self)
        for line in self.env['purchase.order.line'].sudo().search([
                ('company_id', 'in', companies.ids), ('product_id.is_vehicle', '=', True), ('state', '=', 'purchase')]):
            gap = line.qty_received - self._i360_billed_quantity(line)
            if not gap:
                continue
            amount = abs(gap) * line.currency_id._convert(
                line.price_subtotal / (line.product_qty or 1.0), line.company_id.currency_id, line.company_id, today)
            if gap > 0:
                unbilled += amount
            else:
                unreceived += amount
        for line in self.env['sale.order.line'].sudo().search([
                ('company_id', 'in', companies.ids), ('product_id.is_vehicle', '=', True), ('state', '=', 'sale')]):
            invoiced = sum((-1 if inv.move_id.move_type == 'out_refund' else 1) * inv.quantity
                           for inv in line.invoice_lines if inv.parent_state == 'posted')
            gap = invoiced - line.qty_delivered
            if gap > 0:
                lots = line.i360_reservation_ids.filtered(lambda r: r.state in ('active', 'converted')).lot_id \
                    or line.move_ids.move_line_ids.lot_id
                costs = lots.with_company(line.company_id).mapped('standard_price')
                undelivered += gap * (sum(costs) / len(costs) if costs else 0.0)
            elif gap < 0:
                moves = line.move_ids.filtered(
                    lambda m: m.state == 'done' and m.location_dest_id.usage in ('customer', 'transit'))
                uninvoiced -= gap * sum(moves.mapped('value')) / (sum(moves.mapped('quantity')) or 1.0)
        return unbilled, unreceived, undelivered, uninvoiced

    def _i360_billed_quantity(self, line):
        def quantity(lines):
            return sum((-1 if inv.move_id.move_type == 'in_refund' else 1) * inv.quantity
                       for inv in lines if inv.parent_state == 'posted')
        billed = quantity(line.invoice_lines)
        order = line.order_id
        if not billed and 'auto_sale_order_id' in order._fields and order.auto_sale_order_id:
            # The bill made from the invoice of the other branch is not linked to the purchase order.
            bills = self.env['account.move'].sudo().search([
                ('auto_invoice_id', 'in', order.auto_sale_order_id.invoice_ids.ids), ('state', '=', 'posted'),
                ('company_id', '=', line.company_id.id)])
            billed = quantity(bills.invoice_line_ids.filtered(lambda l: l.product_id == line.product_id))
        return billed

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
