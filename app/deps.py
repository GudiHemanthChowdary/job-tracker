"""Dependencies shared by the endpoints.

get_current_user is the single place that answers "who is making this
request?". Every protected endpoint depends on it, so a request without a valid
token never reaches the endpoint code at all.
"""

import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from .database import get_db
from .models import User
from .security import decode_access_token

# auto_error=False so we can send our own 401 message instead of FastAPI's.
bearer_scheme = HTTPBearer(auto_error=False)

UNAUTHORIZED = HTTPException(
    status_code=status.HTTP_401_UNAUTHORIZED,
    detail="Not authenticated",
    headers={"WWW-Authenticate": "Bearer"},
)


def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    db: Session = Depends(get_db),
) -> User:
    if credentials is None:
        raise UNAUTHORIZED

    try:
        payload = decode_access_token(credentials.credentials)
        user_id = int(payload["sub"])
    except (jwt.PyJWTError, KeyError, ValueError):
        # Bad signature, expired, or not even a token we made.
        raise UNAUTHORIZED

    user = db.get(User, user_id)
    if user is None:
        # Token is valid but the account is gone.
        raise UNAUTHORIZED
    return user
