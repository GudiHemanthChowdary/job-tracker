# Job Application Tracker API

A small backend for keeping track of job applications: company, role, where you
applied, when, the current status, the deadline, notes, and a history of every
status change. Built with FastAPI, SQLAlchemy and SQLite, with real JWT
authentication, so each account only ever sees its own applications.

I built this because I was tracking fifteen applications in a notes app and
losing track of which ones had gone quiet.

**Live demo:** <https://job-tracker-wm4i.onrender.com> - the interactive API docs are at <https://job-tracker-wm4i.onrender.com/docs> (see [Deployment](#deployment) for what the free tier does and does not keep)

## What it does

- Sign up with an email and password (passwords are stored as bcrypt hashes, never as text)
- Log in and receive a JWT access token
- Create, read, update and delete your own applications
- Filter your list by status, or search by company name
- Move an application through statuses (applied, screening, interview, offer, rejected, withdrawn) and keep a history of every move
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

Now open <http://127.0.0.1:8000/docs>. That is the interactive API
documentation, and it is the easiest way to try the endpoints: sign up, log in,
copy the `access_token`, click **Authorize** at the top right, paste it in, and
the other endpoints will work.

The database is a single file, `jobtracker.db`, created automatically on first
start. Delete the file to start over.

## API endpoints

| Method | Path | Auth | What it does |
| --- | --- | --- | --- |
| GET | `/` | no | Small landing page |
| GET | `/health` | no | Returns `{"status": "ok"}` |
| GET | `/docs` | no | Interactive API documentation |
| POST | `/auth/signup` | no | Create an account: `{"email", "password"}` |
| POST | `/auth/login` | no | Log in, returns `{"access_token", "token_type"}` |
| GET | `/auth/me` | yes | The logged-in user |
| POST | `/applications` | yes | Create an application |
| GET | `/applications` | yes | List mine. Optional `?status=interview`, `?company=zoho` |
| GET | `/applications/{id}` | yes | One of mine |
| PATCH | `/applications/{id}` | yes | Edit fields (company, role, source, date_applied, deadline, notes) |
| PATCH | `/applications/{id}/status` | yes | Change status, writes a history row |
| GET | `/applications/{id}/history` | yes | Status history for one application |
| DELETE | `/applications/{id}` | yes | Delete one of mine (204 No Content) |

"Auth: yes" means the request needs a header `Authorization: Bearer <token>`.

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

# list them, filtered
curl "http://127.0.0.1:8000/applications?status=applied" \
  -H "Authorization: Bearer $TOKEN"
```

## Tests

```bash
python3 -m pytest -q
```

30 tests. They cover sign-up and login, bad and expired tokens, and the
ownership rule: a second user cannot read, edit, change the status of, read the
history of, or delete the first user's application, and their list never
contains it.

GitHub Actions runs the same suite on every push (`.github/workflows/tests.yml`).

## Deployment

The project deploys to any host that runs a Python web process. `render.yaml` is
ready for Render's free tier: create a Blueprint in Render, point it at this
repository, and it reads the build and start commands from that file, and
generates a `SECRET_KEY` for you.

Two honest notes about the free tier, both from Render's own docs (checked
December 2026):

- Free web services spin down after 15 minutes with no traffic and take about a
  minute to wake, so the first request after a quiet period is slow.
- A free web service has an ephemeral filesystem. Local files, including the
  SQLite database, are lost on every redeploy, restart or spin-down. Fine for a
  demo. For a tracker you actually use, point `DATABASE_URL` at Postgres: Neon's
  free tier has no time limit and needs no card, and Render's own free Postgres
  works too but expires 30 days after creation. No code changes, the connection
  string is the only difference.

Environment variables:

| Name | Default | What it is |
| --- | --- | --- |
| `SECRET_KEY` | `dev-only-secret-change-me` | Signs the JWTs. Must be a long random string in production. |
| `DATABASE_URL` | `sqlite:///./jobtracker.db` | Any SQLAlchemy URL, including `postgresql://...` |
| `ACCESS_TOKEN_EXPIRE_MINUTES` | `720` | How long a login lasts |

## How it is built

```
app/
  main.py          the FastAPI app, startup, landing page
  config.py        settings from environment variables
  database.py      engine, session, get_db
  models.py        the three tables
  schemas.py       request and response shapes
  security.py      password hashing and JWT create/decode
  deps.py          get_current_user
  routers/
    auth.py        signup, login, me
    applications.py the CRUD endpoints
tests/
  conftest.py      fresh in-memory database per test
  test_auth.py     auth tests
  test_applications.py  CRUD + ownership tests
```

Every file is short on purpose. See [WALKTHROUGH.md](WALKTHROUGH.md) for what
each one does line by line, why JWT instead of sessions, why the ownership check
is written the way it is, and the questions an interviewer will ask about it.

## About the first draft

I used an AI assistant to write the first draft of this project and then worked
through it file by file until I could explain every part. `WALKTHROUGH.md` is
that work written down, including the parts I had to change or fix myself. I am
saying this because the point of the project is that I can defend it, not that I
typed every character.
