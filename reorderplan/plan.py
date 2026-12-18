"""Demand, safety stock, reorder point and order quantity per SKU.

The maths is the standard continuous-review model used in most ERP
replenishment screens, written out so every number can be checked:

    d   = average daily demand over the look-back window (zero days included)
    s   = standard deviation of daily demand
    L   = supplier lead time in days, sL its standard deviation
    z   = service-level factor, NormalDist().inv_cdf(service level)

    safety stock    SS  = z * sqrt(L * s^2 + d^2 * sL^2)
    reorder point   ROP = d * L + SS
    order-up-to     T   = ROP + d * R            (R = review period)
    position        IP  = on hand + on order

When IP <= ROP the order is T - IP, raised to the MOQ and rounded up to
the pack size.
"""
from __future__ import annotations

import math
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, timedelta
from statistics import NormalDist

from .loaders import Sale, StockItem

SEVERITY_ORDER = {"critical": 0, "high": 1, "medium": 2, "low": 3, "info": 4}


@dataclass
class Policy:
    as_of: date
    lookback_days: int = 56
    service_level: float = 0.95
    review_period_days: float = 7.0
    overstock_days: float = 120.0
    min_history_days: int = 14
    intermittent_adi: float = 1.32

    def __post_init__(self) -> None:
        if not 0.5 <= self.service_level < 1:
            raise ValueError("service level must be between 0.5 and 0.999")
        if self.lookback_days < 7:
            raise ValueError("look-back window must be at least 7 days")


@dataclass
class Alert:
    severity: str
    code: str
    detail: str


@dataclass
class SkuPlan:
    sku: str
    name: str
    supplier: str
    on_hand: float
    on_order: float
    lead_time_days: float
    history_days: int
    total_sold: float
    avg_daily_demand: float
    std_daily_demand: float
    service_level: float
    safety_stock: float
    reorder_point: float
    order_up_to: float
    inventory_position: float
    order_qty: int
    unit_cost: float
    order_value: float
    days_of_cover: float | None
    stockout_date: date | None
    alerts: list[Alert] = field(default_factory=list)

    @property
    def needs_order(self) -> bool:
        return self.order_qty > 0

    @property
    def worst(self) -> str | None:
        if not self.alerts:
            return None
        return min(self.alerts, key=lambda a: SEVERITY_ORDER[a.severity]).severity


def daily_series(sales: list[Sale], sku: str, start: date, end: date) -> list[float]:
    by_day: dict[date, float] = defaultdict(float)
    for s in sales:
        if s.sku == sku and start <= s.day <= end:
            by_day[s.day] += s.qty
    n = (end - start).days + 1
    # Returns can make a day negative; demand for planning is never below zero.
    return [max(0.0, by_day.get(start + timedelta(days=i), 0.0)) for i in range(n)]


def _mean_std(xs: list[float]) -> tuple[float, float]:
    n = len(xs)
    if n == 0:
        return 0.0, 0.0
    m = sum(xs) / n
    if n < 2:
        return m, 0.0
    var = sum((x - m) ** 2 for x in xs) / (n - 1)
    return m, math.sqrt(var)


def round_order(raw: float, moq: float, pack: float) -> int:
    if raw <= 0:
        return 0
    q = max(raw, moq)
    pack = pack if pack > 0 else 1.0
    return int(math.ceil(q / pack - 1e-9) * pack)


def plan_sku(item: StockItem, sales: list[Sale], policy: Policy, first_sale: date | None = None) -> SkuPlan:
    end = policy.as_of
    start = end - timedelta(days=policy.lookback_days - 1)
    if first_sale and first_sale > start:
        # A new SKU: average over the days it has existed, not the whole window.
        start = min(first_sale, end - timedelta(days=policy.min_history_days - 1))
    series = daily_series(sales, item.sku, start, end)
    d, s = _mean_std(series)
    history = len(series)
    sl = item.service_level if item.service_level is not None else policy.service_level
    z = NormalDist().inv_cdf(sl)
    L = item.lead_time_days
    ss = z * math.sqrt(L * s * s + d * d * item.lead_time_std_days ** 2)
    rop = d * L + ss
    target = rop + d * policy.review_period_days
    ip = item.on_hand + item.on_order
    qty = round_order(target - ip, item.moq, item.pack_size) if (d > 0 and ip <= rop) else 0
    cover = item.on_hand / d if d > 0 else None
    stockout = end + timedelta(days=int(cover)) if cover is not None else None
    plan = SkuPlan(
        sku=item.sku, name=item.name, supplier=item.supplier or "(no supplier)",
        on_hand=item.on_hand, on_order=item.on_order, lead_time_days=L,
        history_days=history, total_sold=sum(series),
        avg_daily_demand=d, std_daily_demand=s, service_level=sl,
        safety_stock=ss, reorder_point=rop, order_up_to=target,
        inventory_position=ip, order_qty=qty, unit_cost=item.unit_cost,
        order_value=qty * item.unit_cost, days_of_cover=cover, stockout_date=stockout,
    )
    plan.alerts = _alerts(plan, series, policy, first_sale)
    return plan


