"""A per-user limit on the endpoints that change data.

Why it exists: a logged-in account can call the API as fast as it likes. Someone
who leaks their token, or a page with a bug that retries in a loop, can create
thousands of rows in a minute. This puts a ceiling on that: thirty writes a
minute per account, then a 429 with a Retry-After header telling the client when
to come back.

How it works: for each user id we keep the times of their recent writes. Before a
write we drop everything older than the window, and if the list is already full
we refuse. That is a sliding window, so there is no moment where the count resets
to zero and a client gets a free burst - which a fixed "30 per calendar minute"
would allow at 12:00:59 and 12:01:00.

Why a function call and not a FastAPI dependency: the create endpoint has to look
up its idempotency key first, so that a replay (a request we already answered)
costs nothing and returns the row it made the first time. A dependency would run
before that lookup, and a client retrying after a lost response would get a 429
for a row that already exists.

What it does not do: it lives in this process's memory. Two copies of the app
behind a load balancer would each allow thirty, and a restart forgets everyone.
The fix is a shared counter in Redis (INCR with an expiry) or a limit at the
proxy. Both are written down in WALKTHROUGH.md rather than pretended away.
"""

import time
from collections import deque

from fastapi import HTTPException, status

from . import config
from .models import User

# user id -> the times of their recent writes, oldest first
_hits: dict[int, deque[float]] = {}


def _now() -> float:
    """The clock, in one place so a test can move it without sleeping."""
    return time.monotonic()


def reset() -> None:
    """Forget every recorded write. Tests call this between cases."""
    _hits.clear()


def check_write(user: User) -> None:
    """Count one write for this user, or raise 429 if they are over budget.

    Every endpoint that changes data calls this before it touches the database,
    so a refused request never writes anything.
    """
    limit = config.RATE_LIMIT_WRITES
    window = config.RATE_LIMIT_WINDOW_SECONDS
    now = _now()

    hits = _hits.setdefault(user.id, deque())
    cutoff = now - window
    while hits and hits[0] <= cutoff:
        hits.popleft()

    if len(hits) >= limit:
        # The oldest write in the window is the one that frees a slot, so that is
        # how long the client has to wait. Rounded up, never less than a second.
        retry_after = max(1, int(hits[0] + window - now + 0.999))
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=f"Too many changes in a row. Try again in {retry_after} seconds.",
            headers={
                "Retry-After": str(retry_after),
                "X-RateLimit-Limit": str(limit),
                "X-RateLimit-Remaining": "0",
            },
        )

    hits.append(now)
