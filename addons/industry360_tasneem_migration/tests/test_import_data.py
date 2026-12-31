import base64

from odoo.exceptions import AccessError
from odoo.tests import TransactionCase, new_test_user, tagged


@tagged('post_install', '-at_install', 'industry360')
class TestImportData(TransactionCase):
    """T-320. Synthetic data only."""

    def _wizard(self, kind, text):
        return self.env['industry360.import.data'].with_user(self.env.ref('base.user_admin')).create({
            'kind': kind, 'file': base64.b64encode(text.encode()), 'date': '2026-01-01'})

    def setUp(self):
        super().setUp()
        self.branch = self.env['stock.warehouse'].search([('company_id', '=', self.env.company.id)], limit=1).code

    def test_imp_01_customers_checked_then_imported(self):
        """The check keeps nothing; a duplicate inside the file is found; the corrected file is imported."""
        head = 'name,phone,lang,company_registry\n'
        first = 'Synthetic Import One,+966500000901,en_US,\n'
        wizard = self._wizard('customers', head + first + 'Synthetic Import Two,0500000901,en_US,\n')
        wizard.action_check()
        self.assertEqual(wizard.error_count, 1)
        self.assertFalse(self.env['res.partner'].search([('name', '=like', 'Synthetic Import%')]))
        wizard.action_import()
        self.assertEqual(wizard.state, 'checked', 'nothing is imported while a row is wrong')
        self.assertFalse(self.env['res.partner'].search([('name', '=like', 'Synthetic Import%')]))
        wizard = self._wizard('customers', head + first)
        wizard.action_check()
        self.assertFalse(wizard.error_count)
        wizard.action_import()
        self.assertEqual(wizard.state, 'done')
        self.assertEqual(len(self.env['res.partner'].search([('name', '=', 'Synthetic Import One')])), 1)

    def test_imp_02_employees(self):
        self.env['hr.department'].with_context(lang='en_US').create({'name': 'Synthetic Department', 'company_id': False})
        head = 'name,job_title,department,branch,contract_start,manager\n'
        wizard = self._wizard('employees', head + 'Synthetic Boss,Boss,Synthetic Department,%s,2026-01-01,\n'
                              'Synthetic Worker,Worker,Synthetic Department,%s,,Synthetic Boss\n'
                              'Synthetic Lost,Worker,No Such,%s,,\n' % ((self.branch,) * 3))
        wizard.action_check()
        self.assertEqual(wizard.line_ids.filtered('error').mapped('row_number'), [4])
        wizard = self._wizard('employees', head + 'Synthetic Boss,Boss,Synthetic Department,%s,2026-01-01,\n'
                              'Synthetic Worker,Worker,Synthetic Department,%s,,Synthetic Boss\n' % ((self.branch,) * 2))
        wizard.action_import()
        worker = self.env['hr.employee'].search([('name', '=', 'Synthetic Worker')])
        self.assertEqual(worker.parent_id.name, 'Synthetic Boss')
        self.assertEqual(str(worker.parent_id.version_id.contract_date_start), '2026-01-01')

    def test_imp_03_balances(self):
        """One balanced draft entry; a receivable needs its partner; an unbalanced file is refused."""
        partner = self.env['res.partner'].create({'name': 'Synthetic Debtor'})
        Account = self.env['account.account']
        company = [('company_ids', 'in', self.env.company.root_id.ids)]
        receivable = Account.search(company + [('account_type', '=', 'asset_receivable')]).filtered('code')[:1]
        equity = Account.search(company + [('account_type', 'in', ('equity', 'liability_current'))]).filtered('code')[:1]
        head = 'branch,account,partner,debit,credit,due_date,reference\n'
        line = '%s,%s,%%s,1000,,2026-02-01,OLD-1\n' % (self.branch, receivable.code)
        rest = '%s,%s,,,%%s,,\n' % (self.branch, equity.code)
        wizard = self._wizard('balances', head + line % '' + rest % '1000')
        wizard.action_check()
        self.assertEqual(wizard.error_count, 1, wizard.line_ids.mapped('error'))
        wizard = self._wizard('balances', head + line % partner.name + rest % '900')
        wizard.action_check()
        self.assertIn('100', wizard.line_ids.filtered('error').error)
        wizard = self._wizard('balances', head + line % partner.name + rest % '1000')
        wizard.action_import()
        self.assertEqual(wizard.state, 'done')
        move = self.env['account.move'].browse(wizard.line_ids.filtered('res_id').res_id)
        self.assertEqual((move.state, move.amount_total), ('draft', 1000.0))
        self.assertEqual(str(move.line_ids.filtered('partner_id').date_maturity), '2026-02-01')

    def test_imp_04_administrators_only(self):
        user = new_test_user(self.env, login='i360_import_user', groups='industry360_automotive.group_vehicle_manager')
        with self.assertRaises(AccessError):
            self.env['industry360.import.data'].with_user(user).create({'kind': 'customers', 'file': b'x'})
