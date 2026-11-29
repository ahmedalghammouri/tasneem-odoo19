"""Accounting per branch company (decision E-01, option A).

Each branch gets its own customer invoice journal (own invoice and credit note sequences;
l10n_sa_edi adds its ZATCA format as usual, nothing is onboarded), a cash journal and a bank
journal (no IBAN or account number). Branch analytic accounts are applied by company through
standard analytic distribution models. Inter-branch journals never carry an e-invoicing format.
"""
import logging

from odoo import api, fields, models

_logger = logging.getLogger(__name__)

MODULE = 'industry360_tasneem_setup'
BRANCHES = [
    # (company xmlid, code, analytic xmlid, warehouse xmlid, label)
    ('company_branch_khobar', 'KHB', 'analytic_branch_khobar', 'warehouse_khb', 'Al Khobar'),
    ('company_branch_ahsa', 'AHS', 'analytic_branch_ahsa', 'warehouse_ahs', 'Al Ahsa'),
]


class AccountJournal(models.Model):
    _inherit = 'account.journal'

    i360_branch_sales = fields.Boolean(
        string='Branch Customer Invoices',
        help="Customer invoices of this branch's sales orders are created in this journal.")

    def _compute_edi_format_ids(self):
        # account_edi computes the e-invoicing formats of sales journals (ZATCA with l10n_sa_edi).
        # Inter-branch journals are never sent to ZATCA.
        super()._compute_edi_format_ids()
        for journal in self.filtered('i360_inter_branch'):
            journal.edi_format_ids = False


class ResCompany(models.Model):
    _inherit = 'res.company'

    @api.model
    def _i360_setup_branch_accounting(self):
        """Idempotent: creates what is missing, never changes posted entries."""
        main = self.env.ref('base.main_company')
        if main.chart_template != 'sa':
            return True  # runs again after the chart is loaded (hooks.py)
        Journal = self.env['account.journal'].sudo()
        sale_template = Journal.search([('type', '=', 'sale'), ('company_id', '=', main.id),
                                        ('i360_inter_branch', '=', False)], order='sequence', limit=1)
        for company_xmlid, code, _analytic, _wh, label in BRANCHES:
            company = self.env.ref(f'{MODULE}.{company_xmlid}')
            specs = [
                (f'journal_sales_{code.lower()}', {
                    'name': f'{label} Customer Invoices', 'code': code, 'type': 'sale', 'sequence': 1,
                    'refund_sequence': True, 'i360_branch_sales': True,
                    'default_account_id': sale_template.default_account_id.id}),
                (f'journal_cash_{code.lower()}', {
                    'name': f'{label} Cash', 'code': f'CS{code[0]}', 'type': 'cash', 'sequence': 1}),
                (f'journal_bank_{code.lower()}', {
                    'name': f'{label} Bank', 'code': f'BN{code[0]}', 'type': 'bank', 'sequence': 2}),
            ]
            for xmlid, vals in specs:
                journal = self.env.ref(f'{MODULE}.{xmlid}', raise_if_not_found=False)
                if not journal:
                    journal = Journal.search([('company_id', '=', company.id), ('code', '=', vals['code'])], limit=1)
                if not journal:
                    journal = Journal.with_company(company).create(dict(vals, company_id=company.id))
                self.env['ir.model.data']._update_xmlids([{
                    'xml_id': f'{MODULE}.{xmlid}', 'record': journal, 'noupdate': True}])
        # Inter-branch journals: no e-invoicing format, even if one was added earlier.
        inter = Journal.search([('i360_inter_branch', '=', True)])
        if 'edi_format_ids' in Journal._fields:
            inter.filtered('edi_format_ids').write({'edi_format_ids': [(5, 0, 0)]})
        # Branch analytic by company (standard analytic distribution models).
        Model = self.env['account.analytic.distribution.model'].sudo()
        for company, analytic_xmlid in [(main, 'analytic_branch_head_office')] + [
                (self.env.ref(f'{MODULE}.{c}'), a) for c, _code, a, _wh, _l in BRANCHES]:
            analytic = self.env.ref(f'{MODULE}.{analytic_xmlid}')
            if not Model.search_count([('company_id', '=', company.id)]):
                Model.create({'company_id': company.id, 'analytic_distribution': {str(analytic.id): 100}})
        # Internal transfers (Yard -> Showroom) in every warehouse.
        for warehouse in self.env['stock.warehouse'].sudo().search([('company_id', 'child_of', main.id)]):
            warehouse.int_type_id.with_context(active_test=False).filtered(lambda t: not t.active).write({'active': True})
        self._i360_fix_pricelist_currency()
        self._i360_enable_lots_on_invoices()
        return True

    @api.model
    def _i360_enable_lots_on_invoices(self):
        """Standard setting 'Display Lots & Serial Numbers on Invoices' (a database-wide group,
        not per company): the printed customer invoice lists the VIN."""
        group = self.env.ref('stock_account.group_lot_on_invoice', raise_if_not_found=False)
        user_group = self.env.ref('base.group_user')
        if group and group not in user_group.implied_ids:
            user_group.sudo().write({'implied_ids': [(4, group.id)]})
        return True

    @api.model
    def _i360_fix_pricelist_currency(self):
        """Pricelists created before the company switched to SAR keep the old currency (the
        parent's default pricelist was USD). Align them with their company's currency; only
        draft quotations follow, confirmed orders and posted documents are not touched."""
        main = self.env.ref('base.main_company')
        companies = self.env['res.company'].sudo().search([('id', 'child_of', main.id)])
        for pricelist in self.env['product.pricelist'].sudo().search([('company_id', 'in', companies.ids)]):
            if pricelist.currency_id == pricelist.company_id.currency_id:
                continue
            Order = self.env['sale.order'].sudo()
            if Order.search_count([('pricelist_id', '=', pricelist.id), ('state', 'not in', ('draft', 'sent', 'cancel'))]):
                _logger.warning('Pricelist %s is used by confirmed orders; currency left as %s.',
                                pricelist.display_name, pricelist.currency_id.name)
                continue
            pricelist.currency_id = pricelist.company_id.currency_id
        # Draft quotations whose currency differs from their pricelist's follow the pricelist.
        drafts = self.env['sale.order'].sudo().search([
            ('company_id', 'in', companies.ids), ('state', 'in', ('draft', 'sent'))]).filtered(
            lambda o: o.pricelist_id and o.currency_id != o.pricelist_id.currency_id)
        if drafts:
            self.env.add_to_compute(self.env['sale.order']._fields['currency_id'], drafts)
            drafts.flush_recordset()
            for order in drafts:
                order._recompute_prices()
        return True


class SaleOrder(models.Model):
    _inherit = 'sale.order'

    def _prepare_invoice(self):
        vals = super()._prepare_invoice()
        if not self.i360_internal_transfer:
            journal = self.env['account.journal'].search([
                ('company_id', '=', self.company_id.id), ('type', '=', 'sale'),
                ('i360_branch_sales', '=', True)], limit=1)
            if journal:
                vals['journal_id'] = journal.id
        return vals
