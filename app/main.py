"""The application entry point: creates the FastAPI app and wires it up.

Run locally with:  uvicorn app.main:app --reload
Then open:         http://127.0.0.1:8000/docs
"""

from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import FileResponse

from .database import Base, engine
from .routers import applications, auth


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Create any missing tables on startup. Fine for a project this size; a
    # bigger one would use migrations (Alembic) instead.
    Base.metadata.create_all(bind=engine)
    yield


app = FastAPI(
    title="Job Application Tracker",
    version="0.1.0",
    description="Track job applications: create, filter, update status, delete.",
    lifespan=lifespan,
)

app.include_router(auth.router)
app.include_router(applications.router)


BASE_DIR = Path(__file__).resolve().parent


@app.get("/", include_in_schema=False)
def home():
    """A small landing page, so the live URL is readable in a browser."""
    return FileResponse(BASE_DIR / "static" / "index.html")


@app.get("/health", tags=["meta"])
def health():
    return {"status": "ok"}
