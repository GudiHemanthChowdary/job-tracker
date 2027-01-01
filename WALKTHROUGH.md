# Walkthrough

This is the file to read before an interview. It explains what every file does,
why the design is the way it is, and the questions that come up about it.

Read it once top to bottom. Then open `app/routers/applications.py` and follow
one request through, because that is the part you will be asked about.

---

## 1. What the project is, in plain words

A job application tracker. A person signs up, logs in, and records every job
they apply to: company, role, where they found it, the date, a deadline, notes.
Each application has a status, and every status change is stored, so you can see
that Zoho went applied to screening to interview over three weeks.

On top of the plain CRUD it searches, sorts and pages its list, limits how fast one
account can write, and treats a repeated create as the same create rather than a
second one. Those four are the parts an interviewer actually asks about, so each
has its own section here (9, 10 and 11).

It is a backend and a small frontend. The backend is a JSON API: a database,
login, tokens, access control and tests. The frontend is one page of plain HTML,
CSS and JavaScript served by that same app, so a reviewer can sign up and click
through it instead of reading `curl` examples. It started as a backend only, with
FastAPI's `/docs` page as the client; the page at `/` was added for the same
reason the README exists, so the project can be seen working rather than only
described.

Three rules the code follows everywhere:

1. **Nothing is trusted from the client.** The client never sends a user id. The
   server decides who you are from your token.
2. **Every query is scoped.** Every read or write of an application is filtered
   by the logged-in user's id.
3. **Small files, boring design.** No clever abstractions, because I have to be
   able to explain every line.

---

## 2. The map

A request travels through the files in this order:

```
HTTP request
  -> app/main.py            which router handles this path
  -> app/routers/*.py       the endpoint function
  -> app/deps.py            who is making the request (token -> user)
  -> app/schemas.py         is the request body valid
  -> app/models.py          the database rows
  -> app/database.py        the session, commit, rollback
  -> app/schemas.py         shape the response
HTTP response
```

`app/config.py` and `app/security.py` are used from several of those places, and
`app/ratelimit.py` is called by the four endpoints that change data, before they
touch the database.

The page itself is three static files in `app/static/`. `GET /` returns
`index.html`; the browser then fetches `/static/style.css` and `/static/app.js`,
and every button on the page calls the API with `fetch`, so the path above runs
once per click.

---

## 3. File by file

### `requirements.txt`

Six runtime packages and two test packages, pinned to exact versions so that a
build next month installs what I tested today.

- `fastapi` - the web framework: routing, validation, automatic docs
- `uvicorn` - the actual server that listens on a port and speaks HTTP
- `SQLAlchemy` - talks to the database in Python instead of raw SQL strings
- `pydantic[email]` - validation (comes with FastAPI, plus email checking)
- `PyJWT` - creates and verifies the tokens
- `bcrypt` - hashes passwords
- `pytest`, `httpx` - tests, and the test client that calls the app without a network

If asked why not Flask: FastAPI gives me validation and `/docs` for free, and it
is what most Python backend job ads list now.

### `app/config.py` (24 lines)

Settings, all read from environment variables with a development default: the
database URL, the JWT signing secret, how long a token lasts, the write limit and
its window, and the page size and its cap.

The point: the same code runs on my laptop and on a server, and no secret is
ever committed to git. The default secret is deliberately an obvious placeholder
(`dev-only-secret-change-me`) so that a deployment that forgot to set it is
wrong in an obvious way rather than silently insecure. In a real product I would
refuse to start if `SECRET_KEY` is the default while `DATABASE_URL` is not
SQLite.

### `app/database.py` (32 lines)

- `create_engine(...)` opens the connection pool. For SQLite it passes
  `check_same_thread=False`, because FastAPI may handle a request on a different
  thread than the one that opened the connection. Postgres does not need that.
- `pool_pre_ping=True` tests a pooled connection before using it, so a connection
  that the database closed while idle does not turn into a random 500 error.
- The `postgres://` to `postgresql://` line exists because hosts like Render hand
  out URLs with the old prefix and SQLAlchemy rejects it. It is a real bug I hit
  and fixed.
- `Base` is the class every table inherits from; SQLAlchemy collects the table
  definitions from it.
- `get_db()` is a generator dependency: FastAPI runs it before the endpoint and
  the code after `yield` when the request finishes, so every request gets a
  session and every session is closed even if the endpoint raises. That is the
  whole reason it is written as `try/finally`.

### `app/models.py` (89 lines)

Four tables, described as Python classes.

**`users`** - `id`, `email` (unique, indexed), `password_hash`, `created_at`.
There is no `password` column anywhere, on purpose.

**`applications`** - `id`, `user_id` (foreign key to users, indexed), `company`,
`role`, `source`, `date_applied`, `status`, `deadline`, `notes`, `created_at`,
`updated_at`.

- `user_id` is the column the whole ownership rule rests on.
- It is indexed because every list query filters on it.
- `date_applied` is a `Date` and not a `DateTime` because "the day I applied" has
  no time of day. `created_at` is a `DateTime` because it does.
- `status` is stored as a short string, validated against a fixed set in
  `schemas.py`. I chose a string over a database `ENUM` because adding a new
  status later is a one-line change in Python instead of a migration.
- `updated_at` uses `onupdate=func.now()` so the database stamps it on every
  update without the endpoint code remembering to.
- `cascade="all, delete-orphan"` on the relationships means deleting an
  application also deletes its history rows, and no orphan rows are left behind.

