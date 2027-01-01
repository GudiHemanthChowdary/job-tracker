"""Settings for the app.

Everything that changes between your laptop and the server is read from an
environment variable, with a development default. That way the same code runs
in both places and no secret is ever written into the source code.
"""

import os

DATABASE_URL = os.getenv("DATABASE_URL", "sqlite:///./jobtracker.db")
SECRET_KEY = os.getenv("SECRET_KEY", "dev-only-secret-change-me")
JWT_ALGORITHM = "HS256"
ACCESS_TOKEN_EXPIRE_MINUTES = int(os.getenv("ACCESS_TOKEN_EXPIRE_MINUTES", "720"))

# How many writes one account may make in a window, and how long the window is.
# Thirty changes a minute is far more than a person clicking buttons needs and
# far less than a script hammering the API gets away with.
RATE_LIMIT_WRITES = int(os.getenv("RATE_LIMIT_WRITES", "30"))
RATE_LIMIT_WINDOW_SECONDS = int(os.getenv("RATE_LIMIT_WINDOW_SECONDS", "60"))

# How many rows a page of the list returns by default, and the most a client may
# ask for. The cap is what stops ?limit=1000000 from turning into a slow query.
PAGE_SIZE_DEFAULT = int(os.getenv("PAGE_SIZE_DEFAULT", "20"))
PAGE_SIZE_MAX = int(os.getenv("PAGE_SIZE_MAX", "100"))
