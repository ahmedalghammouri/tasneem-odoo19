from datetime import date

from odoo import fields
from odoo.exceptions import AccessError, ValidationError
from odoo.tests import TransactionCase, new_test_user, tagged

from ..models.standards import LEAD_SOURCES, PARAM, STEPS


@tagged('post_install', '-at_install', 'industry360')
class TestStandards(TransactionCase):
    """The adopted standard is applied once and never overwrites what the company changed."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.main = cls.env.ref('base.main_company')
        cls.khobar = cls.env.ref('industry360_tasneem_setup.company_branch_khobar')
        cls.ahsa = cls.env.ref('industry360_tasneem_setup.company_branch_ahsa')

    def test_std_01_all_steps(self):
        applied = self.env['ir.config_parameter'].sudo().get_param(PARAM).split(',')
        self.assertFalse(set(STEPS) - set(applied))

    def test_std_02_values_from_scratch(self):
        """Every step gives its value on companies where nothing is set."""
        companies = self.main | self.khobar | self.ahsa
        companies.write({
            'i360_payment_approval': False, 'i360_credit_note_approval': False, 'i360_entry_approval': False,
            'i360_disc_sales_pct': 0, 'i360_disc_sales_amount': 0, 'i360_disc_manager_pct': 0,
            'i360_disc_manager_amount': 0, 'po_double_validation': 'one_step', 'i360_dep_mode': 'advance',
            'i360_dep_retained_account_id': False, 'attendance_overtime_validation': 'no_validation'})
        self.env['ir.config_parameter'].sudo().set_param(PARAM, '')
        self.env['res.company']._i360_apply_standards()
        for company in companies:
            self.assertTrue(company.i360_payment_approval and company.i360_credit_note_approval
                            and company.i360_entry_approval)
            self.assertEqual((company.i360_disc_sales_pct, company.i360_disc_manager_amount), (2.0, 5000.0))
            self.assertEqual((company.po_double_validation, company.po_double_validation_amount), ('two_step', 50000.0))
            self.assertEqual(company.i360_dep_mode, 'downpayment')
            self.assertEqual(company.i360_dep_retained_account_id.with_company(company).code, '500013')
            self.assertEqual(company.attendance_overtime_validation, 'by_manager')
            meal = self.env.ref('hr_expense.expense_product_meal').with_company(company)
            self.assertTrue(meal.property_account_expense_id)
        rules = self.env['account.reconcile.model'].search([('company_id', '=', self.main.id)])
        codes = rules.line_ids.account_id.with_company(self.main).mapped('code')
        self.assertIn('400051', codes)
        self.assertIn('400058', codes)
        sources = self.env['utm.source'].with_context(lang='en_US').search([]).mapped('name')
        self.assertFalse(set(LEAD_SOURCES) - set(sources))

    def test_std_03_a_change_is_kept(self):
        self.khobar.write({'i360_payment_approval': False, 'i360_disc_sales_pct': 1.0, 'i360_dep_mode': 'advance'})
        self.env['res.company']._i360_apply_standards()
        self.assertFalse(self.khobar.i360_payment_approval)
        self.assertEqual((self.khobar.i360_disc_sales_pct, self.khobar.i360_dep_mode), (1.0, 'advance'))

    def test_std_04_working_hours(self):
        """Showrooms work six days, 48 hours, with Friday off; the head office five days."""
        for company in self.khobar | self.ahsa:
            calendar = company.resource_calendar_id
            self.assertNotIn('4', calendar.attendance_ids.mapped('dayofweek'), 'Friday is the weekly rest')
            self.assertNotIn('PLACEHOLDER', calendar.name)
            self.assertAlmostEqual(sum(a.hour_to - a.hour_from for a in calendar.attendance_ids), 48.0)
        self.assertAlmostEqual(self.khobar.resource_calendar_id.hours_per_day, 8.0)

    def test_std_05_public_holidays_once(self):
        Leave = self.env['resource.calendar.leaves']
        domain = [('company_id', '=', self.khobar.id), ('resource_id', '=', False),
                  ('name', 'in', ('Founding Day', 'Saudi National Day'))]
        self.env['res.company']._cron_i360_public_holidays()
        count = Leave.search_count(domain)
        self.assertGreaterEqual(count, 4)
        self.env['res.company']._cron_i360_public_holidays()
        self.assertEqual(Leave.search_count(domain), count)

    def test_std_06_longest_leave(self):
        """A marriage leave is five days at most."""
        kind = self.env.ref('hr_holidays.l10n_sa_leave_type_marriage')
        employee = self.env['hr.employee'].create({'name': 'Synthetic Groom', 'company_id': self.khobar.id})
        sunday = date(fields.Date.today().year + 1, 5, 2)
        vals = {'employee_id': employee.id, 'holiday_status_id': kind.id, 'request_date_from': sunday}
        Leave = self.env['hr.leave'].with_context(leave_skip_date_check=True)
        with self.assertRaises(ValidationError):
            Leave.create(dict(vals, request_date_to=date(sunday.year, 5, 8)))
        self.assertTrue(Leave.create(dict(vals, request_date_to=date(sunday.year, 5, 6))))

    def test_std_07_bank_rule_patterns(self):
        import re
        rules = {r.line_ids.account_id.with_company(self.main).code: r.match_label_param
                 for r in self.env['account.reconcile.model'].search([('company_id', '=', self.main.id)])
                 if r.match_label == 'match_regex'}
        self.assertTrue(re.search(rules['400051'], 'SARIE transfer 12'))
        self.assertTrue(re.search(rules['400058'], 'MADA POS commission 05/12'))
        self.assertFalse(re.search(rules['400058'], 'Customer transfer Visa'))

    def test_std_08_roles(self):
        """T-252: each role has what its job needs, and no role prepares and approves the same document."""
        def user(role):
            return new_test_user(self.env, login='i360_role_%s' % role, company_id=self.khobar.id,
                                 groups='industry360_tasneem_standards.role_%s' % role)

        advisor, manager, gm, accountant, finance, storekeeper, officer = (user(role) for role in (
            'advisor', 'branch_manager', 'general_manager', 'accountant', 'finance_manager', 'storekeeper', 'hr_officer'))
        payment_approver = 'industry360_finance_controls.group_payment_approver'
        self.assertFalse(accountant.has_group(payment_approver))
        self.assertTrue(finance.has_group(payment_approver) and gm.has_group(payment_approver))
        self.assertFalse(manager.has_group('industry360_vehicle_deals.group_vehicle_general_manager'))
        self.assertFalse(advisor.has_group('industry360_automotive.group_vehicle_manager'))
        self.assertFalse(gm.has_group('account.group_account_manager'), 'locks and closing stay with finance')
        for person in (advisor, storekeeper, manager, accountant):
            with self.assertRaises(AccessError):
                self.env['industry360.payroll.input'].with_user(person).search([])
            with self.assertRaises(AccessError):
                self.env['industry360.hr.offboarding'].with_user(person).search([])
        self.env['industry360.payroll.input'].with_user(officer).search([])
        for person in (advisor, storekeeper, officer):
            for right in ('create', 'write', 'unlink'):
                self.assertFalse(self.env['account.payment'].with_user(person).has_access(right), person.login)
        sections = {person: {s['key'] for s in self.env['industry360.vehicle.dashboard'].with_user(person)
                             .get_dashboard()['sections']} for person in (advisor, finance, officer)}
        self.assertNotIn('finance', sections[advisor])
        self.assertNotIn('hr', sections[advisor])
        self.assertIn('finance', sections[finance])
        self.assertIn('hr', sections[officer])

    def test_std_09_dashboards_by_role(self):
        """Every job role opens each dashboard its rights allow, without an access error."""
        for role in ('advisor', 'branch_manager', 'general_manager', 'cashier', 'storekeeper', 'buyer', 'accountant',
                     'finance_manager', 'hr_officer', 'hr_manager', 'auditor'):
            person = new_test_user(self.env, login='i360_dash_%s' % role, company_id=self.khobar.id,
                                   groups='industry360_tasneem_standards.role_%s' % role)
            board = self.env['industry360.vehicle.dashboard'].with_user(person).with_company(self.khobar)
            for key, _label in board._i360_sections():
                with self.subTest(role=role, section=key):
                    board.get_dashboard(key)