**`idempotency_keys`** - `id`, `user_id`, `key`, `application_id`, `created_at`,
with a unique constraint on `(user_id, key)`. One row per create request we have
already answered. Section 11 is why it exists and how the race is handled.

**`status_events`** - `id`, `application_id`, `from_status`, `to_status`,
`changed_at`. One row per status change. The first row has `from_status = NULL`,
meaning "created with this status".

Why a separate table instead of just a `status` column: the column tells you
where an application is now, the table tells you how it got there. "Applied on
the 3rd, screening on the 9th, interview on the 15th" is exactly what you want to
see when a company goes quiet, and it is the part that shows I understand that
data has history.

### `app/schemas.py` (114 lines)

Pydantic models: the contract with the outside world. They are separate from
`models.py` on purpose.

- `UserCreate` - email must be a valid email, password 8 to 72 characters. The
  72 is bcrypt's input limit: longer passwords are silently truncated, so I
  reject them instead of quietly cutting them.
- `UserOut` - `id`, `email`, `created_at`. Note what is missing: the hash. The
  response model is what stops a hash from ever leaking, even if a future
  endpoint returns the whole user object by mistake.
- `Token` - `access_token` and `token_type`.
- `ApplicationCreate` / `ApplicationUpdate` - the writable fields. Neither has
  `user_id` or `status`-by-owner, so a client cannot create a record for someone
  else or move it to another account. `ApplicationUpdate` has every field
  optional, which is what makes `PATCH` work: send only what changed.
- `StatusUpdate` - just a status, validated against the `Status` enum.
- `SortField` and `SortOrder` - the two columns the list may be ordered by, and
  `asc` or `desc`. They are enums, so `?sort_by=company` is a 422 instead of a
  column name reaching the query builder.
- `ApplicationPage` - the envelope the list returns: `items`, `total`, `limit`,
  `offset`, `has_more`.
- `ApplicationOut` - what a client sees. No `user_id` in it either: the client
  already knows who it is, and exposing ids invites clients to start depending on
  them.

The `Status` enum is the single source of truth for valid statuses. Anything else
is rejected with a 422 before it reaches my code.

### `app/security.py` (40 lines)

Two jobs.

**Passwords.** `hash_password` runs bcrypt with a random salt; `verify_password`
checks a password against the stored hash. bcrypt is deliberately slow, so if the
database leaks, guessing passwords is expensive. This is why the login endpoint
never compares plain strings.

**Tokens.** `create_access_token(user_id)` builds `{"sub": "7", "exp": <time>}`
and signs it with `SECRET_KEY`. `decode_access_token` verifies the signature and
the expiry, and raises if either is wrong.

What the signature buys: the server can trust the payload without storing
sessions anywhere. What it does not do: hide anything. Anyone can base64-decode
a JWT and read `sub` and `exp`. So no secrets go in a token - only an id and an
expiry.

### `app/deps.py` (45 lines)

`get_current_user` is the one function that answers "who is this?". Every
protected endpoint depends on it.

Step by step:

1. `HTTPBearer(auto_error=False)` pulls the token out of
   `Authorization: Bearer <token>`. `auto_error=False` lets me return my own
   clean 401 instead of FastAPI's default.
2. No token at all -> 401.
3. Decode it. Any `jwt.PyJWTError` (bad signature, expired, malformed), a missing
   `sub`, or a `sub` that is not a number -> 401. All one message, because a
   stranger does not need to know which part was wrong.
4. Look the user up. Token valid but the account is gone -> 401.
5. Return the `User` row, and the endpoint carries on.

Endpoints depend on this, so an unauthenticated request never reaches endpoint
code at all. That is FastAPI's dependency injection doing the work: the endpoint
signature declares what it needs and the framework resolves it before calling.

### `app/routers/auth.py` (45 lines)

Three endpoints.

- `POST /auth/signup` - lowercases the email, rejects a duplicate with 400,
  hashes the password, saves the user, returns it without the hash. Two people
  cannot register the same email because the column is unique and I check first;
  the unique constraint is the real guarantee if two requests race.
- `POST /auth/login` - finds the user, verifies the password, returns a token.
  Wrong password and unknown email give the **same** 401 message, because
  "no such email" would let someone enumerate which emails have accounts.
  This endpoint is also the place where the password check cost is constant:
  a missing user skips bcrypt, which leaks a little timing information. A
  production system would verify against a dummy hash to equalise it.
- `GET /auth/me` - returns the current user. Small, but it is how a client checks
  "is my token still good?" on page load, and it is the easiest endpoint to test
  the token logic with.

### `app/routers/applications.py` (265 lines)

The heart of the project. Seven endpoints, all protected.

The key piece is this helper:

```python
def get_own_application(application_id, user, db):
    application = db.get(models.Application, application_id)
    if application is None or application.user_id != user.id:
        raise HTTPException(status_code=404, detail="Application not found")
    return application
```

Every single-record endpoint (get, patch, status, history, delete) calls it
first. That is the ownership rule in one place instead of five. The comparison is
`application.user_id != user.id` and not `!= user_id_from_the_url`, because the
user id comes from the token, which the client cannot forge.

**404, not 403.** 403 would say "this exists but is not yours", which confirms
that a record with that id exists and tells a stranger something about my data.
404 says "not found", which is true from their side.

The endpoints:

