import logging
from datetime import datetime, time

import pytz

from odoo import Command, api, fields, models

_logger = logging.getLogger(__name__)

PARAM = 'industry360_tasneem_standards.applied'
SETUP = 'industry360_tasneem_setup.'
# In the order they are applied. A step that returns False (for example before the chart of accounts is loaded) is
# tried again at the next update.
STEPS = ('finance_approvals', 'discount_limits', 'purchase_limit', 'deposits', 'bank_rules', 'online_signature',
         'lead_sources', 'expense_accounts', 'overtime', 'working_hours', 'labels', 'leave_types', 'used_cars', 'return_location')
# (first weekday, hours) of the working day; Friday is the weekly rest (Saudi labour law, articles 98 and 104).
SHIFTS = ((9.0, 13.0, 'morning'), (14.0, 18.0, 'afternoon'))
SHOWROOM_DAYS = ('5', '6', '0', '1', '2', '3')  # Saturday to Thursday: 48 hours a week
OFFICE_DAYS = ('6', '0', '1', '2', '3')  # Sunday to Thursday: 40 hours a week
LEAD_SOURCES = ('Showroom Visit', 'Phone Call', 'WhatsApp', 'Instagram', 'Snapchat', 'TikTok', 'Exhibition',
                'Bank or Finance Company', 'Chery Head Office')
EXPENSES = {'expense_product_meal': '400026', 'expense_product_travel_accommodation': '400025',
            'expense_product_mileage': '400048', 'expense_product_gift': '400046',
            'expense_product_communication': '400020'}
BANK_RULES = (
    ('Bank fees', '400051', r'(?i)(bank|transfer|service)\s*(fee|charge)|sarie|رسوم|عمولة تحويل'),
    ('Card machine commission', '400058', r'(?i)(mada|visa|master\s*card|pos).*(fee|commission|mdr)|عمولة (مدى|نقاط البيع)'),
)
# Articles 113, 114, 117 and 151 of the labour law, in calendar days.
LEAVE_DAYS = {'marriage': 5, 'paternity': 3, 'maternity': 84, 'hajj': 15, 'sick_leave_100': 30, 'sick_leave_75': 60,
              'sick_leave_0': 30}
HOLIDAYS = (('Founding Day', 2, 22), ('Saudi National Day', 9, 23))


