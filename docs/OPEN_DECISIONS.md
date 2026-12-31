# Decisions

No decision is open in the build. The client adopted the standard on 2026-12-31: the values are in
`docs/STANDARD_VALUES.md`, the roles in `docs/ROLE_MATRIX.md`.

| ID | Decision | Adopted |
|----|----------|---------|
| S-01 | Who owns vehicle sales | Odoo. Repairs and spare parts run in the DMS. The old switch is hidden |
| E-01 | Branches | Child companies (option A) |
| DEC-11 | Reservation validity | Three days |
| DEC-13 | Invoice addressee of a financed sale | The party named in the approval |
| DEC-14 | Deposit refund or retention | Approved decision, then a draft document posted by Finance after a second person's approval |
| DEC-20 | Bank PO | Unique per company, required before the invoice |
| FR-01..08 | Finance points | `docs/FINANCE_REVIEW.md`, column "Adopted" |