- `POST /applications` - looks up its `Idempotency-Key` first (a replay returns
  the row the first request made), then builds the row with `user_id=user.id`
  from the token. `db.flush()` gets the new id without committing, so the first
  `StatusEvent` and the idempotency row can point at it, then one `commit()`
  saves all of them. Either all the rows exist or none does.
- `GET /applications` - starts from `filter(user_id == user.id)`, adds the
  optional status and company filters and the `q` search, counts what matches,
  then sorts and takes one page. Always scoped first, filtered second, paged
  last. Section 9 goes through the order of those steps.
- `GET /applications/{id}` - the helper, nothing else.
- `PATCH /applications/{id}` - `model_dump(exclude_unset=True)` means only fields
  the client actually sent are changed, so a request with just `notes` cannot
  wipe the company name.
- `PATCH /applications/{id}/status` - writes a `StatusEvent` and updates the
  column. It skips the write when the status is unchanged, so history does not
  fill with duplicates when someone clicks the same status twice.
- `GET /applications/{id}/history` - returns the events, oldest first.
- `DELETE /applications/{id}` - 204, and the cascade removes the history rows.

Why the status change is its own endpoint rather than part of `PATCH`: moving an
application along is the most common action in the app and it has a side effect
(the history row). A separate endpoint makes that side effect obvious in the API
and keeps `PATCH` a plain field edit.

### `app/ratelimit.py` (78 lines)

The write limit, and the only new file this round of work added to `app/`.

- `_hits` is a dict from user id to the times of that user's recent writes. It is
  module state, not a table: a rate limit is about the last sixty seconds, and
  writing it to Postgres on every request would cost more than it saves.
- `check_write(user)` drops the hits older than the window, raises a 429 with
  `Retry-After` if the list is already full, and otherwise records one more hit.
- `_now()` is a function so the tests can move the clock instead of sleeping for
  a minute.
- `reset()` empties the dict between tests.

Why a plain function call and not a FastAPI dependency: `POST /applications` has
to look up its idempotency key first, so that a replay costs nothing. A
dependency would run before that lookup and a client retrying a lost response
would get a 429 for a row that already exists. Section 10 is the longer version.

### `app/main.py` (54 lines)

Creates the app, includes the two routers, mounts the static folder, serves the
page at `/`, and defines `/health`.

`app.mount("/static", StaticFiles(directory=...))` is what makes `/static/app.js`
a real URL. FastAPI only serves what is routed, so the folder has to be mounted;
a mounted `StaticFiles` directory is the standard way. `GET /` still returns
`index.html` by hand, so the app lives at the root instead of at
`/static/index.html`.

The `lifespan` function runs `Base.metadata.create_all(bind=engine)` on startup,
which creates any missing tables. For a project this size that is fine. For a
real product I would use Alembic migrations, because `create_all` only creates
missing tables, it never alters an existing one, so a column change on a live
database would be silently ignored.

`/health` returns `{"status": "ok"}`. It exists because hosting platforms and
uptime checkers need an endpoint that answers cheaply, and because it is the
first thing I check when a deployment misbehaves.

### `app/static/index.html`, `app/static/app.js`, `app/static/style.css`

The frontend. Section 6 goes through it.

### `tests/conftest.py` (86 lines)

Test setup, and it is worth understanding because it is the part that makes the
tests trustworthy.

- Each test gets a brand new in-memory SQLite database (`sqlite://` with no
  file), so tests cannot see each other's data and the real `jobtracker.db` is
  never touched.
- `StaticPool` keeps every connection pointed at the same in-memory database.
  Without it, each new connection would get its own empty database and the tables
  would appear to vanish.
- `app.dependency_overrides[get_db]` swaps the real session for the test session
  for every request. This is FastAPI's dependency injection again: because the
  database is injected rather than imported inside the endpoints, a test can
  replace it without touching production code.
- `TestClient(app)` is created without the `with` keyword on purpose, so the app's
  startup (which would create the real database file) does not run.
- `make_user` signs up and logs in a user and returns the auth header, which is
  what almost every test needs first.
- `write_budget` is an autouse fixture: it clears the rate limiter's memory and
  raises the limit to a thousand for the duration of each test. Without it, a
  test that creates thirty rows would trip the limit meant for a minute of
  clicking, and the counts would leak into the next test. The rate-limit tests
  set their own small limit on top, and move a fake clock.

### `tests/test_auth.py` (110 lines)

What it proves:

- sign-up returns the user and never the password or hash
- the stored value is a bcrypt hash and it verifies (`test_password_is_hashed_not_stored_in_plain_text`)
- duplicate email is 400, short password and bad email are 422, email is
  case-insensitive
- wrong password and unknown email are both 401 with the same message
- `/auth/me` works with a token and is 401 without one
- a garbage token, an expired token, and a token signed with a different secret
  are all 401. The last one is the important one: it proves the signature is
  actually checked and not just decoded.

### `tests/test_applications.py` (162 lines)

The CRUD tests are ordinary. The ownership tests are the ones to talk about:

```python
def test_other_user_cannot_update_my_application(client, auth, other_auth):
    created = create(client, auth)
    response = client.patch(f"/applications/{created['id']}", json={"company": "Hacked"}, headers=other_auth)
    assert response.status_code == 404
    # And my record really is unchanged.
    assert client.get(f"/applications/{created['id']}", headers=auth).json()["company"] == "Zoho"
```

That second assertion matters. Checking the 404 alone would pass even if the
update happened and then errored. Checking the record afterwards proves the write
did not happen.

