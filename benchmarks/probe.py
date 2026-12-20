"""Run inside a disposable interpreter containing one pinned upstream distribution."""

import json
import sys
from datetime import datetime, timedelta, timezone
from importlib.metadata import distribution, distributions


def cache_lookup(age, ttl):
    from cachetools import TTLCache

    now = 0
    cache = TTLCache(maxsize=1, ttl=ttl, timer=lambda: now)
    cache["item"] = True
    now = age
    return "item" in cache


def redirect(code, location):
    from httpx import Response

    return Response(code, headers={"Location": "/next"} if location else {}).is_redirect


def rate_limit(prior, limit, age, same_subject, matching):
    from qinzora.engine import evaluate
    from qinzora.models import Event, Policy

    policy = Policy(
        name="demo", service="shop", kind="rate_limit", threshold=limit, window_seconds=10
    )
    event = Event(service="shop" if matching else "other", route="/cart", subject="a")
    timestamp = datetime(2025, 1, 1, tzinfo=timezone.utc)
    history = [
        {
            "at": timestamp - timedelta(seconds=age),
            "event": event.model_copy(
                update={"event_id": str(i), "subject": "a" if same_subject else "b"}
            ),
        }
        for i in range(prior)
    ]
    return evaluate(policy, event, timestamp, history) == "request_rate_exceeded"


if __name__ == "__main__":
    package, revision = sys.argv[1:]
    origin = json.loads(distribution(package).read_text("direct_url.json"))
    if origin["vcs_info"]["commit_id"] != revision:
        raise SystemExit("Unexpected upstream revision")
    run = {"cachetools": cache_lookup, "httpx": redirect, "qinzora": rate_limit}[package]
    print(
        json.dumps(
            {
                "versions": {d.name: d.version for d in distributions()},
                "outputs": [run(**row) for row in json.load(sys.stdin)],
            },
            sort_keys=True,
        )
    )
