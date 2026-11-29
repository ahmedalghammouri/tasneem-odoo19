import logging

_logger = logging.getLogger(__name__)

MODULE = 'industry360_tasneem_setup'

# PLACEHOLDER: purchase orders at or above this amount (SAR) need a manager's approval.
# The client has not confirmed the real threshold.
PLACEHOLDER_PO_APPROVAL_AMOUNT = 50000.0

# Pending client decision E-01: branches as child companies, one warehouse each.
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
        'po_double_validation_amount': PLACEHOLDER_PO_APPROVAL_AMOUNT,
    })


def _setup_languages(env):
    lang = env['res.lang']._activate_lang('ar_001')
    if lang:
        env['base.language.install'].create({
            'lang_ids': [(6, 0, lang.ids)], 'overwrite': False,
        }).lang_install()


def _load_saudi_chart(env):
    company = env.ref('base.main_company')
    if company.chart_template == 'sa':
        return
    if company.root_id._existing_accounting():
        _logger.warning(
            'Company %s already has accounting entries; the Saudi chart of accounts was not loaded.',
            company.name)
        return
    env['account.chart.template'].try_loading('sa', company)
    _logger.info('Saudi chart of accounts loaded for %s', company.name)


def post_init_hook(env):
    main = env.ref('base.main_company')
    branches = env.ref(f'{MODULE}.company_branch_khobar') | env.ref(f'{MODULE}.company_branch_ahsa')
    _setup_warehouses(env)
    _setup_company_dependent(env, main | branches)
    _setup_languages(env)
    if main.chart_template != 'sa':
        # Same mechanism Odoo uses after installing a localization: load the chart once the
        # registry is fully loaded (see account/models/ir_module.py, _register_hook).
        env.registry._auto_install_template = _load_saudi_chart
