import base64
from datetime import date, datetime, timedelta

from dateutil.relativedelta import relativedelta

from odoo import fields
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tests import TransactionCase, new_test_user, tagged

from ..models.offboarding import end_of_service_award, service_years


@tagged('post_install', '-at_install', 'industry360')
class TestHrControls(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company = cls.env['res.company'].create({'name': 'HR Test Co', 'country_id': cls.env.ref('base.sa').id,
                                                     'currency_id': cls.env.ref('base.SAR').id})
        cls.env.ref('base.SAR').active = True

        def user(login, groups):
            return new_test_user(cls.env, login=login, groups=groups, company_id=cls.company.id,
                                 company_ids=[(6, 0, cls.company.ids)], tz='Asia/Riyadh')
        cls.boss = user('i360_hr_boss', 'base.group_user')
        cls.worker_user = user('i360_hr_worker', 'base.group_user')
        cls.officer = user('i360_hr_officer', 'hr.group_hr_user')
        cls.manager = user('i360_hr_manager', 'hr.group_hr_manager,hr_recruitment.group_hr_recruitment_manager,'
                                              'hr_attendance.group_hr_attendance_manager')
        cls.manager2 = user('i360_hr_manager2', 'hr.group_hr_manager')
        cls.calendar = cls.env['resource.calendar'].create({
            'name': 'Test 8-17', 'tz': 'Asia/Riyadh', 'company_id': cls.company.id, 'attendance_ids': [
                (5, 0, 0)] + [(0, 0, {'name': 'D', 'dayofweek': str(d), 'hour_from': 8, 'hour_to': 16})
                              for d in (6, 0, 1, 2, 3)]})
        cls.boss_employee = cls._employee('Boss', cls.boss)
        cls.worker = cls._employee('Worker', cls.worker_user, parent_id=cls.boss_employee.id, barcode='I36077')

    @classmethod
    def _employee(cls, name, user=None, start='2025-01-01', wage=6000, **vals):
        return cls.env['hr.employee'].create(dict({
            'name': name, 'user_id': user.id if user else False, 'company_id': cls.company.id, 'tz': 'Asia/Riyadh',
            'date_version': start, 'contract_date_start': start, 'wage': wage,
            'resource_calendar_id': cls.calendar.id}, **vals))

    def _punch(self, day, start=8, end=16, employee=None):
        """Riyadh hours."""
        base = datetime.combine(day, datetime.min.time())
        return self.env['hr.attendance'].create({
            'employee_id': (employee or self.worker).id, 'check_in': base + timedelta(hours=start - 3),
            'check_out': base + timedelta(hours=end - 3)})

    # -- end of service ------------------------------------------------------------------------------
    def test_hr_01_award_by_law(self):
        """PAY-04: Articles 80, 84, 85 and 87."""
        for years, reason, expected in (
                (1, 'employer', 3000), (5, 'employer', 15000), (7, 'employer', 27000), (10, 'contract_end', 45000),
                (1.9, 'resignation', 0), (2, 'resignation', 2000), (5, 'resignation', 5000),
                (7, 'resignation', 18000), (10, 'resignation', 45000), (7, 'family', 27000), (1, 'force_majeure', 3000),
                (7, 'article_80', 0), (0.2, 'probation', 0), (0, 'employer', 0)):
            self.assertAlmostEqual(end_of_service_award(6000, years, reason), expected, 2, '%s %s' % (years, reason))
        self.assertAlmostEqual(service_years(date(2020, 1, 1), date(2025, 6, 30)), 5.5, 4)
        self.assertEqual(service_years(date(2020, 1, 1), date(2019, 1, 1)), 0)

    def test_hr_02_offboarding(self):
        """Clearance before the settlement; a second person approves; an approved settlement is fixed."""
        leaver_user = new_test_user(self.env, login='i360_leaver', groups='base.group_user',
                                    company_id=self.company.id, company_ids=[(6, 0, self.company.ids)])
        leaver = self._employee('Leaver', leaver_user, start='2020-01-01')
        record = self.env['industry360.hr.offboarding'].with_user(self.manager).create({
            'employee_id': leaver.id, 'reason': 'resignation', 'notice_date': '2026-11-30', 'last_day': '2026-12-10'})
        self.assertTrue(record.notice_warning, '10 days of notice instead of 30')
        record.last_day = '2026-12-31'
        self.assertFalse(record.notice_warning)
        record.action_start()
        self.assertEqual(len(record.task_ids), 8)
        record.leave_days = 10
        self.assertAlmostEqual(record.years, 7, 3)
        self.assertAlmostEqual(record.award, 18000, 2)
        self.assertAlmostEqual(record.leave_amount, 2000, 2)
        self.assertEqual(record.due_date, date(2027, 1, 14))
        with self.assertRaises(UserError):
            record.action_review()
        record.task_ids.action_done()
        self.assertFalse(leaver_user.active, 'the access task removes the user')
        record.write({'deduction': 500, 'adjustment_note': 'Salary advance'})
        record.action_review()
        with self.assertRaises(UserError):
            record.action_approve()
        record.with_user(self.manager2).action_approve()
        self.assertAlmostEqual(record.total, 19500, 2)
        self.assertEqual(leaver.departure_date, date(2026, 12, 31))
        leaver.version_id.wage = 9000
        record.invalidate_recordset()
        self.assertAlmostEqual(record.total, 19500, 2, 'an approved settlement does not move')
        with self.assertRaises(UserError):
            record.deduction = 0
        html = self.env['ir.actions.report']._render_qweb_html(
            'industry360_hr_controls.report_settlement', record.ids)[0].decode()
        self.assertIn('Salary advance', html)
        with self.assertRaises(UserError):
            record.action_paid()
        record.payment_reference = 'SYNTHETIC-1'
        record.action_paid()
        self.assertEqual(record.state, 'done')

    # -- documents -----------------------------------------------------------------------------------
    def test_hr_03_document_alerts(self):
        today = fields.Date.context_today(self.env['hr.employee'])
        self.worker.hr_responsible_id = self.officer
        kind = self.env.ref('industry360_hr_controls.doc_type_national_id')
        Document = self.env['industry360.hr.document']
        soon = Document.create({'employee_id': self.worker.id, 'type_id': kind.id, 'name': '2000000001',
                                'expiry_date': today + timedelta(days=20)})
        later = Document.create({'employee_id': self.worker.id, 'type_id': kind.id, 'name': '2000000002',
                                 'expiry_date': today + timedelta(days=200)})
        Document._cron_i360_expiry_alerts()
        Document._cron_i360_expiry_alerts()
        self.assertEqual(len(soon.activity_ids), 1, 'one alert per expiry date')
        self.assertEqual(soon.activity_ids.user_id, self.officer)
        self.assertFalse(later.activity_ids)
        self.assertIn(soon, Document.search([('state', '=', 'soon')]))
        self.assertIn(later, Document.search([('state', '=', 'valid')]))
        soon.expiry_date = today + timedelta(days=400)
        self.assertFalse(soon.activity_ids, 'renewed')
        with self.assertRaises(AccessError):
            soon.with_user(self.worker_user).read(['name'])

    # -- recruitment ---------------------------------------------------------------------------------
    def test_hr_04_vacancy(self):
        department = self.env['hr.department'].create({'name': 'Dept', 'company_id': self.company.id})
        job = self.env['hr.job'].create({'name': 'Advisor', 'company_id': self.company.id,
                                         'department_id': department.id})
        applicants = self.env['hr.applicant'].create([
            {'partner_name': 'Candidate %s' % i, 'job_id': job.id, 'company_id': self.company.id,
             'department_id': department.id} for i in range(2)])
        with self.assertRaises(UserError):
            applicants[0].create_employee_from_applicant()
        request = self.env['industry360.vacancy.request'].with_user(self.boss).with_company(self.company).create({
            'department_id': department.id, 'job_id': job.id, 'headcount': 1, 'reason': 'Growth'})
        request.action_request()
        with self.assertRaises(AccessError):
            request.action_approve()
        with self.assertRaises(UserError):
            request.state = 'approved'
        request.with_user(self.manager).action_approve()
        self.assertEqual(request.state, 'approved')
        applicants[0].create_employee_from_applicant()
        self.assertTrue(applicants[0].employee_id)
        self.assertEqual(request.state, 'filled')
        with self.assertRaises(UserError):
            applicants[1].create_employee_from_applicant()

    # -- attendance ----------------------------------------------------------------------------------
    def test_hr_05_correction(self):
        yesterday = datetime.now().replace(hour=5, minute=0, second=0, microsecond=0) - timedelta(days=1)
        vals = {'employee_id': self.worker.id, 'check_in': yesterday, 'check_out': yesterday + timedelta(hours=8),
                'reason': 'Forgot'}
        Correction = self.env['industry360.attendance.correction']
        correction = Correction.with_user(self.worker_user).create(vals)
        correction.action_request()
        with self.assertRaises(AccessError):
            correction.action_approve()
        self.assertTrue(correction.with_user(self.boss).can_decide)
        correction.with_user(self.boss).action_approve()
        self.assertEqual(correction.attendance_id.check_in, yesterday)
        with self.assertRaises(AccessError):
            Correction.with_user(self.worker_user).create(dict(vals, employee_id=self.boss_employee.id))
        with self.assertRaises(ValidationError):
            Correction.create(dict(vals, check_out=yesterday - timedelta(hours=1)))

    def test_hr_06_import(self):
        def load(text):
            wizard = self.env['industry360.attendance.import'].with_user(self.officer).create(
                {'file': base64.b64encode(text.encode()), 'company_id': self.company.id})
            wizard.action_import()
            return wizard
        clean = 'Badge,In,Out\nI36077,2026-11-02 08:00,2026-11-02 16:00\nI36077,03/11/2026 08:05,03/11/2026 16:00\n'
        load(clean)
        rows = self.env['hr.attendance'].search([('employee_id', '=', self.worker.id)], order='check_in')
        self.assertEqual(rows.mapped('check_in'), [datetime(2026, 11, 2, 5, 0), datetime(2026, 11, 3, 5, 5)])
        load(clean)
        self.assertEqual(self.env['hr.attendance'].search_count([('employee_id', '=', self.worker.id)]), 2)
        with self.assertRaises(UserError):
            load('I36077,2026-11-04 08:00,2026-11-04 16:00\nNOBODY,2026-11-04 08:00,2026-11-04 16:00\n')
        self.assertEqual(self.env['hr.attendance'].search_count([('employee_id', '=', self.worker.id)]), 2)

    # -- payroll inputs --------------------------------------------------------------------------------
    def test_hr_07_payroll_inputs(self):
        """PAY-01: 26 October to 25 November 2026; absence, lateness, exceptions, freeze and reopening."""
        self.company.i360_payroll_cutoff_day = 25
        day = date(2026, 10, 26)
        while day <= date(2026, 11, 25):
            if day.weekday() in (6, 0, 1, 2, 3) and day not in (date(2026, 11, 3), date(2026, 11, 4)):
                self._punch(day, start=10 if day == date(2026, 11, 5) else 8)
            day += timedelta(days=1)
        self._punch(date(2026, 11, 26))  # after the cut-off
        sheet = self.env['industry360.payroll.input'].with_user(self.manager).create(
            {'company_id': self.company.id, 'month': '2026-11-15'})
        self.assertEqual((sheet.period_from, sheet.period_to), (date(2026, 10, 26), date(2026, 11, 25)))
        sheet.action_load()
        line = sheet.line_ids.filtered(lambda l: l.employee_id == self.worker)
        self.assertEqual(line.absent_days, 2)
        self.assertAlmostEqual(line.late_hours, 2, 2)
        self.assertTrue(line.exceptions)
        self.assertAlmostEqual(line._deduction(), 2 * 200 + 2 * 25, 2)
        line.excused_days = 1
        self.assertAlmostEqual(line._deduction(), 200 + 50, 2)
        with self.assertRaises(UserError):
            sheet.action_close()
        for each in sheet.line_ids.filtered('exceptions'):
            each.note = 'Explained'
        sheet.action_close()
        self.assertEqual(sheet.state, 'closed')
        with self.assertRaises(UserError):
            line.excused_days = 2
        with self.assertRaises(UserError):
            self._punch(date(2026, 11, 3))
        with self.assertRaises(UserError):
            self.env['hr.attendance'].search([('employee_id', '=', self.worker.id)], limit=1, order='check_in').unlink()
        self._punch(date(2026, 11, 29))
        self.company.i360_payroll_cutoff_day = 20
        self.assertEqual(sheet.period_to, date(2026, 11, 25), 'a closed period does not move')
        self.assertEqual(sheet.action_reopen()['res_model'], 'industry360.hr.reason.wizard')
        sheet.action_reopen('Correction of one day')
        self.assertEqual(sheet.state, 'review')

    # -- leave -----------------------------------------------------------------------------------------
    def test_hr_08_annual_leave(self):
        plan = self.env.ref('industry360_hr_controls.accrual_annual_leave')
        self.assertEqual(sorted(plan.level_ids.mapped('added_value')), [1.75, 2.5])
        start = (fields.Date.today() - relativedelta(months=4)).replace(day=1)
        new = self._employee('New Hire', start=start)
        self.env['hr.leave.allocation']._cron_i360_annual_leave()
        self.env['hr.leave.allocation']._cron_i360_annual_leave()
        allocation = self.env['hr.leave.allocation'].search([('employee_id', '=', new.id)])
        self.assertEqual(len(allocation), 1)
        self.assertEqual(allocation.state, 'validate')
        self.env['hr.leave.allocation']._update_accrual()
        self.assertAlmostEqual(allocation.number_of_days, 4 * 1.75, 2)

    def test_hr_09_dashboard(self):
        Dashboard = self.env['industry360.vehicle.dashboard']
        self.officer.group_ids += self.env.ref('industry360_automotive.group_vehicle_user')
        self.assertIn('hr', dict(Dashboard.with_user(self.officer)._i360_sections()))
        self.assertNotIn('hr', dict(Dashboard.with_user(self.worker_user)._i360_sections()))
        data = Dashboard.with_user(self.officer).with_company(self.company).get_dashboard('hr')
        self.assertTrue(data)
