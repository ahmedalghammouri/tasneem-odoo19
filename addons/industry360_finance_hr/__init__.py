from . import models
from . import wizard


def post_init_hook(env):
    env['stock.warehouse']._i360_fin_fill_company_use_locations()
