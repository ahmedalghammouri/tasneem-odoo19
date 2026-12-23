#!/bin/bash
# Creates the database tasneem_trial from zero: all Tasneem addons and fresh synthetic demo data.
# It refuses to touch an existing database. If anything fails, it removes the half-made database,
# so a copy with Odoo's default admin password is never left behind.
set -euo pipefail

DB=tasneem_trial
MODULES=industry360_tasneem_demo,industry360_tasneem_migration,industry360_chery_dms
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
    echo "Database $DB already exists. Nothing was changed. See 'Start again from zero' in the README." >&2
    exit 1
fi

cleanup() {
    echo "FAILED: removing the incomplete database $DB." >&2
    dropdb --if-exists --force "$DB" || true
    rm -rf "/var/lib/odoo/filestore/$DB"
}
trap cleanup ERR INT TERM

echo "Creating $DB with fresh demo data. This takes several minutes."
/entrypoint.sh odoo -d "$DB" -i "$MODULES" --workers=0 --max-cron-threads=0 --no-http --stop-after-init

/entrypoint.sh odoo shell -d "$DB" --workers=0 --no-http --log-level=warn <<'PY'
import os
demo = env['ir.module.module'].search([('name', '=', 'industry360_tasneem_demo')])
assert demo.state == 'installed', 'the demo addon was not installed'
env.ref('base.user_admin').password = os.environ['ADMIN_PASSWORD']
params = env['ir.config_parameter'].sudo()
params.set_param('web.base.url', 'https://' + os.environ['APP_DOMAIN'])
params.set_param('web.base.url.freeze', 'True')
params.set_param('report.url', 'http://localhost:8069')
env.cr.commit()
print('TASNEEM_INIT_OK vehicles:', env['stock.lot'].search_count([]), 'sales orders:', env['sale.order'].search_count([]))
PY

# odoo shell can end with status 0 after an error, so check that the default password is really gone
[ "$(psql -d "$DB" -Atc "SELECT value FROM ir_config_parameter WHERE key = 'web.base.url'")" = "https://$APP_DOMAIN" ]
trap - ERR INT TERM
echo "Done. Database $DB is ready. Sign in as: admin"
