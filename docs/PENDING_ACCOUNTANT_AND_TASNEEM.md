# Waiting on the accountant or Tasneem (after v0.9.0-local)

Every value below is empty or neutral in the code and in a clean install. On tasneem_dev only, some carry
DEMO values marked as synthetic so the screens can be shown.

## Accountant

| Ref | What is needed | Where | Until then |
|-----|----------------|-------|------------|
| FR-01..05 | Finance review points (deposit entries, vehicle valuation, landed cost after sale, ZATCA gate, inter-branch transfers) | docs/FINANCE_REVIEW.md | Behaviour as documented there |
| FR-06 | Deposit accounting mode (advance payment or down-payment tax invoice) and the retained deposits account | Vehicle Management > Settings | Mode A on dev; retained account empty in a clean install |
| FR-07 | Trade-in accounting and used-car VAT | Settings: "Used-car Tax Treatment Confirmed" | Draft vendor bill without taxes, nothing posted; deals selling a used car show a warning |
| FR-08 | VAT on complimentary accessories (free items given with a car) | docs/FINANCE_REVIEW.md | Complimentary line at 100% discount, taxable amount 0; deals show a note |
| FIN-08 | Asset model (accounts, journal, method, duration) for company-use vehicles | Settings: "Company-use Vehicle Asset Model" | "Move to Company Use" is refused (dev has a DEMO model) |
| FIN-10 | Confirm or change the nine month-end tasks; which are required | Accounting > Month-end Close | Seeded as draft |
| FIN-10 | VIN valuation against the stock account: which accounts; in Odoo 19 stock moves post no entries (FR-02), so the live difference equals the whole VIN valuation until the treatment is decided | Close task "VIN valuation agreed with the stock account" | Figure shown, no conclusion drawn |
| PUR-04 | Confirm the prepayment uses the vendor's payable account (Odoo's standard) and which bank journal per branch | Purchase order button | First bank journal of the branch |
| PAY-05 | Commission rule or rate and how it maps to the GL | Saudi payroll structure, input "Sales Commission" | Input type only; amounts entered by hand |

## Tasneem

| Ref | What is needed | Where | Until then |
|-----|----------------|-------|------------|
| SAL-01 | Discount limits: salesperson and Vehicle Manager (% and SR) | Settings > Deals | 0 = every discount needs a Vehicle Manager |
| Trade-ins | General Manager threshold; offer validity (days) | Settings > Deals | No second level; 7 days |
| HND-01/02 | Confirm the document and handover checklist items | Configuration > Deal Checklists | Seeded as draft |
| CRM-02 | Test drive terms text | Printed test drive form | Placeholder |
| Ageing | Age buckets | Settings | 30, 60, 90, 180 |
| HR-02 | Real job positions per branch | Recruitment | Draft synthetic positions on dev only |
| HR-06 | Appraisal template content | Appraisals | One draft synthetic template on dev only |
| Pricing | Sale price of each used car after intake (Vehicle Manager) | Vehicle form | "Price not set"; the deal cannot be confirmed |
