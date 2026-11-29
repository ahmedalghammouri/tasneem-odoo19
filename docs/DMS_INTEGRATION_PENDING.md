# Chery DMS integration: what is needed before building the connector

Status: **skeleton only** (`industry360_chery_dms`). The module adds a company switch
(off by default), brands with a "sales owned by DMS" flag (decision S-01), read-only
reference fields (DMS vehicle ID on the VIN, DMS order reference on sales), an empty
field mapping table, a sync log and an adapter whose methods raise
"DMS integration not configured: waiting for Chery DMS specification".
It makes no network request and nothing is scheduled. No API path, field name or
authentication scheme is assumed anywhere in the code.

## Needed from Chery

1. **API specification**: endpoints, request/response formats, versioning, rate limits,
   pagination, time zones and date formats.
2. **Sandbox / test environment** with synthetic data, and its availability (IPv4/IPv6,
   allow-listing of the Odoo.sh outbound IPs if required).
3. **Authentication method** (for example OAuth client credentials, API keys, mutual TLS)
   and how credentials are issued, rotated and revoked.
4. **Field list** for vehicles (VIN, model codes, colour, trim, status), sales/orders,
   customers, invoices and handover, with mandatory fields and code lists.
5. **Events or polling**: whether the DMS pushes changes (webhooks) or Odoo must poll, and
   how changes since the last sync are identified.

## Needed from Tasneem

1. **Ownership of each record** (system of record): vehicles/VINs, customer sales (S-01 per
   brand), customers, prices, payments, invoices, handover, service.
2. **Error handling**: what happens when a record is rejected, duplicated or arrives out of
   order; who is notified; how retries work.
3. **Reconciliation rules**: daily/periodic checks between DMS and Odoo (VIN status, sold
   vehicles, amounts), tolerances, and who resolves differences.
4. **Go-live order**: which flows start first and how existing records are matched
   (the reference fields are empty until then).

## Credentials

Credentials will be stored as **Odoo.sh environment secrets** (or the server's protected
configuration), **never in git**, never in module data and never in this document.
Development and tests use no credentials and make no external calls.

## When the specification arrives

1. Fill the field mapping table (`Inventory > Vehicles > Chery DMS > Field Mapping`) with the
   confirmed fields; status moves from Pending to Confirmed.
2. Implement the adapter methods against the sandbox, with tests that mock the transport.
3. Add logging to the sync log, then scheduling only after Tasneem approves the flows.
