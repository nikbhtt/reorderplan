import math
from datetime import date, timedelta
from statistics import NormalDist

import pytest

from reorderplan.loaders import Sale, StockItem
from reorderplan.plan import Policy, daily_series, plan_all, plan_sku, round_order

AS_OF = date(2026, 12, 18)


def flat_sales(sku, per_day, days=28, end=AS_OF):
    return [Sale(end - timedelta(days=i), sku, per_day) for i in range(days)]


def codes(plan):
    return {a.code for a in plan.alerts}


def test_safety_stock_and_reorder_point_match_hand_calculation():
    # Alternate 8 and 12 a day: mean 10, sample std known exactly.
    sales = [Sale(AS_OF - timedelta(days=i), "A", 8 if i % 2 else 12) for i in range(28)]
    item = StockItem("A", on_hand=500, lead_time_days=9, lead_time_std_days=2)
    pol = Policy(as_of=AS_OF, lookback_days=28)
    p = plan_sku(item, sales, pol, first_sale=AS_OF - timedelta(days=27))
    s = math.sqrt(sum((x - 10) ** 2 for x in [8, 12] * 14) / 27)
    z = NormalDist().inv_cdf(0.95)
    ss = z * math.sqrt(9 * s * s + 100 * 4)
    assert p.avg_daily_demand == pytest.approx(10)
    assert p.std_daily_demand == pytest.approx(s)
    assert p.safety_stock == pytest.approx(ss)
    assert p.reorder_point == pytest.approx(90 + ss)
    assert p.order_up_to == pytest.approx(90 + ss + 70)
    assert p.order_qty == 0 and "below_reorder_point" not in codes(p)


def test_round_order_respects_moq_and_case_pack():
    assert round_order(0, 50, 12) == 0
    assert round_order(-5, 50, 12) == 0
    assert round_order(10, 50, 12) == 60   # MOQ 50, rounded up to 5 cases
    assert round_order(61, 0, 12) == 72
    assert round_order(7.2, 0, 1) == 8
    assert round_order(24, 0, 24) == 24    # exact multiple is not bumped


def test_order_quantity_tops_up_to_order_up_to_level():
    item = StockItem("A", on_hand=20, lead_time_days=5, pack_size=10)
    p = plan_sku(item, flat_sales("A", 10), Policy(as_of=AS_OF), first_sale=AS_OF - timedelta(days=27))
    # Flat demand: std 0, so ROP = 50, target = 50 + 7*10 = 120, raw order 100.
    assert p.reorder_point == pytest.approx(50)
    assert p.order_qty == 100
    assert p.order_value == 0
    assert {"stockout_before_arrival", "below_reorder_point"} <= codes(p)


def test_returns_never_make_demand_negative():
    sales = [Sale(AS_OF, "A", 5), Sale(AS_OF, "A", -9), Sale(AS_OF - timedelta(days=1), "A", 4)]
    assert daily_series(sales, "A", AS_OF - timedelta(days=2), AS_OF) == [0.0, 4.0, 0.0]


def test_new_sku_is_averaged_over_its_life_not_the_whole_window():
    sales = flat_sales("NEW", 6, days=20)
    item = StockItem("NEW", on_hand=500, lead_time_days=5)
    p = plan_sku(item, sales, Policy(as_of=AS_OF), first_sale=AS_OF - timedelta(days=19))
    assert p.history_days == 20
    assert p.avg_daily_demand == pytest.approx(6)


def test_very_new_sku_gets_minimum_window_and_short_history_flag():
    sales = flat_sales("NEW", 7, days=5)
    item = StockItem("NEW", on_hand=500, lead_time_days=5)
    p = plan_sku(item, sales, Policy(as_of=AS_OF), first_sale=AS_OF - timedelta(days=4))
    assert p.history_days == 14
    assert p.avg_daily_demand == pytest.approx(35 / 14)
    assert "short_history" in codes(p)


def test_dead_stock_and_overstock_are_separate():
    pol = Policy(as_of=AS_OF)
    dead = plan_sku(StockItem("D", on_hand=40, lead_time_days=7, unit_cost=10), [], pol)
    assert codes(dead) == {"dead_stock"} and dead.order_qty == 0
    over = plan_sku(StockItem("O", on_hand=1000, lead_time_days=7), flat_sales("O", 2, days=56), pol,
                    first_sale=AS_OF - timedelta(days=55))
    assert "overstock" in codes(over) and "dead_stock" not in codes(over)


def test_open_po_is_flagged_when_on_hand_alone_wont_last():
    item = StockItem("P", on_hand=30, on_order=200, lead_time_days=10)
    p = plan_sku(item, flat_sales("P", 5), Policy(as_of=AS_OF), first_sale=AS_OF - timedelta(days=27))
    assert "depends_on_open_po" in codes(p)
    assert p.stockout_date == AS_OF + timedelta(days=6)


def test_per_sku_service_level_overrides_policy():
    sales = [Sale(AS_OF - timedelta(days=i), "A", 8 if i % 2 else 12) for i in range(28)]
    pol = Policy(as_of=AS_OF)
    lo = plan_sku(StockItem("A", 500, 9), sales, pol, AS_OF - timedelta(days=27))
    hi = plan_sku(StockItem("A", 500, 9, service_level=0.99), sales, pol, AS_OF - timedelta(days=27))
    assert hi.service_level == 0.99 and hi.safety_stock > lo.safety_stock


def test_plan_all_warns_about_unplanned_skus_and_future_rows():
    sales = flat_sales("A", 3) + [Sale(AS_OF, "GHOST", 2), Sale(AS_OF + timedelta(days=2), "A", 9)]
    plans, warnings = plan_all([StockItem("A", 100, 5)], sales, Policy(as_of=AS_OF))
    assert [p.sku for p in plans] == ["A"]
    assert any("GHOST" in w for w in warnings)
    assert any("after 2026-12-18" in w for w in warnings)


def test_policy_rejects_nonsense():
    with pytest.raises(ValueError):
        Policy(as_of=AS_OF, service_level=1.0)
    with pytest.raises(ValueError):
        Policy(as_of=AS_OF, lookback_days=3)
