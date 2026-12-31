"""The daily loop's sweep step, run against fake sweeps so no network is touched."""
from dataclasses import replace

import main
from main import MAX_REFUSALS, run_sweeps
from tracker import sweep
from tracker.scrapers import Blocked


def fake_rows(store, *skus, category="dairy_eggs"):
    return [{"store": store, "sku": s, "category": category, "group": f"{store}:x"} for s in skus]


def run_with(results: dict, rules: list[dict], rows=None, paused=(), asked=None):
    original, stores = sweep.run, main.STORES
    main.STORES = {key: replace(store, paused=key in paused) for key, store in stores.items()}

    def fake_run(rule):
        if asked is not None:
            asked.append(rule["name"])
        outcome = results[rule["name"]]
        if isinstance(outcome, Exception):
            raise outcome
        return outcome

    sweep.run = fake_run
    rows, failures = (rows or []), []
    try:
        run_sweeps(rules, "2026-10-09", rows, failures, {})
    finally:
        sweep.run, main.STORES = original, stores
    return rows, failures


def test_every_rule_runs_and_rows_get_the_date():
    rules = [{"name": "migros_sut", "store": "migros", "shop_category": "sut-c-6c", "category": "dairy_eggs"},
             {"name": "a101_sut", "store": "a101", "shop_category": "C0502", "category": "dairy_eggs"}]
    rows, failures = run_with({"migros_sut": fake_rows("migros", "1", "2"), "a101_sut": fake_rows("a101", "9")}, rules)
    assert failures == []
    assert len(rows) == 3 and all(r["date"] == "2026-10-09" for r in rows)


def test_one_broken_sweep_is_reported_and_the_rest_still_run():
    rules = [{"name": "broken", "store": "migros", "shop_category": "x-c-1", "category": "dairy_eggs"},
             {"name": "fine", "store": "migros", "shop_category": "y-c-2", "category": "dairy_eggs"}]
    rows, failures = run_with({"broken": RuntimeError("timeout"), "fine": fake_rows("migros", "5")}, rules)
    assert failures == ["sweep:broken"]
    assert [r["sku"] for r in rows] == ["5"]


def test_a_product_already_collected_is_not_added_twice():
    rules = [{"name": "a", "store": "migros", "shop_category": "a-c-1", "category": "dairy_eggs"},
             {"name": "b", "store": "migros", "shop_category": "b-c-2", "category": "dairy_eggs"}]
    already = fake_rows("migros", "1")
    rows, _ = run_with({"a": fake_rows("migros", "1", "2"), "b": fake_rows("migros", "2", "3")}, rules, already)
    assert sorted(r["sku"] for r in rows) == ["1", "2", "3"]


def shelves(store, count):
    return [{"name": f"{store}_{i}", "store": store, "category": "dairy_eggs"} for i in range(count)]


def test_a_shop_that_keeps_refusing_is_left_alone_and_the_other_still_runs():
    rules, asked = shelves("a101", 10) + shelves("migros", 2), []
    results = {r["name"]: Blocked("403") if r["store"] == "a101" else fake_rows("migros", r["name"]) for r in rules}
    rows, failures = run_with(results, rules, asked=asked)
    assert len(failures) == MAX_REFUSALS
    assert len([name for name in asked if name.startswith("a101")]) == MAX_REFUSALS
    assert len(rows) == 2


def test_a_single_refusal_does_not_stop_the_shop():
    rules = shelves("migros", 6)
    results = {r["name"]: Blocked("403") if i % 2 == 0 else fake_rows("migros", str(i)) for i, r in enumerate(rules)}
    rows, failures = run_with(results, rules)
    assert (len(rows), len(failures)) == (3, 3)


def test_a_paused_shop_is_never_contacted():
    rules, asked = shelves("a101", 3) + shelves("migros", 1), []
    rows, failures = run_with({"migros_0": fake_rows("migros", "1")}, rules, paused=("a101",), asked=asked)
    assert asked == ["migros_0"]
    assert failures == [] and len(rows) == 1
