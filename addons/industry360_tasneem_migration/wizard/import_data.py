"""T-320: customers, vendors, employees and opening balances from CSV files.

The check really creates every row inside a transaction that is rolled back, so it finds exactly what the import
would refuse (duplicates, VAT format, unknown accounts). Nothing is kept until every row is right.
"""
import base64
import csv
import io
from collections import defaultdict

from odoo import Command, _, api, fields, models
from odoo.exceptions import AccessError, RedirectWarning, UserError, ValidationError
from odoo.tools import float_is_zero

REQUIRED = {
    'customers': ('name', 'phone'), 'vendors': ('name', 'partner_type'),
    'employees': ('name', 'job_title', 'department', 'branch'), 'balances': ('branch', 'account', 'debit', 'credit')}
FILES = {'customers': 'customers.csv', 'vendors': 'vendors_banks.csv', 'employees': 'employees.csv',
         'balances': 'opening_balances.csv'}


class DryRun(Exception):
    pass


class ImportData(models.TransientModel):
    _name = 'industry360.import.data'
    _description = 'Import Opening Data'

    kind = fields.Selection([
        ('customers', 'Customers'), ('vendors', 'Vendors and Finance Companies'), ('employees', 'Employees'),
        ('balances', 'Opening Balances')], string='What to Import', required=True, default='customers')
    file = fields.Binary(string='CSV File', required=True)
    filename = fields.Char()
    date = fields.Date(string='Opening Date', default=lambda self: fields.Date.context_today(self).replace(day=1))
    state = fields.Selection([('draft', 'Draft'), ('checked', 'Checked'), ('done', 'Imported')], default='draft',
                             readonly=True)
    line_ids = fields.One2many('industry360.import.data.line', 'wizard_id', readonly=True)
    error_count = fields.Integer(compute='_compute_error_count')
    result_message = fields.Text(readonly=True)

    @api.depends('line_ids.error')
    def _compute_error_count(self):
        for wizard in self:
            wizard.error_count = len(wizard.line_ids.filtered('error'))

    # -- file ---------------------------------------------------------------------------------------
    def _rows(self):
        try:
            text = base64.b64decode(self.file).decode('utf-8-sig')
        except (ValueError, UnicodeDecodeError):
            raise UserError(_('The file must be a UTF-8 CSV file.'))
        reader = csv.DictReader(io.StringIO(text))
        headers = [(h or '').strip().lower() for h in (reader.fieldnames or [])]
        missing = [name for name in REQUIRED[self.kind] if name not in headers]
        if missing:
            raise UserError(_('Missing columns: %s', ', '.join(missing)))
        for number, raw in enumerate(reader, start=2):
            row = {(k or '').strip().lower(): (v or '').strip() for k, v in raw.items() if isinstance(v, (str, type(None)))}
            if any(row.values()):
                yield number, defaultdict(str, row)

    def _company(self, branch):
        Warehouse = self.env['stock.warehouse']
        warehouse = Warehouse.search([('code', '=ilike', branch)], limit=1) if branch else Warehouse
        company = warehouse.company_id or self.env['res.company'].search([('name', '=ilike', branch)], limit=1)
        if not company:
            raise UserError(_('unknown branch "%s"', branch))
        return company

    def _need(self, row, *names):
        missing = [name for name in names if not row[name]]
        if missing:
            raise UserError(_('empty: %s', ', '.join(missing)))

    # -- one method per file --------------------------------------------------------------------------
    def _partner_vals(self, row):
        country = self.env['res.country'].search([('code', '=ilike', row['country_code'] or 'SA')], limit=1)
        lang = row['lang'] or 'ar_001'
        if lang not in dict(self.env['res.lang'].get_installed()):
            raise UserError(_('unknown language "%s"', lang))
        return {'name': row['name'], 'phone': row['phone'], 'email': row['email'], 'street': row['street'],
                'city': row['city'], 'country_id': country.id, 'vat': row['vat'] or False, 'lang': lang,
                'company_registry': row['company_registry'] or False, 'company_id': False}

    def _arabic_name(self, record, row):
        if row['name_ar'] and record._fields['name'].translate:
            record.with_context(lang='ar_001').name = row['name_ar']

    def _import_customers(self, row):
        self._need(row, 'name', 'phone')
        vals = dict(self._partner_vals(row), customer_rank=1, is_company=row['is_company'] in ('1', 'true', 'yes'))
        if row['national_id']:
            vals['i360_national_id'] = row['national_id']
        partner = self.env['res.partner'].create(vals)
        self._arabic_name(partner, row)
        return partner

    def _import_vendors(self, row):
        self._need(row, 'name', 'partner_type')
        if row['partner_type'] not in ('vendor', 'finance_bank'):
            raise UserError(_('partner_type is vendor or finance_bank'))
        vals = dict(self._partner_vals(row), is_company=True, supplier_rank=1)
        if row['partner_type'] == 'finance_bank':
            vals['customer_rank'] = 1  # it also receives invoices
        partner = self.env['res.partner'].create(vals)
        self._arabic_name(partner, row)
        if row['iban']:
            bank = self.env['res.bank'].search([('name', '=ilike', row['bank_name'])], limit=1) if row['bank_name'] else \
                self.env['res.bank']
            if row['bank_name'] and not bank:
                bank = bank.create({'name': row['bank_name']})
            self.env['res.partner.bank'].create(
                {'acc_number': row['iban'], 'partner_id': partner.id, 'bank_id': bank.id})
        return partner

    def _import_employees(self, row):
        self._need(row, 'name', 'job_title', 'department', 'branch')
        company = self._company(row['branch'])
        Employee = self.env['hr.employee']
        if row['identification_id'] and Employee.with_context(active_test=False).search_count(
                [('identification_id', '=', row['identification_id'])], limit=1):
            raise UserError(_('an employee with this ID number exists'))
        department = self.env['hr.department'].with_context(lang='en_US').search(
            [('name', '=ilike', row['department']), ('company_id', 'in', (False, company.id, *company.parent_ids.ids))],
            limit=1)
        if not department:
            raise UserError(_('unknown department "%s"', row['department']))
        manager = Employee
        if row['manager']:
            manager = Employee.search([('name', '=ilike', row['manager'])], limit=1)
            if not manager:
                raise UserError(_('unknown manager "%s": write the manager first', row['manager']))
        job = self.env['hr.job'].with_context(lang='en_US').search([('name', '=ilike', row['job_title'])], limit=1)
        vals = {'name': row['name'], 'company_id': company.id, 'department_id': department.id,
                'job_id': job.id, 'job_title': row['job_title'], 'parent_id': manager.id,
                'identification_id': row['identification_id'] or False, 'work_email': row['work_email'] or False,
                'work_phone': row['work_phone'] or False, 'resource_calendar_id': company.resource_calendar_id.id}
        employee = Employee.with_company(company).create(vals)
        if row['contract_start']:
            employee.version_id.contract_date_start = fields.Date.to_date(row['contract_start'])
        return employee

    def _balance_line(self, row, company):
        amounts = [float((row[name] or '0').replace(',', '')) for name in ('debit', 'credit')]
        if min(amounts) < 0 or all(amounts) or not any(amounts):
            raise UserError(_('write a debit or a credit'))
        account = self.env['account.account'].with_company(company).search(
            [('code', '=', row['account']), ('company_ids', 'in', company.root_id.ids)], limit=1)
        if not account:
            raise UserError(_('unknown account "%s"', row['account']))
        partner = self.env['res.partner']
        if row['partner']:
            partner = partner.search([('parent_id', '=', False), '|', '|', ('name', '=ilike', row['partner']),
                                      ('vat', '=', row['partner']), ('company_registry', '=', row['partner'])], limit=1)
            if not partner:
                raise UserError(_('unknown partner "%s": import the partners first', row['partner']))
        elif account.account_type in ('asset_receivable', 'liability_payable'):
            raise UserError(_('a receivable or payable needs its partner'))
        if account.account_type == 'asset_current' and not float_is_zero(sum(amounts), 2) and \
                self._is_vehicle_stock(account, company):
            raise UserError(_('the vehicle stock comes from Import Opening VINs, not from this file'))
        return {'account_id': account.id, 'partner_id': partner.id, 'debit': amounts[0], 'credit': amounts[1],
                'name': row['reference'] or _('Opening balance'),
                'date_maturity': fields.Date.to_date(row['due_date']) if row['due_date'] else False}

    def _is_vehicle_stock(self, account, company):
        categories = self.env['product.template'].search([('is_vehicle', '=', True)]).categ_id.with_company(company)
        return account in categories.property_stock_valuation_account_id

    # -- run ----------------------------------------------------------------------------------------------
    def _run(self, dry):
        """Rows as (number, label, error, model, id). Raises DryRun inside to undo everything."""
        self.ensure_one()
        results = []
        worker = self.sudo().with_context(tracking_disable=True, lang='en_US')
        try:
            with self.env.cr.savepoint():
                moves = defaultdict(list)
                for number, row in self._rows():
                    label = row['name'] or ' '.join(filter(None, (row['branch'], row['account'], row['partner'])))
                    record, error = None, False
                    try:
                        with self.env.cr.savepoint():
                            if self.kind == 'balances':
                                company = worker._company(row['branch'])
                                moves[company].append(worker._balance_line(row, company))
                            else:
                                record = getattr(worker, '_import_%s' % self.kind)(row)
                                record.flush_recordset()
                                if self.kind in ('customers', 'vendors'):
                                    # the duplicate check does not run for the superuser
                                    record.with_user(self.env.user)._i360_check_duplicates()
                    except RedirectWarning as exc:
                        error = exc.args[0]
                    except (UserError, ValidationError, ValueError) as exc:
                        error = str(exc)
                    results.append([number, label, error, record._name if record else False, record.id if record else 0])
                if self.kind == 'balances' and not any(r[2] for r in results):
                    results += worker._create_openings(moves)
                if dry or any(r[2] for r in results):
                    raise DryRun
        except DryRun:
            self.env.invalidate_all()
            results = [[*r[:3], False, 0] for r in results]
        return results

    def _create_openings(self, moves):
        """One draft entry per branch: the accountant checks it against the trial balance and posts it."""
        results = []
        for company, lines in moves.items():
            difference = company.currency_id.round(sum(l['debit'] - l['credit'] for l in lines))
            if difference:
                results.append([0, company.name, _('debit and credit differ by %s', difference), False, 0])
                continue
            journal = self.env['account.journal'].search(
                [('company_id', 'parent_of', company.id), ('type', '=', 'general')], limit=1)
            move = self.env['account.move'].with_company(company).create({
                'move_type': 'entry', 'journal_id': journal.id, 'company_id': company.id, 'date': self.date,
                'ref': _('Opening balances %s', self.date), 'line_ids': [Command.create(line) for line in lines]})
            results.append([0, '%s: %s' % (company.name, move.ref), False, move._name, move.id])
        return results

    def _finish(self, results, dry):
        self.line_ids.unlink()
        self.env['industry360.import.data.line'].create([
            {'wizard_id': self.id, 'row_number': n, 'label': label, 'error': error, 'res_model': model, 'res_id': res}
            for n, label, error, model, res in results])
        bad = len([r for r in results if r[2]])
        self.state = 'checked' if dry or bad else 'done'
        self.result_message = _('Check: %(ok)s right, %(bad)s to correct. Nothing was imported.',
                                ok=len(results) - bad, bad=bad) if self.state == 'checked' else \
            _('%s imported.', len([r for r in results if r[3]]))
        return {'type': 'ir.actions.act_window', 'res_model': self._name, 'res_id': self.id, 'view_mode': 'form',
                'target': 'new'}

    def _check_admin(self):
        if not self.env.user.has_group('base.group_system'):
            raise AccessError(_('Only an administrator imports the opening data.'))

    def action_check(self):
        self._check_admin()
        return self._finish(self._run(dry=True), dry=True)

    def action_import(self):
        self._check_admin()
        return self._finish(self._run(dry=False), dry=False)


class ImportDataLine(models.TransientModel):
    _name = 'industry360.import.data.line'
    _description = 'Import Opening Data Row'
    _order = 'error desc, row_number'

    wizard_id = fields.Many2one('industry360.import.data', required=True, ondelete='cascade')
    row_number = fields.Integer(string='Row')
    label = fields.Char(string='Record')
    error = fields.Char(string='To Correct')
    res_model = fields.Char()
    res_id = fields.Integer()

    def action_open(self):
        self.ensure_one()
        return {'type': 'ir.actions.act_window', 'res_model': self.res_model, 'res_id': self.res_id, 'view_mode': 'form'}
