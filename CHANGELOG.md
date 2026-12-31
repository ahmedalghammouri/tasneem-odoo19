# Changelog

Pushed to the private GitHub repository since 2026-12-23. Synthetic data only. Test counts are the full suite on `tasneem_test`.

## v0.11.1 (2026-12-31)
Found while the user manual was photographed on Enterprise.
- The Accountant and Finance Manager roles can post the bill and the invoice of a vehicle, open vehicles and deals, and
  record landed costs (Accounting > Accounting > Landed Costs). They move no stock and change no vehicle. The Finance
  Manager also has the accountant's menus, so the approvals, the period lock and the month close are within reach.
- "Stock at cost" and the stock ages are current as soon as a vehicle moves.
- The customer invoice of a vehicle books the cost of its own VIN as cost of sales. Odoo books the average cost of the
  variant, which is wrong when two cars of one variant were bought at different prices.
- Month close: the VIN valuation task shows only the unexplained difference, and lists what timing explains.
- An invoice between branches is not reset to draft while the other branch still has its bill; Odoo would create a
  second bill.
- A credit note takes back a landed cost that arrived after the invoice of the vehicle.
- The entry of a landed cost is posted in the branch of the cost.
- The bill of a traded-in car goes to the stock account, not to the cost of sales.

## v0.11.0 (2026-12-31)
Gap closure, second batch: the partial items are completed with the standard (Blueprint proposal, Odoo standard or the
published Saudi rules). Every value stays editable.
- A quotation reserves its vehicle for three days (two in 0.10.0). An update moves both databases to three; reservations
  already running keep their date.
- Dashboards rebuilt in OWL and QWeb with Odoo's own Chart.js; the Website app is not used. One screen with tabs: Overview
  (opens with the app and from the menu), Management, Sales, Leads, Stock, Maintenance and Parts, Finance, HR. Tabs follow
  the user's rights. Change against the previous period, targets, monthly charts, dark mode, phone layout.
- New `industry360_finance_controls`: vendor payments, refunds, credit notes and manual entries are approved by a second
  person (one setting each); periods are locked and reopened with a reason and a log; the cost of a vehicle that arrives
  after its sale moves to cost of sales; landed cost by vehicle report.
- New `industry360_hr_controls`: employee documents with expiry alerts, approved vacancies before hiring, attendance
  corrections and CSV import, monthly payroll inputs with exceptions, annual leave accrual (21 then 30 days), offboarding
  with clearance and an end-of-service award by articles 80 to 88.
- New `industry360_tasneem_standards`: the adopted standard values, applied once and never over a user's change
  (docs/STANDARD_VALUES.md), and 11 job roles (docs/ROLE_MATRIX.md). Longest leave per type by the labour law.
- Payroll: payslips need the closed monthly inputs and are validated by a second person. Overtime (article 107), absence,
  adjustments, commission, the approved award and unused leave are lines of the payslip. GOSI ceiling of 45,000 SAR and
  the rates of the new system; the company share now posts to the right side. Payroll variance between months.
- Month close: 17 tasks with live figures, a note on every exception, review by a second person, reopening with a reason.
- Import Opening Data: customers, vendors, employees and opening balances, with a check that keeps nothing.
- Used cars: VAT on the full price is the default; the profit margin method needs a registration with ZATCA.
- Acceptance scripts rewritten for the 11 areas of the Blueprint.
- D-04 The final invoice of a financed deal goes to the customer or the finance provider, as the approval says.
- D-19 One offer per deal; a second one needs the General Manager. A discount is settled before the quotation is sent.
- T-206 A quotation signed online is filed as the signed sales agreement on the deal.
- The conditions printed on the forms are records per form and branch, in Arabic and English.

## v0.10.0 (2026-12-31)
Final Blueprint controls, first batch of the gap closure plan (T-2xx). Scope rule set by GEMY on 2026-12-31: everything
about vehicles runs in Odoo; repairs and spare parts run in the DMS.
- T-201 Issuing a vehicle quotation (sent, or marked as issued) reserves its VIN for two days; a quotation without a VIN is
  not issued; choosing another VIN moves the reservation. The default validity went from 3 to 2 days.
- T-202 One open quotation per customer and vehicle, across branches (a Vehicle Manager can allow a second one with a
  reason). Every change after issuing is kept as a numbered version; the version is on the printed quotation.
- T-203 No duplicate customers: phone (any format), national ID or Iqama, commercial registration and VAT number are
  checked, and the message opens the existing record. A Vehicle Manager can keep a duplicate with a reason. Also on leads.
