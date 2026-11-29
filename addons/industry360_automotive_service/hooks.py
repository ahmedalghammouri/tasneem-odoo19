def post_init_hook(env):
    """Teams are set up by helpdesk.team._i360_setup_service_teams (data/helpdesk_data.xml)."""
    env['helpdesk.team']._i360_setup_service_teams()
