from . import models
from . import wizard


def post_init_hook(env):
    env['stock.warehouse']._i360_crm_fill_demo_locations()
    env['stock.lot']._cron_i360_ageing()
