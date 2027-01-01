"""Idempotency keys on create.

A client that sends `Idempotency-Key: <value>` gets the same row back if it sends
the same request again, instead of a second identical application. That covers a
double-clicked button and a retry after a dropped connection.
"""

APPLICATION = {
    "company": "Zoho",
    "role": "Backend Developer Intern",
    "date_applied": "2026-12-20",
    "notes": "Referred by a senior",
}


def post(client, headers, key=None, **overrides):
    extra = {"Idempotency-Key": key} if key else {}
    return client.post("/applications", json={**APPLICATION, **overrides}, headers={**headers, **extra})


def total(client, headers):
    return client.get("/applications", headers=headers).json()["total"]


def test_the_same_key_twice_creates_one_row(client, auth):
    first = post(client, auth, key="double-click-1")
    second = post(client, auth, key="double-click-1")

    assert first.status_code == 201
    assert second.status_code == 200
    assert second.headers["Idempotent-Replay"] == "true"
    assert second.json()["id"] == first.json()["id"]
    assert total(client, auth) == 1


def test_a_replay_returns_the_row_as_it_is_now(client, auth):
    first = post(client, auth, key="k-1").json()
    client.patch(
        f"/applications/{first['id']}/status", json={"status": "interview"}, headers=auth
    )

    replay = post(client, auth, key="k-1")
    assert replay.json()["status"] == "interview"
    assert replay.json()["id"] == first["id"]


def test_a_replay_does_not_write_a_second_history_row(client, auth):
    created = post(client, auth, key="k-2").json()
    post(client, auth, key="k-2")

    history = client.get(f"/applications/{created['id']}/history", headers=auth).json()
    assert len(history) == 1


def test_without_a_key_two_posts_make_two_rows(client, auth):
    post(client, auth)
    post(client, auth)

    assert total(client, auth) == 2


def test_two_different_keys_make_two_rows(client, auth):
    post(client, auth, key="first")
    post(client, auth, key="second")

    assert total(client, auth) == 2


def test_the_key_belongs_to_the_user_who_used_it(client, auth, other_auth):
    mine = post(client, auth, key="shared-key")
    theirs = post(client, other_auth, key="shared-key")

    # Same string, different accounts: both are new rows, each owned by its user.
    assert mine.status_code == 201
    assert theirs.status_code == 201
    assert mine.json()["id"] != theirs.json()["id"]
    assert total(client, auth) == 1
    assert total(client, other_auth) == 1


def test_a_key_longer_than_the_limit_is_rejected(client, auth):
    assert post(client, auth, key="x" * 81).status_code == 422
    assert total(client, auth) == 0


def test_a_key_of_exactly_the_limit_is_accepted(client, auth):
    assert post(client, auth, key="x" * 80).status_code == 201


def test_deleting_the_application_frees_the_key(client, auth):
    created = post(client, auth, key="k-3").json()
    assert client.delete(f"/applications/{created['id']}", headers=auth).status_code == 204

    # The key pointed at a row that is gone. The next request with it is a real
    # create, not a replay of a deleted application.
    again = post(client, auth, key="k-3")
    assert again.status_code == 201
    assert "Idempotent-Replay" not in again.headers
    # One row, and it is a fresh create rather than a replay. (The id is not
    # compared: SQLite happily reuses the number of a deleted row.)
    assert total(client, auth) == 1