class ResCompany(models.Model):
    _inherit = 'res.company'

    @api.model
    def _i360_standard_steps(self):
        return list(STEPS)

    @api.model
    def _i360_apply_standards(self):
        """Apply every step once. What a user changes afterwards is never touched again."""
        params = self.env['ir.config_parameter'].sudo()
        done = set(filter(None, (params.get_param(PARAM) or '').split(',')))
        companies = self.sudo().search([])
        for step in self._i360_standard_steps():
            if step not in done and getattr(companies, '_i360_std_%s' % step)() is not False:
                done.add(step)
                _logger.info('Standard values applied: %s', step)
        params.set_param(PARAM, ','.join(sorted(done)))
        self._cron_i360_public_holidays()
        return True

    def _i360_std_account(self, code):
        self.ensure_one()
        return self.env['account.account'].with_company(self).search(
            [('code', '=', code), ('company_ids', 'in', self.root_id.ids)], limit=1)

    # -- finance -----------------------------------------------------------------------------------
    def _i360_std_finance_approvals(self):
        """Payments, credit notes and manual entries: prepared by one person, approved by another."""
        self.write({'i360_payment_approval': True, 'i360_credit_note_approval': True, 'i360_entry_approval': True})

    def _i360_std_discount_limits(self):
        """D-19: advisor up to 2% and 2,000 SAR, Vehicle Manager up to 5% and 5,000 SAR, above it the General Manager."""
        for company in self:
            if not any(company[name] for name in ('i360_disc_sales_pct', 'i360_disc_sales_amount',
                                                  'i360_disc_manager_pct', 'i360_disc_manager_amount')):
                company.write({'i360_disc_sales_pct': 2.0, 'i360_disc_sales_amount': 2000.0,
                               'i360_disc_manager_pct': 5.0, 'i360_disc_manager_amount': 5000.0})

    def _i360_std_purchase_limit(self):
        """D-22: orders from 50,000 SAR need a purchase manager."""
        self.filtered(lambda c: c.po_double_validation == 'one_step').write(
            {'po_double_validation': 'two_step', 'po_double_validation_amount': 50000.0})

    def _i360_std_deposits(self):
        """D-05: a deposit is a down payment with its tax invoice (VAT is due on an advance payment)."""
        accounts = {company: company._i360_std_account('500013') for company in self}
        if not all(accounts.values()):
            return False
        for company, account in accounts.items():
            company.i360_dep_mode = 'downpayment'
            if not company.i360_dep_retained_account_id:
                company.i360_dep_retained_account_id = account
        return True

    def _i360_std_bank_rules(self):
        """FIN-07: bank fees and card commissions are proposed by their label; the accountant confirms them."""
        Rule = self.env['account.reconcile.model']
        for company in self.root_id:
            for name, code, pattern in BANK_RULES:
                account = company._i360_std_account(code)
                if not account:
                    return False
                if not Rule.search_count([('company_id', '=', company.id), ('line_ids.account_id', '=', account.id)]):
                    Rule.create({'name': name, 'company_id': company.id, 'match_label': 'match_regex',
                                 'match_label_param': pattern,
                                 'line_ids': [Command.create({'account_id': account.id, 'label': name})]})
        return True

    def _i360_std_expense_accounts(self):
        """HR expenses: each category posts to its own account of the Saudi chart."""
        for company in self:
            for xmlid, code in EXPENSES.items():
                product = self.env.ref('hr_expense.%s' % xmlid, raise_if_not_found=False)
                account = company._i360_std_account(code)
                if not account:
                    return False
                product = product and product.with_company(company)
                if product and not product.property_account_expense_id:
                    product.property_account_expense_id = account
        return True

    # -- sales ---------------------------------------------------------------------------------------
    def _i360_std_online_signature(self):
        """T-206: the customer may sign the quotation online; nothing is paid online."""
        self.write({'portal_confirmation_sign': True, 'portal_confirmation_pay': False})

    def _i360_std_lead_sources(self):
        Source = self.env['utm.source']
        known = {(name or '').lower() for name in Source.with_context(lang='en_US').search([]).mapped('name')}
        Source.with_context(lang='en_US').create(
            [{'name': name} for name in LEAD_SOURCES if name.lower() not in known])

    # -- people ----------------------------------------------------------------------------------------
    def _i360_std_overtime(self):
        """HR-03: extra hours are paid only after the manager's approval."""
        self.write({'attendance_overtime_validation': 'by_manager'})

    def _i360_std_working_hours(self):
        """Showrooms: Saturday to Thursday, 8 hours. Head office: Sunday to Thursday, 8 hours."""
        for xmlid, name in (('calendar_khobar', 'Al Khobar Working Hours'), ('calendar_ahsa', 'Al Ahsa Working Hours')):
            calendar = self.env.ref(SETUP + xmlid, raise_if_not_found=False)
            untouched = calendar and ('PLACEHOLDER' in (calendar.name or '')
                                      or '4' in calendar.attendance_ids.mapped('dayofweek'))
            if untouched:
                calendar.write({'name': name, 'attendance_ids': self._i360_std_week(SHOWROOM_DAYS)})
                calendar.company_id.resource_calendar_id = calendar
        main = self.env.ref('base.main_company')
        if not main.resource_calendar_id or main.resource_calendar_id == self.env.ref(
                'resource.resource_calendar_std', raise_if_not_found=False):
            main.resource_calendar_id = self.env['resource.calendar'].create({
                'name': 'Head Office Working Hours', 'company_id': main.id, 'tz': 'Asia/Riyadh',
                'attendance_ids': self._i360_std_week(OFFICE_DAYS)})

    @api.model
    def _i360_std_week(self, days):
        names = dict(self.env['resource.calendar.attendance']._fields['dayofweek'].selection)
        return [Command.clear()] + [
            Command.create({'name': '%s %s' % (names[day], period), 'dayofweek': day, 'hour_from': start,
                            'hour_to': stop, 'day_period': period})
            for day in days for start, stop, period in SHIFTS]

    def _i360_std_return_location(self):
        """RET-01: a returned vehicle is received into the inspection location of its branch."""
        for code in ('khb', 'ahs'):
            warehouse = self.env.ref(SETUP + 'warehouse_%s' % code, raise_if_not_found=False)
            location = self.env.ref(SETUP + 'location_%s_inspection' % code, raise_if_not_found=False)
            if warehouse and location and not warehouse.i360_return_location_id:
                warehouse.i360_return_location_id = location

    def _i360_std_used_cars(self):
        """FR-07: 15% on the full price. The profit margin method needs a registration with ZATCA."""
        self.write({'i360_fr07_confirmed': True})

    def _i360_std_leave_types(self):
        """Odoo's Saudi leave types: no allocation, the manager then HR, a document, and the longest leave by law."""
        for name, days in LEAVE_DAYS.items():
            kind = self.env.ref('hr_holidays.l10n_sa_leave_type_%s' % name, raise_if_not_found=False)
            if not kind:
                continue
            vals = {'leave_validation_type': 'both', 'support_document': True, 'i360_max_days': days,
                    'include_public_holidays_in_duration': True}
            if not self.env['hr.leave'].search_count([('holiday_status_id', '=', kind.id)], limit=1):
                vals['requires_allocation'] = False
            kind.write(vals)

    @api.model
    def _cron_i360_public_holidays(self):
        """The two fixed public holidays, this year and the next. The Eid holidays follow the announced dates and are
        entered by HR."""
        Leave = self.env['resource.calendar.leaves'].sudo()
        zone = pytz.timezone('Asia/Riyadh')
        year = fields.Date.context_today(self).year

        def utc(moment):
            return zone.localize(moment).astimezone(pytz.utc).replace(tzinfo=None)

        for company in self.sudo().search([('partner_id.country_id.code', '=', 'SA')]):
            for name, month, day in HOLIDAYS:
                for when in (datetime(year, month, day), datetime(year + 1, month, day)):
                    start, stop = utc(when), utc(datetime.combine(when, time(23, 59, 59)))
                    if not Leave.search_count([('company_id', '=', company.id), ('resource_id', '=', False),
                                               ('calendar_id', '=', False), ('date_from', '<=', stop),
                                               ('date_to', '>=', start)]):
                        Leave.with_company(company).create({'name': name, 'calendar_id': False,
                            'date_from': start, 'date_to': stop})
        return True

    # -- names -----------------------------------------------------------------------------------------
    def _i360_std_labels(self):
        """Names written while a decision was open are replaced by the adopted ones."""
        positions = self.env['account.fiscal.position'].search([('name', 'ilike', 'PENDING ACCOUNTANT')])
        positions.write({
            'name': 'Inter-Branch (outside the scope of VAT)',
            'note': 'Transfer at cost between branches of the same taxable person (one VAT registration): not a supply '
                    'for VAT.'})

