# AI Accountant — Validation Report (Phase 9)

This report independently recomputes expected financial results directly from `data/Restaurant_chain_dummy_data_Sep-Nov_2026.xlsx` (via pandas, outside the application) and compares them against what the application actually returns. Automated test count at the time of this report: **140 passed** (`python -m pytest tests\ -v`), covering every item below plus the additional categories in Section 2.

## 1. Financial validation table

| # | Question | Expected (independent calc) | Application | Difference | Status | Source |
|---|---|---|---|---|---|---|
| 1 | Zomato Oct — Net sales (POS/sales side) | 2,883,611.00 | 2,883,611.00 | 0.00 | ✅ PASS | `Daily sales`, 248 rows, `Channel='Zomato'`, Oct 2026 |
| 2 | Zomato Oct — Gross sales | 3,203,720.00 | 3,203,720.00 | 0.00 | ✅ PASS | `Daily sales`, same filter |
| 3 | Zomato Oct — Net order value (settlement side) | 3,227,579.00 | 3,227,579.00 | 0.00 | ✅ PASS | `Aggregator payouts`, 40 rows, `Payout date` in Oct 2026 |
| 4 | Zomato Oct — Amount received (38 of 40 settled) | 2,300,066.65 | 2,300,066.65 | 0.00 | ✅ PASS | `Aggregator payouts`, settled rows only |
| 5 | Zomato Oct — Payout vs. bank gap (settled rows) | -1,200.00 (sheet's own `Difference` column, summed) | -1,200.00 | 0.00 | ✅ PASS | `Aggregator payouts.Difference` |
| 6 | Zomato Oct — Sales vs. settlement gap | -343,968.00 | -343,968.00 | 0.00 | ✅ PASS | (1) − (3) |
| 7 | Zomato Oct by outlet — biggest gap | Indiranagar, -51,432.00 | Indiranagar, -51,432.00 | 0.00 | ✅ PASS | Same two sheets, grouped by outlet; 8-outlet sum reconciles to row 6 exactly |
| 8 | Vendor outstanding — total (all 50 vendors) | 4,211,215.50 | 4,211,215.50 | 0.00 | ✅ PASS | `Purchase invoices` (Σ Invoice total − Σ Amount paid) **and** `Vendor payables.Total` row independently |
| 9 | Vendor outstanding — per-vendor cross-check | 50/50 vendors match | 50/50 match | 0 mismatches | ✅ PASS | `Vendor payables` sheet, vendor-by-vendor |
| 10 | Vendor overdue liability, as of 30 Nov 2026 | **1,860,082.70** (sum of `Vendor payables`'s own 4 overdue-bucket columns, 31 vendors) | **1,860,082.70** (after fix — see Section 3) | 0.00 | ✅ PASS (previously FAILED — see Section 3) | `Vendor payables`, 4 overdue-bucket columns, vendor-by-vendor, 50/50 match |
| 11 | Best outlet, Nov 2026 | Koramangala, 2,401,319.00 | Koramangala, 2,401,319.00 | 0.00 | ✅ PASS | `Summary` sheet's own Nov-2026 column, all 8 outlets |
| 12 | Outlet ranking, Sep 2026 (all 8 outlets) | matches `Summary` exactly | matches exactly | 0.00 (all 8) | ✅ PASS | `Summary` sheet's Sep-2026 column |
| 13 | Outlet ranking, Oct 2026 (all 8 outlets) | matches `Summary` exactly | matches exactly | 0.00 (all 8) | ✅ PASS | `Summary` sheet's Oct-2026 column |
| 14 | Bank closing balance, 30 Nov 2026 | 19,165,031.95 (literal last row of `Bank statement`, by original row order — `Balance` is a running total, so date-sorting alone is insufficient) | 19,165,031.95 | 0.00 | ✅ PASS | `Bank statement`, last row |
| 15 | Projected cash after paying overdue vendors | 19,165,031.95 − 1,860,082.70 = 17,304,949.25 | 17,304,949.25 | 0.00 | ✅ PASS (previously wrong — see Section 3) | Rows 10 + 14 |
| 16 | Row counts (all 13 sheets) | 9 outlets, 100 vendors, 2,946 daily sales, 34 catering invoices, 208 aggregator payouts, 150 purchase invoices, 50 vendor payables (Total row excluded), 218 petty cash, 159 cash-UPI variance, 4 bank accounts, 2,087 bank statement | All match exactly | 0 | ✅ PASS | Direct workbook inspection, Phase 1 |

**Every mandatory question (1, 8, 11) and every bonus question attempted (7, 10, 15) passes with zero difference against an independent recomputation from the raw workbook — none are marked passed on the strength of the application's own self-consistency alone.**

## 2. Other testing performed

| Category | What was tested | Result |
|---|---|---|
| Data ingestion & cleaning | 4 date formats, outlet name/code/misspelling normalization, Central Kitchen aliases, `Vendor payables` header offset, `Total` row exclusion | 20 + 8 tests, all pass |
| Database integrity | FK referential integrity (outlet_code, vendor_id — SQLite does not enforce FKs by default, so checked explicitly), PK uniqueness, no negative money values | 8 tests, all pass |
| Duplicate detection mechanism | **Synthetic duplicates injected directly** — the real workbook has zero duplicates, which previously meant the detector was never actually proven to fire. Now tested against a crafted duplicate pair and a 3-way duplicate group | 3 tests, all pass |
| Missing/duplicate transactions | Workbook has zero of both (verified); detector mechanism separately proven (above) | ✅ |
| Partial vendor payments | Status classification (unpaid/partially_paid/paid) tested against real invoice amounts | ✅ |
| Inconsistent outlet names | `BLR01`-as-name-in-Petty-cash, 3 misspellings in Cash-UPI variance, 2 Central Kitchen alternate labels — all resolve correctly; unknown names logged, never guessed | ✅ |
| AI intent extraction | All 5 intents, Pydantic validation (invalid aggregator/month rejected), ambiguous questions → clarification, unknown tool names → clarification, **live-tested against the real Groq API** with all 3 mandatory questions | ✅ (automated + live) |
| FastAPI endpoints | All 6 endpoints, correct status codes (200/400/404/422/503), OpenAPI docs | 15 tests, all pass |
| Telegram messaging | Access control (allow-list), webhook secret-token verification, malformed-JSON handling (was a 500, now 400), non-text messages (previously silently ignored, now get a reply), **live-tested on the real bot** with all 3 mandatory questions | ✅ (automated + live) |
| Conversation follow-ups | Per-chat isolation (two different users don't see each other's context), "what about November?" resolving against prior context — **live-tested** | ✅ (automated + live) |
| Error handling & security | Missing LLM credentials → 503 not a crash; bad API key → wrapped exception, never a raw provider error; empty questions → 422; unknown vendor/outlet names → 400, never guessed | ✅ |

## 3. Failure found and fixed during this audit

**Vendor overdue liability was overstated by 61% (₹2,995,536.60 reported vs. ₹1,860,082.70 correct) before this phase.**

- **Root cause**: a vendor can have both an overdue portion and a separate not-yet-due portion of their balance at the same time (confirmed in the real data — e.g. Malnad Oil Mills Pvt Ltd: ₹328,566 total outstanding, but only ₹98,143.50 of it is actually overdue). The `overdue_only` filter was correctly selecting *which vendors* to include, but then summing each selected vendor's **entire** outstanding balance rather than just the overdue portion.
- **Why it wasn't caught in Phases 4–8**: every existing test checked internal self-consistency (e.g. "overdue total ≤ full total", "cash after = cash before − liability") — properties that hold whether the liability figure is right or wrong. No test before this phase compared the figure against an independent recomputation from the raw workbook. This is exactly the gap Phase 9's "independently calculate expected results and compare" requirement exists to close.
- **Fix**: `get_vendor_outstanding` now computes `overdue_amount` per vendor as the sum of only the invoices that are themselves past due, and the `overdue_only` total now sums that field instead of each vendor's full `outstanding`. Verified against the workbook's own 4 overdue-bucket columns, vendor-by-vendor, with 0 mismatches across all 50 vendors (row 9/10 above).
- **Status**: **Fixed and verified.** Two regression tests lock in the exact correct value (`test_overdue_amount_excludes_not_yet_due_portion_of_same_vendor`, `test_overdue_amount_matches_workbooks_own_overdue_buckets_per_vendor`) so this cannot silently regress.
- **Downstream impact**: this also corrected the cash-position bonus answer ("what happens to cash if we pay overdue vendors this week") — see row 15.

## 4. Unresolved items / not yet independently confirmed

- **Context-reset on an unrelated follow-up topic** (Phase 8): a prompt-level instruction was added so the LLM ignores stale conversation context when a new question is about a different topic. This is **not yet confirmed by a live test** — it requires asking the real bot a Zomato question followed immediately by an unrelated outlet-performance question, which has not yet been run. Marked **NOT YET VERIFIED**, not passed.
- **Data-quality summary and by-outlet comparison bot replies** (Phase 8 features): built and unit-tested, but not yet confirmed via a live Telegram message in this conversation. Marked **NOT YET VERIFIED** for the live path specifically (the underlying calculation is independently verified in rows 7 and the data-quality tests).
- No issue in the financial validation table (Section 1) is unresolved as of this report.

## 5. How to reproduce this validation yourself

```powershell
python -m pytest tests\ -v
```
Expect `140 passed`. Every figure in Section 1 can also be recomputed independently with pandas directly against `data/Restaurant_chain_dummy_data_Sep-Nov_2026.xlsx` — the exact filters used are named in the Source column above.
