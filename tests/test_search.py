"""Search and sorting on the list endpoint.

The list takes four things that narrow or order it: the status filter, the
`q` search, `sort_by` and `order`. These tests check each one and, more
importantly, that they work together and that none of them can reach another
user's rows.
"""


def create(client, headers, **overrides):
    payload = {
        "company": "Zoho",
        "role": "Backend Developer Intern",
        "source": "LinkedIn",
        "date_applied": "2026-12-20",
        "deadline": "2027-01-10",
        "notes": "Referred by a senior",
        **overrides,
    }
    response = client.post("/applications", json=payload, headers=headers)
    assert response.status_code == 201, response.text
    return response.json()


def page(client, headers, query=""):
    response = client.get("/applications?" + query, headers=headers)
    assert response.status_code == 200, response.text
    return response.json()


def companies(client, headers, query=""):
    return [a["company"] for a in page(client, headers, query)["items"]]


# --- search ---------------------------------------------------------------


def test_search_matches_the_company(client, auth):
    create(client, auth, company="Zoho")
    create(client, auth, company="Freshworks")

    assert companies(client, auth, "q=zoho") == ["Zoho"]


def test_search_matches_the_role(client, auth):
    create(client, auth, company="Zoho", role="Backend Developer Intern")
    create(client, auth, company="Freshworks", role="Support Engineer")

    assert companies(client, auth, "q=backend") == ["Zoho"]


def test_search_matches_the_notes(client, auth):
    create(client, auth, company="Zoho", notes="Referred by Priya in platform")
    create(client, auth, company="Freshworks", notes="Applied on the careers page")

    assert companies(client, auth, "q=priya") == ["Zoho"]


def test_search_ignores_case(client, auth):
    create(client, auth, company="Zoho")

    assert companies(client, auth, "q=ZOHO") == ["Zoho"]
    assert companies(client, auth, "q=zoho") == ["Zoho"]


def test_search_that_matches_nothing_returns_an_empty_page(client, auth):
    create(client, auth, company="Zoho")

    body = page(client, auth, "q=qualcomm")
    assert body["items"] == []
    assert body["total"] == 0
    assert body["has_more"] is False


def test_search_and_status_filter_narrow_together(client, auth):
    create(client, auth, company="Zoho Labs", status="applied")
    create(client, auth, company="Zoho Labs", status="interview")
    create(client, auth, company="Freshworks", status="interview")

    body = page(client, auth, "q=zoho&status=interview")
    assert [a["company"] for a in body["items"]] == ["Zoho Labs"]
    assert [a["status"] for a in body["items"]] == ["interview"]
    assert body["total"] == 1


def test_search_never_reaches_another_users_rows(client, auth, other_auth):
    create(client, auth, company="Zoho", notes="mine")
    create(client, other_auth, company="Zoho", notes="theirs")

    body = page(client, auth, "q=zoho")
    assert body["total"] == 1
    assert body["items"][0]["notes"] == "mine"


def test_the_total_counts_the_search_not_the_whole_table(client, auth):
    for name in ("Zoho", "Freshworks", "Infosys"):
        create(client, auth, company=name)

    body = page(client, auth, "q=zoho")
    assert body["total"] == 1
    assert len(body["items"]) == 1


def test_an_empty_search_is_the_same_as_no_search(client, auth):
    create(client, auth, company="Zoho")
    create(client, auth, company="Freshworks")

    assert page(client, auth, "q=")["total"] == 2


# --- sorting --------------------------------------------------------------


def test_default_sort_is_newest_applied_first(client, auth):
    create(client, auth, company="Older", date_applied="2026-12-01")
    create(client, auth, company="Newer", date_applied="2026-12-24")

    assert companies(client, auth) == ["Newer", "Older"]


def test_sort_by_date_applied_oldest_first(client, auth):
    create(client, auth, company="Older", date_applied="2026-12-01")
    create(client, auth, company="Newer", date_applied="2026-12-24")

    assert companies(client, auth, "sort_by=date_applied&order=asc") == ["Older", "Newer"]


def test_sort_by_deadline_soonest_first(client, auth):
    create(client, auth, company="Later", deadline="2027-02-01")
    create(client, auth, company="Sooner", deadline="2027-01-05")

    assert companies(client, auth, "sort_by=deadline&order=asc") == ["Sooner", "Later"]


def test_a_missing_deadline_sorts_last_not_first(client, auth):
    # SQLite and Postgres disagree about where NULL belongs, which is exactly
    # why the query says NULLS LAST out loud.
    create(client, auth, company="No deadline", deadline=None)
    create(client, auth, company="Has deadline", deadline="2027-01-05")

    assert companies(client, auth, "sort_by=deadline&order=asc") == ["Has deadline", "No deadline"]
    assert companies(client, auth, "sort_by=deadline&order=desc") == ["Has deadline", "No deadline"]


def test_an_unknown_sort_column_is_rejected(client, auth):
    assert client.get("/applications?sort_by=company", headers=auth).status_code == 422


def test_an_unknown_sort_order_is_rejected(client, auth):
    assert client.get("/applications?sort_by=deadline&order=sideways", headers=auth).status_code == 422
