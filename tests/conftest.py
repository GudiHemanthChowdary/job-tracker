"""Shared test setup.

Each test gets a brand new empty database, so tests cannot affect each other
and the real jobtracker.db is never touched.
"""

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app import config, ratelimit
from app.database import Base, get_db
from app.main import app


@pytest.fixture(autouse=True)
def write_budget(monkeypatch):
    """A fresh, generous write budget for every test.

    The rate limiter counts writes in module memory, so without this a test that
    creates thirty rows would trip the limit meant for a minute of clicking, and
    the counts would leak into the next test. The rate-limit tests set their own
    small limit on top of this, and move the clock instead of sleeping.
    """
    monkeypatch.setattr(config, "RATE_LIMIT_WRITES", 1000)
    ratelimit.reset()
    yield
    ratelimit.reset()


@pytest.fixture()
def client():
    # An in-memory SQLite database that lives only for this one test.
    # StaticPool keeps every connection on the same in-memory database.
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    TestingSession = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    Base.metadata.create_all(bind=engine)

    def override_get_db():
        db = TestingSession()
        try:
            yield db
        finally:
            db.close()

    # Swap the real database session for the test one, for every request.
    app.dependency_overrides[get_db] = override_get_db
    yield TestClient(app)  # not a context manager, so startup does not run
    app.dependency_overrides.clear()


@pytest.fixture()
def make_user(client):
    """Create an account and log in. Returns the auth headers for that user."""

    def _make_user(email: str, password: str = "password123"):
        response = client.post("/auth/signup", json={"email": email, "password": password})
        assert response.status_code == 201, response.text

        response = client.post("/auth/login", json={"email": email, "password": password})
        assert response.status_code == 200, response.text

        # Each login is a write-free call, but the write budget is per user id and
        # this fixture is called once per test, so nothing to reset here.

        return {"Authorization": f"Bearer {response.json()['access_token']}"}

    return _make_user


@pytest.fixture()
def auth(make_user):
    """Headers for the first user."""
    return make_user("hemanth@example.com")


@pytest.fixture()
def other_auth(make_user):
    """Headers for a different user, used in the ownership tests."""
    return make_user("stranger@example.com")
