# reorderplan

[![CI](https://github.com/nikbhtt/reorderplan/actions/workflows/ci.yml/badge.svg)](https://github.com/nikbhtt/reorderplan/actions/workflows/ci.yml)

Tells a small store or distributor **what to reorder today, how much, and from whom**, using nothing more than a sales export and a stock snapshot.

## The problem

Most small businesses reorder by feel: someone looks at the shelf, remembers last month, and places an order. The result is the same two failures over and over. Fast movers run out while a purchase order is still in transit, and slow movers sit in the warehouse for months tying up cash. The data to do better is already in the POS or ERP export. It just needs a planner that turns it into a purchase list a buyer can act on.

`reorderplan` reads two CSVs and produces:

- a **purchase list** grouped by supplier, with quantities rounded to MOQ and case pack;
- **alerts** ranked by severity, from "out of stock now" down to "demand is too patchy to trust the model";
- an **Excel workbook** for the buyer (purchase list with supplier subtotals, all SKUs, alerts, assumptions);
- Markdown, CSV or JSON output for chat, pipelines or dashboards, and an exit code for schedulers.

## Quick start

```bash
pip install git+https://github.com/nikbhtt/reorderplan
python examples/build_example.py           # writes examples/sales.csv and stock.csv
reorderplan examples/sales.csv examples/stock.csv --xlsx plan.xlsx
```

Output for the bundled example (8 weeks of synthetic sales for a tea and kitchenware store):

```
# Reorder plan as of 18 Dec 2026

9 SKUs planned from 56 days of sales at a 95% service level, 7-day review period.

**Order now:** 4 SKUs, 597 units, purchase value 130,740.00.
Alerts: 3 critical, 5 high, 1 medium, 1 low, 3 info.

| Supplier           | SKU            | Order qty | Value     | On hand | ROP | Stockout |
|--------------------|----------------|----------:|----------:|--------:|----:|----------|
| Brahmaputra Tea Co | TEA-ASSAM-250  | 336       | 70,560.00 | 0       | 209 | 18 Dec   |
| Brahmaputra Tea Co | TEA-GREEN-100  | 120       | 19,200.00 | 25      | 92  | 21 Dec   |
| Brahmaputra Tea Co | TEA-MASALA-NEW | 96        | 22,080.00 | 30      | 80  | 23 Dec   |
| Kerala Spice House | SPICE-KIT      | 45        | 18,900.00 | 40      | 68  | 05 Jan   |
```

## How the numbers are worked out

For each SKU, over the look-back window (default 56 days, or the SKU's own life if it is newer, with a 14-day floor):

| Quantity | Formula |
|---|---|
| Average daily demand `d`, std `s` | from the daily sales series; returns never push a day below zero |
| Safety stock | `SS = z · √(L·s² + d²·σL²)` where `z` comes from the service level, `L` is lead time, `σL` its variability |
| Reorder point | `ROP = d·L + SS` |
| Order-up-to level | `ROP + d·R` where `R` is the review period |
| Inventory position | `on hand + on order` |
| Order quantity | `order-up-to − position`, raised to MOQ, rounded up to whole cases, only when position ≤ ROP |

The service level can be set globally (`--service-level 0.97`) or per SKU with a `Service Level` column (98 or 0.98 both work).

## Checks

| Severity | Code | Fires when |
|---|---|---|
| critical | `out_of_stock` | selling but nothing on hand |
| critical | `stockout_before_arrival` | on hand + on order runs out before a new order could arrive |
| high | `depends_on_open_po` | on hand alone runs out within lead time, so the open PO has to land on time |
| high | `below_reorder_point` | position at or under ROP: an order is proposed |
| medium | `dead_stock` | stock on hand and no sales in the window |
| low | `overstock` | more days of cover than `--overstock-days` (default 120) |
| info | `intermittent_demand` | sold on too few days (ADI > 1.32) for the normal model to be reliable |
| info | `short_history` | fewer than 14 days of sales; plan uses the floor window |

Warnings also list SKUs that sell but are missing from the stock file, and sales dated after the planning date.

## Input

Column names are matched loosely, so ERP and Tally-style exports usually load as they are.

**Sales** (one row per sale or per day): `date` (Order Date, Invoice Date, Bill Date…), `sku` (Item Code, Product Code…), `qty` (Units Sold, Quantity…). Dates may be ISO, `18/12/2026`, `18-Dec-2026` and similar. Negative quantities are returns.

**Stock** (one row per SKU): required `sku`, `on_hand` (Closing Stock, SOH…), `lead_time_days`; optional `on_order` (Open PO, In Transit), `lead_time_std_days`, `moq`, `pack_size` (Case Pack), `unit_cost` (Rate, ₹ and commas are fine), `supplier` (Vendor), `name`, `service_level`.

## Options and exit codes

```
reorderplan SALES STOCK [--as-of YYYY-MM-DD] [--lookback 56] [--service-level 0.95]
            [--review-days 7] [--overstock-days 120] [--format md|csv|json]
            [--out FILE] [--xlsx FILE] [--fail-on critical|high|medium|low]
```

| Exit | Meaning |
|---|---|
| 0 | no alerts at or above `--fail-on` |
| 1 | at least one such alert (useful for a nightly job that should page someone) |
| 2 | bad input: missing columns, duplicate SKUs, unreadable dates, invalid policy |

## Design choices

- **Plain statistics, explained.** A buyer can check every number with a calculator, and the Assumptions sheet in the workbook states the policy used.
- **Honest about where the model is weak.** Intermittent and brand-new SKUs are flagged for a human rather than given false precision.
- **New SKUs are not diluted.** A product launched 20 days ago is averaged over 20 days, not 56.
- **One dependency** (`openpyxl`, for the workbook). Everything else is the standard library.

## Tests

```bash
pip install -e ".[dev]"
pytest -q
```

19 tests cover the safety-stock and reorder-point maths against hand calculation, MOQ and case-pack rounding, returns, new-SKU windows, every alert type, loose column matching, the CLI exit codes, the workbook's supplier subtotals and the planted cases in the example.

## License

MIT