There is a test for each verb: read, update, change status, read history, delete.
Plus `test_list_only_returns_my_applications`, which proves the list is scoped and
not just filtered in the client.

---

## 4. One request, traced end to end

`curl -X POST /applications -H "Authorization: Bearer <token>" -d '{"company": "Zoho", ...}'`

1. Uvicorn accepts the HTTP request and hands it to the FastAPI app.
2. FastAPI matches `POST /applications` to `create_application` in
   `routers/applications.py`.
3. FastAPI sees the signature wants `user: User = Depends(get_current_user)` and
   runs `deps.get_current_user` first: `HTTPBearer` extracts the token,
   `security.decode_access_token` checks the signature and expiry, `db.get(User, id)`
   loads the row. The endpoint does not run until this succeeds.
4. FastAPI validates the body against `ApplicationCreate`. A missing company or a
   bad date is a 422 here, before my code runs.
5. The endpoint builds `Application(user_id=user.id, ...)`, adds the first
   `StatusEvent`, commits, refreshes, returns the row.
6. FastAPI serialises it through `ApplicationOut`, which is why `user_id` and the
   timestamps I did not list never appear, and why the response is a 201 with the
   created object.

---

## 5. Why JWT and not sessions

A session stores the login on the server: the browser gets a cookie with a random
id, and the server keeps a table or cache of "id 8f3a... = user 7".

A JWT is self-contained: the server signs `{user id, expiry}` and can verify it
later without storing anything.

Why I chose JWT here:

- **The client is not a browser in the usual case.** This is a JSON API that a
  mobile app, a script, or a separate frontend would call. `Authorization: Bearer`
  works the same everywhere; cookies need browser plumbing and CORS rules.
- **No shared session store.** One process, no Redis, nothing to keep in sync. If
  I ran three copies of the app behind a load balancer, any of them could verify
  the token without talking to the others.
- **It is stateless and easy to reason about.** The token says who you are and
  until when. That is the whole mechanism.

What I give up, and I should say this out loud because it is the standard
follow-up:

- **You cannot log someone out on the server.** The token stays valid until it
  expires. That is why the expiry is 12 hours and not 30 days. Fixing it properly
  means a token denylist or short-lived access tokens plus refresh tokens.
- **A token cannot be revoked or narrowed** without the same work. Changing a
  password does not invalidate existing tokens.
- **Bigger payload on every request** than a cookie id.

For a browser-only app on one domain with server-rendered pages, sessions in
cookies with `HttpOnly` and `SameSite` are the safer default, and I would say so
in an interview rather than pretend JWT is always better.

Now that there is a frontend, that caveat is not hypothetical: the client *is* a
browser, and the token sits in `localStorage`, where any script on the page could
read it. Section 6 is what that gives up and what the cookie version would need.

---

## 6. The frontend: one page, no framework

Three files in `app/static/`, served by the same FastAPI app, so the page and the
API share an origin: no second deployment, no CORS headers, and
`fetch("/applications")` simply works.

### `index.html` (136 lines)

Structure only: a header, an error banner, a login/signup section, and an app
section with the add form and the list. Both sections start hidden with the
`hidden` attribute and the JavaScript unhides the right one. `#banner`, `#empty`
and `#list` are the empty elements it writes into.

Two small decisions worth knowing:

- `<meta name="viewport">` is what makes the page readable on a phone. Without
  it, a phone renders the desktop layout zoomed out.
- The fields carry `minlength` and `maxlength` matching the Pydantic rules. That
  is convenience, not security: the server still validates, because anyone can
  delete an attribute in devtools.

### `app.js` (516 lines)

Read it in four parts:

1. **`api(path, options)`** - the only place that calls `fetch`. It adds the
   `Authorization: Bearer` header, turns a non-2xx response into a thrown `Error`
   carrying a sentence from the API, and on a 401 clears the token and shows the
   login form. Every other function goes through it, so "what happens when the
   token expires" is answered in one place.
2. **`readError(response)`** - FastAPI sends `{"detail": "Email already
   registered"}` for a 400 and a list of field errors for a 422. This turns
   either shape into one line a person can read.
3. **Rendering** - `renderList()` builds the list from `state.applications` with
   `document.createElement` and `textContent`. There is no `innerHTML` anywhere,
   which is the frontend half of not being injectable. The status pill class comes
   from the six known statuses, never from free text.
4. **The buttons and the controls** - `moveStatus()` sends
   `PATCH /applications/{id}/status` and reloads the current page, so the filter,
   the sort and the count stay correct. `toggleHistory()` fetches
   `GET /applications/{id}/history` the first time it is opened and keeps it in a
   `Map`, so closing and reopening does not hit the API again. `listQuery()` is the
   one place that builds the query string from `state`, and the search box waits
   250ms after the last keystroke so typing "freshworks" is one request, not ten.
   `renderPager()` writes "Showing 1-20 of 47" and disables Previous and Next at
   the ends.

`NEXT_STATUS = {applied: screening, screening: interview, interview: offer}` is
the "move it along" rule. It is a deliberate copy of the statuses in `schemas.py`
rather than something clever fetched from the server: two copies of six words are
cheaper to read than an endpoint that returns them.

### `style.css` (422 lines)

Mobile first: the base layout is one column, and one
`@media (min-width: 34rem)` turns the add form into two columns. System font
stack, no webfont, no CDN. One class per status for the coloured pill.

### What the page deliberately does not do

No routing, no state library, no optimistic updates, no pagination. After a change
it reloads the list and re-renders it whole. For a few dozen applications that is
simpler, and it cannot drift out of sync with the server.

