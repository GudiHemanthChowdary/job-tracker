"""Request and response shapes.

These are not database tables. They are the contract with the outside world:
what a client may send, and what we promise to send back. Keeping them separate
from models.py means a client can never set user_id or password_hash.
"""

from datetime import date, datetime
from enum import Enum

from pydantic import BaseModel, ConfigDict, EmailStr, Field


class Status(str, Enum):
    applied = "applied"
    screening = "screening"
    interview = "interview"
    offer = "offer"
    rejected = "rejected"
    withdrawn = "withdrawn"


class UserCreate(BaseModel):
    email: EmailStr
    # 72 is bcrypt's input limit; anything longer is silently cut off.
    password: str = Field(min_length=8, max_length=72)


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    email: EmailStr
    created_at: datetime


class Token(BaseModel):
    access_token: str
    token_type: str = "bearer"


class ApplicationCreate(BaseModel):
    company: str = Field(min_length=1, max_length=120)
    role: str = Field(min_length=1, max_length=120)
    source: str | None = Field(default=None, max_length=60)
    date_applied: date
    status: Status = Status.applied
    deadline: date | None = None
    notes: str | None = None


class SortField(str, Enum):
    """The two columns the list can be ordered by."""

    date_applied = "date_applied"
    deadline = "deadline"


class SortOrder(str, Enum):
    asc = "asc"
    desc = "desc"


class ApplicationUpdate(BaseModel):
    """Every field is optional: only the fields you send are changed."""

    company: str | None = Field(default=None, min_length=1, max_length=120)
    role: str | None = Field(default=None, min_length=1, max_length=120)
    source: str | None = Field(default=None, max_length=60)
    date_applied: date | None = None
    deadline: date | None = None
    notes: str | None = None


class StatusUpdate(BaseModel):
    status: Status


class StatusEventOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    from_status: str | None
    to_status: str
    changed_at: datetime


class ApplicationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    company: str
    role: str
    source: str | None
    date_applied: date
    status: Status
    deadline: date | None
    notes: str | None
    created_at: datetime
    updated_at: datetime


class ApplicationPage(BaseModel):
    """One page of the list, plus what a client needs to ask for the next one.

    A plain list would leave the client guessing whether more rows exist, so the
    list endpoint returns this envelope instead: the rows, the total that match
    the filters, and the limit and offset that produced this page.
    """

    items: list[ApplicationOut]
    total: int
    limit: int
    offset: int
    has_more: bool
