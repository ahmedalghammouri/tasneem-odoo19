# Open decisions

| ID | Topic | Current state in the build | Action once decided |
|----|-------|----------------------------|---------------------|
| S-01 | Who owns customer vehicle sales: the Chery DMS or Odoo | **Two switches exist and both work independently.** (1) Company setting `dms_owns_vehicle_sales` in `industry360_automotive` (Inventory > Settings > Vehicles), with the per-order "Standalone Sales Channel" exception set by a Vehicle Manager. (2) Per-brand flag "Sales Owned by DMS" in `industry360_chery_dms` (Inventory > Vehicles > Chery DMS > Vehicle Brands), with no exception except inter-branch transfers. | **Keep only one** once Tasneem decides S-01 (company-wide or per brand), remove the other and its tests, and update the UAT scripts. |
| E-01 | Branches as child companies (option A) or warehouses in one company (option B) | Option A chosen by the owner for the development build; option B kept in tag `e01-option-b`. Client confirmation pending. | Confirm with the client. |
| DEC-11 | Reservation validity | 3 days (company setting `reservation_days`). | Confirm the default. |
| DEC-13 | Invoice addressee in financed sales | Customer. | Confirm. |
| DEC-14 | Deposit refund/retain | Decision and approver recorded; no payment created. | Confirm. |
| DEC-20 | Bank PO uniqueness | Unique per company. | Confirm. |
| FR-01..05 | Finance review points | See `docs/FINANCE_REVIEW.md`. | Accountant approval. |
