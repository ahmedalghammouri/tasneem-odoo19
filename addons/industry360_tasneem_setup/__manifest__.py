{
    'name': 'Industry360: Tasneem Co. Setup',
    'version': '19.0.1.1.0',
    'summary': 'Company, branches, warehouses, catalogue, CRM, HR and analytic setup for Tasneem Co.',
    'description': """
Configuration as code for Tasneem Co. for Vehicle Trading.

One company with two branches (child companies), Al Khobar and Al Ahsa.
Standard values for approvals, deposits, banks, HR and lead sources: industry360_tasneem_standards.
Company identifiers (VAT, CR, IBAN, establishment numbers) are entered by the company.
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
