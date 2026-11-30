# Changelog

Local tags only (nothing pushed). Synthetic data only. Test counts are the full suite on `tasneem_test`.

## v0.8.0-local (2026-11-30)
Vehicle Management Phase 3, new addon `industry360_vehicle_crm` (depends on the deals addon, crm, sale_crm).
- CRM-02 test drives: demo cars (Make Demo Car / End Demo Use, Vehicle Manager only) kept in a Demo
  Cars location per branch and refused for reservation and sale; Sales > Test Drives with states
  Booked, Out, Returned, Cancelled, No-show; overlapping bookings refused with a row lock on the car
  taken before the insert (two users at the same moment: one succeeds, tested with two connections);
  valid licence before Out; one drive Out per car; calendar by car and salesperson, list, today's
  kanban; return photos (photo type "Test drive"); printed form EN/AR with signatures and a terms
  placeholder; on return a follow-up activity and a note in the lead's chatter.
- CRM-01 leads: model and spec of interest, payment preference, budget, trade-in, preferred branch;
  Book Test Drive, New Deal (available VINs of the spec in the branch, oldest first, optional
  reservation) and Trade-in Evaluation; Reporting > Vehicle Leads (pivot, graph) with conversion to deals.
- Overview home screen (OWL client action, the app opens on it): available stock by model, reserved,
  ready, deliveries this month, open deposits and deposits needing a decision, deals by stage, discount
  approvals pending, test drives today, trade-ins in evaluation, over 90 days in stock; stock at cost for
  Vehicle Managers only. All figures from one server method with the user's rights and branches.
- Stock ageing: pivot and graph by branch, model, spec and age bucket, age from the first receipt into
  the branch, buckets in Settings (default 30,60,90,180), cost tied up for Vehicle Managers, filters new
  or used, on hold, demo cars; refreshed daily and when the buckets change.
- Demo: two demo cars, six test drives around today, vehicle interest on the five demo leads, five
  more vehicles available, demo receipts back-dated so every age bucket shows.
- Tests: 144 passed, 0 failed (9 new).

## v0.7.0-local (2026-11-30)
Vehicle Management Phase 2, new addon `industry360_vehicle_deals` (depends on the app; no core edits).
- Deals (Sales > Deals): kanban by stage computed from the existing states (Quotation, Reserved,
  Deposit Received, Financing Approved, Invoiced, Ready for Handover, Delivered; Cancelled by filter),
  cards with the vehicle photo, spec, VIN, customer, salesperson, branch, total, cash or finance, days in
  stage and a red marker with what blocks the next step. Deal form with the existing buttons, price
  breakdown and smart buttons. Reporting > Deals Pipeline (pivot, graph). Inter-branch transfers are
  not deals.
- SAL-01 discount approval: discount = any price below list price (line discount, lowered price,
  complimentary accessories at list value), in SR and %. Per-branch limits for the salesperson and the
  Vehicle Manager, General Manager group above; all 0 = every discount needs a Vehicle Manager (pending
  Tasneem). Confirm refused server-side; request, approve and reject with a reason; any change resets
  the approval. Reporting > Discounts with the approver.
- Accessories: Vehicle Accessories category; lines Fitted or Loose, Paid or Complimentary; delivered
  from the branch Accessories location; fitted accessories fill the vehicle's fitted-accessories list on
  delivery. The Phase 1 accessory tags were copied once into that list (the tags stay).
- Document and handover checklists (Configuration > Deal Checklists, draft seeds to be confirmed by
  Tasneem): item required/optional, attachment required, cash/finance/both; who and when. Ready for
  Handover blocked by missing required documents, Delivered blocked by open handover items; Vehicle
  Manager override with a reason, logged. Handover dealer fields (plate, Istimara, insurer, policy) on
  the handover, the vehicle and the printed record; warranty start = delivery date.
- Trade-ins (Sales > Trade-ins): condition checklist with photos; Draft, Evaluated, Approved, Accepted,
  Received, Rejected, Expired; Used Car Evaluator group, Vehicle Manager approval, General Manager above
  a threshold (0 = none). Received: used serial-tracked variant in Used Vehicles, lot in the branch Used
  Cars location at the approved value (Odoo's manual move value), draft vendor bill without taxes,
  nothing posted (FR-07). Used cars kept out of the new-vehicle screens; Vehicles > Used Cars.
- FNC-03: approved amount + down payment + deposits + trade-in = invoice total to the halala, else
  Ready for Handover is refused with each figure (manager override with reason). The pro forma of a
  financed deal shows the financed amount.
- DMS switch: confirm, invoice and handover actions hidden and refused on the deal.
- Phase 0 tests: the deal checklists are switched off in the Phase 0 gate tests; the report test of the
  handover record uses a manager override (its synthetic financing does not add up).
- Demo: four synthetic deals (A discount pending, B discount approved with a received trade-in, C
  documents missing, D FNC-03 mismatch), a trade-in in evaluation, accessory products, handover dealer
  fields and checklist on S00008.
- Tests: 135 passed, 0 failed (16 new).

## v0.6.2-local (2026-11-30)
Patch to the v0.6.1 deposits release.
- Demo data: the vehicle products get the company's default sales tax before any demo order is
  created, and the demo waits for the Saudi chart of accounts when it is installed in the same run
  as the setup module (it used to run first, so orders had no VAT and landed costs no journal).
  New test `industry360_tasneem_demo` TestDemoTaxes, run on a throwaway database created and dropped
  for the purpose (fresh install with demo data).
- tasneem_dev: no draft or sent demo order was without VAT; the confirmed or invoiced ones were left
  untouched (S00007, S00008, S00009 cancelled, S00011, S00012, S00013). A synthetic received deposit
  (DEP/AHS/2026/0002, 10,000) was added on the taxed quotation S00010 for screen D04.
- Pro forma: the deposit line reads "Less: deposit received" with the amount in the same format as
  the totals (no leading minus sign).
- Arabic printouts: the whole page, company header and footer included, follows the document
  language, in the HTML preview and in the PDF (body direction from the document language, a CSS rule
  in our report stylesheet, and the PDF header/footer direction taken from our document pages). No core
  layout template is overridden. Test RPT-03b.
- Tests: 119 passed, 0 failed, plus the demo test on the throwaway database.

## Earlier tags
- v0.6.1-local: deposits review fixes (12 items), demo marker out of notes, deposit screens retaken.
- v0.6.0-local: deposits as their own document in Vehicle Management.
- v0.5.1-local / v0.5.0-local: Vehicle Management app, Phase 1.
- v0.4.3-local, v0.4.2-local, v0.4.1-local, v0.4-local: manual review and display fixes, reserve wizard,
  repair and helpdesk.
- v0.3-local: branch journals, cash/bank, analytic. v0.2-local: migration toolkit, branch transfer,
  UAT, Arabic guides. v0.1-local: Tasneem setup (option A), reports, DMS skeleton.
