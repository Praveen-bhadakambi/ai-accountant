# AI Accountant — Phase 2: System Architecture & Database Design

This builds directly on `DATA_ANALYSIS.md` (Phase 1). Every table, column, and join below uses the actual sheet names, column names, and relationships verified there — nothing here is invented. No code or schema has been created yet; this is the design for your approval.

---

## 1. Architecture overview

```mermaid
flowchart TD
    U[Restaurant owner / finance head] -->|Telegram message: text or voice note| TG[Telegram Bot API]
    TG -->|Webhook POST| FA[FastAPI: POST /telegram/webhook]
    FA --> VAL{Validate Telegram\nsecret token header}
    VAL -->|invalid| REJ[Reject - HTTP 401]
    VAL -->|valid| VOICE{Voice note?}
    VOICE -->|yes| STT[Speech-to-text\nvia LLM API]
    VOICE -->|no| CTX
    STT --> CTX[Load conversation context\nfor this chat_id]
    CTX --> LLM1[LLM call 1: intent + entity extraction\nfunction-calling against a FIXED set\nof registered calculation functions]
    LLM1 --> REG{Maps cleanly to one\nregistered function + valid args?}
    REG -->|no / ambiguous| CLARIFY[Ask a clarifying question\nvia Telegram]
    REG -->|yes| CALC[Calculation Engine\nPython + SQLAlchemy + Decimal]
    CALC <--> DB[(SQLite database)]
    CALC --> TRACE[Attach source trace:\nsheet name, row ids, import batch]
    TRACE --> LLM2[LLM call 2: phrase the final answer\nfrom the structured result ONLY\n- never computes numbers]
    LLM2 --> SAVE[Update conversation context]
    SAVE --> OUT[Telegram reply: text / PDF / link]
    OUT --> U
```

**Why two separate LLM calls, not one.** LLM call 1 only chooses *which* pre-tested calculation function to run and *what arguments* to pass it (outlet, date range, vendor, metric) — it never sees raw financial data and never does arithmetic. LLM call 2 only turns an already-computed, already-verified structured result into a natural sentence — it is explicitly forbidden (by what we pass it) from inventing or adjusting any number. This is the mechanism behind assignment rule 2 ("never allow the LLM to invent financial numbers") and rule 8 ("never hardcode financial results" — the functions are generic, parameterized, not one hardcoded answer per question).

---

## 2. Request flow, step by step

1. **Telegram → FastAPI**: Telegram delivers the message to our webhook URL as a POST request. We verify Telegram's `X-Telegram-Bot-Api-Secret-Token` header against our configured secret before processing anything — this stops anyone else from posting fake messages to our endpoint.
2. **Voice notes**: if the message is a voice note, we download the audio via the Telegram file API and transcribe it before anything else touches it — from that point on, voice and text messages follow an identical path.
3. **Context load**: we pull this chat's `conversation_state` row (if any) — last outlet, date range, vendor, or metric mentioned — so "what about November?" can resolve without the user repeating everything.
4. **Intent extraction (LLM call 1)**: the LLM is given the message, the conversation context, and a fixed schema listing the available calculation functions (e.g. `get_aggregator_payout_vs_sales(aggregator, month, outlet=None)`, `get_vendor_payables(vendor=None, overdue_only=False)`, `get_outlet_ranking(month, metric="net_sales")`). It returns a structured function call — one of a known, finite list — never free text SQL, never a number.
5. **Validation**: the chosen function and its arguments are validated with Pydantic before execution. If the LLM's chosen function/arguments don't validate, or no function clearly matches, we ask the user a clarifying question instead of guessing.
6. **Calculation engine**: the matched Python function runs, using SQLAlchemy to query SQLite and Python's `Decimal` for all money arithmetic (never `float`, to avoid rounding drift on financial totals). This is the *only* place numbers are computed.
7. **Source trace**: every calculation function returns not just a number but which rows it used — table name, row IDs, and the `import_batches` record that sourced them — enabling "say where each number came from."
8. **Answer phrasing (LLM call 2)**: the LLM receives only the structured result (number + trace + any caveats the function flagged, e.g. "18 payouts not yet settled") and turns it into a natural sentence. It is not given database access or the ability to alter the number.
9. **Context save**: the resolved outlet/date/vendor/metric from this turn is written back to `conversation_state` for the next follow-up.
10. **Reply**: sent back via the Telegram Bot API as a text message; for a request that doesn't fit in a chat message (e.g. a full comparison table), a PDF is generated and sent as a document instead.

---

## 3. Database schema proposal

