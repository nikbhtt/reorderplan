"""reorderplan SALES.csv STOCK.csv [options]

Exit codes: 0 no alerts at or above --fail-on, 1 alerts at or above it,
2 bad input.
"""
from __future__ import annotations

import argparse
import sys
from datetime import date
from pathlib import Path

from .excel import write_workbook
from .loaders import LoadError, load_sales, load_stock
from .plan import SEVERITY_ORDER, Policy, plan_all
from .report import to_csv, to_json, to_markdown


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="reorderplan", description="Reorder points, purchase list and stockout alerts from sales and stock CSVs.")
    p.add_argument("sales")
    p.add_argument("stock")
    p.add_argument("--as-of", help="planning date (default: latest sale date)")
    p.add_argument("--lookback", type=int, default=56, help="days of sales history to use (default 56)")
    p.add_argument("--service-level", type=float, default=0.95, help="target in-stock probability during lead time (default 0.95)")
    p.add_argument("--review-days", type=float, default=7, help="days between ordering cycles (default 7)")
    p.add_argument("--overstock-days", type=float, default=120)
    p.add_argument("--format", choices=["md", "csv", "json"], default="md")
    p.add_argument("--out", help="write the report here instead of stdout")
    p.add_argument("--xlsx", help="also write the purchase-list workbook here")
    p.add_argument("--fail-on", choices=["critical", "high", "medium", "low"], default="critical")
    a = p.parse_args(argv)
    try:
        sales = load_sales(a.sales)
        stock = load_stock(a.stock)
        if not stock:
            raise LoadError("stock file has no SKUs")
        as_of = date.fromisoformat(a.as_of) if a.as_of else max((s.day for s in sales), default=date.today())
        policy = Policy(as_of=as_of, lookback_days=a.lookback, service_level=a.service_level,
                        review_period_days=a.review_days, overstock_days=a.overstock_days)
    except (OSError, LoadError, ValueError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    plans, warnings = plan_all(stock, sales, policy)
    text = {"md": lambda: to_markdown(plans, policy, warnings), "csv": lambda: to_csv(plans),
            "json": lambda: to_json(plans, policy, warnings)}[a.format]()
    if a.out:
        Path(a.out).write_text(text, encoding="utf-8")
    else:
        sys.stdout.write(text if text.endswith("\n") else text + "\n")
    if a.xlsx:
        write_workbook(plans, policy, warnings, a.xlsx)
        print(f"wrote {a.xlsx}", file=sys.stderr)
    limit = SEVERITY_ORDER[a.fail_on]
    hit = any(SEVERITY_ORDER[al.severity] <= limit for pl in plans for al in pl.alerts)
    return 1 if hit else 0
