import logging

_logger = logging.getLogger(__name__)

MODULE = 'industry360_tasneem_setup'

# Standard (D-22): purchase orders at or above this amount (SAR) need a purchase manager's approval, so every
# vehicle order does and small purchases do not. Editable in Purchase > Settings.
PO_APPROVAL_AMOUNT = 50000.0

# Branches as child companies, one warehouse each.
BRANCHES = [
    ('company_branch_khobar', 'KHB', 'Al Khobar'),
    ('company_branch_ahsa', 'AHS', 'Al Ahsa'),
]
BRANCH_LOCATIONS = [
    ('yard', 'Yard'),
    ('showroom', 'Showroom'),
    ('inspection', 'Inspection'),
    ('on_hold', 'On Hold'),
    ('accessories', 'Accessories'),
]


def _register_xmlid(env, name, record):
    env['ir.model.data']._update_xmlids([{
        'xml_id': f'{MODULE}.{name}',
        'record': record,
        'noupdate': True,
    }])


def _setup_warehouses(env):
    head_office = env['stock.warehouse'].search([('company_id', '=', env.ref('base.main_company').id)], limit=1)
    if head_office:
        head_office.write({'name': 'Head Office', 'code': 'HO'})
        _register_xmlid(env, 'warehouse_ho', head_office)
    for company_xmlid, code, name in BRANCHES:
        company = env.ref(f'{MODULE}.{company_xmlid}')
        warehouse = env['stock.warehouse'].search([('company_id', '=', company.id)], limit=1)
        if warehouse:
            warehouse.write({'name': name, 'code': code})
        else:
            warehouse = env['stock.warehouse'].create({
                'name': name, 'code': code, 'company_id': company.id,
                'partner_id': company.partner_id.id,
            })
        _register_xmlid(env, f'warehouse_{code.lower()}', warehouse)
        for slug, label in BRANCH_LOCATIONS:
            location = env['stock.location'].search([
                ('location_id', '=', warehouse.lot_stock_id.id), ('name', '=', label)], limit=1)
            if not location:
                location = env['stock.location'].create({
                    'name': label,
                    'location_id': warehouse.lot_stock_id.id,
                    'usage': 'internal',
                    'company_id': company.id,
                })
            _register_xmlid(env, f'location_{code.lower()}_{slug}', location)


def _setup_company_dependent(env, companies):
    category = env.ref(f'{MODULE}.product_category_vehicles')
    for company in companies:
        category.with_company(company).write({
            'property_cost_method': 'average',
            'property_valuation': 'real_time',
        })
    companies.write({
        'po_double_validation': 'two_step',
        'po_double_validation_amount': PO_APPROVAL_AMOUNT,
    })


def _setup_languages(env):
    lang = env['res.lang']._activate_lang('ar_001')
    if lang:
        env['base.language.install'].create({
            'lang_ids': [(6, 0, lang.ids)], 'overwrite': False,
        }).lang_install()


