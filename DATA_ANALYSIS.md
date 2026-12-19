# AI Accountant — Phase 1 Dataset & Requirements Analysis

Source file inspected: `data/Restaurant_chain_dummy_data_Sep-Nov_2026.xlsx` (your downloaded copy).
Everything below comes from running pandas/openpyxl directly against this file — no column name, value, or relationship here is assumed. Where something could not be verified from the data, it is called out explicitly in the Uncertainties section rather than guessed.

---

## 1. Worksheet inventory

| # | Sheet | Rows (data, excl. header) | Cols | Type |
|---|---|---|---|---|
| 1 | Readme | 10 lines of prose | 1 | Narrative, not data |
| 2 | Summary | 44 lines, 5 stacked mini-tables | 5 | Pre-computed report, not a single table |
| 3 | Outlets | 9 | 12 | Master data |
| 4 | Daily sales | 2,946 | 20 | Transaction fact table |
| 5 | Catering invoices | 34 | 18 | Transaction fact table |
| 6 | Aggregator payouts | 208 | 19 | Settlement fact table |
| 7 | Vendors | 100 | 12 | Master data |
| 8 | Purchase invoices | 150 | 19 | Transaction fact table |
| 9 | Vendor payables | 51 (header starts row 3, not row 1) | 13 | Pre-aggregated report, as of 30 Nov 2026 |
| 10 | Petty cash | 218 | 7 | Transaction fact table |
| 11 | Cash-UPI variance | 159 | 11 | Daily reconciliation table |
| 12 | Bank accounts | 4 | 8 | Master data |
| 13 | Bank statement | 2,087 | 7 | Transaction fact table |

**Readme** describes the data pack narratively (period: 1 Sep–30 Nov 2026; 8 outlets + a central kitchen + staff canteen in Bengaluru; amounts in INR; explicitly says to expect untidiness). **Summary** is not a single table — it's four stacked mini-reports (net sales by outlet, net sales by channel, purchases by location, open balances as of 30 Nov) with blank separator rows between them. Both were read raw, not force-fit into a dataframe.

**Vendor payables** has an irregular header: row 1 is `As of: 30 Nov 2026`, row 2 is blank, the real header starts on row 3. Any ingestion code must account for this explicitly rather than assume `header=0`.

---

## 2. Column descriptions

### Outlets (master)
`Outlet code`, `Outlet` (name), `Address`, `Format` (Casual dining / QSR / Takeaway+delivery / Central kitchen+staff canteen), `Seats`, `Swiggy restaurant ID`, `Zomato restaurant ID`, `UPI MID`, `Card MID`, `Outlet manager`, `Cashiers`, `POS` (system name). 9 rows = 8 physical outlets (BLR01–BLR08) + 1 row `CK` = Central Kitchen, whose `Format` combines "Central kitchen + staff canteen." Seats/Swiggy ID/Zomato ID/UPI MID/Card MID/Cashiers/POS are null for the `CK` row — legitimately blank, since a central kitchen doesn't take dine-in or aggregator orders, not a data gap.

### Daily sales (fact)
`Date`, `Day`, `Month`, `Outlet code`, `Outlet`, `Channel` (Dine-in / Takeaway / Swiggy / Zomato / Catering), `Orders`, `Gross sales`, `Discounts`, `Loyalty redeemed`, `Net sales`, `GST @5%`, `Total billed`, `Cash`, `UPI`, `Card`, `Collected by aggregator / on credit`, `Aggregator commission`, `GST on commission`, `Penalties`. No nulls anywhere in this sheet. Row-level check: `Cash + UPI + Card + Collected by aggregator/on credit` equals `Total billed` exactly (within ₹1) for all 2,946 rows — this sheet's payment-channel breakdown is internally consistent.

### Catering invoices (fact)
`Invoice no`, `Invoice date`, `Event date`, `Client`, `Billed by outlet`, `Pax`, `Rate per plate`, `Gross`, `Discount`, `Net`, `GST @5%`, `Invoice total`, `Credit days`, `Due date`, `Amount received`, `Received on`, `Balance`, `Status`. `Received on` is null for 16 of 34 rows — these are the invoices not yet (fully) paid, consistent with their `Balance`/`Status` values, not a data defect.