## 7. Why the ownership check matters

This bug has a name: **IDOR**, insecure direct object reference. The endpoint
takes an id from the URL and returns whatever has that id. If the query is
`db.get(Application, id)` with no user condition, then changing the number in the
URL shows you someone else's data.

Concretely, without the check:

```
GET /applications/41  (mine)      -> 200, my Zoho application
GET /applications/42  (someone)   -> 200, their application, notes included
```

Ids are sequential, so this is not a clever attack. Changing one digit is the
whole exploit. Authentication alone does not prevent it: the attacker is logged
in, just as themselves. That is why "logged in" and "allowed to see this row" are
two separate checks, and why every single-record endpoint goes through
`get_own_application` instead of trusting the id in the path.

Two details that show it was thought about rather than copied:

- The comparison uses the user from the token, never a user id from the request.
- The response is 404, so the endpoint does not confirm that the row exists.

The tests prove it from the outside: a second account is created, and every verb
against the first account's application returns 404 while the record is verified
unchanged afterwards.

---

## 8. What the tests prove, and what they do not

They prove the auth flow, the token checks, the CRUD behaviour, the ownership
rule, and the three things added on top: search and sorting, paging with a total,
the write limit, and idempotent creates. All of it through the real HTTP layer
with a real (in-memory) database. That is the layer where the security bugs live,
which is why the tests go through the API instead of calling functions directly.

They do not prove: performance under load, concurrent writes (the idempotency race
is closed by a database constraint, not by a test), anything about the deployed
environment, or the SQLite-to-Postgres difference - which is exactly why the
`NULLS LAST` rule is written out in the query rather than left to whichever
database happens to run it. I would say that
plainly rather than claim full coverage. There is no coverage number here on
purpose, because "90% coverage" is not the same as "the security rule is tested".

---

## 9. Search, sorting and paging

`GET /applications` takes seven query parameters and returns an envelope instead
of a bare list:

```json
{"items": [...], "total": 47, "limit": 20, "offset": 20, "has_more": true}
```

**Why an envelope.** A bare list cannot answer "is there another page?" without
the client counting rows and guessing. With `total`, the page can say "showing
21-40 of 47" and the Next button can be disabled honestly. The cost is that every
existing client breaks, which is why the frontend and the two older list tests
changed in the same commit.

**The order of the steps** is the part to be able to explain:

1. `filter(user_id == user.id)` - the ownership rule, always first
2. the status filter, the company filter, the `q` search
3. `query.count()` - the total, computed after the filters and before the window
4. `order_by(...)` with `nullslast(...)`
5. `.offset(offset).limit(limit)`

Counting at step 3 rather than counting the rows returned is what makes `total`
mean "rows you could page through". Counting before the filters would give the
size of the table, which is a different and useless number.

**NULLS LAST.** `deadline` is nullable, and the two databases disagree about where
a NULL belongs in an ORDER BY: SQLite puts them first on an ascending sort,
Postgres puts them last. That is exactly the difference that passes on a laptop
and looks wrong on the deployed app. `nullslast()` writes the rule out loud, so an
application with no deadline sits at the end of a deadline sort on both. There is
a test for each direction.

**Search.** One `OR` over three columns:

```python
or_(company.ilike(pattern), role.ilike(pattern), notes.ilike(pattern))
```

`ILIKE` is case-insensitive in both databases (for ASCII), so "zoho" finds "Zoho".
`notes` is nullable and a NULL never matches `LIKE`, so rows with no notes drop
out of a search - which is correct, there is nothing there to match. The pattern
is `%term%`, which cannot use a plain index. That is fine at this size and is the
first thing I would change: a Postgres full-text column (`to_tsvector`) or a
trigram index would make it scale.

**Offset or cursor?** I used offset, because the UI wants "page 2 of 3" and offset
is what a Next button needs. What offset costs:

- The database still walks and discards the first `offset` rows, so page 500 is
  slower than page 1 and a huge `offset` is a cheap way to make the server work.
  That is why `limit` is capped at 100.
- If a row is inserted or deleted while someone is paging, rows shift between
  pages: you see one twice, or skip one. For one person adding their own
  applications that is a nuisance, not a bug.

A cursor fixes both. The client sends the last row it saw
(`?after=<date_applied>,<id>`) and the query becomes
`WHERE (date_applied, id) < (:date, :id) ORDER BY date_applied DESC, id DESC
LIMIT 20`. The database starts exactly where it left off and can use an index,
and nothing shifts underneath. What you give up: no jumping to page 7, and the
sort key has to be stable and unique - which is why the cursor is
`(date_applied, id)` and not `date_applied` alone. Two applications applied on
the same day need the id as a tiebreaker or the cursor is ambiguous. I would move
to that when the list is big enough that page 500 exists, and I would make
`total` an estimate instead of a `COUNT(*)` over everything.

**Frontend.** The page keeps four values: `q`, `filter`, `sort`, `offset`. Every
change to the first three resets `offset` to 0, because page 3 of a different
search is meaningless. One detail worth mentioning: deleting the last row on the
last page leaves the offset past the end, so `loadApplications` steps back a page
when a page comes back empty. Otherwise you would be looking at an empty list with
a count of 41 above it.

---

## 10. Rate limiting, and why the edge is the right place

Four endpoints change data: create, edit, change status, delete. Each allows
thirty calls a minute per account. Past that: `429` with `Retry-After: 34`,
`X-RateLimit-Limit: 30`, `X-RateLimit-Remaining: 0`, and a sentence a person can
read.

