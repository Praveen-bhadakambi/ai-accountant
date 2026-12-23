# AI Accountant — Restaurant Financial Intelligence Assistant

Karbon Card Intern-Engineering (VA) assignment. A Telegram bot that answers natural-language financial questions about an 8-outlet Bengaluru restaurant chain — built on top, not instead of, deterministic SQL/Pandas calculations: **the LLM never computes a number**, it only picks which pre-written, pytest-tested function to call and phrases the already-computed result.

```
"How much did Zomato pay us in October?"  ->  ₹2,300,066.65
```
— traced back to 40 real settlement rows and 248 real sales rows, independently cross-checked against the raw workbook. See `VALIDATION_REPORT.md` for the full methodology.

## What it answers

- **Zomato/Swiggy reconciliation**: what an aggregator paid vs. what sales recorded, per outlet, with the gap explained by real commission/GST/penalty figures
- **Vendor outstanding**: who's unpaid, who's partially paid, who's overdue (and by how much — not their whole balance, just the overdue portion)
- **Outlet performance**: ranked by net sales, any month, with month-over-month comparison
- **Cash position**: current bank balance, and the effect of paying overdue vendors
- **Data quality**: what messy data was found and fixed during ingestion (dates, misspelled/coded outlet names, duplicates)
- Follow-up questions, with per-user conversation memory ("What about November?")

## Architecture

```mermaid
flowchart TD
    U[Restaurant owner] -->|Telegram message| TG[Telegram Bot API]
    TG -->|Webhook| FA[FastAPI /telegram/webhook]
    FA --> LLM1[LLM: pick a tool + extract arguments\nGroq, function-calling]
    LLM1 --> CALC[Calculation Engine\nPython + SQLAlchemy + Decimal]
    CALC <--> DB[(SQLite, full-refresh from the workbook)]
    CALC --> LLM2[LLM: phrase the answer\nfrom the computed result ONLY]
    LLM2 --> OUT[Reply: text + source citation + table]
    OUT --> U
```

Full diagrams, database ER model, and the reasoning behind every design choice: `ARCHITECTURE.md`.

## Project structure

```
app/
├── config.py            # all env-var reading, nowhere else
├── db/                  # SQLAlchemy models + session
├── ingestion/            # loads, cleans, validates the Excel workbook into SQLite
├── calculations/         # the ONLY place financial numbers are computed
├── llm/                  # intent parsing, routing, answer phrasing (Groq)
├── api/                  # FastAPI routes
└── telegram/              # bot handlers (polling for local dev, webhook for production)
scripts/                  # ingest.py, demo scripts, the local polling bot runner
tests/                    # 140+ tests — see Testing below
```

## Setup (local development)

```powershell
git clone https://github.com/<your-username>/ai-accountant.git
cd ai-accountant
python -m venv venv
.\venv\Scripts\Activate.ps1
pip install -r requirements.txt
copy .env.example .env
notepad .env   # fill in LLM_API_KEY (Groq) and TELEGRAM_BOT_TOKEN (BotFather) — see TELEGRAM_SETUP.md
```

Place the workbook at `data\Restaurant_chain_dummy_data_Sep-Nov_2026.xlsx`, then:

```powershell
python scripts\ingest.py
```

## Database setup

The app uses SQLite via SQLAlchemy, with every table portable to Postgres by a one-line `DATABASE_URL` change (no SQLite-specific query syntax anywhere). `scripts\ingest.py` is a **full refresh**: every run clears and reloads every table from the current workbook, so it's always safe to re-run and never produces duplicates. See `ARCHITECTURE.md` Section 3 for the full schema and `DATA_ANALYSIS.md` for how every column maps back to the original sheets.

## Running it

Two terminals:
```powershell
uvicorn app.main:app --reload
```
```powershell
python scripts\run_telegram_bot_polling.py
```
Then message your bot on Telegram. (Production uses a webhook instead of polling — see `DEPLOYMENT.md`.)

## API documentation

Interactive docs (Swagger UI), generated automatically from the code: **http://127.0.0.1:8000/docs** once the server is running.