### Aggregator payouts (fact)
`Settlement ID`, `Aggregator` (Swiggy/Zomato), `Restaurant ID`, `Period from`, `Period to`, `Orders`, `Net order value`, `Commission`, `GST on commission (18%)`, `Penalties`, `Ads / promotions`, `TDS 194-O`, `Payout expected`, `Payout date`, `Amount received`, `UTR`, `Difference`, `Status`, `Remarks`. `Amount received`/`UTR`/`Difference` null for 18 rows (settlements not yet paid out); `Remarks` populated for only 9 of 208 rows (only exception cases get a remark). `Restaurant ID` here matches exactly against `Outlets.Swiggy restaurant ID` / `Outlets.Zomato restaurant ID` with zero orphans — this is a clean join key.

### Vendors (master)
`Vendor ID`, `Vendor name`, `Category`, `Status` (Active/Inactive — not yet checked how many are Inactive), `GSTIN`, `Area`, `Credit days`, `Contact person`, `Phone`, `Bank`, `Account no`, `Onboarded on`. `GSTIN` null for 9 vendors (plausibly GST-unregistered, under the registration threshold — not necessarily an error), `Onboarded on` null for 15 vendors (a real gap — no way to backfill from this data).

### Purchase invoices (fact)
`Vendor invoice no`, `Invoice date`, `Vendor ID`, `Vendor name (as on bill)`, `Vendor GSTIN`, `Bill to` (outlet), `Category`, `Description`, `Taxable value`, `GST rate`, `CGST`, `SGST`, `IGST`, `Invoice total`, `Due date`, `Amount paid`, `Balance due`, `Payment status`, `Payment ref`. See Section 3 — `Invoice date` is the single messiest column in the whole workbook.

### Vendor payables (pre-aggregated report, as of 30 Nov 2026)
`Vendor ID`, `Vendor name`, `Category`, `Credit days`, `No. of bills`, `Invoiced`, `Paid`, `Outstanding`, `Not yet due`, `Overdue 1-30/31-60/61-90/90+ days`. One row has null `Vendor name`/`Category`/`Credit days` (same vendor ID affected in both this sheet and the underlying masters — see Section 3).

### Petty cash (fact)
`Date`, `Outlet`, `Item`, `Paid to`, `Amount`, `Bill available` (Yes/No), `Paid by (cashier)`. `Paid to` null for 11 of 218 rows.

### Cash-UPI variance (daily reconciliation)
`Date`, `Outlet`, `Cashier`, `Cash as per POS`, `UPI as per POS`, `Cash counted at closing`, `UPI as per payment app report`, `Cash difference`, `UPI difference`, `Net difference`, `Cashier remarks`. `Cashier remarks` null for 34 of 159 rows — populated only when there's a story behind the variance.

### Bank accounts (master)
`Account`, `Bank`, `Branch`, `Account no`, `IFSC`, `Type`, `Used for`, `Opening balance 1 Sep 2026`. Only the main operating account has full bank details; the other 3 rows (UPI/QR collections, card machines, etc.) are conduits without their own account numbers — expected, not a gap.

### Bank statement (fact)
`Txn date`, `Value date`, `Narration`, `Ref no`, `Withdrawal (Dr)`, `Deposit (Cr)`, `Balance`. Each row is either a debit or a credit, never both — hence `Withdrawal (Dr)` null on credit rows (151) and `Deposit (Cr)` null on debit rows (1,937). `Ref no` null for 1 row (the opening-balance row).

---

## 3. Data quality issues found (verified, not assumed)

**A. `Purchase invoices.Invoice date` is genuinely messy — confirmed.** 110 of 150 rows parse as real dates; 40 rows are plain text in at least four different formats mixed in the same column: `2026-09-01 00:00:00`, `01-09-2026`, `02/09/26`, `04 Sep 2026`. This is why pandas reports the whole column's dtype as `object` rather than a date type — a handful of bad rows poison the entire column's type. Any "which vendors are overdue" or date-filtered query must parse this column explicitly rather than trust pandas' auto-detection.

**B. Outlet names are inconsistent across sheets.** `Daily sales`, `Catering invoices` use the full outlet names cleanly (`Koramangala`, `Indiranagar`, etc. — zero mismatches against the `Outlets` master). But:
 - `Petty cash.Outlet` mixes full names and outlet codes for the same outlets (`Koramangala` in some rows, `BLR01` in others, for all 8 outlets).
 - `Cash-UPI variance.Outlet` contains three misspellings: `Malleswaram` (master: `Malleshwaram`), `Kormangala` (master: `Koramangala`), `Indira Nagar` (master: `Indiranagar`).
 Both need a normalization/lookup step before any per-outlet rollup that includes these two sheets.

