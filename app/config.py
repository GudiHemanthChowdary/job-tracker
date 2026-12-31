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
