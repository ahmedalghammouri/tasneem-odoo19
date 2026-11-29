BRANCH_TEAMS = [
    ('team_logistics_khobar', 'Logistics - Al Khobar', 'industry360_tasneem_setup.company_branch_khobar'),
    ('team_logistics_ahsa', 'Logistics - Al Ahsa', 'industry360_tasneem_setup.company_branch_ahsa'),
]


def post_init_hook(env):
    """Branch logistics teams, only where the Tasneem branch companies exist."""
    Team = env['helpdesk.team']
    for xmlid, name, company_xmlid in BRANCH_TEAMS:
        company = env.ref(company_xmlid, raise_if_not_found=False)
        if not company or env.ref(f'industry360_automotive_service.{xmlid}', raise_if_not_found=False):
            continue
        team = Team.with_company(company).create({'name': name, 'company_id': company.id})
        env['ir.model.data']._update_xmlids([{
            'xml_id': f'industry360_automotive_service.{xmlid}', 'record': team, 'noupdate': True}])
