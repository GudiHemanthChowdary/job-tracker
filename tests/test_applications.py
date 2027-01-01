"""Tests for the applications endpoints, including the ownership rule."""

APPLICATION = {
    "company": "Zoho",
    "role": "Backend Developer Intern",
    "source": "LinkedIn",
    "date_applied": "2026-12-20",
    "deadline": "2027-01-10",
    "notes": "Referred by a senior",
}


def create(client, headers, **overrides):
    payload = {**APPLICATION, **overrides}
    response = client.post("/applications", json=payload, headers=headers)
    assert response.status_code == 201, response.text
    return response.json()


def test_create_requires_a_token(client):
    assert client.post("/applications", json=APPLICATION).status_code == 401


def test_create_and_read_back(client, auth):
    created = create(client, auth)
    assert created["company"] == "Zoho"
    assert created["status"] == "applied"

    response = client.get(f"/applications/{created['id']}", headers=auth)
    assert response.status_code == 200
    assert response.json()["role"] == "Backend Developer Intern"


def test_create_writes_the_first_history_entry(client, auth):
    created = create(client, auth)
    history = client.get(f"/applications/{created['id']}/history", headers=auth).json()
    assert len(history) == 1
    assert history[0]["from_status"] is None
    assert history[0]["to_status"] == "applied"


def test_list_only_returns_my_applications(client, auth, other_auth):
    create(client, auth, company="Zoho")
    create(client, auth, company="Freshworks")
    create(client, other_auth, company="Infosys")

    mine = client.get("/applications", headers=auth).json()["items"]
    assert sorted(a["company"] for a in mine) == ["Freshworks", "Zoho"]

    theirs = client.get("/applications", headers=other_auth).json()["items"]
    assert [a["company"] for a in theirs] == ["Infosys"]


def test_filter_by_status(client, auth):
    create(client, auth, company="Zoho")
    create(client, auth, company="Freshworks", status="screening")

    applied = client.get("/applications?status=applied", headers=auth).json()["items"]
    assert [a["company"] for a in applied] == ["Zoho"]

    screening = client.get("/applications?status=screening", headers=auth).json()["items"]
    assert [a["company"] for a in screening] == ["Freshworks"]


def test_filter_by_company(client, auth):
    create(client, auth, company="Zoho")
    create(client, auth, company="Freshworks")

    response = client.get("/applications?company=fresh", headers=auth)
    assert [a["company"] for a in response.json()["items"]] == ["Freshworks"]


def test_invalid_status_filter_is_rejected(client, auth):
    assert client.get("/applications?status=ghosted", headers=auth).status_code == 422


def test_update_fields(client, auth):
    created = create(client, auth)
    response = client.patch(
        f"/applications/{created['id']}",
        json={"notes": "Interview on 5 Jan", "deadline": "2027-01-04"},
        headers=auth,
    )
    assert response.status_code == 200
    body = response.json()
    assert body["notes"] == "Interview on 5 Jan"
    assert body["deadline"] == "2027-01-04"
    # Fields we did not send are untouched.
    assert body["company"] == "Zoho"


def test_change_status_appends_history(client, auth):
    created = create(client, auth)

    client.patch(f"/applications/{created['id']}/status", json={"status": "screening"}, headers=auth)
    response = client.patch(
        f"/applications/{created['id']}/status", json={"status": "interview"}, headers=auth
    )
    assert response.json()["status"] == "interview"

    history = client.get(f"/applications/{created['id']}/history", headers=auth).json()
    assert [(h["from_status"], h["to_status"]) for h in history] == [
        (None, "applied"),
        ("applied", "screening"),
        ("screening", "interview"),
    ]


def test_same_status_twice_does_not_duplicate_history(client, auth):
    created = create(client, auth)
    client.patch(f"/applications/{created['id']}/status", json={"status": "applied"}, headers=auth)
    history = client.get(f"/applications/{created['id']}/history", headers=auth).json()
    assert len(history) == 1


def test_delete(client, auth):
    created = create(client, auth)
    assert client.delete(f"/applications/{created['id']}", headers=auth).status_code == 204
    assert client.get(f"/applications/{created['id']}", headers=auth).status_code == 404


def test_missing_application_is_404(client, auth):
    assert client.get("/applications/999", headers=auth).status_code == 404


# --- the ownership rule: another user must not touch my records ---------------


def test_other_user_cannot_read_my_application(client, auth, other_auth):
    created = create(client, auth)
    response = client.get(f"/applications/{created['id']}", headers=other_auth)
    assert response.status_code == 404


def test_other_user_cannot_update_my_application(client, auth, other_auth):
    created = create(client, auth)
    response = client.patch(
        f"/applications/{created['id']}", json={"company": "Hacked"}, headers=other_auth
    )
    assert response.status_code == 404
    # And my record really is unchanged.
    assert client.get(f"/applications/{created['id']}", headers=auth).json()["company"] == "Zoho"


def test_other_user_cannot_change_my_status(client, auth, other_auth):
    created = create(client, auth)
    response = client.patch(
        f"/applications/{created['id']}/status", json={"status": "rejected"}, headers=other_auth
    )
    assert response.status_code == 404
    assert client.get(f"/applications/{created['id']}", headers=auth).json()["status"] == "applied"


def test_other_user_cannot_read_my_history(client, auth, other_auth):
    created = create(client, auth)
    assert client.get(f"/applications/{created['id']}/history", headers=other_auth).status_code == 404


def test_other_user_cannot_delete_my_application(client, auth, other_auth):
    created = create(client, auth)
    assert client.delete(f"/applications/{created['id']}", headers=other_auth).status_code == 404
    assert client.get(f"/applications/{created['id']}", headers=auth).status_code == 200
