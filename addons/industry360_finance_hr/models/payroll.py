"""Payroll controls (T-244 to T-247): payslips read the closed monthly inputs, the settlement of a leaver follows the
Saudi labour law, the GOSI rates follow the registration of the employee, and a second person validates."""
from datetime import date

from dateutil.relativedelta import relativedelta

from odoo import _, api, fields, models, tools
from odoo.exceptions import UserError

SAUDI_STRUCTURE = 'l10n_sa_hr_payroll.ksa_saudi_employee_payroll_structure'
GOSI_CEILING = 45000.0  # monthly basic salary plus housing
GOSI_EMPLOYEE = 'l10n_sa_saudi_gosi_employee_contribution'
GOSI_COMPANY = 'l10n_sa_saudi_gosi_company_contribution'
GOSI_FOREIGN = 'l10n_sa_non_saudi_gosi_company_contribution'
# Saudis registered for the first time on or after 3 July 2024: (from, employee, company).
GOSI_NEW_SYSTEM = (
    (date(2028, 7, 1), 0.1175, 0.1375), (date(2027, 7, 1), 0.1125, 0.1325), (date(2026, 7, 1), 0.1075, 0.1275),
    (date(2025, 7, 1), 0.1025, 0.1225))
# Reason of the offboarding: reason type of Odoo's departure reasons.
DEPARTURE = {'resignation': 'resigned', 'worker_81': 'end_of_contract', 'family': 'end_of_contract',
             'article_80': 'fired', 'probation': 'fired'}


class HrEmployee(models.Model):
    _inherit = 'hr.employee'

    i360_gosi_new_system = fields.Boolean(
        string='New GOSI System', groups='hr.group_hr_user',
        help='A Saudi registered in GOSI for the first time on or after 3 July 2024: the pension contribution rises '
             'every July until 2028.')


class HrPayslip(models.Model):
    _inherit = 'hr.payslip'

    i360_computed_by_id = fields.Many2one('res.users', string='Computed by', readonly=True, copy=False)

    # -- sources ------------------------------------------------------------------------------------------
    def _i360_is_saudi(self):
        self.ensure_one()
        return self.struct_id == self.env.ref(SAUDI_STRUCTURE, raise_if_not_found=False)

    def _i360_input_line(self):
        """The line of the employee on the closed inputs of the month."""
        self.ensure_one()
        return self.env['industry360.payroll.input.line'].sudo().search([
            ('employee_id', '=', self.employee_id.id), ('company_id', '=', self.company_id.id),
            ('sheet_id.month', '=', self.date_to.replace(day=1)), ('sheet_id.state', '=', 'closed')], limit=1)

    def _i360_settlement(self):
        """The approved settlement of an employee who leaves in the period of this payslip."""
        self.ensure_one()
        return self.env['industry360.hr.offboarding'].sudo().search([
            ('employee_id', '=', self.employee_id.id), ('state', 'in', ('approved', 'done')),
            ('last_day', '>=', self.date_from), ('last_day', '<=', self.date_to)], limit=1)

    def _i360_amount(self, key):
        """Amount of one of our salary rules."""
        self.ensure_one()
        if key in ('leave', 'settlement'):
            settlement = self._i360_settlement()
            return settlement.leave_amount if key == 'leave' else settlement.addition - settlement.deduction
        line = self._i360_input_line()
        if not line:
            return 0.0
        if key == 'overtime':
            # Article 107: the hourly wage plus half of the hourly basic salary.
            version = self.version_id
            hours = (version.resource_calendar_id.hours_per_day or 8.0) * 30
            wage = self.employee_id._i360_actual_wage(self.date_to)
            return line.overtime_hours * (wage + version.wage * 0.5) / hours
        return -line._deduction() if key == 'absence' else line.adjustment

    # -- native calculations corrected ----------------------------------------------------------------------
    def _l10n_sa_get_eos_benefit(self):
        """The approved award (articles 84 to 88) instead of the native formula, in the month of the last day only."""
        self.ensure_one()
        return self.company_id.currency_id.round(self._i360_settlement().award)

    def _rule_parameter(self, code, *args, **kwargs):
        value = super()._rule_parameter(code, *args, **kwargs)
        if code not in (GOSI_EMPLOYEE, GOSI_COMPANY, GOSI_FOREIGN) or not self:
            return value
        self.ensure_one()
        employee = self.employee_id.sudo()
        if code != GOSI_FOREIGN and employee.i360_gosi_new_system:
            for start, worker, company in GOSI_NEW_SYSTEM:
                if self.date_to >= start:
                    value = -(worker if code == GOSI_EMPLOYEE else company)
                    break
        base = self.version_id.wage + self.version_id.l10n_sa_housing_allowance
        return value * GOSI_CEILING / base if base > GOSI_CEILING else value

    # -- controls -----------------------------------------------------------------------------------------
    def _i360_check_inputs(self):
        for slip in self.filtered(lambda s: s.employee_id and s.date_to and s._i360_is_saudi()):
            if slip.company_id.i360_payroll_inputs_required and not slip.credit_note and not slip._i360_input_line():
                raise UserError(_('%(employee)s is not on closed payroll inputs of %(month)s. Close the inputs first.',
                                  employee=slip.employee_id.name, month=slip.date_to.strftime('%m/%Y')))
            leaving = slip.employee_id.sudo().departure_date
            if leaving and slip.date_from <= leaving <= slip.date_to and not slip._i360_settlement():
                raise UserError(_('%s leaves in this period: approve the final settlement first.', slip.employee_id.name))

    def compute_sheet(self):
        drafts = self.filtered(lambda s: s.state == 'draft')
        drafts._i360_check_inputs()
        res = super().compute_sheet()
        drafts.write({'i360_computed_by_id': self.env.uid})
        return res

    def action_payslip_done(self):
        for slip in self:
            if slip.company_id.i360_payroll_second_person and not self.env.su and \
                    self.env.user in (slip.i360_computed_by_id or slip.create_uid):
                raise UserError(_('The payslips are validated by a second person, not by the one who computed them.'))
        return super().action_payslip_done()


