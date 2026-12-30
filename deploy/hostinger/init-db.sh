#!/bin/bash
# Creates one database from zero, with all Tasneem addons and their settings:
#   init-db.sh          tasneem_trial, with fresh synthetic demo data
#   init-db.sh clean    tasneem_clean, without vehicles, customers, invoices or any other transaction
# It refuses to touch an existing database. If anything fails, it removes the half-made database,
# so a copy with Odoo's default admin password is never left behind.
set -euo pipefail

MODULES=industry360_vehicle_crm,industry360_finance_hr,industry360_tasneem_migration,industry360_chery_dms
case "${1:-demo}" in
    demo)
        DB=tasneem_trial
        DOMAIN="$APP_DOMAIN"
        MODULES="industry360_tasneem_demo,$MODULES"
        ;;
    clean)
        DB=tasneem_clean
        DOMAIN="${CLEAN_DOMAIN:-}"
        if [ -z "$DOMAIN" ] || [ "$DOMAIN" = "$APP_DOMAIN" ]; then
            echo "CLEAN_DOMAIN in .env.hostinger must be a second subdomain, different from APP_DOMAIN." >&2
            exit 1
        fi
        ;;
    *)
        echo "Use: init-db.sh [demo|clean]" >&2
        exit 1
        ;;
esac
export DB DOMAIN
export PGHOST="$HOST" PGUSER="$USER" PGPASSWORD="$PASSWORD"

if [ "${#ADMIN_PASSWORD}" -lt 12 ] || [[ "$ADMIN_PASSWORD" == *CHANGE_ME* ]]; then
    echo "ADMIN_PASSWORD in .env.hostinger must be your own value, 12 characters or more." >&2
    exit 1
fi
if [ ! -f /mnt/enterprise/web_enterprise/__manifest__.py ]; then
    echo "Odoo Enterprise is missing: ./enterprise/web_enterprise was not found." >&2
    exit 1
fi
if [ "$(psql -d postgres -Atc "SELECT 1 FROM pg_database WHERE datname = '$DB'")" = 1 ]; then
    if [ "$(psql -d "$DB" -Atc "SELECT to_regclass('public.sale_order') IS NOT NULL")" = t ]; then
        echo "Database $DB already exists. Nothing was changed. See 'Start again from zero' in the README." >&2
    else
        echo "Database $DB exists but has no Tasneem data (Odoo was started before this step)." >&2
        echo "Nothing was changed. See 'Empty database' in the README." >&2
    fi
    exit 1
fi

cleanup() {
    echo "FAILED: removing the incomplete database $DB." >&2
    dropdb --if-exists --force "$DB" || true
    rm -rf "/var/lib/odoo/filestore/$DB"
}
trap cleanup ERR INT TERM

echo "Creating $DB. This takes several minutes."
/entrypoint.sh odoo -d "$DB" -i "$MODULES" --workers=0 --max-cron-threads=0 --no-http --stop-after-init

/entrypoint.sh odoo shell -d "$DB" --workers=0 --no-http --log-level=warn <<'PY'
import os
want_demo = os.environ['DB'] == 'tasneem_trial'
demo = env['ir.module.module'].search([('name', '=', 'industry360_tasneem_demo')])
assert (demo.state == 'installed') == want_demo, 'demo addon state: %s' % demo.state
records = {m: env[m].with_context(active_test=False).search_count([])
           for m in ('stock.lot', 'sale.order', 'purchase.order', 'account.move', 'account.payment', 'stock.picking')}
assert want_demo or not any(records.values()), 'the clean database has records: %s' % records
env.ref('base.user_admin').password = os.environ['ADMIN_PASSWORD']
params = env['ir.config_parameter'].sudo()
params.set_param('web.base.url', 'https://' + os.environ['DOMAIN'])
params.set_param('web.base.url.freeze', 'True')
params.set_param('report.url', 'http://localhost:8069')
env.cr.commit()
print('TASNEEM_INIT_OK', os.environ['DB'], records)
PY

# odoo shell can end with status 0 after an error, so check that the default password is really gone
[ "$(psql -d "$DB" -Atc "SELECT value FROM ir_config_parameter WHERE key = 'web.base.url'")" = "https://$DOMAIN" ]
trap - ERR INT TERM
echo "Done. Database $DB is ready. Sign in as: admin"
