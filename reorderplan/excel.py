"""Purchase list workbook for the buyer: one sheet per view, frozen headers,
number formats, and a subtotal per supplier."""
from __future__ import annotations

from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from .plan import Policy, SkuPlan
from .report import PLAN_COLUMNS, plan_row, summary

HEAD = PatternFill("solid", fgColor="1F3A5F")
SEV_FILL = {"critical": "F8D7DA", "high": "FFE8CC", "medium": "FFF3CD", "low": "E2E3E5"}


def _header(ws, cols: list[str]) -> None:
    ws.append(cols)
    for c in ws[1]:
        c.font = Font(bold=True, color="FFFFFF")
        c.fill = HEAD
        c.alignment = Alignment(vertical="center")
    ws.freeze_panes = "A2"


def _widths(ws) -> None:
    for i, col in enumerate(ws.columns, start=1):
        longest = max((len(str(c.value)) for c in col if c.value is not None), default=8)
        ws.column_dimensions[get_column_letter(i)].width = min(60, max(9, longest + 2))


def write_workbook(plans: list[SkuPlan], policy: Policy, warnings: list[str], path: str | Path) -> Path:
    wb = Workbook()
    ws = wb.active
    ws.title = "Purchase list"
    cols = ["Supplier", "SKU", "Name", "Order qty", "Unit cost", "Order value", "On hand", "On order", "Reorder point", "Expected stockout"]
    _header(ws, cols)
    orders = sorted((p for p in plans if p.needs_order), key=lambda p: (p.supplier, p.sku))
    supplier = None
    sub = 0.0
    for p in orders + [None]:
        if supplier is not None and (p is None or p.supplier != supplier):
            ws.append([f"{supplier} total", None, None, None, None, round(sub, 2)])
            for c in ws[ws.max_row]:
                c.font = Font(bold=True)
            sub = 0.0
        if p is None:
            break
        supplier = p.supplier
        sub += p.order_value
        ws.append([p.supplier, p.sku, p.name, p.order_qty, p.unit_cost, round(p.order_value, 2), p.on_hand,
                   p.on_order, round(p.reorder_point, 1), p.stockout_date])
        ws.cell(ws.max_row, 10).number_format = "dd-mmm-yyyy"
    for row in ws.iter_rows(min_row=2, min_col=5, max_col=6):
        for c in row:
            c.number_format = "#,##0.00"
    _widths(ws)

    ws2 = wb.create_sheet("All SKUs")
    _header(ws2, PLAN_COLUMNS)
    for p in plans:
        r = plan_row(p)
        ws2.append([r[k] for k in PLAN_COLUMNS])
    _widths(ws2)

    ws3 = wb.create_sheet("Alerts")
    _header(ws3, ["Severity", "SKU", "Name", "Check", "Detail"])
    for p in plans:
        for a in p.alerts:
            if a.severity == "info":
                continue
            ws3.append([a.severity.upper(), p.sku, p.name, a.code, a.detail])
            if a.severity in SEV_FILL:
                ws3.cell(ws3.max_row, 1).fill = PatternFill("solid", fgColor=SEV_FILL[a.severity])
    _widths(ws3)

    ws4 = wb.create_sheet("Assumptions")
    s = summary(plans)
    for k, v in [("As of", policy.as_of.isoformat()), ("Look-back days", policy.lookback_days),
                 ("Service level", policy.service_level), ("Review period days", policy.review_period_days),
                 ("Overstock limit days", policy.overstock_days), ("SKUs planned", s["skus"]),
                 ("SKUs to order", s["skus_to_order"]), ("Purchase value", s["purchase_value"]),
                 ("Safety stock", "z * sqrt(L * s^2 + d^2 * sL^2)"), ("Reorder point", "d * L + safety stock")]:
        ws4.append([k, v])
    for w in warnings:
        ws4.append(["Warning", w])
    _widths(ws4)
    path = Path(path)
    wb.save(path)
    return path
