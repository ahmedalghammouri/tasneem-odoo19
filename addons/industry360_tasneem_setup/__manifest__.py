{
    'name': 'Industry360: Tasneem Co. Setup',
    'version': '19.0.1.0.0',
    'summary': 'Company, branches, warehouses, catalogue, CRM, HR and analytic setup for Tasneem Co.',
    'description': """
Configuration as code for Tasneem Co. for Vehicle Trading.

Pending client decisions are kept easy to change:
- E-01: one company with two branches (child companies) Al Khobar and Al Ahsa.
- Purchase double validation threshold: PLACEHOLDER value (see PLACEHOLDER_PO_APPROVAL_AMOUNT in hooks.py).
- Working schedules per branch: PLACEHOLDER.
Legal values (VAT, CR, IBAN, GOSI, WPS, end-of-service) are intentionally left empty.
""",
    'category': 'Industries',
    'author': 'Industry360',
    'license': 'Other proprietary',
    'depends': [
        'industry360_automotive',
        'l10n_sa',
        'crm',
        'sale_crm',
        'purchase',
        'hr',
        'account',
        # Enterprise: inter-branch transfers at cost (sale -> purchase -> receipt with the VIN).
        'sale_purchase_stock_inter_company_rules',
        'account_edi',
        # Enterprise payroll posting; no salary values or accounts beyond Odoo's defaults.
        'hr_payroll_account',
    ],
    'data': [
        'data/res_company_data.xml',
        'data/stock_data.xml',
        'data/product_data.xml',
        'data/crm_data.xml',
        'data/analytic_data.xml',
        'data/hr_data.xml',
        'data/product_taxes.xml',
        'security/ir.model.access.csv',
        'views/branch_transfer_views.xml',
    ],
    'post_init_hook': 'post_init_hook',
    'installable': True,
    'application': False,
}
