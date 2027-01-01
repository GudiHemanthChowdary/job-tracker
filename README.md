# Job Application Tracker

A small app for keeping track of job applications: company, role, where you
applied, when, the current status, the deadline, notes, and a history of every
status change. The list searches, sorts and pages; the write endpoints are rate
limited per account, and creating an application twice with the same key does not
make two rows. FastAPI, SQLAlchemy and SQLite on the server, with real JWT
authentication, so each account only ever sees its own applications. The
frontend is plain HTML, CSS and JavaScript served by that same app: no
framework, no build step, no CDN.

I built this because I was tracking fifteen applications in a notes app and
losing track of which ones had gone quiet.

**Live demo:** <https://job-tracker-wm4i.onrender.com> - that URL is the app
itself, so you can sign up and click through it. The interactive API docs are at
<https://job-tracker-wm4i.onrender.com/docs>. Give the first request about a
minute: the free tier sleeps when nobody has used it (see [Deployment](#deployment)
for what the free tier does and does not keep).

## What it does

- Sign up with an email and password (passwords are stored as bcrypt hashes, never as text)
- Log in and receive a JWT access token
- Create, read, update and delete your own applications, from a page in the browser or from `curl`
- Search the list by company, role or notes, filter it by status, and sort it by date applied or deadline
- Page through the list twenty rows at a time, with the total count so the page can say "showing 1-20 of 47"
- Rate limit: thirty writes a minute per account, then a 429 with a `Retry-After` header
- Send an `Idempotency-Key` header when creating, so a double-clicked button or a retried request cannot make two identical rows
- Move an application through statuses (applied, screening, interview, offer, rejected, withdrawn) with a button, and keep a history of every move
- Open one application's status history without leaving the page
- Every endpoint that touches an application checks that it belongs to the logged-in user

## Run it locally

You need Python 3.10 or newer.

```bash
git clone https://github.com/GudiHemanthChowdary/job-tracker.git
cd job-tracker

python3 -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt

# a secret for signing tokens; any long random string works locally
export SECRET_KEY="dev-secret-change-me"

uvicorn app.main:app --reload
```

Now open <http://127.0.0.1:8000/>. That is the app: sign up, log in, add an
application, move it along.

If you would rather use the API directly, <http://127.0.0.1:8000/docs> is the
interactive documentation: sign up, log in, copy the `access_token`, click
**Authorize** at the top right, paste it in, and the other endpoints will work.

The database is a single file, `jobtracker.db`, created automatically on first
start. Delete the file to start over.

## API endpoints

| Method | Path | Auth | What it does |
| --- | --- | --- | --- |
| GET | `/` | no | The app: one HTML page |
| GET | `/static/*` | no | The CSS and JavaScript that page loads |
| GET | `/health` | no | Returns `{"status": "ok"}` |
| GET | `/docs` | no | Interactive API documentation |
| POST | `/auth/signup` | no | Create an account: `{"email", "password"}` |
| POST | `/auth/login` | no | Log in, returns `{"access_token", "token_type"}` |
| GET | `/auth/me` | yes | The logged-in user |
| POST | `/applications` | yes | Create an application. Optional `Idempotency-Key` header |
| GET | `/applications` | yes | One page of mine: `?q=zoho&status=interview&sort_by=deadline&order=asc&limit=20&offset=0` |
| GET | `/applications/{id}` | yes | One of mine |
| PATCH | `/applications/{id}` | yes | Edit fields (company, role, source, date_applied, deadline, notes) |
| PATCH | `/applications/{id}/status` | yes | Change status, writes a history row |
| GET | `/applications/{id}/history` | yes | Status history for one application |
| DELETE | `/applications/{id}` | yes | Delete one of mine (204 No Content) |

"Auth: yes" means the request needs a header `Authorization: Bearer <token>`.

`GET /applications` returns an envelope, not a bare list:

```json
{"items": [...], "total": 47, "limit": 20, "offset": 20, "has_more": true}
```

`q` searches company, role and notes together (case-insensitive). `sort_by` is
`date_applied` (the default) or `deadline`; `order` is `desc` (the default) or
`asc`; applications with no deadline always sort last. `limit` is capped at 100.

The four endpoints that change data (`POST /applications`, both `PATCH`es and
`DELETE`) allow thirty calls a minute per account. Past that they answer `429`
with `Retry-After: <seconds>`, `X-RateLimit-Limit` and `X-RateLimit-Remaining: 0`.
Two of those knobs are environment variables (see [Deployment](#deployment)).

### Example

```bash
# create an account
curl -X POST http://127.0.0.1:8000/auth/signup \
  -H 'Content-Type: application/json' \
  -d '{"email": "me@example.com", "password": "password123"}'

# log in and keep the token
TOKEN=$(curl -s -X POST http://127.0.0.1:8000/auth/login \
  -H 'Content-Type: application/json' \
  -d '{"email": "me@example.com", "password": "password123"}' \
  | python3 -c 'import json,sys; print(json.load(sys.stdin)["access_token"])')

# add an application
curl -X POST http://127.0.0.1:8000/applications \
  -H "Authorization: Bearer $TOKEN" \
  -H 'Content-Type: application/json' \
  -d '{"company": "Zoho", "role": "Backend Intern", "source": "LinkedIn", "date_applied": "2026-12-20"}'

# list them, filtered and searched
curl "http://127.0.0.1:8000/applications?q=zoho&status=applied&limit=20&offset=0" \
  -H "Authorization: Bearer $TOKEN"
```

## Tests

```bash
python3 -m pytest -q
```

77 tests. They cover sign-up and login, bad and expired tokens, and the
ownership rule: a second user cannot read, edit, change the status of, read the
history of, or delete the first user's application, and their list never
contains it. Then one file per thing added on top of the CRUD:

- `tests/test_search.py` - search by company, role and notes, combined with the status filter, and the two sort columns with missing deadlines last
- `tests/test_pagination.py` - the envelope, the window, the total, `has_more`, and a walk over every page that proves no row is repeated or skipped
- `tests/test_rate_limit.py` - the limit trips, the 429 carries `Retry-After`, the window resets, the budget is per user, and a replay is free
- `tests/test_idempotency.py` - the same key twice makes one row, different keys make two, and the key belongs to the account that used it

The rate-limit tests move a fake clock instead of sleeping, so the whole suite
still runs in about thirty seconds. The last frontend test checks that `/`
serves the page with the search box, the sort choice and the pager. They do not
run the JavaScript, which is why the deployed URL gets clicked through by hand
(see [The frontend](#the-frontend)).

GitHub Actions runs the same suite on every push (`.github/workflows/tests.yml`).

## Deployment

The live demo runs on Render's free tier, deployed from `render.yaml` (free plan,
`SECRET_KEY` generated by Render, start command binding `0.0.0.0` and `$PORT`).
The database is a Neon Postgres free-tier database, so records survive restarts
and redeploys. Local development still uses SQLite: the only thing that changes
between the two is `DATABASE_URL`.

Two things worth knowing about the free tiers:

- Render's free web service spins down after 15 minutes without traffic and takes
  about a minute to wake, so the first request after a quiet period is slow.
- A free web service also has an ephemeral filesystem, which is exactly why the
  database is not a local file. Neon's free tier has no time limit and needs no
  card, and the connection string is the only configuration it needs.

Environment variables:

| Name | Default | What it is |
| --- | --- | --- |
| `SECRET_KEY` | `dev-only-secret-change-me` | Signs the JWTs. Must be a long random string in production. |
| `DATABASE_URL` | `sqlite:///./jobtracker.db` | Any SQLAlchemy URL, including `postgresql://...` |
| `ACCESS_TOKEN_EXPIRE_MINUTES` | `720` | How long a login lasts |
| `RATE_LIMIT_WRITES` | `30` | Writes allowed per account per window |
| `RATE_LIMIT_WINDOW_SECONDS` | `60` | Length of that window |
| `PAGE_SIZE_DEFAULT` | `20` | Rows in a page when the client does not ask |
| `PAGE_SIZE_MAX` | `100` | The largest page a client may ask for |

## How it is built

```
app/
  main.py          the FastAPI app, startup, static files, the page at /
  config.py        settings from environment variables
  database.py      engine, session, get_db
  models.py        the three tables
  schemas.py       request and response shapes
  security.py      password hashing and JWT create/decode
  deps.py          get_current_user
  ratelimit.py     the per-user write limit (a sliding window in memory)
  routers/
    auth.py        signup, login, me
    applications.py the CRUD endpoints
  static/
    index.html     the page: the two forms and the list
    app.js         the whole frontend, one file of vanilla JavaScript
    style.css      the styling, mobile first
```
tests/
  conftest.py      fresh in-memory database and write budget per test
  test_auth.py     auth tests
  test_applications.py  CRUD + ownership tests
  test_search.py   search and sorting
  test_pagination.py    pages, totals and has_more
  test_rate_limit.py    the write limit, with a fake clock
  test_idempotency.py   the same key twice makes one row
  test_frontend.py the page and its assets are served
```

Every file is short on purpose. See [WALKTHROUGH.md](WALKTHROUGH.md) for what
each one does line by line, why JWT instead of sessions, why the ownership check
is written the way it is, and the questions an interviewer will ask about it.

## The frontend

One page at `/`, served by the same FastAPI app, so there is no second deployment
and no CORS to configure: the page and the API share one origin.

- `index.html` - the markup: a log in / sign up form, an add form, the list, and
  the empty elements the JavaScript fills.
- `app.js` - everything else: the API calls, the list, the status buttons, the
  history, the error messages.
- `style.css` - mobile first: one column by default, two columns for the form
  fields once the screen is wider than about 540px.

What it does: sign up, log in, add an application, list them (searchable by
company, role or notes, filterable by status, sortable by date applied or
deadline, one page of twenty at a time with a Previous/Next pair), move one along
with a button, open its status history, delete one. The add form sends an
`Idempotency-Key` per submission, and a rate-limited write shows the API's own
sentence in the banner. An
empty list says so instead of showing a blank page, and a failure is a sentence
from the API (`Email already registered`, `password: String should have at least
8 characters`) rather than a silent nothing.

Why no React: the whole frontend is about 400 lines of JavaScript. A framework
would add a build step, a `node_modules` folder and a second thing to deploy, for
a page with one list and two forms. Plain DOM code is a bit more code to write
and a lot less to explain, and I can point at every line of it.

### Where the token lives, and what that gives up

The token is kept in `localStorage` under `jobtracker.token`, and `app.js` sends
it on every request as `Authorization: Bearer <token>`. On page load it calls
`GET /auth/me`; a 401 there means the token is stale, so it is thrown away and
the login form comes back.

What that gives up, which I would say in an interview before being asked:

- **Any script that runs on this page can read the token.** `localStorage` is not
  hidden from JavaScript, so an XSS bug means a stolen token. The mitigation here
  is that nothing from the server is ever inserted as HTML: the list is built with
  `textContent` and `document.createElement`, never `innerHTML`, so a company name
  like `<img src=x onerror=alert(1)>` is shown as text.
- **The usual fix is a cookie with `HttpOnly` and `SameSite=Lax`**, which
  JavaScript cannot read. That brings CSRF back as a concern, so it needs a CSRF
  token or a strict `SameSite` policy, and it only works cleanly because the page
  and the API share an origin. With a separate frontend domain it needs CORS with
  credentials and a stricter cookie setup.
- **There is no server-side logout.** "Log out" deletes the token from this
  browser, but that token stays valid until it expires (12 hours). Same limitation
  as section 5 of the walkthrough, now with a button in front of it.
- **The 12-hour expiry is what limits the damage.** There is no refresh token, so
  after 12 hours the user logs in again.

The questions this invites: "Where is the token?" (localStorage), "What happens
if the site has an XSS bug?" (the token is stolen; that is why nothing is
rendered as HTML), "Why not a cookie?" (safer against XSS, but it needs CSRF
protection, and it is what I would use for a real product), "How do you log out
everywhere?" (you cannot, until there is a token denylist or short-lived tokens
with refresh).

## About the first draft

I used an AI assistant to write the first draft of this project and then worked
through it file by file until I could explain every part, backend and frontend.
`WALKTHROUGH.md` is that work written down, including the parts I had to change
or fix myself. I am saying this because the point of the project is that I can
defend it, not that I typed every character.
