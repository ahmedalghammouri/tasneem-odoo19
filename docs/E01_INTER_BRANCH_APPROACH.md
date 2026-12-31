# E-01: inter-branch vehicle transfers (option A)

Decision E-01 (owner): each branch is a child company of Tasneem Co. for Vehicle Trading
(Tasneem Co. - Al Khobar, Tasneem Co. - Al Ahsa). Option B (one company, branches as
warehouses) is kept unfinished in branch `e01-option-b-wip` / tag `e01-option-b`.

## Problem

Odoo 19 keeps a lot's cost per company (`stock.lot.standard_price` is company-dependent).
A plain two-step transfer from one branch company to another through a transit location
was valued at 0 in the receiving branch, so its customer invoice booked no COGS
(see tag `e01-option-a`, TC-CST-05 "KNOWN GAP").

## Approach: native Odoo Enterprise inter-company rules

An inter-branch transfer is an inter-company sale at cost:

1. The sending branch creates a sale order to the receiving branch's company partner,
   priced at the VIN's current cost in the sending branch, flagged `i360_internal_transfer`,
   with the VIN reserved as for any vehicle sale.
2. Confirming it creates the receiving branch's purchase order and receipt
   (`sale_purchase_inter_company_rules`, `sale_purchase_stock_inter_company_rules`).
3. Validating the delivery sends the vehicle to Odoo's "Inter-company transit" location and
   copies the VIN to the receiving branch's receipt. The vehicle becomes `incoming`, so it
   cannot be reserved or sold in either branch while in transit.
4. Posting the sending branch's invoice (Inter-Branch Sales journal) creates and posts the
   receiving branch's vendor bill (Inter-Branch Purchases journal) (`account_inter_company_rules`).
5. When the receiving branch validates its receipt, the vehicle is valued at the transfer price
   (its cost) and becomes `available` there.

No VAT is applied (fiscal position "Inter-Branch (outside the scope of VAT)", one taxable person).
Accounting assumptions are listed in `docs/FINANCE_REVIEW.md`, FR-05.

Our code (`industry360_tasneem_setup/models/inter_branch.py`, `stock.lot.action_i360_transfer_to_branch`)
only prices the order, reserves the VIN, validates the delivery with that VIN and posts the invoice.
`industry360_automotive` validates stock moves in their own company (so the lot cost lands in the
right branch) and sets vehicles sent to transit to `incoming`.

## Why native

The Enterprise modules already create the purchase order, receipt and vendor bill, value the
receipt at the purchase price and copy the serial number; no custom valuation code is needed.

## Source files checked (19.0, `D:\ODOO DEVELP\enterprise` and the odoo:19.0-20251208 image)

- `enterprise/sale_purchase_inter_company_rules/models/sale_order.py`: `_action_confirm` creates the
  purchase order in the company found from the customer partner; `_prepare_purchase_order_data`
  sets the fiscal position from the selling company's partner.
- `enterprise/sale_purchase_stock_inter_company_rules/models/stock_picking.py`: `button_validate`
  copies delivered move lines to the receipt; `_prepare_move_lines` keeps `lot_id` when the lot has
  no company (otherwise only `lot_name`).
- `enterprise/sale_purchase_stock_inter_company_rules/models/sale_order.py`: `_get_location_final`
  sends inter-company deliveries to the partner's customer location (inter-company transit).
- `enterprise/sale_purchase_stock_inter_company_rules/models/res_company.py`: warehouse, receipt type
  and `intercompany_sync_delivery_receipt`.
- `enterprise/account_inter_company_rules/models/account_move.py` and `res_company.py`:
  `_find_company_from_partner` (partner `parent_of`), bill creation in
  `intercompany_purchase_journal_id`, taxes recomputed through the fiscal position.
- `odoo/addons/account/models/partner.py`: `account.fiscal.position.map_tax` - a fiscal position
  without tax mappings removes all taxes.
- `odoo/addons/stock_account/models/stock_lot.py`, `stock_move.py`, `product.py`: lot valuation
  (`lot_valuated`, company-dependent `standard_price`, `_update_standard_price` in the active company).
- `odoo/orm/models.py`: `_check_company` / `_check_company_domain` - a lot must belong to the same
  company or to no company, hence vehicle lots without company.

## Tests

TC-CST-05 (cost and COGS across branches), TC-INV-03 (transfer through transit with the same VIN),
TC-INV-04 (VIN in transit cannot be reserved or sold in either branch), TC-SEC-02 (branch visibility).
