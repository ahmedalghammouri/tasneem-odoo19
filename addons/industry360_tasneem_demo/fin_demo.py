"""SYNTHETIC Phase 4 demo data: supplier prepayments, a company-use vehicle (with a DEMO asset model on this
development database only), a month-end checklist, draft job positions and an appraisal template.
Idempotent: runs once, marked by the PO reference DEMO-PREPAY-1."""
from odoo import api, fields, models

from .hooks import Demo, vin

JOBS = ['Sales Consultant', 'Vehicle Cashier', 'PDI Inspector', 'Service Advisor']
JOBS_AR = {'Sales Consultant': 'مستشار مبيعات', 'Vehicle Cashier': 'أمين صندوق السيارات',
           'PDI Inspector': 'فاحص ما قبل التسليم', 'Service Advisor': 'مستشار خدمة'}


class ResCompanyFin(models.Model):
    _inherit = 'res.company'

    @api.model
    def _i360_demo_finance_hr(self):
        if 'industry360.month.close' not in self.env:
            return True
        PO = self.env['purchase.order'].sudo()
        if PO.search_count([('partner_ref', '=', 'DEMO-PREPAY-1')]):
            return True
        if not self.env['stock.lot'].sudo().search_count([('name', '=', vin(1008))]):
            return True  # Phase 3 demo not run yet
        demo = Demo(self.env)
        demo.partners()
        env = demo.env
        admin = env.ref('base.user_admin')
        S = 'industry360_tasneem_setup'

        # PUR-04: a prepaid PO received and billed (prepayment applied), and a prepaid PO not yet billed.
        po1, receipt1, _lots = demo.receive(demo.khb, demo.wh_khb, demo.suppliers[0], [(demo.suv[2], vin(1011), 94000.0)])
        po1.partner_ref = 'DEMO-PREPAY-1'
        pay1 = self._i360_demo_prepay(env, po1, 30000.0, admin)
        po1.action_create_invoice()
        bill = po1.invoice_ids[:1].with_user(admin).with_context(allowed_company_ids=po1.company_id.ids)
        bill.invoice_date = fields.Date.context_today(self)
        bill.ref = 'DEMO-BILL-0001 (synthetic)'
        bill.action_post()
        po2 = env['purchase.order'].sudo().with_company(demo.ahs).create({
            'partner_id': demo.suppliers[1].id, 'company_id': demo.ahs.id, 'partner_ref': 'DEMO-PREPAY-2',
            'picking_type_id': demo.wh_ahs.in_type_id.id,
            'order_line': [(0, 0, {'product_id': demo.pickup[1].id, 'product_qty': 2, 'price_unit': 82500.0})]})
        po2.button_confirm()
        if po2.state == 'to approve':
            po2.button_approve()
        self._i360_demo_prepay(env, po2, 50000.0, admin)

        # FIN-08 (development only): a DEMO asset model so the screen can show the draft asset. Production keeps
        # the setting empty until the accountant chooses the model and accounts.
        Account = env['account.account'].sudo()
        company = demo.khb
        root = company.root_id
        asset_acc = Account.search([('company_ids', 'in', root.id), ('account_type', '=', 'asset_fixed')], limit=1)
        dep_acc = Account.search([('company_ids', 'in', root.id), ('account_type', '=', 'asset_non_current')], limit=1) \
            or asset_acc
        exp_acc = Account.search([('company_ids', 'in', root.id), ('account_type', '=', 'expense_depreciation')],
                                 limit=1)
        journal = env['account.journal'].sudo().search([('company_id', 'in', (company | root).ids),
                                                         ('type', '=', 'general')], limit=1)
        if asset_acc and exp_acc and journal:
            model = env['account.asset'].sudo().create({
                'name': 'DEMO company-use vehicles (synthetic, not for production)', 'state': 'model',
                'company_id': company.id, 'method_number': 60, 'method_period': '1',
                'account_asset_id': asset_acc.id, 'account_depreciation_id': dep_acc.id,
                'account_depreciation_expense_id': exp_acc.id, 'journal_id': journal.id})
            company.sudo().i360_company_use_asset_model_id = model
            lot = env['stock.lot'].sudo().search([('name', '=', vin(1009))], limit=1)
            if lot and lot.commercial_state == 'available':
                lot.with_user(admin).with_context(allowed_company_ids=env.companies.ids).action_i360_move_to_company_use()

        # FIN-10: this month's checklist for the group, a few tasks done.
        close = env['industry360.month.close'].sudo().create({'company_id': demo.main.id,
                                                              'date_from': fields.Date.context_today(self)})
        close.task_ids.filtered(lambda t: t.code in ('deposits', 'payroll')).with_user(admin).action_done()

        # HR-02 / HR-06: draft job positions per branch and one draft appraisal template (no real people).
        Job = env['hr.job'].sudo()
        for branch in (demo.khb, demo.ahs):
            for name in JOBS:
                if not Job.search_count([('name', '=', name), ('company_id', '=', branch.id)]):
                    job = Job.with_context(lang='en_US').create({
                        'name': name, 'company_id': branch.id, 'no_of_recruitment': 1,
                        'description': '<p>Draft position (synthetic), to be confirmed by Tasneem HR.</p>'})
                    job.update_field_translations('name', {'ar_001': JOBS_AR[name]})
        if 'hr.appraisal.template' in env:
            env['hr.appraisal.template'].sudo().create({
                'description': 'Dealership staff appraisal (draft, synthetic)', 'company_id': demo.main.id,
                'appraisal_employee_feedback_template': '<p>What went well this period? What will you improve?</p>',
                'appraisal_manager_feedback_template': '<p>Targets, customer feedback and next objectives.</p>'})
        return True

    @api.model
    def _i360_demo_prepay(self, env, po, amount, user):
        action = po.with_context(allowed_company_ids=po.company_id.ids).action_i360_register_prepayment()
        payment = env['account.payment'].sudo().browse(action['res_id'])
        payment.write({'amount': amount, 'memo': 'Prepayment %s (synthetic)' % po.name})
        approver = payment.with_user(user).with_context(allowed_company_ids=po.company_id.ids)
        if 'i360_fin_state' in payment._fields and approver._i360_fin_needs_approval():
            requester = env['res.users'].sudo().search([('login', 'like', 'demo.cashier.'),
                                                        ('company_id', '=', po.company_id.id)], limit=1)
            payment.with_user(requester).sudo().action_i360_fin_request()
            approver.action_i360_fin_approve()  # approving posts the payment
        else:
            approver.action_post()
        return payment
