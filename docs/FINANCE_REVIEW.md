# Finance review list

Points recorded for review by Finance. Behaviour is unchanged until Finance decides.

| # | Topic | Current behaviour | Source |
|---|-------|-------------------|--------|
| FR-01 | Deposit journal entries | Deposits are standard customer payments created with the `force_payment_move` context, so every deposit gets a journal entry (receivable credit against the outstanding/bank account) even with `account_accountant` installed, where Odoo would otherwise create payments without an entry until bank reconciliation. | `industry360_automotive/models/sale_order.py` (`action_i360_register_deposit`) |
| FR-02 | Vehicle valuation | Vehicle category: costing AVCO, valuation "Perpetual (at invoicing)" (`real_time`), valuation by lot/serial (`lot_valuated`). In Odoo 19 stock moves post no journal entries; COGS is booked at invoicing. | `industry360_automotive` tests, `industry360_tasneem_setup` data |
| FR-03 | Landed cost after the sale | A landed cost validated after the vehicle is delivered raises the VIN's receipt value, so the Margin by VIN report includes it. Odoo 19 posts no COGS adjustment for it (the stock entry is only made for quantity still in stock), so GL COGS and the margin report differ by that amount until Finance decides the treatment. | TC-CST-03 |
| FR-04 | ZATCA gate | The ready-for-handover gate checks `edi_document_ids` (format `sa_zatca`, state `sent`) only when `l10n_sa_edi` is installed and the journal uses it. This branch is untested against a real `l10n_sa_edi` setup (no onboarding, no network calls to ZATCA in development). | `industry360_automotive/models/stock_lot.py` (`_i360_zatca_errors`) |
