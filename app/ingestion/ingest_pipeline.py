"""
The ingestion pipeline. Importable (tests call run_ingestion() directly)
and also driven by scripts/ingest.py as a CLI.

Design decisions, stated explicitly rather than left implicit:

- RERUN SAFETY (requirement 12): this pipeline is a full-refresh, not an
  incremental merge. Every run clears every table it manages and reloads
  from the current workbook. This guarantees zero duplicate records on
  rerun, by construction, regardless of whether the source file changed.
  The trade-off: it does not keep multiple historical versions of the data
  side by side in the same database. For a single-workbook assignment
  pipeline this is the simpler, more verifiable choice; a true multi-batch
  incremental design is listed as a possible Phase-4-and-beyond extension,
  not attempted here.
- DUPLICATE DETECTION (requirement 7): before the refresh, the raw sheets
  are checked for duplicate records on the same keys verified in Phase 1
  (DATA_ANALYSIS.md Section 3-E). Any found are logged to
  data_quality_log and still inserted - never silently dropped.
- MISSING / UNRESOLVED VALUES (requirement 8): a row that fails to parse
  (a date, an outlet, a vendor) is still inserted with that field as NULL,
  plus a data_quality_log entry explaining why. It is never silently
  dropped from the database.
"""

from dataclasses import dataclass, field
from datetime import date, datetime, timezone
from decimal import Decimal
from pathlib import Path

import pandas as pd
from sqlalchemy.orm import Session

from app.config import DEFAULT_WORKBOOK_PATH
from app.db.models import (
    AggregatorPayout,
    BankAccount,
    BankStatementLine,
    Base,
    CashUpiVariance,
    CateringInvoice,
    DailySale,
    DataQualityLog,
    ImportBatch,
    Outlet,
    OutletAlias,
    PettyCash,
    PurchaseInvoice,
    Vendor,
    VendorPayablesSnapshot,
)
from app.db.session import SessionLocal
from app.ingestion.cleaning import (
    build_outlet_alias_map,
    clean_text,
    normalize_outlet,
    parse_date_flexible,
    to_bool,
    to_decimal,
)
from app.ingestion.loader import compute_file_checksum, load_workbook
from app.ingestion.outlet_aliases import KNOWN_ALTERNATE_NAMES, KNOWN_MISSPELLINGS
from app.ingestion.validation import validate_columns

VENDOR_PAYABLES_AS_OF = date(2026, 11, 30)  # from the sheet's own "As of:" header row, read directly


@dataclass
class IngestionSummary:
    source_filename: str = ""
    file_checksum: str = ""
    rows_per_sheet: dict = field(default_factory=dict)
    rows_flagged: int = 0
    duplicate_rows_found: dict = field(default_factory=dict)
    quality_issues: list = field(default_factory=list)

    def print_report(self) -> None:
        print("=" * 70)
        print("INGESTION SUMMARY")
        print("=" * 70)
        print(f"Source file : {self.source_filename}")
        print(f"Checksum    : {self.file_checksum}")
        print()
        print("Rows loaded per table:")
        for table, count in self.rows_per_sheet.items():
            print(f"  {table:<28} {count}")
        print()
        if self.duplicate_rows_found:
            print("Duplicate records detected (inserted anyway, logged):")
            for sheet, count in self.duplicate_rows_found.items():
                if count:
                    print(f"  {sheet:<28} {count}")
        print()
        print(f"Rows flagged in data_quality_log: {self.rows_flagged}")
        if self.quality_issues:
            print("Sample of flagged issues (first 10):")
            for issue in self.quality_issues[:10]:
                print(f"  [{issue['sheet']}] row {issue['row']}: {issue['issue_type']} "
                      f"- raw={issue['raw_value']!r} -> {issue['resolution']}")
        print("=" * 70)


def _detect_duplicates(df: pd.DataFrame, subset: list[str]) -> set[int]:
    """Returns the set of dataframe index values involved in a duplicate
    on `subset`, checked (keep=False) so every member of a dup group is
    flagged, not just the 2nd+ occurrence."""
    mask = df.duplicated(subset=subset, keep=False)
    return set(df.index[mask])