**C. Vendor name on purchase invoices doesn't match the vendor master for 49 of 150 rows (33%).** Mostly ALL-CAPS versions (`RAGHAVENDRA RICE TRADERS PVT LTD` vs `Raghavendra Rice Traders Pvt Ltd`) or shortened forms (`Shree Balaji` vs `Shree Balaji Cleaning Supplies Co.`). This is not a blocker — `Vendor ID` is present on every purchase-invoice row and is the correct join key — but it means `Vendor name (as on bill)` cannot be trusted for grouping or display; always join on `Vendor ID` and display the master's `Vendor name`.

**D. [Resolved — false alarm] The "broken vendor record" is not a vendor at all.** It's the `Total` row at the bottom of `Vendor payables` (`Vendor ID` literally reads `Total`), summing all 150 bills. `Vendor name`/`Category`/`Credit days` are null there because it's a grand-total row, not a data defect. It does not exist in the `Vendors` master or in `Purchase invoices`. Ingestion must explicitly exclude or special-case this row rather than treat it as vendor data.

**E. [Resolved] No exact-duplicate transaction rows anywhere.** Checked: `Daily sales` on `(Date, Outlet code, Channel)`, `Aggregator payouts` on `(Aggregator, Restaurant ID, Period from, Period to)`, `Purchase invoices` on `Vendor invoice no`, `Catering invoices` on `Invoice no`, `Petty cash` on `(Date, Outlet, Item, Paid to, Amount)`. Zero duplicates in all five checks.

**F. [Resolved] No negative or structurally invalid amounts found anywhere checked.** Covers `Daily sales` (gross/net/billed), `Purchase invoices` (taxable value, invoice total, GST rate — all valid slabs: 0%, 5%, 18%; zero rows where `Amount paid > Invoice total`), `Aggregator payouts` (net order value, payout expected, amount received), `Petty cash.Amount` (range ₹90–₹1,630, no negatives), and all three `Cash-UPI variance` difference columns (small positive/negative swings, nothing outlier-sized, consistent with genuine till discrepancies rather than data error).

**G. `Bank statement.Ref no` does not literally match `Aggregator payouts.UTR`** as a column-to-column join — but the UTR is embedded as a substring inside `Bank statement.Narration` (e.g. narration `NEFT CR-SWIGGY LIMITED-UTIB260909000000` contains UTR `UTIB260909000000` exactly as it appears in `Aggregator payouts.UTR`). So the real link is "UTR substring of Narration," not a clean foreign key — ingestion will need to parse this out rather than assume a direct column match.

**H. [New, verified] `Purchase invoices.Payment ref` ↔ `Bank statement.Ref no` is a clean, direct, exact-match join** — all 84 non-null payment refs found. This is the vendor-payment equivalent of finding G's aggregator-payment link, and it's a much easier join (no substring parsing needed).

**I. [New, verified] Full inventory of `Bank statement.Narration` prefixes**, confirming the bank statement can be fully decomposed and attributed back to a source sheet: `MERCHANT SETTL` (card settlements), `UPI SETTLEMENT MID PTM` (UPI settlements), `NEFT CR` (aggregator payouts — see G), `NEFT DR`/`IMPS DR`/`RTGS DR` (vendor payments — see H), `SI` (standing instructions, likely rent), `CASH DEP <OUTLET>` and `CASH DEPOSIT BY <CASHIER>` (cash banked per outlet/cashier — links to `Cash-UPI variance` and `Petty cash`), `BILLPAY` (utility bills), `GST CHALLAN CPIN` (GST payments), `BULK SALARY UPLOAD` (payroll), `CHGS` (bank charges), `OPENING BALANCE`.

---

## 4. Entity relationships (verified by actually joining, not assumed)

