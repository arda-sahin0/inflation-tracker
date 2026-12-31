import requests


class Blocked(RuntimeError):
    """The shop refused the request (HTTP 403), with or without a bot challenge."""


def check(response: requests.Response) -> None:
    """Raise Blocked on a refusal and the usual HTTPError on any other bad status."""
    if response.status_code == 403:
        challenged = response.headers.get("cf-mitigated") == "challenge"
        raise Blocked("403, bot challenge" if challenged else "403 Forbidden")
    response.raise_for_status()