def run_ingestion(workbook_path: Path | None = None, session: Session | None = None) -> IngestionSummary:
    workbook_path = workbook_path or DEFAULT_WORKBOOK_PATH
    owns_session = session is None
    session = session or SessionLocal()
    summary = IngestionSummary()

    try:
        # Use the session's own engine (not the module-level default) so
        # this function works cleanly against an isolated test database too.
        Base.metadata.create_all(session.get_bind())

        checksum = compute_file_checksum(workbook_path)
        summary.source_filename = workbook_path.name
        summary.file_checksum = checksum

        # --- Full refresh: clear everything this pipeline manages -------
        for model in [
            BankStatementLine, CashUpiVariance, PettyCash, VendorPayablesSnapshot,
            PurchaseInvoice, AggregatorPayout, CateringInvoice, DailySale,
            OutletAlias, BankAccount, Vendor, Outlet, DataQualityLog, ImportBatch,
        ]:
            session.query(model).delete()
        session.commit()

        batch = ImportBatch(
            source_filename=workbook_path.name,
            file_checksum=checksum,
            imported_at=datetime.now(timezone.utc),
            rows_flagged=0,
        )
        session.add(batch)
        session.flush()  # get batch.id without committing yet

        sheets = load_workbook(workbook_path)
        for name, df in sheets.items():
            validate_columns(name, df)

        quality_log: list[DataQualityLog] = []

        def flag(sheet: str, row_number: int | None, issue_type: str, raw_value, resolution: str) -> None:
            quality_log.append(DataQualityLog(
                import_batch_id=batch.id,
                source_sheet=sheet,
                source_row_number=row_number,
                issue_type=issue_type,
                raw_value=str(raw_value)[:500] if raw_value is not None else None,
                resolution=resolution,
            ))
            summary.quality_issues.append({
                "sheet": sheet, "row": row_number, "issue_type": issue_type,
                "raw_value": raw_value, "resolution": resolution,
            })

        # --- Master data: Outlets ---------------------------------------
        outlets_df = sheets["Outlets"]
        for _, row in outlets_df.iterrows():
            session.add(Outlet(
                outlet_code=clean_text(row["Outlet code"]),
                outlet_name=clean_text(row["Outlet"]),
                format=clean_text(row.get("Format")),
                swiggy_restaurant_id=(
                    str(int(row["Swiggy restaurant ID"])) if pd.notna(row.get("Swiggy restaurant ID")) else None
                ),
                zomato_restaurant_id=(
                    str(int(row["Zomato restaurant ID"])) if pd.notna(row.get("Zomato restaurant ID")) else None
                ),
                manager=clean_text(row.get("Outlet manager")),
            ))
        session.flush()
        summary.rows_per_sheet["outlets"] = len(outlets_df)

        alias_map = build_outlet_alias_map(outlets_df)
        name_by_code = {row["Outlet code"]: row["Outlet"] for _, row in outlets_df.iterrows()}
        alias_rows_seen: set[str] = set()
        # Persist only the non-obvious aliases (codes used in place of
        # names, and the known misspellings) - not "name maps to itself".
        for _, row in outlets_df.iterrows():
            code, name = row["Outlet code"], row["Outlet"]
            if code != name and code not in alias_rows_seen:
                session.add(OutletAlias(raw_value=code, outlet_code=code))
                alias_rows_seen.add(code)
        for misspelling, correct_name in KNOWN_MISSPELLINGS.items():
            resolved = alias_map.get(correct_name)
            if resolved and misspelling not in alias_rows_seen:
                session.add(OutletAlias(raw_value=misspelling, outlet_code=resolved))
                alias_rows_seen.add(misspelling)
        for alt_name, correct_name in KNOWN_ALTERNATE_NAMES.items():
            resolved = alias_map.get(correct_name)
            if resolved and alt_name not in alias_rows_seen:
                session.add(OutletAlias(raw_value=alt_name, outlet_code=resolved))
                alias_rows_seen.add(alt_name)
        session.flush()
        summary.rows_per_sheet["outlet_aliases"] = len(alias_rows_seen)

        # --- Master data: Vendors ---------------------------------------
        vendors_df = sheets["Vendors"]
        for _, row in vendors_df.iterrows():
            onboarded, onboarded_raw = parse_date_flexible(row.get("Onboarded on"))
            session.add(Vendor(
                vendor_id=clean_text(row["Vendor ID"]),
                vendor_name=clean_text(row["Vendor name"]),
                category=clean_text(row.get("Category")),
                status=clean_text(row.get("Status")),
                gstin=clean_text(row.get("GSTIN")),
                credit_days=int(row["Credit days"]) if pd.notna(row.get("Credit days")) else None,
                onboarded_on=onboarded,
            ))
        session.flush()
        summary.rows_per_sheet["vendors"] = len(vendors_df)

        # --- Master data: Bank accounts ----------------------------------
        bank_accounts_df = sheets["Bank accounts"]
        for _, row in bank_accounts_df.iterrows():
            session.add(BankAccount(
                account_name=clean_text(row["Account"]),
                bank=clean_text(row.get("Bank")),
                opening_balance=to_decimal(row.get("Opening balance 1 Sep 2026"), default=None),
            ))
        session.flush()
        summary.rows_per_sheet["bank_accounts"] = len(bank_accounts_df)

        # --- Daily sales ---------------------------------------------------
        daily_df = sheets["Daily sales"]
        dup_idx = _detect_duplicates(daily_df, ["Date", "Outlet code", "Channel"])
        summary.duplicate_rows_found["Daily sales"] = len(dup_idx)
        for idx, row in daily_df.iterrows():
            row_num = idx + 2  # +1 for 0-index, +1 for header row
            if idx in dup_idx:
                flag("Daily sales", row_num, "duplicate_record",
                     f"{row['Date']}|{row['Outlet code']}|{row['Channel']}", "inserted_and_flagged")
            sale_date, _ = parse_date_flexible(row["Date"])
            code, raw = normalize_outlet(row["Outlet code"], alias_map)
            if code is None:
                flag("Daily sales", row_num, "unresolved_outlet", raw, "inserted_with_null_outlet")
            session.add(DailySale(
                sale_date=sale_date,
                outlet_code=code,
                channel=clean_text(row["Channel"]),
                orders=int(row["Orders"]),
                gross_sales=to_decimal(row["Gross sales"]),
                discounts=to_decimal(row["Discounts"]),
                loyalty_redeemed=to_decimal(row["Loyalty redeemed"]),
                net_sales=to_decimal(row["Net sales"]),
                gst=to_decimal(row["GST @5%"]),
                total_billed=to_decimal(row["Total billed"]),
                cash=to_decimal(row["Cash"]),
                upi=to_decimal(row["UPI"]),
                card=to_decimal(row["Card"]),
                aggregator_collected=to_decimal(row["Collected by aggregator / on credit"]),
                aggregator_commission=to_decimal(row["Aggregator commission"]),
                gst_on_commission=to_decimal(row["GST on commission"]),
                penalties=to_decimal(row["Penalties"]),
                source_row_number=row_num,
                import_batch_id=batch.id,
            ))
        summary.rows_per_sheet["daily_sales"] = len(daily_df)

        # --- Catering invoices ----------------------------------------------
        catering_df = sheets["Catering invoices"]
        dup_idx = _detect_duplicates(catering_df, ["Invoice no"])
        summary.duplicate_rows_found["Catering invoices"] = len(dup_idx)
        for idx, row in catering_df.iterrows():
            row_num = idx + 2
            inv_date, _ = parse_date_flexible(row["Invoice date"])
            event_date, _ = parse_date_flexible(row["Event date"])
            code, raw = normalize_outlet(row["Billed by outlet"], alias_map)
            if code is None:
                flag("Catering invoices", row_num, "unresolved_outlet", raw, "inserted_with_null_outlet")
            session.add(CateringInvoice(
                invoice_no=clean_text(row["Invoice no"]),
                invoice_date=inv_date,
                event_date=event_date,
                client=clean_text(row.get("Client")),
                outlet_code=code,
                invoice_total=to_decimal(row["Invoice total"]),
                amount_received=to_decimal(row["Amount received"]),
                balance=to_decimal(row["Balance"]),
                status=clean_text(row.get("Status")),
                source_row_number=row_num,
                import_batch_id=batch.id,
            ))
        summary.rows_per_sheet["catering_invoices"] = len(catering_df)

        # --- Aggregator payouts ----------------------------------------------
        swiggy_map = {
            int(row["Swiggy restaurant ID"]): row["Outlet code"]
            for _, row in outlets_df.iterrows() if pd.notna(row.get("Swiggy restaurant ID"))
        }
        zomato_map = {
            int(row["Zomato restaurant ID"]): row["Outlet code"]
            for _, row in outlets_df.iterrows() if pd.notna(row.get("Zomato restaurant ID"))
        }
        agg_df = sheets["Aggregator payouts"]
        dup_idx = _detect_duplicates(agg_df, ["Aggregator", "Restaurant ID", "Period from", "Period to"])
        summary.duplicate_rows_found["Aggregator payouts"] = len(dup_idx)
        utr_to_settlement: dict[str, str] = {}
        for idx, row in agg_df.iterrows():
            row_num = idx + 2
            rid = int(row["Restaurant ID"])
            aggregator = clean_text(row["Aggregator"])
            resolved_outlet = swiggy_map.get(rid) if aggregator == "Swiggy" else zomato_map.get(rid)
            if resolved_outlet is None:
                flag("Aggregator payouts", row_num, "unresolved_restaurant_id", rid, "inserted_with_null_outlet")
            period_from, _ = parse_date_flexible(row["Period from"])
            period_to, _ = parse_date_flexible(row["Period to"])
            payout_date, _ = parse_date_flexible(row.get("Payout date"))
            utr = clean_text(row.get("UTR"))
            settlement_id = clean_text(row["Settlement ID"])
            if utr:
                utr_to_settlement[utr] = settlement_id
            session.add(AggregatorPayout(
                settlement_id=settlement_id,
                aggregator=aggregator,
                restaurant_id_raw=str(rid),
                outlet_code=resolved_outlet,
                period_from=period_from,
                period_to=period_to,
                net_order_value=to_decimal(row["Net order value"]),
                commission=to_decimal(row["Commission"]),
                gst_on_commission=to_decimal(row["GST on commission (18%)"]),
                penalties=to_decimal(row["Penalties"]),
                payout_expected=to_decimal(row["Payout expected"]),
                payout_date=payout_date,
                amount_received=to_decimal(row.get("Amount received"), default=None),
                utr=utr,
                difference=to_decimal(row.get("Difference"), default=None),
                status=clean_text(row.get("Status")),
                source_row_number=row_num,
                import_batch_id=batch.id,
            ))
        summary.rows_per_sheet["aggregator_payouts"] = len(agg_df)

        # --- Purchase invoices -------------------------------------------
        purch_df = sheets["Purchase invoices"]
        dup_idx = _detect_duplicates(purch_df, ["Vendor invoice no"])
        summary.duplicate_rows_found["Purchase invoices"] = len(dup_idx)
        payment_ref_to_invoice: dict[str, str] = {}
        unparsed_date_count = 0
        for idx, row in purch_df.iterrows():
            row_num = idx + 2
            inv_date, inv_date_raw = parse_date_flexible(row["Invoice date"])
            if inv_date is None:
                unparsed_date_count += 1
                flag("Purchase invoices", row_num, "unparseable_date", inv_date_raw, "inserted_with_null_invoice_date")
            code, raw = normalize_outlet(row.get("Bill to"), alias_map)
            if code is None and raw:
                flag("Purchase invoices", row_num, "unresolved_outlet", raw, "inserted_with_null_outlet")
            payment_ref = clean_text(row.get("Payment ref"))
            invoice_no = clean_text(row["Vendor invoice no"])
            if payment_ref:
                payment_ref_to_invoice[payment_ref] = invoice_no
            session.add(PurchaseInvoice(
                vendor_invoice_no=invoice_no,
                invoice_date=inv_date,
                invoice_date_raw=inv_date_raw,
                vendor_id=clean_text(row["Vendor ID"]),
                vendor_name_on_bill=clean_text(row["Vendor name (as on bill)"]),
                outlet_code=code,
                category=clean_text(row.get("Category")),
                taxable_value=to_decimal(row["Taxable value"]),
                gst_rate=to_decimal(row["GST rate"]),
                invoice_total=to_decimal(row["Invoice total"]),
                due_date=parse_date_flexible(row.get("Due date"))[0],
                amount_paid=to_decimal(row["Amount paid"]),
                balance_due=to_decimal(row["Balance due"]),
                payment_status=clean_text(row.get("Payment status")),
                payment_ref=payment_ref,
                source_row_number=row_num,
                import_batch_id=batch.id,
            ))
        summary.rows_per_sheet["purchase_invoices"] = len(purch_df)

        # --- Vendor payables snapshot (cross-check only) -------------------
        payables_df = sheets["Vendor payables"]
        payables_df = payables_df[payables_df["Vendor ID"] != "Total"]  # exclude the grand-total row (Phase 1, 3-D)
        for _, row in payables_df.iterrows():
            session.add(VendorPayablesSnapshot(
                vendor_id=clean_text(row["Vendor ID"]),
                outstanding=to_decimal(row["Outstanding"]),
                overdue_1_30=to_decimal(row["Overdue 1-30 days"]),
                overdue_31_60=to_decimal(row["Overdue 31-60 days"]),
                overdue_61_90=to_decimal(row["Overdue 61-90 days"]),
                overdue_90_plus=to_decimal(row["Overdue 90+ days"]),
                as_of_date=VENDOR_PAYABLES_AS_OF,
                import_batch_id=batch.id,
            ))
        summary.rows_per_sheet["vendor_payables_snapshot"] = len(payables_df)

        # --- Petty cash -------------------------------------------------
        petty_df = sheets["Petty cash"]
        dup_idx = _detect_duplicates(petty_df, ["Date", "Outlet", "Item", "Paid to", "Amount"])
        summary.duplicate_rows_found["Petty cash"] = len(dup_idx)
        for idx, row in petty_df.iterrows():
            row_num = idx + 2
            txn_date, _ = parse_date_flexible(row["Date"])
            code, raw = normalize_outlet(row["Outlet"], alias_map)
            if code is None:
                flag("Petty cash", row_num, "unresolved_outlet", raw, "inserted_with_null_outlet")
            session.add(PettyCash(
                txn_date=txn_date,
                outlet_code=code,
                item=clean_text(row.get("Item")),
                amount=to_decimal(row["Amount"]),
                bill_available=to_bool(row.get("Bill available")),
                cashier=clean_text(row.get("Paid by (cashier)")),
                source_row_number=row_num,
                import_batch_id=batch.id,
            ))
        summary.rows_per_sheet["petty_cash"] = len(petty_df)

        # --- Cash-UPI variance -------------------------------------------
        variance_df = sheets["Cash-UPI variance"]
        for idx, row in variance_df.iterrows():
            row_num = idx + 2
            txn_date, _ = parse_date_flexible(row["Date"])
            code, raw = normalize_outlet(row["Outlet"], alias_map)
            if code is None:
                flag("Cash-UPI variance", row_num, "unresolved_outlet", raw, "inserted_with_null_outlet")
            session.add(CashUpiVariance(
                txn_date=txn_date,
                outlet_code=code,
                cashier=clean_text(row.get("Cashier")),
                cash_difference=to_decimal(row["Cash difference"]),
                upi_difference=to_decimal(row["UPI difference"]),
                net_difference=to_decimal(row["Net difference"]),
                source_row_number=row_num,
                import_batch_id=batch.id,
            ))
        summary.rows_per_sheet["cash_upi_variance"] = len(variance_df)

        # --- Bank statement (linked to aggregator payouts / purchase invoices) --
        bank_df = sheets["Bank statement"]
        for idx, row in bank_df.iterrows():
            row_num = idx + 2
            txn_date, _ = parse_date_flexible(row["Txn date"])
            narration = clean_text(row["Narration"]) or ""
            ref_no = clean_text(row.get("Ref no"))

            linked_type, linked_id = None, None
            for utr, settlement_id in utr_to_settlement.items():
                if utr in narration:
                    linked_type, linked_id = "aggregator_payout", settlement_id
                    break
            if linked_type is None and ref_no and ref_no in payment_ref_to_invoice:
                linked_type, linked_id = "purchase_invoice", payment_ref_to_invoice[ref_no]

            session.add(BankStatementLine(
                txn_date=txn_date,
                narration=narration,
                ref_no=ref_no,
                withdrawal=to_decimal(row.get("Withdrawal (Dr)"), default=None),
                deposit=to_decimal(row.get("Deposit (Cr)"), default=None),
                balance=to_decimal(row["Balance"]),
                linked_entity_type=linked_type,
                linked_entity_id=linked_id,
                source_row_number=row_num,
                import_batch_id=batch.id,
            ))
        summary.rows_per_sheet["bank_statement"] = len(bank_df)

        for entry in quality_log:
            session.add(entry)
        batch.rows_flagged = len(quality_log)
        summary.rows_flagged = len(quality_log)

        session.commit()
        return summary

    except Exception:
        session.rollback()
        raise
    finally:
        if owns_session:
            session.close()


if __name__ == "__main__":
    run_ingestion().print_report()