- T-204 Price lists, coupons and promotions are enabled. A discount is measured against the price list of the deal, and
  Odoo's whole-order discount line now counts (it escaped the approval before).
- T-205 A confirmed deal is locked; only a Vehicle Manager unlocks it.
- T-207 A financed sale is invoiced only with its Bank PO number, which is on the quotation and invoice. Bank Deals shows
  the invoice and what is still to collect.
- T-209 Cancelling an issued deal needs a reason and the approval of a Vehicle Manager.
- T-210 Return requests (refund or exchange): a delivered vehicle is received back only with an approved request, which is
  closed after the receipt and the credit note (and the new deal of an exchange).
- T-211 The outcome of a test drive is required; report Test Drive Outcomes.
- T-212 Handover appointment and calendar.
- T-220 A vehicle received from a supplier is on hold until its receipt inspection passes; defects need a note, notify
  the branch's Vehicle Manager and keep it on hold. Vehicles already in stock are not affected.
- T-221 Shipment details on purchase orders (vessel, bill of lading, containers, port dates) and Vehicles on the Way.
- T-223 A vendor bill that differs from its order in price or quantity needs the approval of a purchase manager.
- T-250 Hidden for the first go-live: trade-ins and used cars, repair orders in Odoo, and the "vehicle sales in the DMS" switch. The first two
  return from Settings > Vehicle Management.
- T-301 to T-307, T-309, T-310 DMS link, Odoo side (`industry360_chery_dms` 19.0.1.0.0): maintenance and spare parts invoices
  and credit notes received once, compared with the DMS and posted without stock moves; parts quantities set equal to the DMS
  in locked locations with a daily reconciliation; read-only maintenance orders; customers and vehicles received; a queue with
  retries and exceptions; a simulator for test databases. Off by default. No connection to Chery yet: see
  docs/DMS_MESSAGES.md. What Odoo would send to the DMS is not built.
- T-213 An overdue follow-up on a lead, a vehicle quotation or a test drive goes to the branch's Vehicle Manager once,
  after the days set in Settings (1 by default, 0 = off). Connecting the social platforms is not part of this (D-21).
- T-314 Dashboards menu: Sales, Leads and Stock, by branch and period, every figure opens its records. Monthly targets per
  branch or salesperson (Configuration > Sales Targets). A sale counts at its posted invoice (D-13, proposed); first response time of leads, conversion, lost reasons.
- T-316 A fourth dashboard, Maintenance and Parts, as received from the DMS: orders by status and payer, invoices and
  collection, parts balances and messages that need attention.
- T-317 Vehicle Profitability (was Margin by VIN): model, branch, salesperson and month; accessories sold and their stock
  cost, discounts on the whole order, and the profit of the deal. Management report only: accounting entries are unchanged.
- Fixed: a sold vehicle of the opening stock showed no cost in this report; it now takes the value of its delivery.
- Fixed: a Vehicle Manager without accounting rights could not cancel a deal.
- The controls of T-201, T-207, T-220 and T-223 can each be switched off per company in Settings.
- Upgrade: `-u industry360_automotive`. New Odoo dependency: `sale_loyalty` (standard).

## VPS trial: second database without records (2026-12-30)
- Optional second Odoo on its own subdomain (`CLEAN_DOMAIN`, database `tasneem_clean`): the same addons and settings
  as the demo, without vehicles, customers, invoices or other transactions. The demo database is not touched.
- Odoo starts only for a database that init-db.sh finished, so it can no longer create an empty one by itself.

## VPS trial deployment (2026-12-23)
- `docker-compose.hostinger.yml`, `deploy/hostinger/` and `.env.hostinger.example`: a separate trial stack for the
  Hostinger VPS behind Traefik, with its own new database and fresh synthetic demo data. No addon code changed.
- Checked on the laptop behind a local Traefik: creation from zero, login, PDF, websocket, addon update.

## v0.9.0-local (2026-12-06)
Phase 4, new addon `industry360_finance_hr` (finance and HR gaps). No screenshots (on GEMY's instruction,
the screen pass comes after all phases).
- PUR-04 supplier prepayment: "Register Supplier Prepayment" on a confirmed PO prepares a draft outbound
  vendor payment in the branch's own bank journal, linked to the PO (purchase user); only an accountant
  posts it. The PO shows prepaid, not yet applied and balance; posting a bill of the PO reconciles the
  prepayment with it (a partial bill takes what it needs, the rest stays open). Purchase > Reporting >
  Supplier Prepayments (by supplier and branch, open part, age).
