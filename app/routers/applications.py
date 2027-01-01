"""All endpoints about job applications.

Notice the pattern in every function: the first thing it does is resolve the
current user, and every database query is filtered by that user's id. That is
the ownership rule, and it is enforced in one place per endpoint instead of
being trusted to the client.

The endpoints that change data call ratelimit.check_write first, so one account
cannot write faster than thirty times a minute.
"""

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Response, status
from sqlalchemy import or_
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from sqlalchemy.sql import nullslast

from .. import config, models, ratelimit, schemas
from ..database import get_db
from ..deps import get_current_user

router = APIRouter(prefix="/applications", tags=["applications"])

# How many characters of an Idempotency-Key header we are willing to store.
IDEMPOTENCY_KEY_MAX = 80


def get_own_application(application_id: int, user: models.User, db: Session) -> models.Application:
    """Fetch one application, but only if it belongs to this user.

    We return 404 rather than 403 when it belongs to someone else: 403 would
    confirm that the row exists, which tells a stranger something they should
    not know. 404 says "not found", which is true from their point of view.
    """
    application = db.get(models.Application, application_id)
    if application is None or application.user_id != user.id:
        raise HTTPException(status_code=404, detail="Application not found")
    return application


def find_by_idempotency_key(user: models.User, key: str, db: Session):
    """The application an earlier request with this key created, or None."""
    record = (
        db.query(models.IdempotencyKey)
        .filter(models.IdempotencyKey.user_id == user.id, models.IdempotencyKey.key == key)
        .first()
    )
    if record is None:
        return None
    return db.get(models.Application, record.application_id)


