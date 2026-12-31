"""All endpoints about job applications.

Notice the pattern in every function: the first thing it does is resolve the
current user, and every database query is filtered by that user's id. That is
the ownership rule, and it is enforced in one place per endpoint instead of
being trusted to the client.
"""

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from .. import models, schemas
from ..database import get_db
from ..deps import get_current_user

router = APIRouter(prefix="/applications", tags=["applications"])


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


@router.post("", response_model=schemas.ApplicationOut, status_code=status.HTTP_201_CREATED)
def create_application(
    payload: schemas.ApplicationCreate,
    user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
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
    db.commit()
    db.refresh(application)
    return application


@router.get("", response_model=list[schemas.ApplicationOut])
def list_applications(
    status_filter: schemas.Status | None = Query(default=None, alias="status"),
    company: str | None = Query(default=None),
    user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    query = db.query(models.Application).filter(models.Application.user_id == user.id)
    if status_filter is not None:
        query = query.filter(models.Application.status == status_filter.value)
    if company:
        query = query.filter(models.Application.company.ilike(f"%{company}%"))
    return query.order_by(
        models.Application.date_applied.desc(), models.Application.id.desc()
    ).all()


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
    application = get_own_application(application_id, user, db)
    db.delete(application)
    db.commit()
    return None