- FIN-08 company use: "Move to Company Use" (Vehicle Manager or accountant) moves the VIN to the branch
  Company Use location (outside saleable stock) and prepares a draft asset at the VIN's value with the
  asset model of the settings; refused while that model is empty (pending the accountant). A vehicle in
  company use cannot be reserved or sold. "Return to Stock for Sale" (Vehicle Manager, reason) moves it
  back and gives the accountant a To-Do on the asset, in the accountant's language. Nothing is posted.
- FIN-10 month-end close (Accounting > Month-end Close): one checklist per company and month with nine
  seeded tasks (draft, to be confirmed by the accountant; Arabic and English), responsible, done by/on,
  evidence and note; live figures with a link to their list (unreconciled bank lines, open deposits, VINs
  in transit, received VINs without landed cost, VIN valuation against the stock account, open supplier
  prepayments). Close Month: finance manager only, refused while required tasks are open, sets the global
  lock date.
- HR-02 / HR-06: Recruitment and Appraisals installed (both in the local Enterprise checkout); branch
  isolation by Odoo's company rules. Demo (tasneem_dev): four draft job positions per branch in English
  and Arabic, one draft appraisal template.
- PAY-05: payslip input type "Sales Commission" on the Saudi structure (no rate, no formula) and Vehicle
  Management > Reporting > Delivered Deals per Salesperson (count, total, discount; calculates nothing).
- Demo (tasneem_dev only): two prepaid POs (one billed and reconciled), a DEMO asset model marked "not for
  production" with one company-use vehicle, this month's close checklist.
- Fresh install fixes found by the clean-install check: the branch helpdesk teams are now created after the
  branch companies exist (setup hook); the demo completes the deal checklists, attaches a synthetic licence
  copy and picks vehicles that are available in the branch (one demo vehicle is still in transit on a
  fresh install).
- Tests: 6 new. Clean install of all modules without demo on a throwaway database: 155 passed, 0 failed.
  Clean install with demo data also succeeds. Running the tests on the demo database fails one cost test
  (TC-CST-05, demo receipts of the same spec change the average cost); tests are meant for a database
  without demo data. Throwaway databases dropped.

## v0.8.1-local (2026-12-01)
Patch: the coordinator's review of the Phase 2 and 3 screens (17 items).
- Years shown without thousands separators (trade-in year in list, form and deal).
- To-Dos (discount and trade-in approval, test drive follow-up) are written in the assignee's language,
  with amounts formatted with grouping and currency and the approval level translated; chatter amounts
  formatted too.
- Arabic: seeded trade-in condition items translatable; "Bank PO" label «رقم أمر شراء البنك»; handovers
  numbered per branch (HND/KHB/2026/0001); the last age bucket reads "Over 180" / «أكثر من 180»;
  every new term translated. Demo (tasneem_dev only): the chatter of the demo records was rewritten in
  Arabic from the modules' own translations; English text typed as data (a damage note) stays as typed.
- Handover: the v0.4 document check boxes are handover checklist items now (values migrated); the old
  boxes and the free-text accessories are hidden from the form and the printed record, kept in the
  database. The Phase 1 accessory tags are hidden; fitted-accessory lines are the source.
- Lists and cards: compact checklists (required as an icon, files as a paperclip count opening a small
  window, done by and date in one column), wider product column on deal lines and the VIN only on
  vehicle lines, deal cards with the customer on its own line, the salesperson as an avatar and the branch
  for multi-branch users only; photo fallback ends with a neutral car silhouette.
- Checklist items that do not apply to the deal's payment type are hidden. Confirm is hidden while a
  discount approval is pending (the server check stays).
- Financed pro forma: one block (total, less deposits, less trade-in, less down payment, financed amount);
  cash deals keep the deposit and balance block.
- Used cars: no sale price after intake, "Price not set" on card and form, a Vehicle Manager sets it on
  the vehicle; a deal for an unpriced used car cannot be confirmed.
- Overview: deliveries this month counted by the deal's branch with the month in the user's time zone
  (handovers had no stored branch).
- Test drives: licence copy required before Out; a duplicate gets a new number; calendar events show the
  model and the customer.
- Tests: the Phase 0 gate tests run with the deal checklists on (completed in their setup); the handover
  report test's financing adds up, so it needs no override. FR-06, FR-07 and FR-08 (VAT on complimentary
  accessories) added to docs/FINANCE_REVIEW.md; deals with complimentary accessories show an FR-08 note.
- Tests: 149 passed, 0 failed.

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
