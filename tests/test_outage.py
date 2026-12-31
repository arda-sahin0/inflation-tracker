"""A shop that disappears and a day without data must not move the index by themselves."""
import pandas as pd
import pytest

from build_site import stats
from index import build_index, build_store_index, last_days, store_comparison

WEIGHTS = {"dairy_eggs": 1}
FOOD = ["dairy_eggs"]


def prices(shops: dict[str, dict[int, float]]) -> pd.DataFrame:
    """shop -> {day of December: price} for one product per shop, shaped like the raw CSVs."""
    return pd.DataFrame([
        {"date": pd.Timestamp(2026, 12, day), "product_id": f"{shop}-1", "store": shop, "group": f"{shop}:x",
         "category": "dairy_eggs", "regular_price": price, "unit": "PIECE", "net_amount": None, "in_stock": True}
        for shop, days in shops.items() for day, price in days.items()])


def food(shops) -> list[float]:
    return build_index(prices(shops), WEIGHTS, FOOD)["food"].tolist()


def test_a_shop_that_disappears_causes_no_jump():
    assert food({"migros": {d: 100 for d in range(1, 11)}, "a101": {1: 500, 2: 500}}) == pytest.approx([100] * 10)


def test_a_missing_shop_does_not_dilute_the_remaining_one():
    index = food({"migros": {1: 100, 2: 100, 3: 110, 4: 121}, "a101": {1: 100, 2: 100}})
    assert index == pytest.approx([100, 100, 110, 121])


def test_a_long_outage_is_treated_the_same_after_the_shop_returns():
    migros = {1: 100, 2: 110, 3: 121, 4: 121, 5: 121, 6: 121, 7: 121}
    during = food({"migros": {d: p for d, p in migros.items() if d < 6}, "a101": {1: 100}})
    after = food({"migros": migros, "a101": {1: 100, 6: 900, 7: 900}})
    assert after[:5] == pytest.approx(during)
    assert after[-1] == pytest.approx(121)


def test_a_short_gap_is_bridged_and_its_change_is_kept():
    index = food({"migros": {1: 100, 2: 100, 3: 100}, "a101": {1: 100, 3: 121}})
    assert index == pytest.approx([100, 100, 110])


def test_a_day_without_any_data_is_flat_and_the_next_day_catches_up():
    index = food({"migros": {1: 100, 3: 110}, "a101": {1: 100, 3: 110}})
    assert index == pytest.approx([100, 100, 110])


def test_shops_are_compared_only_up_to_the_last_shared_day():
    df = prices({"migros": {1: 100, 2: 110, 3: 200}, "a101": {1: 100, 2: 105}})
    stores = build_store_index(df, WEIGHTS, FOOD)
    pair, = store_comparison(stores)
    assert (pair["store"], pair["reference"]) == ("a101", "migros")
    assert pair["end"] == pd.Timestamp("2026-12-02")
    assert (pair["change"], pair["reference_change"]) == (pytest.approx(5), pytest.approx(10))
    assert pd.isna(stores["a101"].iloc[-1])


def test_a_long_outage_stays_empty_in_the_shop_index():
    df = prices({"migros": {d: 100 for d in range(1, 9)}, "a101": {1: 100, 2: 100, 7: 100, 8: 100}})
    assert build_store_index(df, WEIGHTS, FOOD)["a101"].isna().tolist() == [False] * 2 + [True] * 4 + [False] * 2


def test_an_out_of_date_shop_has_a_last_day_and_no_recent_changes():
    df = prices({"migros": {1: 100, 2: 110, 3: 120}, "a101": {1: 100, 2: 105}})
    assert last_days(df)["a101"] == pd.Timestamp("2026-12-02")
    result = stats(build_store_index(df, WEIGHTS, FOOD)["a101"])
    assert result["d1"] is None
    assert result["level"] == pytest.approx(105)


def test_a_shop_can_join_after_another_has_left():
    df = prices({"migros": {1: 100, 2: 110, 3: 110, 4: 110, 5: 121}, "a101": {1: 50, 2: 50}, "sok": {4: 80, 5: 88}})
    stores = build_store_index(df, WEIGHTS, FOOD)
    assert stores["sok"].dropna().tolist() == pytest.approx([110, 121])
    a101, sok = store_comparison(stores)
    assert (a101["change"], a101["reference_change"]) == (pytest.approx(0), pytest.approx(10))
    assert (sok["change"], sok["reference_change"]) == (pytest.approx(10), pytest.approx(10))
    assert sok["start"] == pd.Timestamp("2026-12-04")


def test_a_new_shop_does_not_move_the_index_on_its_first_day():
    index = food({"migros": {1: 100, 2: 100, 3: 100}, "sok": {2: 900, 3: 900}})
    assert index == pytest.approx([100, 100, 100])


def test_a_single_shop_still_gets_an_index():
    stores = build_store_index(prices({"migros": {1: 100, 2: 110}}), WEIGHTS, FOOD)
    assert stores["migros"].tolist() == pytest.approx([100, 110])
    assert store_comparison(stores) == []
