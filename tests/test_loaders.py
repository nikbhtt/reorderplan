from datetime import date

import pytest

from reorderplan.loaders import LoadError, load_sales, load_stock, parse_date, parse_number


def test_parse_number_handles_indian_formats():
    assert parse_number("₹1,20,000.50") == 120000.5
    assert parse_number("(12)") == -12
    assert parse_number("", 3.0) == 3.0


def test_parse_date_formats():
    for t in ("2026-12-18", "18/12/2026", "18-Dec-2026", "18 Dec 2026", "18-12-26"):
        assert parse_date(t) == date(2026, 12, 18)


def test_aliases_map_erp_style_headers(write):
    s = write("s.csv", "Invoice Date,Item Code,Units Sold\n18/12/2026,A1,4\n17/12/2026,A1,-1\n")
    k = write("k.csv", "Item Code,Item Name,SOH,In Transit,Lead Time,MOQ,Case Size,Rate,Vendor,Service Level\n"
                       "A1,Widget,\"1,200\",50,7,100,12,₹45,Acme,98\n")
    sales = load_sales(s)
    assert [x.qty for x in sales] == [4, -1]
    (item,) = load_stock(k)
    assert (item.on_hand, item.on_order, item.lead_time_days, item.moq, item.pack_size) == (1200, 50, 7, 100, 12)
    assert item.unit_cost == 45 and item.supplier == "Acme" and item.service_level == pytest.approx(0.98)


def test_missing_column_and_duplicate_sku_are_errors(write):
    with pytest.raises(LoadError, match="lead_time_days"):
        load_stock(write("k.csv", "SKU,On Hand\nA,3\n"))
    with pytest.raises(LoadError, match="duplicate SKU A"):
        load_stock(write("k2.csv", "SKU,On Hand,Lead Time\nA,3,5\nA,4,5\n"))
