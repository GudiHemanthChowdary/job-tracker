"""The application entry point: creates the FastAPI app and wires it up.

Run locally with:  uvicorn app.main:app --reload
Then open:         http://127.0.0.1:8000/       (the app)
                   http://127.0.0.1:8000/docs   (the API docs)
"""

from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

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
    version="0.2.0",
    description="Track job applications: create, search, sort, page, update status, delete.",
    lifespan=lifespan,
)

app.include_router(auth.router)
app.include_router(applications.router)


BASE_DIR = Path(__file__).resolve().parent

# The frontend is plain HTML, CSS and JavaScript in app/static, served by this
# same app. That is the whole reason there is no second deployment and no CORS
# setup: the page and the API share one origin.
app.mount("/static", StaticFiles(directory=BASE_DIR / "static"), name="static")


@app.get("/", include_in_schema=False)
def home():
    """The app itself: sign up, log in, add applications, move them along."""
    return FileResponse(BASE_DIR / "static" / "index.html")


@app.get("/health", tags=["meta"])
def health():
    return {"status": "ok"}
