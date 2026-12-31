# DMS messages accepted by Odoo

`industry360_chery_dms` receives every message through one method, whatever the transport (webhook, polling, simulator):

```python
env['industry360.dms.message']._i360_receive(message_type, payload, external_ref)   # queue
env['industry360.dms.message']._cron_process()                                      # every 5 minutes
```

`external_ref` is the unique reference of the message. The keys below are Industry360's own. Chery's field names are not known
yet: their future connector only translates Chery's answer into these keys. Dates are ISO 8601; without an offset they are read
as UTC. **Bold** keys are required.

| Type | Interface | Keys |
|---|---|---|
| `customer` | IF-01 | **dms_customer_id**, name, name_ar, mobile, email, national_id, cr_number, vat_number, is_company, street, district, city, postal_code, building_no, additional_no, country, status (active, inactive, merged), merged_into, odoo_customer_id |
| `stock` | IF-02 | **part_no**, **warehouse**, **quantity** (the new balance, not the change), **timestamp**, description, uom, retail_price, replaced_by |
| `stock_balance` | IF-02 | **warehouse**, **timestamp**, **lines** (part_no, quantity, description, uom, retail_price) |
| `order` | IF-03 | **order_no**, **branch**, **vin**, **customer**, **pay_type** (customer, warranty, internal), **status**, **timestamp**, order_type, mileage, date_open, date_close |
| `invoice` | IF-04 | **invoice_no**, **invoice_date**, **document_type** (invoice, credit_note, debit_note), **pay_type**, **branch**, **customer**, **lines**, **amount_untaxed**, **amount_total**, vin, mileage, order_no; for notes also **original_invoice_no**, **reason**, zatca_reason |
| `invoice` line | | **type** (part, labour), **description**, **quantity**, **unit_price**, **vat_rate**, **vat_amount**, discount_percent, part_no |
| `vehicle` | IF-05 | **vin**, dms_vehicle_id, brand, model, model_year, plate, color, owner, warranty_start, warranty_end, warranty_km, timestamp |

`customer` inside an order or invoice, and `owner`, take the customer keys.

## Rules
- The same reference twice is counted and not processed again. The same invoice number under another reference is rejected.
- An older order status, quantity or vehicle never overwrites a newer one.
- Customers are matched by the DMS number, the Odoo number, then ID, commercial registration, VAT number and mobile. Several
  matches wait for a person. Values already in Odoo are completed, never overwritten.
- An order or invoice of an unknown customer, vehicle or order waits, and goes on by itself once the record arrives.
- An invoice is posted only when the VAT of each line and both totals equal the DMS within the branch tolerance (0 by default).
- Technical errors are retried after 5, 30, 120 and 480 minutes, then assigned to the person responsible.

## Settings per branch (Settings > Vehicle Management)
Branch code, parts and labour revenue accounts (required, from the accountant), journal, tolerance (D-10), automatic posting,
customers created from invoices, and the people responsible. DMS warehouses and status codes: Configuration > Brands and
Chery DMS.

## Not built
- The connection to Chery (address, authentication, field names) and anything Odoo sends to the DMS: customers changed in Odoo
  (IF-01), vehicles (IF-05) and the legal invoice status (IF-06). They need Chery's API documentation, and D-03, D-09 and D-17.
- Cost of parts and warranty accounting (D-06, D-07), and payments collected at the DMS counter (D-08).
- The ZATCA reason of a credit note is set only when the message carries `zatca_reason`; otherwise finance chooses it before
  sending the note to ZATCA.