def _alerts(p: SkuPlan, series: list[float], policy: Policy, first_sale: date | None) -> list[Alert]:
    a: list[Alert] = []
    d, L = p.avg_daily_demand, p.lead_time_days
    if d > 0 and p.on_hand <= 0:
        a.append(Alert("critical", "out_of_stock", f"0 on hand while selling {d:.1f}/day; every day costs about {d:.0f} units of sales."))
    elif d > 0 and p.on_hand + p.on_order < d * L:
        a.append(Alert("critical", "stockout_before_arrival",
                       f"{p.on_hand:g} on hand + {p.on_order:g} on order covers {(p.on_hand + p.on_order) / d:.1f} days, "
                       f"but a new order takes {L:g} days. Expected stockout {p.stockout_date:%d %b}."))
    elif d > 0 and p.on_hand < d * L:
        a.append(Alert("high", "depends_on_open_po",
                       f"On hand lasts {p.on_hand / d:.1f} days, less than the {L:g}-day lead time. "
                       f"Safe only if the {p.on_order:g} units on order arrive before {p.stockout_date:%d %b}."))
    if p.needs_order:
        a.append(Alert("high", "below_reorder_point",
                       f"Position {p.inventory_position:g} is at or below the reorder point {p.reorder_point:.0f}. Order {p.order_qty}."))
    if p.total_sold == 0 and p.on_hand > 0:
        a.append(Alert("medium", "dead_stock",
                       f"No sales in {p.history_days} days; {p.on_hand:g} units worth {p.on_hand * p.unit_cost:,.0f} tied up."))
    elif p.days_of_cover is not None and p.days_of_cover > policy.overstock_days:
        a.append(Alert("low", "overstock",
                       f"{p.days_of_cover:.0f} days of cover (limit {policy.overstock_days:g}); about "
                       f"{(p.on_hand - d * policy.overstock_days) * p.unit_cost:,.0f} of excess stock."))
    nonzero = sum(1 for x in series if x > 0)
    if nonzero and len(series) / nonzero > policy.intermittent_adi and p.total_sold > 0:
        a.append(Alert("info", "intermittent_demand",
                       f"Sold on {nonzero} of {len(series)} days. The normal model is rough here; review this SKU by hand."))
    if first_sale and (policy.as_of - first_sale).days + 1 < policy.min_history_days:
        a.append(Alert("info", "short_history", f"Only {(policy.as_of - first_sale).days + 1} days of sales; the plan uses {policy.min_history_days}."))
    return sorted(a, key=lambda x: SEVERITY_ORDER[x.severity])


def plan_all(stock: list[StockItem], sales: list[Sale], policy: Policy) -> tuple[list[SkuPlan], list[str]]:
    """Plan every SKU in the stock file. Returns plans and warnings
    (for example SKUs that sell but are missing from the stock file)."""
    first: dict[str, date] = {}
    for s in sales:
        if s.day <= policy.as_of and (s.sku not in first or s.day < first[s.sku]):
            first[s.sku] = s.day
    stock_skus = {i.sku for i in stock}
    warnings = [f"{sku} has sales but no stock row; it is not planned." for sku in sorted(set(first) - stock_skus)]
    future = [s for s in sales if s.day > policy.as_of]
    if future:
        warnings.append(f"{len(future)} sales rows are after {policy.as_of} and were ignored.")
    plans = [plan_sku(i, sales, policy, first.get(i.sku)) for i in stock]
    plans.sort(key=lambda p: (SEVERITY_ORDER.get(p.worst or "info", 4) if p.alerts else 9, p.stockout_date or date.max, p.sku))
    return plans, warnings
