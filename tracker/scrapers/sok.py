"""
Shelf prices from sokmarket.com.tr, read from the shop's public category pages.

ŞOK lists its products by aisle, 20 to a page, and every product names its own
shelf. An aisle is therefore downloaded once and shared by all its shelves.
"""
import json
import re
import time
from collections import Counter
from datetime import date

import requests

from tracker.naming import parse_size
from tracker.scrapers import check

SITE = "https://www.sokmarket.com.tr"
STORE = 13412
HEADERS = {"User-Agent": "Mozilla/5.0 (compatible; price-index-bot/1.0)", "Accept": "text/html"}
SLEEP_SECONDS = 1.0

SKU_IN_URL = re.compile(r"-p-(\d+)(?:[/?].*)?$")
AISLE_LINK = re.compile(r'href="/([a-z0-9-]+-c-\d+)"')
PAGE_CHUNK = re.compile(r'self\.__next_f\.push\(\[1,("(?:[^"\\]|\\.)*")\]\)')
LISTING = '"initialSearchResult":'
_aisles: dict[str, list[dict]] = {}


def to_sku(value: str) -> str:
    """'https://www.sokmarket.com.tr/mis-sut-1-l-p-6044' -> '6044'"""
    value = value.strip()
    match = SKU_IN_URL.search(value)
    if match:
        return match.group(1)
    if value.isdigit():
        return value
    raise ValueError(f"Can't find a SKU in: {value!r}")


def fetch(path: str = "", page: int = 1) -> str:
    """One page of the site, always as seen by the same shop."""
    response = requests.get(f"{SITE}/{path}", params={"page": page} if page > 1 else {},
                            headers=HEADERS, cookies={"X-Store-Id": str(STORE)}, timeout=30)
    check(response)
    response.encoding = "utf-8"
    return response.text


def listing(html: str) -> dict:
    """The product listing the page carries as embedded data: `results` and `page`."""
    text = "".join(json.loads(chunk) for chunk in PAGE_CHUNK.findall(html))
    start = text.find(LISTING)
    if start < 0:
        raise RuntimeError("ŞOK page has no product listing")
    return json.JSONDecoder().raw_decode(text, start + len(LISTING))[0]


def list_aisle(aisle: str, sleep: float = SLEEP_SECONDS) -> list[dict]:
    """Every product in an aisle, each once, over all its pages."""
    if aisle not in _aisles:
        first = listing(fetch(aisle))
        found = {p["product"]["id"]: p for p in first["results"]}
        for page in range(2, int(first["page"]["totalPages"]) + 1):
            time.sleep(sleep)
            for product in listing(fetch(aisle, page))["results"]:
                found.setdefault(product["product"]["id"], product)
        time.sleep(sleep)
        _aisles[aisle] = list(found.values())
    return _aisles[aisle]


def shelf_of(product: dict) -> dict:
    """The last step of the product's path, e.g. Süt in Süt ve Süt Ürünleri."""
    return product["sku"]["breadCrumbs"][-1]


def listing_row(product: dict, category: str, group: str) -> dict:
    """A price row from a listing entry. Loose goods are priced per kilo, the rest per pack.

    ŞOK writes multipacks as "3*70 g" where the size parser expects "3x70 g".
    """
    item, prices = product["product"], product["prices"]
    size = parse_size(item["name"].replace("*", "x"))[1]
    unit, net_amount = ("GRAM", None) if item["stockUnit"] == "KG" else ("PIECE", size)
    return {
        "store": "sok",
        "sku": item["id"],
        "name": item["name"],
        "store_id": int(product["id"].rsplit(".", 1)[1]),
        "regular_price": round(prices["original"]["value"] * 100),
        "sale_price": round(prices["discounted"]["value"] * 100),
        "loyalty_price": None,
        "unit": unit,
        "net_amount": net_amount,
        "in_stock": bool(product["hasStock"]),
        "product_id": f"sok-{item['id']}",
        "category": category,
        "group": group,
    }


def sweep_rows(rule: dict) -> list[dict]:
    """All products in stock on one shelf. shop_category is '<aisle path>/<shelf path>'."""
    aisle, shelf = rule["shop_category"].split("/")
    return [listing_row(p, rule["category"], rule["group"]) for p in list_aisle(aisle)
            if shelf_of(p)["path"] == shelf and p["hasStock"]]


def scrape(product: dict) -> dict:
    """One hand-picked product, found on the shelf named by its `shelf` entry in products.json."""
    sku = to_sku(product["url"])
    rule = {"shop_category": product["shelf"], "category": product["category"], "group": "picked"}
    for row in sweep_rows(rule):
        if row["sku"] == sku:
            return row
    raise RuntimeError(f"ŞOK product {sku} is not on {product['shelf']}")


def shelf_label(node: dict) -> str:
    return node["name"]


def pages_for(count: int) -> int:
    """Shelves are cut from an aisle that is read whole, so a shelf never needs a second page."""
    return 1


def at_home(products: list[dict], aisle: str) -> list[dict]:
    """The products whose own path runs through this aisle. ŞOK also shows products in neighbouring aisles."""
    return [p for p in products if p["sku"]["breadCrumbs"][1]["path"] == aisle]


def aisle_name(products: list[dict], aisle: str) -> str | None:
    return next((p["sku"]["breadCrumbs"][1]["label"].strip() for p in at_home(products, aisle)), None)


def crawl(skip: set[str], sleep: float = SLEEP_SECONDS, log=print) -> dict:
    """Aisles from the homepage links, shelves from the paths of the products in each aisle."""
    aisles = []
    for path in dict.fromkeys(AISLE_LINK.findall(fetch())):
        time.sleep(sleep)
        name = aisle_name(listing(fetch(path))["results"], path)
        if name in skip:
            log(f"skip  {name}")
            continue
        products = at_home(list_aisle(path, sleep), path)
        if not products:
            log(f"skip  {path}: no products of its own")
            continue
        shelves = {shelf_of(p)["path"]: shelf_of(p)["label"].strip() for p in products}
        counts = Counter(shelf_of(p)["path"] for p in products)
        aisles.append({"name": aisle_name(products, path), "prettyName": path, "count": len(products), "shelves": [
            {"name": label, "prettyName": f"{path}/{shelf}", "count": counts[shelf], "leaves": []}
            for shelf, label in shelves.items()]})
        log(f"      {aisles[-1]['name']}: {len(products)} products, {len(shelves)} shelves")
    return {"store": "sok", "crawled": date.today().isoformat(), "aisles": aisles}