**Why bother.** Every write is a transaction, and an account is a token. A leaked
token, a retry loop in a page, or a script pointed at the API can create thousands
of rows and keep the database busy. Authentication says who you are; it says
nothing about how often you may ask.

**Why the edge.** The textbook answer is "rate limit at the proxy, in front of the
app", and that is where a global limit belongs. A real deployment does it in
nginx, Cloudflare, an API gateway or the platform's own limiter, because:

- it rejects the request before it costs a worker, a database connection and a
  transaction;
- one counter is shared by every instance, so the limit is thirty across the fleet
  rather than thirty per box;
- it can also cap what the app cannot see: unauthenticated floods, per-IP traffic,
  request size.

But the edge does not know who the user is without parsing the JWT, and it cannot
tell a replay from a new write. So the limit that is about fairness - per account,
on writes, after the idempotency lookup - lives in the app, and the per-IP limit
belongs at the edge. Both, not either. If someone asks "why not Redis": this is one
process on a free tier, so a dict is the honest implementation. The moment there
are two instances the dict is wrong, and the fix is `INCR` on a Redis key with
`EXPIRE`, or a token bucket in Lua so the refill is atomic. I would say that before
being asked.

**Sliding window, not a fixed one.** The dict holds the times of recent writes and
drops anything older than the window. A fixed "thirty per calendar minute" would
let a client spend thirty at 12:00:59 and thirty more at 12:01:00 - sixty in one
second - which is the burst a limit exists to stop.

**`Retry-After` is the part people forget.** A 429 without it tells the client "no"
and leaves it guessing, so it retries immediately and makes things worse. The
header is the number of seconds until the oldest write in the window falls out,
rounded up: exactly when a slot frees.

**What the tests prove.** That it trips; that the 429 carries `Retry-After`; that a
refused write creates nothing; that the budget refills when the window moves (with
a fake clock, no sleeping); that one account cannot spend another's budget; that
reads are never limited; that the four write endpoints share one budget; and that a
replay of an idempotent create costs nothing.

---

## 11. Idempotency keys

`POST /applications` with `Idempotency-Key: <value>` is safe to send twice. The
second request returns the row the first one made, with `200` and
`Idempotent-Replay: true`, instead of creating a duplicate.

**What it is for.** Two real cases, neither exotic:

- a double-clicked button, or a phone that fires the submit twice;
- a request that reached the server whose response was lost, so the client retried.

POST is not idempotent: two requests, two rows. A key turns the pair into one
operation.

**How it works.**

1. Look the key up in `idempotency_keys` for this user. Found: return that
   application, with no writes at all.
2. Not found: create the application, its first history row and the key row, and
   commit them together.
3. If the commit fails on the unique constraint, another request with the same key
   won the race. Roll back - which also removes the application we were about to
   create - read the winner's row and return it.

Step 3 is what makes it correct rather than approximately correct. A
check-then-insert without the constraint has a window where two requests both find
nothing and both insert; the database constraint is what closes it. There is no
test that races two threads, because the test client is synchronous. What the tests
prove is the behaviour - same key twice, one row, same id - and the constraint is
what I rely on for the concurrent case. I would say that plainly rather than claim
I proved the race.

**Decisions worth being asked about.**

