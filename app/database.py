"""Database connection and the per-request session."""

from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, sessionmaker

from . import config

# Some hosts hand out URLs starting with "postgres://", but SQLAlchemy only
# accepts "postgresql://". One line, saves an hour of confusion on deploy day.
url = config.DATABASE_URL
if url.startswith("postgres://"):
    url = url.replace("postgres://", "postgresql://", 1)

# SQLite needs this flag because FastAPI may touch the connection from a
# different thread. Postgres does not.
connect_args = {"check_same_thread": False} if url.startswith("sqlite") else {}

engine = create_engine(url, connect_args=connect_args, pool_pre_ping=True)
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)


class Base(DeclarativeBase):
    """Base class every table model inherits from."""


def get_db():
    """Give each request its own session, and always close it afterwards."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
