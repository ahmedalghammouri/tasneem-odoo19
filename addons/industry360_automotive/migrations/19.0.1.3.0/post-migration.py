def migrate(cr, version):
    # GEMY, 2026-12-31: a quotation reserves the vehicle for three days. 0.10.0 had set two.
    cr.execute("UPDATE res_company SET reservation_days = 3 WHERE reservation_days = 2")
