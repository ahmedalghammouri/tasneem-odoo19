# Vehicle Management app («إدارة السيارات»): Phase 4 build spec (tag v0.9.0-local)

Received 2026-11-30 from the project coordinator; approved by GEMY (all phases, design delegated).
Finance and HR gaps: PUR-04, FIN-08, FIN-10, HR-02, HR-06, PAY-05.

## Rules
All Phase 2 rules apply. In addition: every account, asset model, depreciation value or rate stays empty
and is marked "pending the accountant"; any action that needs one of these is refused until it is set.

## 1. PUR-04: supplier down payment
- Button on a vehicle purchase order "Register Supplier Prepayment": a standard outbound vendor payment,
  linked to the PO, against the vendor's payable account, in the company's own bank journal; Odoo's own
  mechanism, no new accounting treatment.
- On the PO: the prepayments, total paid and balance.
- When the vendor bill for the PO is posted, the prepayment reconciles with it automatically (as deposits
  apply to customer invoices).
- Rights: a purchase user prepares, an accountant posts.
- Report: open supplier prepayments by supplier and branch, with their age.
- Tests: PO link, auto-reconcile, partial bill, rights, multi-company.

## 2. FIN-08: demo car to company-use asset
- "Move to Company Use" on the vehicle form (Vehicle Managers and accountants): moves the VIN from
  saleable stock to a "Company Use" location per branch; creates a draft account.asset at the vehicle's
  cost with the asset model from the settings; the model is empty by default and the action is refused
  until the accountant sets it.
- While in company use the vehicle cannot be reserved or sold.
- "Return to Stock for Sale" needs a reason and a Vehicle Manager: moves the vehicle back, creates an
  activity for the accountant to handle the asset in standard Odoo, posts nothing automatically.
- Tests: refusal without a model; the move and draft asset at cost; the sale block; the return with its
  activity.

## 3. FIN-10: month-end close checklist
- New model: a close checklist per company and month; each task has a responsible person, done by and on,
  an evidence attachment and a note.
- Seeded tasks ("draft, to be confirmed by the accountant"): bank reconciliation per branch journal; open
  deposits and deposits needing a decision; landed costs posted for every received VIN; vehicles in
  transit between branches; VIN valuation against the stock account; open supplier prepayments; payroll
  posted; VAT return draft prepared; lock date set.
- Live figures with links: unreconciled bank lines; open deposits; in-transit VINs; received VINs without
  landed cost; difference between VIN valuation and the stock account.
- "Close Month" for the finance manager only; refused while any required task is open; sets the lock
  date through the standard setting.
- Tests: generation, live counts, refusal, lock date, rights.

## 4. HR-02 Recruitment and HR-06 Appraisals
- Confirm hr_recruitment and hr_appraisal are in the local Enterprise checkout, then install them.
- Synthetic setup: draft job positions per branch (sales consultant, vehicle cashier, PDI inspector,
  service advisor); default recruitment stages; one draft appraisal template. No real people; check the
  Arabic labels.
- Rights: branch HR sees its own branch only.
- Tests: clean install with the full suite; branch isolation.

## 5. PAY-05: commission input
- Payslip input type "Sales Commission" on the Saudi payroll structure; structure only, no rate or formula.
- Report: delivered deals per salesperson per month with count, total and discount given; calculates
  nothing.
- Tests: the input type exists on the structure; report figures match the delivered deals.

## 6. Done means
- Tests for each item, full suite green.
- Screenshots EN and AR on a new page: PO with prepayment; reconciled bill; move to company use with the
  draft asset; close checklist with live figures; close refused; Recruitment and Appraisals in Arabic;
  commission report.
- CHANGELOG entry and tag v0.9.0-local.
- A list of every account, model and value still waiting for the accountant or Tasneem.