class PayrollInput(models.Model):
    _inherit = 'industry360.payroll.input'

    def _i360_can_reopen(self):
        used = self.env['hr.payslip'].sudo().search([
            ('company_id', '=', self.company_id.id), ('date_to', '>=', self.month),
            ('date_to', '<', self.month + relativedelta(months=1)), ('state', 'in', ('validated', 'paid'))], limit=1)
        if used:
            raise UserError(_('Validated payslips already use these inputs. Record the difference as an adjustment in the '
                              'next month.'))
        return super()._i360_can_reopen()


class HrOffboarding(models.Model):
    _inherit = 'industry360.hr.offboarding'

    def action_approve(self):
        """The last payslip pays the approved settlement: Odoo needs a departure reason for its award rule."""
        res = super().action_approve()
        Reason = self.env['hr.departure.reason'].sudo()
        for record in self:
            kind = DEPARTURE.get(record.reason, 'end_of_contract')
            record.employee_id.sudo().version_id.departure_reason_id = Reason.search(
                [('l10n_sa_reason_type', '=', kind)], limit=1) or Reason.search([], limit=1)
        return res

    def action_cancel(self):
        approved = self.filtered(lambda r: r.state == 'approved')
        res = super().action_cancel()
        approved.employee_id.sudo().version_id.write({'departure_reason_id': False})
        return res


class PayrollVariance(models.Model):
    """PAY-03: each payslip against the one before, so that every difference is explained before the payment."""
    _name = 'industry360.payroll.variance'
    _description = 'Payroll Variance between Months'
    _auto = False
    _order = 'date_to desc, employee_id'

    employee_id = fields.Many2one('hr.employee', readonly=True)
    company_id = fields.Many2one('res.company', string='Branch', readonly=True)
    payslip_id = fields.Many2one('hr.payslip', readonly=True)
    date_to = fields.Date(string='Period End', readonly=True)
    currency_id = fields.Many2one('res.currency', readonly=True)
    gross = fields.Monetary(readonly=True)
    previous_gross = fields.Monetary(string='Gross, Previous Month', readonly=True)
    net = fields.Monetary(readonly=True)
    previous_net = fields.Monetary(string='Net, Previous Month', readonly=True)
    difference = fields.Monetary(string='Net Difference', readonly=True)
    kind = fields.Selection([('new', 'First Payslip'), ('up', 'Higher'), ('down', 'Lower'), ('same', 'Same')],
                            string='Change', readonly=True)

    def init(self):
        tools.drop_view_if_exists(self.env.cr, self._table)
        self.env.cr.execute("""
            CREATE OR REPLACE VIEW %s AS (
                WITH slips AS (
                    SELECT p.id, p.employee_id, p.company_id, p.date_to, c.currency_id,
                           COALESCE(p.gross_wage, 0) AS gross, COALESCE(p.net_wage, 0) AS net,
                           LAG(p.gross_wage) OVER w AS previous_gross, LAG(p.net_wage) OVER w AS previous_net
                      FROM hr_payslip p
                      JOIN res_company c ON c.id = p.company_id
                     WHERE p.state <> 'cancel' AND COALESCE(p.credit_note, false) = false
                    WINDOW w AS (PARTITION BY p.employee_id, p.struct_id ORDER BY p.date_to, p.id)
                )
                SELECT id, id AS payslip_id, employee_id, company_id, date_to, currency_id, gross, previous_gross, net,
                       previous_net, net - COALESCE(previous_net, 0) AS difference,
                       CASE WHEN previous_net IS NULL THEN 'new' WHEN net > previous_net THEN 'up'
                            WHEN net < previous_net THEN 'down' ELSE 'same' END AS kind
                  FROM slips
            )""" % self._table)
