"""The zero-product alert, run against a fake GitHub so no network is touched."""
from dataclasses import replace

import pytest

from tracker import alerts
from tracker.markets import STORES, TURKEY

MIGROS, A101 = (replace(STORES[key], paused=False) for key in ("migros", "a101"))
MARKET = replace(TURKEY, stores=(MIGROS, A101))


def issue(author=alerts.BOT):
    return {"title": alerts.title(A101), "number": 7, "user": {"login": author}}


@pytest.fixture
def github(monkeypatch):
    """Records every write and serves the open issues listed in `github.issues`."""
    class Fake:
        issues, calls = [], []

        def __call__(self, method, path, **kwargs):
            if method == "GET":
                return self.issues
            self.calls.append((method, path, kwargs["json"]))

    fake = Fake()
    fake.issues, fake.calls = [], []
    monkeypatch.setattr(alerts, "github", fake)
    monkeypatch.setattr(alerts, "last_day", lambda *_: "2026-12-03")
    monkeypatch.setenv("GITHUB_TOKEN", "test")
    monkeypatch.setenv("GITHUB_REPOSITORY", "owner/repo")
    monkeypatch.setenv("GITHUB_REPOSITORY_OWNER", "owner")
    return fake


def test_an_empty_shop_opens_one_issue_for_the_owner(github):
    alerts.report(MARKET, "2026-12-04", {"migros": 7137}, {"a101": "403, bot challenge"})
    (method, path, issue), = github.calls
    assert (method, path) == ("POST", "issues")
    assert issue["title"] == "A101 returned no products"
    assert issue["assignees"] == ["owner"]
    assert "2026-12-03" in issue["body"] and "403, bot challenge" in issue["body"]


def test_a_known_outage_is_not_reported_again(github):
    github.issues = [issue()]
    alerts.report(MARKET, "2026-12-05", {"migros": 7195}, {})
    assert github.calls == []


def test_someone_elses_issue_does_not_silence_the_alert(github):
    github.issues = [issue(author="stranger")]
    alerts.report(MARKET, "2026-12-05", {"migros": 7195}, {})
    assert [path for _, path, _ in github.calls] == ["issues"]


def test_the_issue_is_closed_when_the_shop_returns(github):
    github.issues = [issue()]
    alerts.report(MARKET, "2026-12-06", {"migros": 7000, "a101": 5000}, {})
    assert [(method, path) for method, path, _ in github.calls] == [("POST", "issues/7/comments"), ("PATCH", "issues/7")]
    assert github.calls[-1][2] == {"state": "closed"}


def test_every_shop_empty_reports_every_shop(github):
    alerts.report(MARKET, "2026-12-26", {}, {})
    assert [call[2]["title"] for call in github.calls] == [alerts.title(MIGROS), alerts.title(A101)]


def test_a_paused_shop_raises_no_alert(github):
    market = replace(MARKET, stores=(MIGROS, replace(A101, paused=True)))
    alerts.report(market, "2026-12-31", {"migros": 7793}, {})
    assert github.calls == []


def test_without_a_token_the_alert_is_only_printed(github, monkeypatch, capsys):
    monkeypatch.delenv("GITHUB_TOKEN")
    alerts.report(MARKET, "2026-12-31", {"migros": 7793}, {})
    assert "ALERT A101 returned no products on 2026-12-31" in capsys.readouterr().out
    assert github.calls == []


def test_the_last_day_is_read_from_the_saved_prices():
    assert alerts.last_day(TURKEY, "a101", before="2026-12-31") == "2026-12-03"
    assert alerts.last_day(TURKEY, "migros", before="2026-11-19") == "2026-11-17"
    assert alerts.last_day(TURKEY, "nobody", before="2026-09-13") is None
