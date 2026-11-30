# Vehicle Management app («إدارة السيارات»): Phase 2 build spec (tag v0.7.0-local)

Received 2026-11-30 from the project coordinator; approved by GEMY (all phases, design delegated).
Deals, discount approval, accessories, document and handover checklists, trade-ins, financing check.

## Rules
- Native-first: a deal is a `sale.order`, a vehicle is a `stock.lot`. No second deal or vehicle table.
  Do not change costing, ZATCA, or the existing VIN, reservation and deposit controls.
- Build in `industry360_vehicle_management` or a new addon depending on it. No core or vendor edits.
- Synthetic demo data only, in the demo module.
- Do not create taxes or choose any tax or account treatment; settings that need the accountant stay
  empty or neutral and are marked "pending the accountant (FR-xx)".
- Respect "Vehicle sales via DMS": when on, hide the deal actions that confirm, invoice or deliver.
- Every screen EN and AR, RTL, ar.po complete, «السيارة / السيارات» (never «المركبة»).
- A test per item; full suite green; tag v0.7.0-local.

## 1. Deals screen
- Sales > Deals («الصفقات»): app action on `sale.order` with a vehicle line.
- Kanban stages computed from existing states (no new stage field): Quotation, Reserved, Deposit Received,
  Financing Approved, Invoiced, Ready for Handover, Delivered; Cancelled filter.
- Card: main vehicle photo, model and spec, VIN, customer, salesperson, branch, total, cash or finance,
  days in the current stage; red marker when something blocks the next step (approval pending, missing
  document, financing mismatch).
- Deal form (the app's own view; the Sales form stays): stage bar and existing buttons (Reserve, Register
  Deposit, Print Pro Forma, Create Invoice, Handover); summary panel (vehicle photo and spec, customer,
  payment type with provider and approved amount); price breakdown (list price, discount, accessories with
  complimentary shown as discount, trade-in allowance, VAT as computed by Odoo, total, deposits received,
  financed amount, balance due); smart buttons Reservation, Deposits, Financing, Trade-in, Invoices,
  Handover, Documents.
- Report: pipeline by branch, salesperson and stage (pivot, graph).

## 2. SAL-01: discount approval
- Discount = any price below list price (line discount, lowered unit price, complimentary accessories at
  sale value); per deal in SR and % of list price.
- Per-company settings: salesperson limit and Vehicle Manager limit (% and SR); above the manager limit a
  General Manager group. Until Tasneem gives values every discount needs Vehicle Manager approval
  ("pending Tasneem").
- Confirming above the user's limit is refused server-side in `action_confirm`.
- "Request Discount Approval" creates an activity for the right approver; Approve and Reject need a reason;
  amount, approver and time recorded; any later change to price, discount or accessories resets it.
- Report: discounts by branch and salesperson, with the approver.

## 3. Accessories (INV-05, SAL-01)
- Products in an Accessories category, delivered from the branch Accessories location.
- Accessory lines: Fitted or Loose; Paid or Complimentary (complimentary counts toward the discount).
- On delivery, fitted accessories fill the vehicle's fitted-accessories list (lines; migrate Phase 1 data).
- Handover checklist item "Fitted accessories checked" lists them.

## 4. Document and handover checklists (HND-01, HND-02, FNC-02, PDI-01)
- Configurable templates (Configuration > Checklists): documents, handover. Item: name EN/AR, required or
  optional, attachment/photo required, applies to cash, finance or both.
- Draft seeds ("draft, to be confirmed by Tasneem"): documents (ID/Iqama copy, driving licence, signed
  sales agreement, finance: approval letter or payment notice and down-payment proof, insurance policy);
  handover (exterior and interior walkaround with photos, fitted accessories checked, spare tyre and tools,
  owner's manual and service booklet, keys handed over (count), fuel level, warranty and first service
  explained).
- On the deal each item shows who, when, attachment/photo.
- Ready for Handover blocked until required document items are done; Delivered blocked until required
  handover items are done; Vehicle Manager override with reason, logged (HND-01).
- Handover dealer fields: plate; Istimara number and expiry; insurer; policy number and expiry; odometer
  at delivery; keys count. Warranty start = delivery date. Shown on the vehicle (History) and the printed
  handover record.

## 5. Trade-ins and used cars
- Sales > Trade-ins «سيارات الاستبدال»: customer and deal; make, model, year, colour (free text); VIN,
  odometer, Istimara; condition checklist with photos; evaluator, offered value, validity.
- States Draft → Evaluated → Approved (manager) → Accepted (customer) → Received; Rejected; Expired.
  Value changes only before approval.
- Rights: Used Car Evaluator group evaluates; Vehicle Manager approves; above a configurable amount (empty
  by default = no second level) the General Manager approves.
- Accepted: allowance reduces the customer balance on the deal.
- Received: used vehicle as a serial-tracked variant in a Used Vehicles category; lot received into a
  Used Cars location per branch at the approved value; draft vendor bill to the customer for the
  allowance, no taxes; nothing posts automatically. Accounting: FR-07 (trade-in accounting and used-car
  VAT), pending the accountant.
- Used cars kept out of the new-vehicle kanban; Vehicles > Used Cars with the same gallery and form.
  A deal selling a used car shows "Used car tax treatment pending the accountant" until FR-07.

## 6. FNC-03: financing matched to the invoice
- Financed deal: provider approved amount + customer down payment + deposits applied + trade-in allowance
  = invoice total, to the halala. A mismatch blocks Ready for Handover (each figure and the difference
  shown); Vehicle Manager override with reason, logged.
- Bank pro forma shows the financed amount: total minus deposits, trade-in and down payment.

## 7. Done means
- Tests: stages; discount measurement (line discount, lowered price, complimentary accessory); approval
  levels and reset; confirm refused without approval; accessories fill the fitted list and migration;
  checklist blocking and override; warranty start date; trade-in states and rights; intake (used product,
  lot, receipt at value, draft bill without tax); used cars out of the new-vehicle kanban; FNC-03 match,
  mismatch, override; DMS switch hides deal actions; multi-company isolation.
- Screenshots EN and AR (new page): deals kanban; deal form with price breakdown; discount approval
  request and approval; accessory lines; document checklist blocking readiness; handover checklist with
  photos and dealer fields; trade-in evaluation; trade-in intake into used stock; FNC-03 mismatch; bank
  pro forma with financed amount.
- CHANGELOG entry, tag v0.7.0-local, list of what is left for Tasneem or the accountant.
