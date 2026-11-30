# Changelog

Local tags only (nothing pushed). Synthetic data only. Test counts are the full suite on `tasneem_test`.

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
