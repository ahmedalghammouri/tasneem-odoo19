def migrate(cr, version):
    # GEMY, 2026-12-31: vehicle sales of every brand run in Odoo; the flag is no longer offered.
    cr.execute("UPDATE industry360_vehicle_brand SET dms_owns_sales = FALSE WHERE dms_owns_sales")