Base tables mirror the real transactional sheets 1:1 (per Phase 1, these are the actual sources of truth). `Vendor payables` and `Summary` are **not** base tables — they are pre-aggregated reports built from the transactional sheets, so they are stored as **snapshot/cross-check tables**, used to validate our own computed totals, never as a primary source (Phase 1, Section 5).

### Core tables

**`outlets`** (from the `Outlets` sheet)
`outlet_code` (PK), `outlet_name`, `address`, `format`, `seats`, `swiggy_restaurant_id`, `zomato_restaurant_id`, `upi_mid`, `card_mid`, `manager`, `pos_system`.

**`outlet_aliases`** — new table, not in the original workbook, needed because of the outlet-naming inconsistencies Phase 1 found (`Petty cash` uses codes like `BLR01` instead of names; `Cash-UPI variance` has three misspellings: `Malleswaram`, `Kormangala`, `Indira Nagar`). `id` (PK), `raw_value` (the exact text as it appears in the source sheet), `outlet_code` (FK → `outlets`). Built explicitly from Phase 1's findings — not fuzzy-matched at runtime, since silent fuzzy-matching on financial data is itself a risk. Any raw value during ingestion that doesn't match an alias or a real outlet name gets logged to `data_quality_log`, not guessed.

**`daily_sales`** (from `Daily sales`) — `id` (PK, surrogate), `sale_date`, `outlet_code` (FK), `channel`, `orders`, `gross_sales`, `discounts`, `loyalty_redeemed`, `net_sales`, `gst`, `total_billed`, `cash`, `upi`, `card`, `aggregator_collected`, `aggregator_commission`, `gst_on_commission`, `penalties`, `source_row_number`, `import_batch_id` (FK).

**`catering_invoices`** (from `Catering invoices`) — `invoice_no` (PK, verified unique in Phase 1), `invoice_date`, `event_date`, `client`, `outlet_code` (FK), `pax`, `rate_per_plate`, `invoice_total`, `credit_days`, `due_date`, `amount_received`, `received_on`, `balance`, `status`, `source_row_number`, `import_batch_id`.

**`aggregator_payouts`** (from `Aggregator payouts`) — `settlement_id` (PK, verified unique), `aggregator`, `restaurant_id_raw`, `outlet_code` (FK — resolved at ingestion via the verified clean join against `outlets.swiggy_restaurant_id`/`zomato_restaurant_id`), `period_from`, `period_to`, `orders`, `net_order_value`, `commission`, `gst_on_commission`, `penalties`, `ads_promotions`, `tds`, `payout_expected`, `payout_date`, `amount_received`, `utr`, `difference`, `status`, `remarks`, `source_row_number`, `import_batch_id`.

**`vendors`** (from `Vendors`) — `vendor_id` (PK), `vendor_name`, `category`, `status`, `gstin`, `area`, `credit_days`, `contact_person`, `phone`, `bank`, `account_no`, `onboarded_on`.