- The key is scoped per user, not globally: two people may pick the same string.
- A replay answers `200`, not `201`, because nothing was created.
- A replay returns the row *as it is now*, not as it was. A purist stores the
  original response body and replays it byte for byte; I store the row id and read
  the row, which is smaller and is what a client actually wants ("which row is
  mine?"). The difference shows if someone edits the row between the two requests.
- Keys are never expired. In production a periodic job would delete keys older than
  a day, because the table only grows.
- Deleting the application deletes its key rows, so the key is free again. The
  alternative - a key that replays a row the user deleted - would be worse.
- A replay does not count against the rate limit, which is why the create endpoint
  calls the limiter after the lookup instead of declaring it as a dependency.

---

## 12. Deployment: what changes on a server

Nothing in the code changes. Three things differ:

1. `SECRET_KEY` is a real long random value, set in the host's dashboard, not the
   default from `config.py`. If it leaked, anyone could sign a token for any user
   id, so it is the single most sensitive value in the project.
2. `DATABASE_URL` points at the real database. The `postgres://` fix in
   `database.py` exists because of this step.
3. The start command binds `0.0.0.0` and the host's `$PORT`, not `127.0.0.1:8000`.
   `127.0.0.1` is only reachable from inside the machine, so a server bound to it
   looks like it started fine and is unreachable from outside.

On Render's free tier the disk is not persistent: local files are lost on every
redeploy, restart or spin-down, and a free service spins down after 15 minutes
idle. That is the reason the deployed app does not keep its data in a file. It
points `DATABASE_URL` at a Neon Postgres database instead, and I checked the
thing that actually matters: I created a record, redeployed the service, and the
record was still there afterwards. SQLite stays the local development default
because it needs no server, and the code is identical for both - the connection
string is the only difference. That is also my honest answer to "would you use
SQLite in production".

## 13. Interview questions, with answers

The questions this project invites, in the order they usually arrive. Answers are
written the way I would say them out loud.

**"Walk me through the project."**
It is a FastAPI backend for tracking job applications, with a small frontend served by the same app. Postgres-ready SQLAlchemy models for users, applications, status history and idempotency keys, JWT login, and every endpoint scoped to the logged-in user. The list searches company, role and notes, filters by status, sorts by date applied or deadline, and pages with a total count. The four write endpoints are rate limited per account, and creates take an idempotency key so a double submit makes one row. It has 77 pytest tests, including one per verb proving a second user cannot touch the first user's records, and it is deployed on Render with a Neon Postgres database.

**"Why FastAPI?"**
It validates request bodies from type hints, generates the OpenAPI docs
automatically, and it is async-first, which suits I/O-bound work like database
calls. Flask would need extensions for the same validation and docs. Django would
give me an admin panel and an ORM but is heavier than this needs.

**"Why SQLAlchemy instead of writing SQL?"**
Parameterised queries by default, so SQL injection is not something I can
accidentally write, and the same code runs on SQLite and Postgres. The trade-off
is that you have to know what SQL it generates, which is why I can tell you the
list endpoint is one query with a `WHERE user_id = ?` and an `ORDER BY`.

**"How do you stop SQL injection?"**
Two layers: SQLAlchemy builds parameterised statements, and Pydantic validates and
types the input before it reaches a query. I never build SQL with string
concatenation.

**"Where are passwords stored?"**
Nowhere. I store a bcrypt hash with a per-password salt, in `users.password_hash`.
The hash is one-way and deliberately slow, so a dumped database cannot be turned
back into passwords cheaply. The response model `UserOut` has no hash field, so it
cannot leak by accident either.

**"Why bcrypt and not SHA-256?"**
SHA-256 is designed to be fast, which is exactly wrong for passwords: a GPU can
try billions a second. bcrypt has a work factor that makes each guess expensive
and includes a salt, so the same password hashes differently for two users.

**"Why JWT and not sessions?"**
Covered in section 5: no server-side session store, any instance can verify a
token, and the same token works for a script and for the page. The cost is that
logout and revocation are hard, and the browser side now keeps that token in
`localStorage`, which is the trade-off section 6 is about.

**"Where is the token stored, and what does that give up?"**
In `localStorage`, sent as a bearer header on every request. What it gives up:
JavaScript can read it, so an XSS bug means a stolen token, and "log out" only
deletes it from that browser while the token stays valid until it expires. The
mitigation in the code is that server data is only ever rendered with
`textContent`, never `innerHTML`. The safer design is an `HttpOnly`, `SameSite`
cookie, which needs CSRF protection in exchange.

**"Why no React?"**
One page, one list, two forms. A framework would add a build step, a
`node_modules` folder and a second thing to deploy, for no behaviour this page
needs. Plain DOM code also means I can point at every line, which is the point of
the project.

**"How does the page know the token expired?"**
Every request goes through one `api()` function. On a 401 it clears the token,
shows the login form and prints one message. On page load it calls `GET /auth/me`
for the same reason, so a stale token from yesterday lands on the login form
instead of an empty list.

**"What is in the token?"**
`sub` (the user id) and `exp` (expiry), signed with HS256 and my secret. It is
signed, not encrypted, so it hides nothing: anyone can read it. Nothing sensitive
goes in it.

**"How does the server know who I am?"**
`get_current_user` in `deps.py`. It pulls the bearer token, verifies the
signature and expiry, loads the user, and returns it. Every protected endpoint
declares that dependency, so an unauthenticated request never reaches endpoint
code.

**"What happens if I edit the user id inside the token?"**
The signature stops verifying, because I cannot recompute it without
`SECRET_KEY`, so it is a 401. There is a test for exactly that
(`test_token_signed_with_another_secret_is_401`).

**"What if I just call the API with someone else's application id?"**
`get_own_application` fetches the row and compares `user_id` against the user from
the token, and returns 404 if they differ. There are five tests for it, one per
verb.

**"Why 404 and not 403?"**
403 confirms the record exists. 404 says nothing. For someone else's data, the
safer answer is the one that reveals the least.

**"What is the most serious bug this project could have?"**
A missing ownership filter, because it is invisible in normal use and only shows
up when someone pokes at ids. That is why the check lives in one helper and why
every verb has its own test.

**"Why a separate status history table?"**
The `status` column answers "where is it now", the table answers "how did it get
here", which is the question that matters when a company goes quiet. A single
`status` column would lose that the moment it changed.

**"Why three tables and not one?"**
Users are their own thing with their own credentials; applications belong to a
user; history belongs to an application. Each row has one owner, and the foreign
keys plus cascades keep it that way. Putting notes and history in one wide table
would duplicate the user's data on every row.

**"Why is `date_applied` a date and not a timestamp?"**
The fact being stored is a calendar day. Storing a time invites timezone
conversions for information nobody has.

**"How do you handle validation?"**
Pydantic schemas. Status is an enum, so an unknown status is a 422 before any
code runs. Emails are checked. Password length is bounded at 8 to 72, the upper
bound because bcrypt truncates beyond 72 bytes.

**"What is a FastAPI dependency, in your words?"**
A function that FastAPI runs before the endpoint, whose return value is passed in
as an argument. `get_db` gives each request a session and closes it afterwards;
`get_current_user` turns a token into a user. Because they are injected rather
than imported, tests can swap them, which is how the test suite gets a fresh
database per test.

**"What is N+1 and does this app have it?"**
It is when you fetch a list and then run one query per row for related data. My
list endpoint returns applications only, no relationships loaded, so it is one
query. `GET /applications/{id}/history` does load the history relationship for a
single row, which is two queries and fine. If I added "show the last status change
next to each row in the list", that is where I would have to eager-load with
`joinedload` to avoid N+1.

**"How do you run the tests?"**
`pytest -q`. Each test gets its own in-memory database, the real database session
is swapped out through a dependency override, and the client calls the app over
HTTP. About thirty seconds for 77 tests, because the rate-limit tests move a fake
clock instead of sleeping for a minute.

**"How did you add pagination, and when would you switch to cursors?"**
`limit` and `offset` with a default of 20 and a cap of 100, applied after the
filters and before `.all()`, in an envelope with the total and `has_more`. Counting
after the filters is what makes the total mean "rows you can page through". The
switch to cursors happens when the offsets get big: offset makes the database walk
and discard rows, and an insert or delete mid-session shifts rows between pages.
A cursor is `WHERE (date_applied, id) < (:date, :id)` - the id is in the key
because two applications can share a date - and it starts where the last page
stopped instead of counting. You lose "jump to page 7", and `total` becomes an
estimate.

**"How would you add a proper logout?"**
Two options. Short-lived access tokens (15 minutes) plus a refresh token stored
server-side that can be deleted, or a denylist of token ids (`jti`) checked in
`get_current_user`. The first is the normal answer.

**"What would you change for production?"**
Alembic migrations instead of `create_all`; Postgres instead of SQLite; refresh
tokens and a shorter access-token lifetime; a rate limit on login per IP as well as
per account; the write limit moved to Redis; expiry on idempotency keys; logging
and error tracking; a `SECRET_KEY` that is refused at startup if it is the default;
HTTPS-only with CORS restricted to the real frontend. CI already runs the tests on
every push.

**"Where does rate limiting belong?"**
Per-IP and global limits at the edge - nginx, Cloudflare, the platform - because
they reject before you pay for a worker and a database transaction, and one
counter covers every instance. Per-account limits on writes in the app, because the
edge cannot tell which user a bearer token belongs to without parsing it, and it
cannot tell a replay from a new write. So both: a coarse limit at the edge and the
fairness limit where the identity is. My dict works because there is one process;
with two instances it has to be Redis `INCR` + `EXPIRE`, or a token bucket in Lua
so the refill is atomic.

**"What breaks first at a thousand users?"**
In order. The list: `%term%` search and `offset` both make the database read rows
it then throws away, so that is the first query to get an index or a full-text
column. Then the rate-limit dict, which is per process and dies on restart - it
becomes Redis. Then `COUNT(*)` on every page load, which becomes an estimate or a
cached number. Then the free tier itself: one worker, 512MB, spins down when idle.
Not the auth: bcrypt and a signed token scale fine to a thousand users, which is
why I would not optimise there first.

**"What is an idempotency key, and why did you add one?"**
A value the client sends with a create so the server can tell a retry from a new
request. It is stored per user with a unique constraint, and a second request with
the same key returns the row the first one made instead of inserting another. It
covers a double-clicked button and a request whose response was lost. The
constraint is the part that makes it correct when two requests arrive at the same
time: the loser rolls back and reads the winner's row.

**"What is the weakest part of this project?"**
The rate limit lives in one process's memory, so it is wrong the moment there are
two instances; keys are never expired; the search cannot use an index; and the
free tier spins down when idle, so the first request of the day takes a minute. I
would rather say those than claim it is finished.

**"Did you write this yourself?"**
I used an AI assistant for the first draft and then went through it file by file
until I could explain every part, which is what this document is. I can also tell
you the things I had to fix: the `postgres://` prefix, the SQLite thread flag, the
404-instead-of-403 choice, and the status-history duplicates when the same status
is set twice.

---

## 14. Five-minute demo, if you are asked to show it live

1. Open the live URL. Say what it is in one sentence. Sign up, then add two
   applications in the form.
2. Type a word from one of them in the search box and show the list narrow to it,
   then clear it. Change Sort to "Deadline soonest" and point at the rows with no
   deadline sitting at the bottom. Page forward and point at "showing 1-20 of N".
3. Move one to `interview` with the button. Open its history and point at the two
   rows.
4. Say the token line before he asks: "the token is in localStorage, so an XSS
   bug would leak it; the fix is an HttpOnly cookie plus CSRF protection."
5. Open `/docs`, show the same API there with the bearer token, and the
   `429` response on the write endpoints.
6. Say the ownership line: "create a second account and try to read the first
   account's application: it is a 404, and there is a test for it."
7. Say the limits line: "thirty writes a minute per account, a sliding window in
   memory; at two instances it becomes Redis." Then the idempotency line: "send
   the same key twice, you get the same row back."
8. Show `pytest -q` output in the repo.
9. Stop there. Do not tour every file unless asked.

## 15. Things deliberately not built

Each of these has a one-line answer ready:

- **A separate frontend build** - no framework, no bundler, no `node_modules`.
  The three static files are served exactly as they are.
- **Refresh tokens** - would be the next thing, and I know how I would do it.
- **Cursor pagination** - offset is enough until the list is big; section 9 says
  exactly when and how I would switch.
- **A shared rate-limit store** - Redis instead of a dict in one process.
- **Expiring idempotency keys** - the table only grows today.
- **A full-text or trigram index** - the search is a `%like%` scan.
- **Migrations** - `create_all` is enough for a project with no live users.
- **Roles and admin** - every account is equal, so there is nothing to model.
- **File uploads for resumes** - adds storage and file-type validation, and no
  endpoint needs it yet.
