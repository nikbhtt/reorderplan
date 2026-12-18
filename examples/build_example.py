"""Build a synthetic 8-week sales history and a stock snapshot for a small
online store, with planted situations the planner should catch.

Run: python examples/build_example.py  (writes sales.csv and stock.csv next to it)
"""
import csv
import random
from datetime import date, timedelta
from pathlib import Path

HERE = Path(__file__).resolve().parent
AS_OF = date(2026, 12, 18)
DAYS = 56
rng = random.Random(42)

# sku, name, mean units/day, probability of selling on a given day
PROFILES = [
    ("TEA-ASSAM-250", "Assam tea 250 g", 14, 1.0),
    ("TEA-GREEN-100", "Green tea 100 g", 6, 1.0),
    ("CUP-STEEL-2", "Steel cup, pair", 4, 1.0),
    ("HONEY-500", "Raw honey 500 g", 9, 1.0),
    ("SPICE-KIT", "Masala gift kit", 3, 0.25),      # intermittent
    ("KETTLE-1L", "Electric kettle 1 L", 2, 1.0),
    ("JAR-GLASS", "Glass storage jar", 0, 0.0),       # dead stock
    ("COFFEE-FILTER", "Filter coffee 500 g", 5, 1.0),
    ("TEA-MASALA-NEW", "Masala chai 250 g (new)", 8, 1.0),  # launched 10 days ago
    ("SAMPLE-PACK", "Free sample pack", 20, 1.0),     # sells, but missing from stock file
]

rows = []
for i in range(DAYS):
    day = AS_OF - timedelta(days=DAYS - 1 - i)
    weekend = day.weekday() >= 5
    for sku, _, mean, p in PROFILES:
        if sku == "TEA-MASALA-NEW" and i < DAYS - 10:
            continue
        if mean == 0 or rng.random() > p:
            continue
        lam = mean * (1.3 if weekend else 1.0) / p
        qty = max(0, round(rng.gauss(lam, lam * 0.35)))
        if qty:
            rows.append((day.isoformat(), sku, qty))
rows.append(((AS_OF - timedelta(days=3)).isoformat(), "HONEY-500", -2))  # a return

with open(HERE / "sales.csv", "w", newline="") as f:
    w = csv.writer(f)
    w.writerow(["Order Date", "SKU", "Qty"])
    w.writerows(rows)

stock = [
    # sku, name, on_hand, on_order, lead, lead_std, moq, pack, cost, supplier
    ("TEA-ASSAM-250", "Assam tea 250 g", 0, 0, 10, 2, 100, 24, 210, "Brahmaputra Tea Co"),       # out of stock
    ("TEA-GREEN-100", "Green tea 100 g", 25, 0, 10, 2, 50, 12, 160, "Brahmaputra Tea Co"),       # runs out before order lands
    ("CUP-STEEL-2", "Steel cup, pair", 30, 60, 12, 3, 40, 10, 180, "Moradabad Metalworks"),       # relies on open PO
    ("HONEY-500", "Raw honey 500 g", 140, 0, 7, 1, 60, 12, 290, "Hill Apiaries"),                 # below ROP, order
    ("SPICE-KIT", "Masala gift kit", 40, 0, 14, 4, 20, 5, 420, "Kerala Spice House"),            # intermittent
    ("KETTLE-1L", "Electric kettle 1 L", 400, 0, 21, 5, 50, 10, 650, "Delhi Appliances"),       # overstock
    ("JAR-GLASS", "Glass storage jar", 120, 0, 15, 0, 100, 20, 95, "Firozabad Glass"),           # dead stock
    ("COFFEE-FILTER", "Filter coffee 500 g", 180, 0, 8, 1, 50, 10, 340, "Nilgiri Roasters"),      # healthy
    ("TEA-MASALA-NEW", "Masala chai 250 g (new)", 30, 0, 10, 2, 50, 24, 230, "Brahmaputra Tea Co"),  # new SKU
]
with open(HERE / "stock.csv", "w", newline="") as f:
    w = csv.writer(f)
    w.writerow(["SKU", "Item Name", "Closing Stock", "Open PO", "Lead Time Days", "Lead Time Std Days", "MOQ", "Case Pack", "Unit Cost", "Supplier"])
    w.writerows(stock)
print(f"wrote {len(rows)} sales rows and {len(stock)} SKUs to {HERE}")
