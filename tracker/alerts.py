"""
Tells the repository owner when a shop returns no products.

One GitHub issue is opened per outage and assigned to the owner. It stays open,
without repeats, until the shop returns products again, and is then closed.
Outside GitHub Actions the alert is only printed.
"""
import csv
import os

import requests

from tracker.markets import Market, Store

API = "https://api.github.com"
BOT = "github-actions[bot]"


def last_day(market: Market, store_key: str, before: str) -> str | None:
    """The latest day before `before` with saved prices from this shop."""
    for path in sorted(market.raw.glob("*.csv"), reverse=True):
        if path.stem >= before:
            continue
        with path.open(encoding="utf-8", newline="") as f:
            if any(row["store"] == store_key for row in csv.DictReader(f)):
                return path.stem
    return None


def title(store: Store) -> str:
    return f"{store.name} returned no products"


def github(method: str, path: str, **kwargs):
    repo, token = os.environ["GITHUB_REPOSITORY"], os.environ["GITHUB_TOKEN"]
    response = requests.request(method, f"{API}/repos/{repo}/{path}", timeout=20, headers={
        "Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json"}, **kwargs)
    response.raise_for_status()
    return response.json()


def open_issues() -> dict[str, int]:
    """Title -> number of the open issues this workflow created."""
    found = github("GET", "issues", params={"state": "open", "per_page": 100})
    return {issue["title"]: issue["number"] for issue in found if issue["user"]["login"] == BOT}


def report(market: Market, today: str, counts: dict[str, int], errors: dict[str, str]) -> None:
    """Open an issue for every active shop with zero products and close those of recovered shops."""
    active = [store for store in market.stores if not store.paused]
    empty = [store for store in active if not counts.get(store.key)]
    for store in empty:
        print(f"ALERT {title(store)} on {today}")
    if not os.getenv("GITHUB_TOKEN"):
        return

    issues = open_issues()
    for store in active:
        number = issues.get(title(store))
        if store in empty and number is None:
            github("POST", "issues", json={
                "title": title(store),
                "assignees": [os.environ["GITHUB_REPOSITORY_OWNER"]],
                "body": f"No {store.name} products were collected on {today}.\n\n"
                        f"- Last day with data: {last_day(market, store.key, today) or 'none'}\n"
                        f"- First error: {errors.get(store.key, 'none, the shelves were empty')}\n"
                        f"- Run: {run_url()}\n\n"
                        "This issue closes itself when products come back. If the shop is blocking "
                        "the scraper on purpose, set `paused=True` for it in `tracker/markets.py`."})
        elif store not in empty and number is not None:
            github("POST", f"issues/{number}/comments", json={
                "body": f"{store.name} is back: {counts[store.key]} products on {today}."})
            github("PATCH", f"issues/{number}", json={"state": "closed"})


def run_url() -> str:
    env = os.environ
    return f"{env.get('GITHUB_SERVER_URL', 'https://github.com')}/{env['GITHUB_REPOSITORY']}" \
           f"/actions/runs/{env.get('GITHUB_RUN_ID', '')}"
