import json

from openpyxl import load_workbook

from reorderplan.cli import main


def test_example_catches_every_planted_case(example, capsys):
    sales, stock = example
    rc = main([str(sales), str(stock), "--format", "json"])
    data = json.loads(capsys.readouterr().out)
    assert rc == 1
    found = {(p["sku"], a["code"]) for p in data["skus"] for a in p["alerts"]}
    for expected in [
        ("TEA-ASSAM-250", "out_of_stock"),
        ("TEA-GREEN-100", "stockout_before_arrival"),
        ("CUP-STEEL-2", "depends_on_open_po"),
        ("SPICE-KIT", "intermittent_demand"),
        ("KETTLE-1L", "overstock"),
        ("JAR-GLASS", "dead_stock"),
        ("TEA-MASALA-NEW", "short_history"),
    ]:
        assert expected in found, expected
    healthy = next(p for p in data["skus"] if p["sku"] == "COFFEE-FILTER")
    assert healthy["alerts"] == [] and healthy["order_qty"] == 0
    assert any("SAMPLE-PACK" in w for w in data["warnings"])


def test_exit_codes(example, write, capsys):
    sales, stock = example
    assert main([str(sales), str(stock), "--fail-on", "critical"]) == 1
    calm_sales = write("s.csv", "date,sku,qty\n2026-12-01,A,1\n2026-12-18,A,1\n")
    calm_stock = write("k.csv", "sku,on_hand,lead_time_days\nA,10,3\n")
    assert main([str(calm_sales), str(calm_stock)]) == 0
    assert main([str(calm_sales), str(write("bad.csv", "sku,on_hand\nA,1\n"))]) == 2
    assert main([str(calm_sales), str(calm_stock), "--service-level", "1.2"]) == 2
    assert "error:" in capsys.readouterr().err


def test_workbook_has_sheets_and_supplier_subtotals(example, tmp_path, capsys):
    sales, stock = example
    out = tmp_path / "plan.xlsx"
    main([str(sales), str(stock), "--xlsx", str(out), "--out", str(tmp_path / "plan.md")])
    wb = load_workbook(out)
    assert wb.sheetnames == ["Purchase list", "All SKUs", "Alerts", "Assumptions"]
    ws = wb["Purchase list"]
    rows = [[c.value for c in r] for r in ws.iter_rows(min_row=2)]
    totals = {r[0]: r[5] for r in rows if r[0] and str(r[0]).endswith(" total")}
    lines = [r for r in rows if r[1]]
    for sup, total in totals.items():
        name = sup[: -len(" total")]
        assert total == round(sum(r[5] for r in lines if r[0] == name), 2)
    assert "Brahmaputra Tea Co total" in totals
    assert (tmp_path / "plan.md").read_text().startswith("# Reorder plan")


def test_csv_output_has_one_row_per_sku(example, capsys):
    sales, stock = example
    main([str(sales), str(stock), "--format", "csv"])
    lines = capsys.readouterr().out.strip().splitlines()
    assert len(lines) == 1 + 9
