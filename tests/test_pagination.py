"""Pagination on the list endpoint.

The list returns one page at a time plus a total, so the client can say "showing
1-20 of 47" and offer a Next button. These tests check the arithmetic: the
window, the total, has_more, and that walking every page returns each row once.
"""


def create(client, headers, **overrides):
    payload = {
        "company": "Zoho",
        "role": "Backend Developer Intern",
        "date_applied": "2026-12-20",
        **overrides,
    }
    response = client.post("/applications", json=payload, headers=headers)
    assert response.status_code == 201, response.text
    return response.json()


def many(client, headers, count, prefix="Company"):
    return [create(client, headers, company=f"{prefix} {n:02d}") for n in range(count)]


def page(client, headers, query=""):
    response = client.get("/applications?" + query, headers=headers)
    assert response.status_code == 200, response.text
    return response.json()


def test_the_list_returns_an_envelope_not_a_bare_list(client, auth):
    create(client, auth)

    body = page(client, auth)
    assert set(body) == {"items", "total", "limit", "offset", "has_more"}
    assert body["total"] == 1
    assert body["limit"] == 20
    assert body["offset"] == 0


def test_the_default_page_is_twenty_rows(client, auth):
    many(client, auth, 25)

    body = page(client, auth)
    assert len(body["items"]) == 20
    assert body["total"] == 25
    assert body["has_more"] is True


def test_the_second_page_starts_where_the_first_stopped(client, auth):
    many(client, auth, 25)

    first = page(client, auth, "limit=20&offset=0")
    second = page(client, auth, "limit=20&offset=20")

    assert len(second["items"]) == 5
    assert second["has_more"] is False
    first_ids = {row["id"] for row in first["items"]}
    second_ids = {row["id"] for row in second["items"]}
    assert first_ids & second_ids == set()


def test_walking_every_page_returns_each_row_exactly_once(client, auth):
    created = many(client, auth, 23)

    seen = []
    offset = 0
    while True:
        body = page(client, auth, f"limit=5&offset={offset}")
        seen.extend(row["id"] for row in body["items"])
        if not body["has_more"]:
            break
        offset += 5

    assert sorted(seen) == sorted(row["id"] for row in created)
    assert len(seen) == len(set(seen))


def test_an_offset_past_the_end_is_an_empty_page_with_the_real_total(client, auth):
    many(client, auth, 3)

    body = page(client, auth, "limit=10&offset=50")
    assert body["items"] == []
    assert body["total"] == 3
    assert body["has_more"] is False


def test_a_limit_of_zero_is_rejected(client, auth):
    assert client.get("/applications?limit=0", headers=auth).status_code == 422


def test_a_limit_over_the_cap_is_rejected(client, auth):
    assert client.get("/applications?limit=101", headers=auth).status_code == 422


def test_a_negative_offset_is_rejected(client, auth):
    assert client.get("/applications?offset=-1", headers=auth).status_code == 422


def test_the_total_counts_the_filter_not_the_table(client, auth):
    create(client, auth, company="A", status="applied")
    create(client, auth, company="B", status="interview")
    create(client, auth, company="C", status="interview")

    body = page(client, auth, "status=interview&limit=1")
    assert body["total"] == 2
    assert len(body["items"]) == 1
    assert body["has_more"] is True


def test_the_total_counts_the_search(client, auth):
    create(client, auth, company="Zoho")
    create(client, auth, company="Zoho Labs")
    create(client, auth, company="Freshworks")

    body = page(client, auth, "q=zoho&limit=1")
    assert body["total"] == 2
    assert body["has_more"] is True


def test_pages_do_not_leak_another_users_rows(client, auth, other_auth):
    many(client, auth, 3, prefix="Mine")
    many(client, other_auth, 3, prefix="Theirs")

    body = page(client, auth, "limit=100")
    assert body["total"] == 3
    assert all(row["company"].startswith("Mine") for row in body["items"])