- **Outlets ↔ Daily sales / Catering invoices**: joins cleanly on outlet name (Daily sales, Catering) — zero orphan outlet names in either sheet against the Outlets master.
- **Outlets ↔ Aggregator payouts**: `Aggregator payouts.Restaurant ID` matches exactly against the union of `Outlets.Swiggy restaurant ID` and `Outlets.Zomato restaurant ID` — zero orphans. This is the correct join to attribute a Swiggy/Zomato settlement back to a specific outlet.
- **Aggregator payouts ↔ Bank statement**: linked via UTR embedded in the bank narration text (see 3-G), not a direct column match. This is the path to answer "does the Zomato payout match what actually hit the bank."
- **Vendors ↔ Purchase invoices ↔ Vendor payables**: all three share `Vendor ID` as the reliable key (vendor *name* is not reliable — see 3-C). `Vendor payables` is itself a pre-aggregated rollup of `Purchase invoices` as of 30 Nov 2026 — in Phase 2 we should independently recompute it from `Purchase invoices` and cross-check against this sheet as a sanity check (same logic the `Summary` sheet gives us for sales).
- **Daily sales ↔ Cash-UPI variance ↔ Petty cash**: all three key on outlet + date, but outlet naming differs between them (see 3-B) — needs a normalization/lookup table before joining.
- **Bank statement** is the ultimate ground truth for "what cash actually moved" — it records aggregator settlements (NEFT CR rows), card settlements (MERCHANT SETTL), UPI settlements (UPI SETTLEMENT MID), cash deposits per outlet, and vendor payments (NEFT DR/IMPS DR), all identifiable by `Narration` prefix. I have not yet fully mapped every narration prefix to its source sheet (e.g. which `Narration` pattern corresponds to vendor payments specifically, and whether `Purchase invoices.Payment ref` matches a `Bank statement.Ref no`) — flagged as not yet done.

---

## 5. Source of truth per financial calculation

| Question needs... | Source of truth | Why |
|---|---|---|
| What we billed/sold | `Daily sales` (+ `Catering invoices` for catering) | Only sheet with per-channel, per-outlet, per-day sales detail; internally reconciles to the penny (3-row check above) |
| What an aggregator says it paid | `Aggregator payouts` | Settlement-level statements, by restaurant ID and period |
| What actually hit the bank | `Bank statement` | The only sheet recording real money movement; aggregator/vendor sheets record what's *expected*, not confirmed |
| What we owe vendors | `Purchase invoices` (recomputed) cross-checked against `Vendor payables` (pre-aggregated, as of 30 Nov) | Payables is a snapshot report; invoices are the transactional source it was built from |
| Cross-outlet sales totals, cross-check | `Summary` sheet's pre-computed totals | Independently built by whoever made the workbook — useful as a second opinion on our own SQL, not a primary source |

Where the pre-aggregated reports (`Summary`, `Vendor payables`) disagree with what we compute from the raw transactional sheets, the transactional sheets win, and the discrepancy itself should be surfaced to the user as a data-quality note, per assignment rule 5 ("never silently discard suspicious records").

---

## 6. How the three mandatory questions map to this data

**"How much did Zomato pay us in October, and does it match our sales?"**
- "Paid us": `Aggregator payouts` filtered to `Aggregator == 'Zomato'`, `Payout date` in October (or `Period from`/`Period to` overlapping October — needs a decision, see Uncertainties), summed on `Amount received`.
- "Does it match our sales": compare against `Daily sales` filtered to `Channel == 'Zomato'`, October, summed on `Net sales` (or `Total billed` — needs a decision, since the aggregator payout is net of commission/GST/penalties while sales rows record the gross channel sale). The two numbers will *not* be equal even with clean data — the gap is commission + GST on commission + penalties + ads, all present as separate columns in `Aggregator payouts`. The real answer should reconcile the two, not just state they differ.
- Optionally corroborate the payout actually arrived using the Bank statement UTR-in-narration link (Section 4).

**"Which vendors haven't we paid, and how much do we owe them?"**
- Primary: `Vendor payables.Outstanding` (and the overdue-bucket columns), joined to `Vendors` on `Vendor ID` for names/contact.
- Cross-check: independently recompute `Invoice total − Amount paid` per vendor from `Purchase invoices`, which requires first cleaning the mixed-format `Invoice date` (3-A) if "haven't we paid" is to be date-qualified (e.g. "as of today" vs. "as of 30 Nov").

**"Which outlet did best last month?"**
- "Last month" needs a definition — see Uncertainties (today's date vs. the data's own last full month, November 2026).
- Primary measure: `Daily sales.Net sales` summed by outlet for that month; the `Summary` sheet's pre-computed "Net sales by outlet" table is available as a direct cross-check for Nov and Oct.
- "Best" itself needs a definition — see Uncertainties (net sales alone, or net of aggregator commission/discounts, i.e. closer to cash profit).

---

## 7. Bonus questions — answerability and required assumptions

**"Compare Zomato payouts to sales for each outlet in October. Which gap is biggest?"** — Answerable with existing data: join `Aggregator payouts` (Zomato, October) to outlets via Restaurant ID, join `Daily sales` (Zomato channel, October) by outlet, compute the gap per outlet. Needs the same "which sales figure" decision as the first mandatory question (Section 6), applied consistently per outlet.

