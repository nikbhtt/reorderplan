"""Markdown, CSV and JSON outputs."""
from __future__ import annotations

import csv
import io
import json
from collections import Counter

from .plan import Policy, SkuPlan

PLAN_COLUMNS = [
    "sku", "name", "supplier", "on_hand", "on_order", "lead_time_days", "avg_daily_demand",
    "std_daily_demand", "safety_stock", "reorder_point", "order_up_to", "inventory_position",
    "order_qty", "unit_cost", "order_value", "days_of_cover", "stockout_date", "alerts",
]


def plan_row(p: SkuPlan) -> dict:
    return {
        "sku": p.sku, "name": p.name, "supplier": p.supplier,
        "on_hand": p.on_hand, "on_order": p.on_order, "lead_time_days": p.lead_time_days,
        "avg_daily_demand": round(p.avg_daily_demand, 3), "std_daily_demand": round(p.std_daily_demand, 3),
        "safety_stock": round(p.safety_stock, 1), "reorder_point": round(p.reorder_point, 1),
        "order_up_to": round(p.order_up_to, 1), "inventory_position": p.inventory_position,
        "order_qty": p.order_qty, "unit_cost": p.unit_cost, "order_value": round(p.order_value, 2),
        "days_of_cover": None if p.days_of_cover is None else round(p.days_of_cover, 1),
        "stockout_date": p.stockout_date.isoformat() if p.stockout_date else None,
        "alerts": "; ".join(a.code for a in p.alerts),
    }


def to_csv(plans: list[SkuPlan]) -> str:
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=PLAN_COLUMNS, lineterminator="\n")
    w.writeheader()
    for p in plans:
        w.writerow({k: ("" if v is None else v) for k, v in plan_row(p).items()})
    return buf.getvalue()


def summary(plans: list[SkuPlan]) -> dict:
    sev = Counter(a.severity for p in plans for a in p.alerts)
    orders = [p for p in plans if p.needs_order]
    return {
        "skus": len(plans),
        "skus_to_order": len(orders),
        "units_to_order": sum(p.order_qty for p in orders),
        "purchase_value": round(sum(p.order_value for p in orders), 2),
        "alerts": {k: sev.get(k, 0) for k in ("critical", "high", "medium", "low", "info")},
        "suppliers": sorted({p.supplier for p in orders}),
    }


def to_json(plans: list[SkuPlan], policy: Policy, warnings: list[str]) -> str:
    return json.dumps({
        "as_of": policy.as_of.isoformat(),
        "policy": {"lookback_days": policy.lookback_days, "service_level": policy.service_level,
                   "review_period_days": policy.review_period_days, "overstock_days": policy.overstock_days},
        "summary": summary(plans),
        "warnings": warnings,
        "skus": [dict(plan_row(p), alerts=[a.__dict__ for a in p.alerts]) for p in plans],
    }, indent=2)


def _n(x: float) -> str:
    return f"{x:,.0f}"


def to_markdown(plans: list[SkuPlan], policy: Policy, warnings: list[str]) -> str:
    s = summary(plans)
    out = [f"# Reorder plan as of {policy.as_of:%d %b %Y}", ""]
    out.append(f"{s['skus']} SKUs planned from {policy.lookback_days} days of sales at a "
               f"{policy.service_level:.0%} service level, {policy.review_period_days:g}-day review period.")
    out.append("")
    out.append(f"**Order now:** {s['skus_to_order']} SKUs, {s['units_to_order']:,} units, "
               f"purchase value {s['purchase_value']:,.2f}.")
    a = s["alerts"]
    out.append(f"Alerts: {a['critical']} critical, {a['high']} high, {a['medium']} medium, {a['low']} low, {a['info']} info.")
    out.append("")
    orders = [p for p in plans if p.needs_order]
    if orders:
        out += ["## Purchase list", "", "| Supplier | SKU | Name | Order qty | Value | On hand | ROP | Stockout |", "|---|---|---|---:|---:|---:|---:|---|"]
        for p in sorted(orders, key=lambda p: (p.supplier, p.sku)):
            so = f"{p.stockout_date:%d %b}" if p.stockout_date else "-"
            out.append(f"| {p.supplier} | {p.sku} | {p.name} | {p.order_qty:,} | {p.order_value:,.2f} | {_n(p.on_hand)} | {_n(p.reorder_point)} | {so} |")
        out.append("")
    alerts = [(p, al) for p in plans for al in p.alerts if al.severity != "info"]
    if alerts:
        out += ["## Alerts", "", "| Severity | SKU | Check | Detail |", "|---|---|---|---|"]
        for p, al in sorted(alerts, key=lambda x: ({"critical": 0, "high": 1, "medium": 2, "low": 3}[x[1].severity], x[0].sku)):
            out.append(f"| {al.severity.upper()} | {p.sku} | {al.code} | {al.detail} |")
        out.append("")
    if warnings:
        out += ["## Warnings", ""] + [f"- {w}" for w in warnings] + [""]
    return "\n".join(out)