**`purchase_invoices`** (from `Purchase invoices`) — `id` (PK, surrogate — `Vendor invoice no` is unique per Phase 1 but a surrogate key is safer long-term), `vendor_invoice_no`, `invoice_date` (cleaned/parsed), `invoice_date_raw` (original text, kept for audit — see Section 5), `vendor_id` (FK — the reliable join key; Phase 1 found 33% of `vendor_name_on_bill` values don't match the master, so joins never use the name), `vendor_name_on_bill` (kept as-is for display parity, never for joining), `outlet_code` (FK, from `Bill to`), `category`, `description`, `taxable_value`, `gst_rate`, `cgst`, `sgst`, `igst`, `invoice_total`, `due_date`, `amount_paid`, `balance_due`, `payment_status`, `payment_ref`, `source_row_number`, `import_batch_id`.

**`petty_cash`** (from `Petty cash`) — `id` (PK), `txn_date`, `outlet_code` (FK, resolved via `outlet_aliases`), `item`, `paid_to`, `amount`, `bill_available`, `cashier`, `source_row_number`, `import_batch_id`.

**`cash_upi_variance`** (from `Cash-UPI variance`) — `id` (PK), `txn_date`, `outlet_code` (FK, resolved via `outlet_aliases`), `cashier`, `cash_pos`, `upi_pos`, `cash_counted`, `upi_app_report`, `cash_difference`, `upi_difference`, `net_difference`, `remarks`, `source_row_number`, `import_batch_id`.

**`bank_accounts`** (from `Bank accounts`) — `account_id` (PK, surrogate), `account_name`, `bank`, `branch`, `account_no`, `ifsc`, `type`, `used_for`, `opening_balance`.

**`bank_statement`** (from `Bank statement`) — `id` (PK, surrogate — Phase 1 found `Ref no` isn't reliably unique, e.g. blank on the opening-balance row), `txn_date`, `value_date`, `narration`, `ref_no`, `withdrawal`, `deposit`, `balance`, `account_id` (FK), `linked_entity_type`, `linked_entity_id` (these last two resolved at ingestion: `'aggregator_payout'` via the UTR-embedded-in-narration match Phase 1 found, `'purchase_invoice'` via the direct `payment_ref = ref_no` match Phase 1 confirmed, or `null` if neither applies, e.g. salary/GST/bank-charge rows), `import_batch_id`.

### Cross-check / audit tables (not primary sources)

**`vendor_payables_snapshot`** — a stored copy of the `Vendor payables` sheet as of its stated date (30 Nov 2026), **excluding** the `Total` row Phase 1 found at the bottom (that's a spreadsheet grand-total, not vendor data). Used only to cross-check our own `purchase_invoices`-derived payables calculation — if the two disagree, that disagreement itself becomes a reported data-quality note, never silently resolved in either direction.

**`sales_summary_snapshot`** — the `Summary` sheet's pre-computed "net sales by outlet/channel" figures, same cross-check role for the outlet-ranking and payout-comparison questions.

### Operational tables

**`import_batches`** — `id` (PK), `source_filename`, `file_checksum` (so if you re-download a newer copy of the Google Sheet, every row traces to exactly which file version it came from), `imported_at`, `rows_flagged` (count of rows that needed cleaning or couldn't be fully parsed).

**`data_quality_log`** — `id` (PK), `import_batch_id` (FK), `source_sheet`, `source_row_number`, `issue_type` (e.g. `date_format`, `unmatched_outlet_alias`), `raw_value`, `resolution` (e.g. `parsed_as_2026-09-01`, `logged_unresolved`). This is the implementation of assignment rule 5 ("never silently discard suspicious records") — every row Phase 1's checks or ingestion itself finds questionable gets a row here instead of disappearing.

**`conversation_state`** — `chat_id` (PK), `last_intent`, `last_filters` (JSON: outlet/date range/vendor/metric), `updated_at`. See Section 6.

### Entity-relationship diagram

```mermaid
erDiagram
    OUTLETS ||--o{ DAILY_SALES : has
    OUTLETS ||--o{ CATERING_INVOICES : billed_by
    OUTLETS ||--o{ AGGREGATOR_PAYOUTS : resolved_to
    OUTLETS ||--o{ PURCHASE_INVOICES : bill_to
    OUTLETS ||--o{ PETTY_CASH : has
    OUTLETS ||--o{ CASH_UPI_VARIANCE : has
    OUTLET_ALIASES }o--|| OUTLETS : resolves_to
    VENDORS ||--o{ PURCHASE_INVOICES : billed_by
    BANK_ACCOUNTS ||--o{ BANK_STATEMENT : has
    AGGREGATOR_PAYOUTS |o..o| BANK_STATEMENT : "settles via UTR in narration"
    PURCHASE_INVOICES |o..o| BANK_STATEMENT : "paid via payment_ref = ref_no"
    IMPORT_BATCHES ||--o{ DAILY_SALES : sourced_from
    IMPORT_BATCHES ||--o{ PURCHASE_INVOICES : sourced_from
    IMPORT_BATCHES ||--o{ DATA_QUALITY_LOG : produced

    OUTLETS {
        string outlet_code PK
        string outlet_name
        string format
    }
    OUTLET_ALIASES {
        int id PK
        string raw_value
        string outlet_code FK
    }
    DAILY_SALES {
        int id PK
        date sale_date
        string outlet_code FK
        string channel
        numeric net_sales
        numeric total_billed
        int import_batch_id FK
    }
    CATERING_INVOICES {
        string invoice_no PK
        string outlet_code FK
        numeric invoice_total
        numeric balance
    }
    AGGREGATOR_PAYOUTS {
        string settlement_id PK
        string aggregator
        string outlet_code FK
        numeric net_order_value
        numeric amount_received
        string utr
    }
    VENDORS {
        string vendor_id PK
        string vendor_name
    }
    PURCHASE_INVOICES {
        int id PK
        string vendor_id FK
        string outlet_code FK
        string invoice_date_raw
        numeric invoice_total
        string payment_ref
        int import_batch_id FK
    }
    PETTY_CASH {
        int id PK
        string outlet_code FK
        numeric amount
    }
    CASH_UPI_VARIANCE {
        int id PK
        string outlet_code FK
        numeric net_difference
    }
    BANK_ACCOUNTS {
        int account_id PK
        string account_name
    }
    BANK_STATEMENT {
        int id PK
        int account_id FK
        string narration
        string ref_no
        string linked_entity_type
    }
    IMPORT_BATCHES {
        int id PK
        string source_filename
        string file_checksum
    }
    DATA_QUALITY_LOG {
        int id PK
        int import_batch_id FK
        string source_sheet
        string issue_type
    }
    CONVERSATION_STATE {
        string chat_id PK
        string last_intent
        string last_filters
    }
```

---

## 4. Data cleaning and normalization strategy

Every step below targets a specific, verified Phase 1 finding — nothing speculative:

1. **Date parsing (`Purchase invoices.Invoice date`)**: try ISO (`YYYY-MM-DD[ HH:MM:SS]`) first, then `DD-MM-YYYY`, then `DD/MM/YY`, then `DD Mon YYYY` (the four formats Phase 1 actually found). The parsed value goes in `invoice_date`; the untouched original string goes in `invoice_date_raw`, always. If none of the four formats match, the row is **not dropped** — it's inserted with `invoice_date = NULL` and a `data_quality_log` entry, so it's visible in results rather than silently vanishing.
2. **Outlet normalization**: a static `outlet_aliases` table built directly from Phase 1's findings (the 8 `BLR0x` codes in `Petty cash`, the 3 misspellings in `Cash-UPI variance`). Ingestion looks up each raw outlet value here before resolving to `outlet_code`; anything not found is logged, not guessed via fuzzy matching.
3. **Vendor identity**: always join and group by `vendor_id`, never by name — Phase 1 confirmed 33% of bill-level vendor names don't match the master. The bill-level name is kept as `vendor_name_on_bill` for display/audit only.
4. **`Vendor payables`'s `Total` row**: explicitly excluded from `vendor_payables_snapshot` by filtering `Vendor ID != 'Total'` at ingestion, not by relying on a null check that could silently swallow a real future data issue.
5. **Bank statement linkage**: `linked_entity_type`/`linked_entity_id` are resolved at ingestion using the two confirmed patterns (UTR substring in `Narration` → aggregator payout; `Ref no` = `Payment ref` → purchase invoice). Rows matching neither (salary, GST challan, bank charges, cash deposits) are left unlinked rather than force-matched.

---

## 5. Tracing a number back to the original spreadsheet

Every fact-table row carries `source_row_number` (its position in the original sheet) and `import_batch_id` → `import_batches.source_filename` + `file_checksum`. So any answer the app gives can cite, e.g., *"Daily sales, rows 1,204–1,211, from Restaurant_chain_dummy_data_Sep-Nov_2026.xlsx (imported 16 Dec 2026)"* — satisfying the assignment's "say where each number came from" bonus directly, not as an afterthought.

---

## 6. Conversation context storage

One row per Telegram `chat_id` in `conversation_state`, holding the last resolved outlet/date-range/vendor/metric as JSON. On each new message, the LLM intent step is given this stored context alongside the new message, so "what about November?" or "and for Indiranagar?" resolves against what was just discussed rather than requiring the user to restate everything. This is intentionally simple (one row per chat, last-turn-wins) rather than a full multi-turn transcript store — enough for the assignment's follow-up requirement without over-building state management the assignment doesn't ask for.

---

## 7. How incorrect financial calculations are prevented

- The LLM **never computes a number or writes SQL**. It only selects from a fixed, small set of pre-written, pytest-tested Python functions and supplies their (Pydantic-validated) arguments.
- All money arithmetic uses Python's `Decimal`, not `float`, end to end.
- Every calculation function returns its result **plus** the exact source rows it used — callable code, not an LLM claim.
- `vendor_payables_snapshot` and `sales_summary_snapshot` (the workbook's own pre-computed totals) are used as independent, automated cross-checks in the test suite — if our from-scratch calculation disagrees with the spreadsheet's own summary, that's a test failure to investigate before trusting the pipeline, not something surfaced to the end user as if it were normal.
- A function that can't find enough data to answer confidently returns an explicit "insufficient data" / caveat result rather than a best-guess number, and that caveat is what gets phrased back to the user.

---

## 8. Security and deployment

- **Secrets**: Telegram bot token and LLM API key live only in environment variables (`.env` locally, Render environment variables in production) — already excluded from git via `.gitignore`.
- **Webhook authentication**: Telegram's `secret_token` header is verified on every webhook call before any processing.
- **No injection surface**: all DB access goes through SQLAlchemy's parameterized queries/ORM; the LLM's output is structured function-call arguments, never a string concatenated into SQL.
- **Rate limiting**: a simple per-`chat_id` throttle on the webhook endpoint, both as abuse protection and to bound LLM API cost.
- **Logging**: structured logs with no secrets or full message bodies by default; an audit table of question → matched function → result, for debugging and for the "how we check the numbers" README section.
- **SQLite-in-production risk, called out explicitly**: most PaaS platforms (Render included, on standard web services) reset the local filesystem on every redeploy/restart, which would silently wipe a SQLite file. This needs either a Render **persistent disk** attached to the service, or moving straight to Render's managed Postgres for deployment — SQLite is fine for local development and the screen-recording demo, but not safe as-is for a long-lived public bot. Flagging this now rather than discovering it after deployment.
- **Database portability**: every model is written through SQLAlchemy's ORM layer with portable types (no SQLite-only functions in queries), so switching the connection string to Postgres later is a config change, not a rewrite — matching your original requirement directly.

---

## 9. Technology decisions and justification

| Choice | Why |
|---|---|
| **FastAPI** | async-native (matters for a webhook-driven bot), automatic request validation via Pydantic, which doubles as the guard-rail on LLM function-call arguments |
| **SQLAlchemy ORM** (not raw SQL) | the one piece of infrastructure directly required by "SQLite initially, with a design that can later support PostgreSQL" |
| **SQLite for dev** | zero setup, matches your stated preference; explicitly flagged above as needing a persistent disk or a Postgres swap before real deployment |
| **python-dotenv** | already in `requirements.txt` from Phase 1; loads `.env` locally, Render handles env vars natively in production |
| **Telegram Bot API via webhook** | matches assignment's "a channel the customer already uses"; webhook (vs. polling) is the right model for a FastAPI deployment |
| **LLM for intent extraction + answer phrasing only** | keeps the LLM out of the calculation path entirely, per Section 7 |
| **pytest** | required by your original brief; also the mechanism for the cross-check against `Summary`/`Vendor payables` in Section 7 |
| **Decimal over float** | avoids floating-point drift on money, required by rule 13 in your original brief |

---

## 10. Folder structure

```
ai-accountant/
├── .env.example
├── .gitignore
├── README.md
├── DATA_ANALYSIS.md
├── ARCHITECTURE.md
├── requirements.txt
├── data/
│   └── Restaurant_chain_dummy_data_Sep-Nov_2026.xlsx
├── scripts/
│   ├── explore_data.py            (Phase 1)
│   ├── ingest.py                  (Phase 4: runs the full load + cleaning)
│   └── verify_against_snapshots.py (Phase 4: automated cross-check vs. Summary/Vendor payables)
├── app/
│   ├── __init__.py
│   ├── main.py                    (FastAPI app, webhook route)
│   ├── config.py                  (env loading, provider-agnostic LLM config)
│   ├── db/
│   │   ├── models.py              (every table in Section 3)
│   │   └── session.py
│   ├── ingestion/
│   │   ├── load_workbook.py
│   │   ├── cleaning.py            (date parsing, outlet alias resolution)
│   │   └── outlet_aliases.py      (the static lookup from Section 4.2)
│   ├── calculations/
│   │   ├── registry.py            (the fixed list of callable functions)
│   │   ├── sales.py
│   │   ├── aggregator.py
│   │   ├── vendors.py
│   │   └── outlets.py
│   ├── llm/
│   │   ├── client.py              (provider-swappable wrapper, per your env-var requirement)
│   │   ├── intent.py              (function-calling schema + prompt)
│   │   └── responder.py           (phrasing only — Section 1)
│   ├── telegram/
│   │   ├── bot.py
│   │   └── webhook.py
│   └── conversation/
│       └── context_store.py       (Section 6)
├── tests/
│   ├── test_cleaning.py
│   ├── test_calculations_sales.py
│   ├── test_calculations_aggregator.py
│   ├── test_calculations_vendors.py
│   └── fixtures/
└── deploy/
    └── render.yaml
```

---

## Not yet done — waiting for your approval

No tables, models, or application code have been created. Before Phase 3 (actually writing the SQLAlchemy models and the ingestion script), please confirm:

1. Does this schema and the two cross-check snapshot tables make sense, or should `Vendor payables`/`Summary` be handled differently?
2. Is the `outlet_aliases` approach (explicit static lookup, log-don't-guess for anything unmatched) the right call, or would you prefer fuzzy matching with a confidence threshold?
3. Any concern about the SQLite-on-Render persistence issue flagged in Section 8 — want me to design directly for Postgres instead of SQLite-then-migrate, given it's a deployment risk either way?
4. Folder structure and the 4 defaults from `DATA_ANALYSIS.md` Section 8 — still good to lock in?

Say "go ahead" or tell me what to change, and I'll start Phase 3: the actual SQLAlchemy models and migration script.