@router.post("", response_model=schemas.ApplicationOut, status_code=status.HTTP_201_CREATED)
def create_application(
    payload: schemas.ApplicationCreate,
    response: Response,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Create one application, once.

    If the client sends an `Idempotency-Key` header, a second request with the
    same key returns the row the first one created instead of making another.
    That is what stops a double-click, a flaky network retry, or a browser that
    resends a form from leaving two identical applications behind.
    """
    key = (idempotency_key or "").strip()
    if len(key) > IDEMPOTENCY_KEY_MAX:
        raise HTTPException(
            status_code=422,
            detail=f"Idempotency-Key must be at most {IDEMPOTENCY_KEY_MAX} characters",
        )

    if key:
        existing = find_by_idempotency_key(user, key, db)
        if existing is not None:
            # A replay, not a new row. 200 says "this already happened"; the
            # header says why the client is not getting a 201.
            response.status_code = status.HTTP_200_OK
            response.headers["Idempotent-Replay"] = "true"
            return existing

    # A replay above returned already, so only a request that really creates a
    # row costs a slot in the write budget.
    ratelimit.check_write(user)

    application = models.Application(user_id=user.id, **payload.model_dump())
    db.add(application)
    db.flush()  # gives the new row an id without committing yet

    # The first entry in the history: from nothing to the starting status.
    db.add(
        models.StatusEvent(
            application_id=application.id,
            from_status=None,
            to_status=application.status,
        )
    )
    if key:
        db.add(
            models.IdempotencyKey(user_id=user.id, key=key, application_id=application.id)
        )

    try:
        db.commit()
    except IntegrityError:
        # Two identical requests raced: the other one committed the key first.
        # Ours is rolled back whole - no application, no history row - and we
        # answer with the row that did get created.
        db.rollback()
        existing = find_by_idempotency_key(user, key, db)
        if existing is None:
            raise
        response.status_code = status.HTTP_200_OK
        response.headers["Idempotent-Replay"] = "true"
        return existing

    db.refresh(application)
    return application


@router.get("", response_model=schemas.ApplicationPage)
def list_applications(
    status_filter: schemas.Status | None = Query(default=None, alias="status"),
    company: str | None = Query(default=None, max_length=120),
    q: str | None = Query(
        default=None,
        max_length=200,
        description="Search company, role and notes, case-insensitive.",
    ),
    sort_by: schemas.SortField = Query(default=schemas.SortField.date_applied),
    order: schemas.SortOrder = Query(default=schemas.SortOrder.desc),
    limit: int = Query(default=config.PAGE_SIZE_DEFAULT, ge=1, le=config.PAGE_SIZE_MAX),
    offset: int = Query(default=0, ge=0),
    user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """One page of my applications, filtered, searched, sorted and counted.

    The order of the steps matters: scope to the user, filter, search, count what
    matches, then sort and take one page. Counting after the filters is what
    makes `total` mean "rows you could page through", not "rows in the table".
    """
    query = db.query(models.Application).filter(models.Application.user_id == user.id)

    if status_filter is not None:
        query = query.filter(models.Application.status == status_filter.value)
    if company:
        query = query.filter(models.Application.company.ilike(f"%{company}%"))
    if q:
        pattern = f"%{q.strip()}%"
        # One OR over three columns. ILIKE is case-insensitive in Postgres and
        # SQLite (for ASCII), so "zoho" finds "Zoho".
        query = query.filter(
            or_(
                models.Application.company.ilike(pattern),
                models.Application.role.ilike(pattern),
                models.Application.notes.ilike(pattern),
            )
        )

    total = query.count()

    column = (
        models.Application.deadline
        if sort_by is schemas.SortField.deadline
        else models.Application.date_applied
    )
    # NULLS LAST on both databases: an application with no deadline should sit at
    # the end of a deadline sort, not float to the top because SQLite and
    # Postgres disagree about where NULL belongs.
    if order is schemas.SortOrder.asc:
        ordered = query.order_by(nullslast(column.asc()), models.Application.id.asc())
    else:
        ordered = query.order_by(nullslast(column.desc()), models.Application.id.desc())

    items = ordered.offset(offset).limit(limit).all()
    return schemas.ApplicationPage(
        items=items,
        total=total,
        limit=limit,
        offset=offset,
        has_more=offset + len(items) < total,
    )


@router.get("/{application_id}", response_model=schemas.ApplicationOut)
def get_application(
    application_id: int,
    user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return get_own_application(application_id, user, db)


@router.patch("/{application_id}", response_model=schemas.ApplicationOut)
def update_application(
    application_id: int,
    payload: schemas.ApplicationUpdate,
    user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    ratelimit.check_write(user)
    application = get_own_application(application_id, user, db)
    # exclude_unset means "only the fields the client actually sent".
    for field, value in payload.model_dump(exclude_unset=True).items():
        setattr(application, field, value)
    db.commit()
    db.refresh(application)
    return application


@router.patch("/{application_id}/status", response_model=schemas.ApplicationOut)
def change_status(
    application_id: int,
    payload: schemas.StatusUpdate,
    user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    ratelimit.check_write(user)
    application = get_own_application(application_id, user, db)
    new_status = payload.status.value
    if application.status != new_status:
        db.add(
            models.StatusEvent(
                application_id=application.id,
                from_status=application.status,
                to_status=new_status,
            )
        )
        application.status = new_status
    db.commit()
    db.refresh(application)
    return application


@router.get("/{application_id}/history", response_model=list[schemas.StatusEventOut])
def status_history(
    application_id: int,
    user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    application = get_own_application(application_id, user, db)
    return application.status_events


@router.delete("/{application_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_application(
    application_id: int,
    user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    ratelimit.check_write(user)
    application = get_own_application(application_id, user, db)
    # The idempotency rows point at this application, so they go first. A key
    # whose application was deleted should not come back as a replay later: the
    # next request with that key creates a new row, which is what the client
    # asked for by deleting the old one.
    db.query(models.IdempotencyKey).filter(
        models.IdempotencyKey.application_id == application.id
    ).delete()
    db.delete(application)
    db.commit()
    return None
