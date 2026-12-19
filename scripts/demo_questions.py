"""
Demonstrates the calculation engine answering the assignment's actual
mandatory and bonus questions, using the real ingested data. Run this
after scripts/ingest.py.

Usage:
    python scripts\\demo_questions.py
"""

import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.calculations.aggregator import get_aggregator_reconciliation, get_aggregator_reconciliation_by_outlet  # noqa: E402
from app.calculations.cash import get_cash_position  # noqa: E402
from app.calculations.sales import get_outlet_ranking  # noqa: E402
from app.calculations.vendors import get_vendor_outstanding  # noqa: E402
from app.db.session import SessionLocal  # noqa: E402


def main() -> None:
    session = SessionLocal()
    sep = "=" * 78

    print(sep)
    print("Q1: How much did Zomato pay us in October, and does it match our sales?")
    print(sep)
    r = get_aggregator_reconciliation(session, "Zomato", 2026, 10)
    s, rec = r.result["sales_side"], r.result["reconciliation"]
    settle = r.result["settlement_side"]
    print(f"Zomato paid out (Payout date in Oct, {settle['settlements_paid_out']} of "
          f"{settle['settlements_paid_out'] + settle['settlements_pending']} settlements): "
          f"Rs {settle['amount_received']}")
    print(f"Zomato sales recorded in Oct (POS, {r.sources[0].row_count} rows): Net sales Rs {s['net_sales']}")
    print(f"Aggregator's own Net order value for the same payouts: Rs {settle['net_order_value']}")
    print(f"Gap (sales - settlement): Rs {rec['sales_vs_settlement_gap']}")
    for w in r.warnings:
        print(f"  [!] {w}")
    print()

    print(sep)
    print("Q2: Which vendors haven't we paid, and how much do we owe them?")
    print(sep)
    r = get_vendor_outstanding(session, as_of=date(2026, 11, 30))
    unpaid_or_partial = [v for v in r.result["vendors"] if v["outstanding"] > 0]
    print(f"{len(unpaid_or_partial)} of {r.result['vendor_count']} vendors have an outstanding balance, "
          f"totaling Rs {r.result['total_outstanding']}")
    print("Top 5 by amount owed:")
    for v in unpaid_or_partial[:5]:
        print(f"  {v['vendor_name']:<45} Rs {v['outstanding']:>12}  ({v['status']}, overdue={v['overdue']})")
    print()

    print(sep)
    print("Q3: Which outlet did best last month (November 2026)?")
    print(sep)
    r = get_outlet_ranking(session, 2026, 11)
    print(f"Best outlet: {r.result['best_outlet']} (Net sales Rs {r.result['best_outlet_net_sales']})")
    for row in r.result["ranking"]:
        print(f"  #{row['rank']} {row['outlet_name']:<18} Rs {row['net_sales']:>12}  "
              f"(after aggregator commission: Rs {row['net_sales_after_commission']})")
    print()

    print(sep)
    print("BONUS: Compare Zomato payouts to sales for each outlet in October - biggest gap?")
    print(sep)
    r = get_aggregator_reconciliation_by_outlet(session, "Zomato", 2026, 10)
    print(f"Biggest gap: {r.result['biggest_gap_outlet']} (Rs {r.result['biggest_gap_amount']})")
    for row in r.result["by_outlet"]:
        print(f"  {row['outlet_name']:<18} sales Rs {row['net_sales']:>10}  "
              f"settlement Rs {row['net_order_value']:>10}  gap Rs {row['gap']:>10}")
    print()

    print(sep)
    print("BONUS: Which vendors are overdue, and what happens to cash if we pay them this week?")
    print(sep)
    r = get_cash_position(session, as_of=date(2026, 11, 30), overdue_only=True)
    print(f"Cash available (bank balance, {r.result['balance_as_of_date']}): Rs {r.result['cash_available']}")
    print(f"Overdue vendor liabilities ({r.result['vendor_count_included']} vendors): "
          f"Rs {r.result['total_vendor_liabilities']}")
    print(f"Projected balance after paying them all: Rs {r.result['projected_balance_after_payment']}")
    for a in r.assumptions:
        print(f"  [assumption] {a}")

    session.close()


if __name__ == "__main__":
    main()
