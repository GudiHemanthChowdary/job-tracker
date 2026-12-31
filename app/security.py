"""Passwords and tokens.

Passwords: we never store the password itself, only a bcrypt hash of it. bcrypt
adds a random salt per password and is deliberately slow, so a stolen database
cannot be turned back into passwords by brute force.

Tokens: after login the client gets a JWT, a signed string that says "this is
user 7, and I am valid until <time>". The server can check it without a database
lookup or server-side session, because the signature proves it was made by us
with SECRET_KEY.
"""

from datetime import datetime, timedelta, timezone

import bcrypt
import jwt

from . import config


def hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")


def verify_password(password: str, password_hash: str) -> bool:
    return bcrypt.checkpw(password.encode("utf-8"), password_hash.encode("utf-8"))


def create_access_token(user_id: int) -> str:
    """Build a signed token that names the user and expires later."""
    expire = datetime.now(timezone.utc) + timedelta(
        minutes=config.ACCESS_TOKEN_EXPIRE_MINUTES
    )
    payload = {"sub": str(user_id), "exp": expire}
    return jwt.encode(payload, config.SECRET_KEY, algorithm=config.JWT_ALGORITHM)


def decode_access_token(token: str) -> dict:
    """Check the signature and expiry. Raises jwt.PyJWTError if either is bad."""
    return jwt.decode(token, config.SECRET_KEY, algorithms=[config.JWT_ALGORITHM])
