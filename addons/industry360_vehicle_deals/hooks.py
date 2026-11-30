def post_init_hook(env):
    env['stock.warehouse']._i360_deals_fill_locations()
    env['industry360.vehicle.fitted.accessory']._i360_migrate_phase1()
    env['product.category']._i360_deals_copy_vehicle_costing()