**"Which vendors are overdue, and what happens to cash if we pay them all this week?"** — Answerable: `Vendor payables`'s overdue buckets give "which vendors are overdue" directly. "What happens to cash if we pay them all" requires a current cash position, which only exists as `Bank statement`'s running `Balance` column — the projected balance would be today's closing balance minus total outstanding payables to overdue vendors. This assumes "today" means the last date in the bank statement (30 Nov 2026), since there's no live bank feed — stated explicitly as an assumption, not invented silently.

**"Follow-up questions that remember what was just asked"** — This is an application/conversation-design requirement, not a data question; doesn't depend on anything in this workbook beyond what's already covered.

**"Catching messy data, and saying where each number came from"** — Directly supported by Section 3's findings (date-format inconsistency, outlet-name inconsistency, vendor-name inconsistency) plus citing, for every answer, which sheet/row range/column it was computed from.

---

## 8. Uncertainties and assumptions — defaults applied, documented per the assignment's own rule ("make a sensible assumption and note it")

Items 5 and 6 from the original list are now resolved (see 3-D through 3-I above). The four genuine judgment calls get a default below, each with its reasoning stated so it can be overridden easily:

1. **"October" boundary for payouts** — **Default: filter on `Payout date` falling in October**, not `Period from`/`Period to`. Reasoning: "how much did Zomato pay us in October" is a cash-received question, and `Payout date` is when the money actually moved (corroborated by the bank statement), whereas the settlement period is about when the *sales* happened, which is a different question. A late-October settlement period paid out in early November would count toward November's payouts and October's sales — this split will be called out explicitly in the answer, not hidden.
2. **"Sales" figure for the payout-vs-sales comparison** — **Default: compare the aggregator payout's `Net order value` against `Daily sales.Net sales`** for that channel/outlet/period (not `Total billed`, which includes GST that the aggregator payout figures don't carry at the same stage). This is the closest apples-to-apples pairing without re-deriving GST treatment from scratch; the full reconciliation (payout = net order value − commission − GST on commission − penalties − ads + TDS adjustment) will be shown as a breakdown, not just a single gap number.
3. **"Last month" for the outlet-ranking question** — **Default: November 2026**, the data's last full month, cross-checked against the `Summary` sheet's own "Net sales by outlet" Nov column as a sanity check.
4. **"Best outlet" metric** — **Default: `Daily sales.Net sales`** (after discounts/loyalty, before GST) as the primary ranking measure, since it's directly in the data with no further assumptions needed. I'll also surface aggregator commission as a visible cost next to it so "best by revenue" vs. "best by what actually lands after commission" isn't hidden — but the default ranking metric is net sales.

All four defaults are reversible with a one-line config/flag change in Phase 3 — I'm not hard-coding a one-way decision, just picking a sensible starting point so the project keeps moving, per the assignment's own instruction to do exactly that.

---

## Proposed implementation plan (for your approval — no code or schema created yet)

1. **Phase 2 — Finish the outstanding checks from Section 8.6**, and get your decisions on 8.1–8.4 (or your go-ahead to pick a reasonable default and document it, per the assignment's "make a sensible assumption and note it" instruction).
2. **Phase 3 — SQLite schema design**: one table per real transactional sheet (Outlets, Daily sales, Catering invoices, Aggregator payouts, Vendors, Purchase invoices, Petty cash, Cash-UPI variance, Bank accounts, Bank statement), with `Vendor payables` and `Summary` treated as derived/cross-check views rather than base tables, since they're reports built from the other sheets, not independent sources. Designed so the same schema moves to Postgres without changes, per your tech preferences.
3. **Phase 4 — Ingestion layer**: loads each sheet with the header/type handling and name-normalization this document identified (outlet code↔name mapping, vendor ID as join key, date-format cleanup for `Purchase invoices.Invoice date`), logging every row it had to clean or couldn't parse rather than discarding silently.
4. **Phase 5 — Calculation layer**: SQL/Pandas functions for each mandatory and bonus question, each returning its answer plus the source rows/sheet it came from (for "say where each number came from").
5. **Phase 6 — LLM intent layer**: routes a natural-language question to the right calculation function; never lets the LLM compute or state a number itself.
6. **Phase 7 — Telegram bot + conversation memory** for follow-ups.
7. **Phase 8 — Tests (pytest)** for the calculation layer, then deployment.

I'm pausing here, as instructed — no tables or application code yet. Section 8's defaults are my proposed starting point, documented and reversible — tell me if any should be different, or say "go ahead" to lock them in, and confirm the phase breakdown looks right before I start Phase 3 (SQLite schema design).
