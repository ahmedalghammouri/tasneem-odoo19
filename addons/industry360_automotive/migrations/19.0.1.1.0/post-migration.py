def migrate(cr, version):
    # Final Blueprint: a quotation reserves the vehicle for two days (it was three by default).
    cr.execute("UPDATE res_company SET reservation_days = 2 WHERE reservation_days = 3")
    # GEMY, 2026-12-31: vehicle sales always run in Odoo; the switch is no longer offered.
    cr.execute("UPDATE res_company SET dms_owns_vehicle_sales = FALSE WHERE dms_owns_vehicle_sales")
