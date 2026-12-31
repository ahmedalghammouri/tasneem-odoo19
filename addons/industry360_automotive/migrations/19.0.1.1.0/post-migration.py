def migrate(cr, version):
    # GEMY, 2026-12-31: vehicle sales always run in Odoo; the switch is no longer offered.
    cr.execute("UPDATE res_company SET dms_owns_vehicle_sales = FALSE WHERE dms_owns_vehicle_sales")
