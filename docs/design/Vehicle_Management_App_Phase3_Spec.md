# Vehicle Management app («إدارة السيارات»): Phase 3 build spec (tag v0.8.0-local)

Received 2026-11-30 from the project coordinator; approved by GEMY (all phases, design delegated).
Test drives, vehicle interest on leads, app overview, interactive stock ageing.

## Rules
All Phase 2 rules apply: native-first; no core or vendor edits; synthetic demo data only; no taxes or
account choices; respect the DMS switch; EN and AR with RTL, and «السيارة / السيارات»; a test for each
item, and the full suite stays green.

## 1. CRM-02: test drives without overlap
- Demo car: a vehicle (stock.lot) flagged "Demo car" and kept in a Demo location in its branch. While
  flagged it cannot be reserved or sold. Removing the flag needs a Vehicle Manager.
- New model, Sales > Test Drives «تجارب القيادة»: demo car, customer, lead or deal; salesperson and
  branch; planned start and end; driving licence number and expiry plus an attachment; odometer and fuel
  level out and in; damage note and photos on return (photo type "Test drive").
- States: Booked → Out → Returned; a booking can also end as Cancelled or No-show.
- Rules: no overlapping bookings for the same demo car, enforced server-side with a row lock on the car
  (as RES-01), so two simultaneous saves cannot both succeed; licence expiry in the future before Out;
  only one drive per car Out at a time.
- Views: calendar by car and by salesperson (default), list, kanban of today's drives.
- Printed form EN and AR with customer and staff signatures; terms placeholder until Tasneem sends text.
- On Returned: follow-up activity for the salesperson; the drive shows in the lead's chatter.

## 2. CRM-01: vehicle interest and payment preference on leads
- Lead fields: vehicle interest (model, optional spec); payment preference (cash or finance); budget;
  has trade-in; preferred branch. Keep the standard duplicate alerts and lost reasons.
- Buttons: "Book Test Drive" (prefilled); "New Deal" (quotation for the chosen spec, suggests the
  available VINs of that spec in the preferred branch); "Trade-in Evaluation" (prefilled).
- Reports: leads by source, branch, consultant, model of interest and payment preference, plus
  conversion to deals.

## 3. App overview (home screen)
- Opening the app lands on an Overview client action (OWL), limited to the user's allowed branches; each
  tile opens its filtered list: available stock by model; reserved; ready for handover; deliveries this
  month; open deposits and deposits needing a decision; deals by stage; discount approvals pending; test
  drives today; trade-ins in evaluation; vehicles over 90 days in stock.
- All figures from one server method that respects record rules and multi-company; tested.
- Cost and margin figures only for Vehicle Managers.

## 4. Interactive stock ageing
- The ageing report becomes a pivot and graph by branch, model, spec and age bucket. Age in days from
  the first receipt into the company.
- Buckets are a setting; default 0–30, 31–60, 61–90, 91–180, over 180.
- Clicking a cell opens the vehicles in it. Cost tied up for Vehicle Managers only.
- Filters: new or used, on hold, demo cars.

## 5. Done means
- Tests: overlap refusal including two simultaneous saves; licence expiry; one drive Out per car; demo
  car cannot be reserved or sold; lead fields and buttons; VIN suggestions by spec and branch; overview
  figures per branch and per right; ageing days and buckets; multi-company isolation. Full suite green.
- Screenshots EN and AR on a new page: test drive calendar; booking form; overlap error; printed test
  drive form; lead with vehicle interest; Overview; ageing pivot.
- CHANGELOG entry and tag v0.8.0-local.
