#!/bin/bash
# Starts Odoo for one database, and only after init-db.sh has finished it. Before that it waits, so Odoo
# never creates an empty database by itself (default admin password) and never serves a half-made one.
set -euo pipefail

DB="$1"
export PGHOST="$HOST" PGUSER="$USER" PGPASSWORD="$PASSWORD"
# init-db.sh sets this parameter as its last step
ready() { [ "$(psql -d "$DB" -Atc "SELECT value FROM ir_config_parameter WHERE key = 'web.base.url.freeze'" 2>/dev/null)" = True ]; }

until ready; do
    echo "Database $DB is not ready. Create it with init-db.sh (see deploy/hostinger/README.md). Waiting."
    sleep 10
done
exec /entrypoint.sh odoo -d "$DB" --db-filter="^$DB\$"
