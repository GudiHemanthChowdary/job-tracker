"""The per-user write limit.

The limit lives in app/ratelimit.py: thirty writes a minute per account, then a
429 with a Retry-After header. These tests prove it trips, that it lets the
account through again once the window has moved, and that it is per user and per
write rather than a blanket block.

The clock is monkeypatched, so no test sleeps.
"""

import pytest

from app import config, ratelimit

APPLICATION = {
    "company": "Zoho",
    "role": "Backend Developer Intern",
    "date_applied": "2026-12-20",
}


@pytest.fixture()
def clock(monkeypatch):
    """A clock the test can move forward by hand."""
    now = {"t": 1000.0}
    monkeypatch.setattr(ratelimit, "_now", lambda: now["t"])
    return now


def create(client, headers, **overrides):
    return client.post("/applications", json={**APPLICATION, **overrides}, headers=headers)


def test_the_limit_trips_and_says_when_to_come_back(client, auth, clock, monkeypatch):
    monkeypatch.setattr(config, "RATE_LIMIT_WRITES", 3)

    for _ in range(3):
        assert create(client, auth).status_code == 201

    refused = create(client, auth)
    assert refused.status_code == 429
    assert refused.headers["Retry-After"] == str(config.RATE_LIMIT_WINDOW_SECONDS)
    assert refused.headers["X-RateLimit-Limit"] == "3"
    assert refused.headers["X-RateLimit-Remaining"] == "0"
    assert "Too many changes" in refused.json()["detail"]


def test_a_refused_write_creates_nothing(client, auth, clock, monkeypatch):
    monkeypatch.setattr(config, "RATE_LIMIT_WRITES", 2)

    create(client, auth)
    create(client, auth)
    assert create(client, auth).status_code == 429

    # Two rows, not three: the refused request never reached the endpoint.
    assert client.get("/applications", headers=auth).json()["total"] == 2


def test_the_limit_resets_when_the_window_passes(client, auth, clock, monkeypatch):
    monkeypatch.setattr(config, "RATE_LIMIT_WRITES", 2)

    assert create(client, auth).status_code == 201
    assert create(client, auth).status_code == 201
    assert create(client, auth).status_code == 429

    # Move the clock past the window. The old hits fall out and a slot is free.
    clock["t"] += config.RATE_LIMIT_WINDOW_SECONDS + 1
    assert create(client, auth).status_code == 201


def test_retry_after_counts_down_as_the_window_moves(client, auth, clock, monkeypatch):
    monkeypatch.setattr(config, "RATE_LIMIT_WRITES", 1)
    create(client, auth)

    first = create(client, auth)
    assert first.headers["Retry-After"] == "60"

    clock["t"] += 30
    second = create(client, auth)
    assert second.headers["Retry-After"] == "30"


def test_each_user_has_their_own_budget(client, auth, other_auth, clock, monkeypatch):
    monkeypatch.setattr(config, "RATE_LIMIT_WRITES", 2)

    create(client, auth)
    create(client, auth)
    assert create(client, auth).status_code == 429

    # The other account has spent nothing.
    assert create(client, other_auth).status_code == 201


def test_reads_are_not_limited(client, auth, clock, monkeypatch):
    monkeypatch.setattr(config, "RATE_LIMIT_WRITES", 1)
    create(client, auth)

    for _ in range(5):
        assert client.get("/applications", headers=auth).status_code == 200


def test_every_write_endpoint_shares_the_budget(client, auth, clock, monkeypatch):
    monkeypatch.setattr(config, "RATE_LIMIT_WRITES", 3)
    created = create(client, auth).json()

    # A create, a status change and a delete are three writes: the third is the
    # last one allowed, so a fourth write of any kind is refused.
    assert (
        client.patch(
            f"/applications/{created['id']}/status",
            json={"status": "screening"},
            headers=auth,
        ).status_code
        == 200
    )
    assert client.delete(f"/applications/{created['id']}", headers=auth).status_code == 204
    assert create(client, auth).status_code == 429


def test_an_unauthenticated_write_is_401_not_429(client, clock):
    # The limiter depends on the logged-in user, so there is nobody to count
    # against: the request fails on the token first.
    assert client.post("/applications", json=APPLICATION).status_code == 401


def test_a_replay_does_not_cost_a_slot(client, auth, clock, monkeypatch):
    monkeypatch.setattr(config, "RATE_LIMIT_WRITES", 1)
    keyed = {**auth, "Idempotency-Key": "one-submission"}

    assert client.post("/applications", json=APPLICATION, headers=keyed).status_code == 201

    # The same key again is a replay: the row already exists, so it does no new
    # work and is not counted against the budget.
    assert client.post("/applications", json=APPLICATION, headers=keyed).status_code == 200

    # The budget was spent by the first request, so a genuinely new write is
    # still refused.
    assert client.post("/applications", json=APPLICATION, headers=auth).status_code == 429