| Endpoint | Purpose |
|---|---|
| `GET /health` | Service + database check |
| `POST /ask` | Natural-language question (`{"question": "...", "chat_id": "optional"}`) |
| `GET /reconciliation` | Aggregator reconciliation (`aggregator`, `year`, `month`, `outlet`, `by_outlet`) |
| `GET /vendors/outstanding` | Vendor balances (`vendor`, `as_of`, `overdue_only`) |
| `GET /outlets/performance` | Outlet ranking (`year`, `month`) |
| `GET /data-quality` | What the ingestion pipeline flagged |
| `POST /telegram/webhook` | Production Telegram integration (not for direct use) |

## Testing

```powershell
python -m pytest tests\ -v
```
**140+ tests**, covering: ingestion/cleaning against every real messy-data case found (4 date formats, misspelled/coded outlet names, duplicate detection proven with synthetic injection — not just "found zero in clean data"), database integrity, every calculation function independently verified against the raw workbook, LLM intent parsing and routing (with a fake client — no network needed), every API endpoint, Telegram access control and webhook security, conversation-context isolation per user.

## Financial validation methodology

Every mandatory and bonus financial question was independently recomputed directly from the raw Excel workbook with pandas — **outside** the application — and compared against what the app actually returns. One real bug was found this way (vendor overdue liability overstated by 61%) and fixed, with a regression test locking in the correct value. Full question-by-question comparison table: **`VALIDATION_REPORT.md`**.

## Sample conversations (real, from live testing — not fabricated)

> **You:** How much did Zomato pay us in October?
> **Bot:** Zomato paid you ₹2,300,066.65 for October. The expected payout was higher (₹2,420,192.77), but two settlements are still pending and weren't counted in the amount received.
>
> Source: aggregator_payouts (40 rows); daily_sales (248 rows)

> **You:** Which vendors haven't we paid, and how much do we owe them?
> **Bot:** We have 50 vendors with a total of ₹4,211,215.50 still outstanding. The only vendors with no payment at all are Sri Renuka Dairy Products Agencies (₹288,970.50), Green Valley Beverages (₹208,222.80)...
> **YOU:** Compare Zomato payouts to sales for each outlet in October, which gap is biggest?
> "What about September?" — to show the follow-up/conversation-memory feature working.
>
> Source: purchase_invoices (150 rows)

> **You:** Which outlet did best last month?
> **Bot:** Koramangala topped November 2026 with net sales of ₹2,401,319. It edged out Indiranagar (₹2,348,949) and Whitefield (₹2,112,122).
>
> Source: daily_sales (2,946 rows)
>
> Rank  Outlet       Net Sales
> ----  -----------  ------------
> 1     Koramangala  ₹2,401,319.00
> 2     Indiranagar  ₹2,348,949.00

> **You:** What about November? *(follow-up, same chat, no outlet/vendor restated)*
> **Bot:** As of 30 Nov 2026 you have 50 vendors with a total outstanding of ₹4,211,215.50...

## AI coding tool usage disclosure

This entire project was built with **Claude (Anthropic)** as the implementation partner, across 10 explicit phases (data analysis -> architecture -> ingestion -> calculation engine -> LLM integration -> FastAPI -> Telegram -> advanced features -> testing/validation -> deployment). For every phase: Claude wrote the code, **actually ran it** against the real workbook/database in its own sandboxed environment, and reported real output — not just written-and-assumed-correct code. Several real bugs were caught this way before reaching me, including a reconciliation calculation that mixed two different row sets, and a vendor-overdue-liability calculation that overstated the figure by 61% (both documented with root cause in `VALIDATION_REPORT.md`). I directed each phase's scope, reviewed the output, ran the delivered code and tests on my own machine (PowerShell commands provided for every step), and personally verified the live Telegram bot against the three mandatory questions before accepting any phase as complete.

## Known limitations

- `Summary` sheet (Sep-Nov pre-aggregated report) is used as a cross-check source, not ingested as its own table — it's several stacked mini-tables, not one, and parsing it wasn't needed since every figure it holds is independently reproduced from the transactional sheets instead.
- SQLite on Render's free tier is not persistent across restarts — a deliberate, documented trade-off (see `DEPLOYMENT.md`); nothing financial is at risk since the database is fully rebuilt from the workbook on every boot.
- No multi-step/multi-tool questions yet (e.g. "which vendors are overdue AND what happens to cash" in one message) — currently answered as two follow-up questions instead of one combined call.
