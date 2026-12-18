"""Read sales and stock CSV exports with forgiving column names.

Sales: one row per sale line or per day, with a date, a SKU and a quantity.
Stock: one row per SKU with on-hand, on-order, lead time and buying constraints.
"""
from __future__ import annotations

import csv
import re
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path


class LoadError(ValueError):
    pass


def _key(name: str) -> str:
    return re.sub(r"[^a-z0-9]", "", name.lower())


SALES_ALIASES = {
    "date": ["date", "orderdate", "invoicedate", "saledate", "day", "billdate"],
    "sku": ["sku", "itemcode", "productcode", "item", "productid", "skucode", "article"],
    "qty": ["qty", "quantity", "unitssold", "units", "qtysold", "soldqty"],
}

STOCK_ALIASES = {
    "sku": SALES_ALIASES["sku"],
    "name": ["name", "description", "itemname", "productname", "title"],
    "on_hand": ["onhand", "stock", "closingstock", "qtyonhand", "available", "soh", "inventory"],
    "on_order": ["onorder", "openpo", "inbound", "intransit", "qtyonorder"],
    "lead_time_days": ["leadtimedays", "leadtime", "lt", "supplierleadtime"],
    "lead_time_std_days": ["leadtimestddays", "leadtimestd", "ltstd"],
    "moq": ["moq", "minorderqty", "minimumorderquantity", "minqty"],
    "pack_size": ["packsize", "casesize", "casepack", "pack", "multiple"],
    "unit_cost": ["unitcost", "cost", "purchaseprice", "costprice", "rate"],
    "supplier": ["supplier", "vendor", "suppliername", "vendorname"],
    "service_level": ["servicelevel", "targetservicelevel", "sl"],
}

REQUIRED_SALES = ("date", "sku", "qty")
REQUIRED_STOCK = ("sku", "on_hand", "lead_time_days")


def _map_columns(header: list[str], aliases: dict[str, list[str]], required, what: str) -> dict[str, int]:
    keys = [_key(h) for h in header]
    out: dict[str, int] = {}
    for field, names in aliases.items():
        for n in names:
            if n in keys:
                out[field] = keys.index(n)
                break
    missing = [f for f in required if f not in out]
    if missing:
        raise LoadError(f"{what}: missing column(s) {', '.join(missing)}; found {', '.join(header)}")
    return out


_DATE_FORMATS = ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y", "%d-%m-%y", "%d/%m/%y", "%d %b %Y", "%d-%b-%Y", "%d-%b-%y", "%Y/%m/%d")


def parse_date(text: str) -> date:
    t = text.strip()
    if " " in t and ":" in t:
        t = t.split(" ")[0] if re.match(r"\d{4}-\d{2}-\d{2} ", t) else t.rsplit(" ", 1)[0]
    if "T" in t and re.match(r"\d{4}-\d{2}-\d{2}T", t):
        t = t[:10]
    for f in _DATE_FORMATS:
        try:
            return datetime.strptime(t, f).date()
        except ValueError:
            continue
    raise LoadError(f"unrecognised date {text!r}")


def parse_number(text: str, default: float | None = None) -> float:
    t = (text or "").strip().replace(",", "").replace("₹", "").replace("Rs.", "").strip()
    if t == "" or t == "-":
        if default is None:
            raise LoadError("empty number")
        return default
    neg = t.startswith("(") and t.endswith(")")
    t = t.strip("()")
    try:
        v = float(t)
    except ValueError as e:
        raise LoadError(f"not a number: {text!r}") from e
    return -v if neg else v


def _rows(path: str | Path) -> tuple[list[str], list[list[str]]]:
    with open(path, newline="", encoding="utf-8-sig") as f:
        rows = [r for r in csv.reader(f) if any(c.strip() for c in r)]
    if not rows:
        raise LoadError(f"{path}: file is empty")
    return rows[0], rows[1:]


@dataclass
class Sale:
    day: date
    sku: str
    qty: float


@dataclass
class StockItem:
    sku: str
    on_hand: float
    lead_time_days: float
    on_order: float = 0.0
    lead_time_std_days: float = 0.0
    moq: float = 0.0
    pack_size: float = 1.0
    unit_cost: float = 0.0
    name: str = ""
    supplier: str = ""
    service_level: float | None = None


def load_sales(path: str | Path) -> list[Sale]:
    header, rows = _rows(path)
    cols = _map_columns(header, SALES_ALIASES, REQUIRED_SALES, "sales")
    out = []
    for i, r in enumerate(rows, start=2):
        try:
            sku = r[cols["sku"]].strip()
            if not sku:
                continue
            out.append(Sale(parse_date(r[cols["date"]]), sku, parse_number(r[cols["qty"]])))
        except (IndexError, LoadError) as e:
            raise LoadError(f"sales row {i}: {e}") from e
    return out


def load_stock(path: str | Path) -> list[StockItem]:
    header, rows = _rows(path)
    cols = _map_columns(header, STOCK_ALIASES, REQUIRED_STOCK, "stock")
    out: list[StockItem] = []
    seen: set[str] = set()

    def g(r, field, default=None):
        if field not in cols or cols[field] >= len(r):
            return default
        return r[cols[field]]

    for i, r in enumerate(rows, start=2):
        try:
            sku = g(r, "sku", "").strip()
            if not sku:
                continue
            if sku in seen:
                raise LoadError(f"duplicate SKU {sku}")
            seen.add(sku)
            sl = g(r, "service_level")
            sl_v = parse_number(sl) if sl not in (None, "") else None
            if sl_v is not None and sl_v > 1:
                sl_v = sl_v / 100.0
            item = StockItem(
                sku=sku,
                on_hand=parse_number(g(r, "on_hand", "")),
                lead_time_days=parse_number(g(r, "lead_time_days", "")),
                on_order=parse_number(g(r, "on_order", "") or "", 0.0),
                lead_time_std_days=parse_number(g(r, "lead_time_std_days", "") or "", 0.0),
                moq=parse_number(g(r, "moq", "") or "", 0.0),
                pack_size=parse_number(g(r, "pack_size", "") or "", 1.0) or 1.0,
                unit_cost=parse_number(g(r, "unit_cost", "") or "", 0.0),
                name=(g(r, "name", "") or "").strip(),
                supplier=(g(r, "supplier", "") or "").strip(),
                service_level=sl_v,
            )
        except (IndexError, LoadError) as e:
            raise LoadError(f"stock row {i}: {e}") from e
        if item.lead_time_days < 0 or item.pack_size <= 0:
            raise LoadError(f"stock row {i}: lead time must be >= 0 and pack size > 0")
        out.append(item)
    return out
