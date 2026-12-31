import argparse
import csv
import json
import time
from collections import Counter
from datetime import datetime
from pathlib import Path

from tracker import ROOT, alerts, sweep
from tracker.markets import MARKETS, STORES, Market, locate, select
from tracker.scrapers import Blocked

FIELDS = ["date", "product_id", "category", "store", "sku", "name", "store_id",
          "regular_price", "sale_price", "loyalty_price", "unit", "net_amount", "in_stock", "group"]
MAX_REFUSALS = 3


def scrape_products(market: Market, today: str, rows: list[dict], failures: list[str], warnings: list[str],
                    errors: dict[str, str]) -> None:
    """Add the hand-picked products in markets/<market>/products.json to rows."""
    path = market.config / "products.json"
    products = json.loads(path.read_text(encoding="utf-8")) if path.exists() else []
    for product in products:
        _, store = locate(product["url"])
        if store.paused:
            continue
        try:
            row = store.scraper.scrape(product)
            row.update(date=today, product_id=product["id"], category=product["category"],
                       group=product.get("group", "picked"))
            rows.append(row)
            print(f"OK   {product['id']}: {row['regular_price'] / 100:.2f} {market.currency}")
            if row["store_id"] != store.store_id:
                warnings.append(f"{product['id']}: store_id {row['store_id']} (expected {store.store_id})")
        except Exception as e:
            failures.append(product["id"])
            errors.setdefault(store.key, str(e))
            print(f"FAIL {product['id']}: {e!r}")
        time.sleep(2)


def run_sweeps(rules: list[dict], today: str, rows: list[dict], failures: list[str],
               errors: dict[str, str]) -> None:
    """Add every sweep's products to rows. A failing sweep is reported and skipped, never fatal.

    A paused shop is not contacted, and one that refuses MAX_REFUSALS sweeps in a row is left alone for the day.
    """
    refusals = Counter()
    tracked = {(r["store"], r["sku"]) for r in rows}
    for rule in rules:
        shop = rule["store"]
        if STORES[shop].paused or refusals[shop] >= MAX_REFUSALS:
            continue
        try:
            swept = [r for r in sweep.run(rule) if (r["store"], r["sku"]) not in tracked]
        except Exception as e:
            failures.append(f"sweep:{rule['name']}")
            errors.setdefault(shop, str(e))
            print(f"FAIL sweep {rule['name']}: {e!r}")
            refusals[shop] = refusals[shop] + 1 if isinstance(e, Blocked) else 0
            if refusals[shop] == MAX_REFUSALS:
                print(f"STOP {shop}: refused {MAX_REFUSALS} times in a row, no more requests today")
            continue
        refusals[shop] = 0
        for row in swept:
            row["date"] = today
            tracked.add((row["store"], row["sku"]))
        rows += swept
        print(f"SWEEP {rule['name']}: {len(swept)} products -> {rule['category']}")


def save(rows: list[dict], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=FIELDS)
        writer.writeheader()
        writer.writerows(rows)
    print(f"Saved {len(rows)} rows to {path.relative_to(ROOT)}")


def run_market(market: Market) -> None:
    """Collect, save and report one market. Broken shelves become warnings, an empty shop an alert."""
    print(f"== {market.name}")
    today = datetime.now(market.timezone).date().isoformat()
    rows, failures, warnings, errors = [], [], [], {}
    scrape_products(market, today, rows, failures, warnings, errors)
    run_sweeps(sweep.load_rules(market), today, rows, failures, errors)
    if rows:
        save(rows, market.daily / f"{today}.csv")
    for w in warnings:
        print(f"::warning::{w}")
    if failures:
        print(f"::warning::{len(failures)} failed: {', '.join(failures)}")
    alerts.report(market, today, Counter(row["store"] for row in rows), errors)


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Collect today's prices")
    parser.add_argument("--market", choices=MARKETS, help="only this market (default: all)")
    args = parser.parse_args(argv)
    for market in select(args.market):
        run_market(market)


if __name__ == "__main__":
    main()
