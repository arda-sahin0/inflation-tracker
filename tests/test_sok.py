"""The ŞOK scraper, run against saved listing data so no network is touched."""
import json

import pytest

from tracker import ROOT
from tracker.scrapers import Blocked, sok

LISTING = json.loads((ROOT / "tests" / "fixtures" / "sok_listing.json").read_text(encoding="utf-8"))
AISLE = "sut-ve-sut-urunleri-c-460"
MILK = {"name": "sok_sut", "group": "sok:Süt", "category": "dairy_eggs", "store": "sok",
        "shop_category": f"{AISLE}/sut-c-470"}


def html(listing: dict) -> str:
    """A page that carries the listing the way ŞOK does, split over two script chunks."""
    text = 'x:{"initialSearchResult":' + json.dumps(listing, ensure_ascii=False) + ',"other":1}'
    middle = len(text) // 2
    return "".join(f"<script>self.__next_f.push([1,{json.dumps(part)}])</script>"
                   for part in (text[:middle], text[middle:]))


@pytest.fixture(autouse=True)
def no_cache(monkeypatch):
    monkeypatch.setattr(sok, "_aisles", {})


def test_to_sku():
    assert sok.to_sku("https://www.sokmarket.com.tr/mis-pastorize-dogal-icme-sutu-1-l-p-6044") == "6044"
    assert sok.to_sku(" 6044 ") == "6044"
    with pytest.raises(ValueError):
        sok.to_sku("https://www.sokmarket.com.tr/sut-c-470")


def test_a_shelf_keeps_its_own_products_in_stock(monkeypatch):
    monkeypatch.setattr(sok, "fetch", lambda *_: html(LISTING))
    row, = sok.sweep_rows(MILK)
    assert row["product_id"] == "sok-6044"
    assert row["name"] == "Mis Pastörize Doğal İçme Sütü 1 L"
    assert (row["regular_price"], row["sale_price"]) == (6500, 6500)
    assert (row["unit"], row["net_amount"]) == ("PIECE", 1000)
    assert (row["store"], row["store_id"], row["group"]) == ("sok", sok.STORE, "sok:Süt")


def test_a_promotion_does_not_replace_the_shelf_price():
    row = sok.listing_row(LISTING["results"][2], "other_food", "sok:Cips")
    assert (row["regular_price"], row["sale_price"]) == (6500, 4990)
    assert row["net_amount"] == 250


def test_loose_goods_are_priced_per_kilo():
    row = sok.listing_row(LISTING["results"][3], "vegetables_pulses", "sok:Patates")
    assert (row["unit"], row["net_amount"], row["regular_price"]) == ("GRAM", None, 3950)


def test_multipacks_written_with_a_star_count_every_pack():
    product = json.loads(json.dumps(LISTING["results"][0]))
    product["product"]["name"] = "Mintax Lavabo Açıcı 3*70 g"
    assert sok.listing_row(product, "household", "sok:x")["net_amount"] == 210


def test_an_aisle_is_read_to_its_last_page_and_only_once(monkeypatch):
    asked, results = [], LISTING["results"]

    def fetch(path, page=1):
        asked.append(page)
        return html({"results": results[:2] if page == 1 else results[1:], "page": {"totalPages": 2}})

    monkeypatch.setattr(sok, "fetch", fetch)
    assert len(sok.list_aisle(AISLE, sleep=0)) == len(results)
    sok.list_aisle(AISLE, sleep=0)
    assert asked == [1, 2]


def test_a_page_without_a_listing_is_an_error():
    with pytest.raises(RuntimeError, match="no product listing"):
        sok.listing("<html></html>")


def test_a_refusal_is_reported_as_blocked(monkeypatch):
    class Refused:
        status_code, headers = 403, {"cf-mitigated": "challenge"}

    monkeypatch.setattr(sok.requests, "get", lambda *_, **__: Refused())
    with pytest.raises(Blocked, match="bot challenge"):
        sok.fetch(AISLE)


def test_crawl_maps_aisles_to_shelves_and_skips_unwanted_ones(monkeypatch):
    home = f'<a href="/{AISLE}">Süt</a><a href="/{AISLE}">again</a><a href="/elektronik-c-1">E</a>'
    electronics = json.loads(json.dumps({"results": LISTING["results"][:1], "page": {"totalPages": 1}}))
    electronics["results"][0]["sku"]["breadCrumbs"][1].update(label="Elektronik", path="elektronik-c-1")
    pages = {"": home, AISLE: html(LISTING), "elektronik-c-1": html(electronics)}
    monkeypatch.setattr(sok, "fetch", lambda path="", page=1: pages[path])
    catalog = sok.crawl({"Elektronik"}, sleep=0, log=lambda *_: None)
    aisle, = catalog["aisles"]
    assert aisle["name"] == "Süt ve Süt Ürünleri"
    assert aisle["shelves"][0] == {"name": "Süt", "prettyName": f"{AISLE}/sut-c-470", "count": 2, "leaves": []}
    assert len(aisle["shelves"]) == 1, "shelves of other aisles are left to those aisles"