def _setup_inter_branch(env):
    """Inter-branch vehicle transfers through Odoo Enterprise inter-company rules.

    For each branch: dedicated Inter-Branch Sales / Purchases journals (never sent to ZATCA),
    an 'Inter-Branch (outside the scope of VAT)' fiscal position without taxes, because the branches are one
    taxable person (docs/FINANCE_REVIEW.md FR-05), applied to the other branch's partner, and the
    inter-company rules: a sale order to the other branch creates its purchase order and receipt,
    the delivery passes the VIN to that receipt, and the invoice creates the vendor bill.
    """
    main = env.ref('base.main_company')
    branches = env.ref(f'{MODULE}.company_branch_khobar') | env.ref(f'{MODULE}.company_branch_ahsa')
    Journal = env['account.journal']
    sale_template = Journal.search([('type', '=', 'sale'), ('company_id', '=', main.id)], limit=1)
    purchase_template = Journal.search([('type', '=', 'purchase'), ('company_id', '=', main.id)], limit=1)
    admin = env.ref('base.user_admin')
    for branch, code in zip(branches, ('KHB', 'AHS')):
        sale_journal = Journal.search([('company_id', '=', branch.id), ('code', '=', f'IS{code[0]}')], limit=1) \
            or Journal.create({
                'name': f'Inter-Branch Sales ({code})', 'code': f'IS{code[0]}', 'type': 'sale',
                'company_id': branch.id, 'default_account_id': sale_template.default_account_id.id,
                'i360_inter_branch': True,
            })
        purchase_journal = Journal.search([('company_id', '=', branch.id), ('code', '=', f'IP{code[0]}')], limit=1) \
            or Journal.create({
                'name': f'Inter-Branch Purchases ({code})', 'code': f'IP{code[0]}', 'type': 'purchase',
                'company_id': branch.id, 'default_account_id': purchase_template.default_account_id.id,
                'i360_inter_branch': True,
            })
        for journal in sale_journal | purchase_journal:
            if 'edi_format_ids' in journal._fields:
                journal.edi_format_ids = [(5, 0, 0)]  # inter-branch documents are never sent to ZATCA
        _register_xmlid(env, f'journal_inter_branch_sales_{code.lower()}', sale_journal)
        _register_xmlid(env, f'journal_inter_branch_purchases_{code.lower()}', purchase_journal)
        fiscal_position = env['account.fiscal.position'].search(
            [('company_id', '=', branch.id), ('name', '=', 'Inter-Branch (outside the scope of VAT)')], limit=1) \
            or env['account.fiscal.position'].create({
                'name': 'Inter-Branch (outside the scope of VAT)', 'company_id': branch.id,
                'note': 'Transfer at cost between branches of the same taxable person (one VAT registration): not a supply for VAT.',
            })
        _register_xmlid(env, f'fiscal_position_inter_branch_{code.lower()}', fiscal_position)
        warehouse = env.ref(f'{MODULE}.warehouse_{code.lower()}')
        branch.write({
            'intercompany_generate_sales_orders': False,
            'intercompany_generate_purchase_orders': True,
            'intercompany_generate_bills_refund': True,
            'intercompany_document_state': 'posted',
            'intercompany_user_id': admin.id,
            'intercompany_sync_delivery_receipt': True,
            'intercompany_warehouse_id': warehouse.id,
            'intercompany_receipt_type_id': warehouse.in_type_id.id,
            'intercompany_purchase_journal_id': purchase_journal.id,
        })
    for branch in branches:
        for other in branches - branch:
            other.partner_id.with_company(branch).property_account_position_id = env.ref(
                f'{MODULE}.fiscal_position_inter_branch_{"khb" if branch.name.endswith("Khobar") else "ahs"}')


def _load_saudi_chart(env):
    company = env.ref('base.main_company')
    if company.chart_template != 'sa':
        if company.root_id._existing_accounting():
            _logger.warning(
                'Company %s already has accounting entries; the Saudi chart of accounts was not loaded.',
                company.name)
            return
        env['account.chart.template'].try_loading('sa', company)
        _logger.info('Saudi chart of accounts loaded for %s', company.name)
    _setup_inter_branch(env)
    env['res.company']._i360_setup_branch_accounting()
    env['product.template']._i360_assign_default_taxes()
    _setup_service_teams(env)
    if hasattr(env['res.company'], '_i360_apply_standards'):
        env['res.company']._i360_apply_standards()  # the steps that need the chart of accounts


def _setup_service_teams(env):
    """The branch logistics teams need the branch companies: on a fresh install the service module may load
    before this one, so they are created here too once everything is installed (idempotent)."""
    Team = env.get('helpdesk.team')
    if Team is not None and hasattr(Team, '_i360_setup_service_teams'):
        Team._i360_setup_service_teams()


def post_init_hook(env):
    main = env.ref('base.main_company')
    branches = env.ref(f'{MODULE}.company_branch_khobar') | env.ref(f'{MODULE}.company_branch_ahsa')
    _setup_warehouses(env)
    _setup_company_dependent(env, main | branches)
    _setup_languages(env)
    env['res.config.settings'].create({'group_stock_production_lot': True}).execute()
    if main.chart_template != 'sa':
        # Same mechanism Odoo uses after installing a localization: load the chart once the
        # registry is fully loaded (see account/models/ir_module.py, _register_hook).
        env.registry._auto_install_template = _load_saudi_chart
    else:
        _setup_inter_branch(env)
        env['res.company']._i360_setup_branch_accounting()
        _setup_service_teams(env)
