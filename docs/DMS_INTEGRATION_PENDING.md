# Chery DMS integration: what is needed before building the connector

Status (2026-12-31): the Odoo side is built and tested with a simulator (`industry360_chery_dms`, see
[DMS_MESSAGES.md](DMS_MESSAGES.md)): queue, exceptions, invoices, parts quantities, maintenance order references, customers and
vehicles received from the DMS. The connection to Chery is not built. The module makes no network request, and no API path,
field name or authentication scheme is assumed anywhere in the code.

Vehicle sales of every brand run in Odoo; maintenance and spare parts run in the DMS (GEMY, 2026-12-31). The older
"sales owned by DMS" flag (S-01) is no longer offered.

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
3. Hand each answer to `_i360_receive`; schedule the calls only after Tasneem approves the flows.
