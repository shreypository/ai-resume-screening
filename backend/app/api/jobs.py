"""Job CRUD endpoints. Every job belongs to the authenticated user."""
import uuid

from fastapi import APIRouter, Depends, Request
from sqlalchemy.orm import Session

from app.core.auth import get_current_user
from app.core.database import get_db
from app.core.exceptions import ResourceNotFoundError
from app.core.logging import get_logger
from app.models.db_models import Job, User
from app.schemas.api import JobCreate, JobOut
from app.services import audit_service

router = APIRouter(prefix="/jobs", tags=["jobs"])
logger = get_logger("app.api.jobs")


@router.post("", response_model=JobOut, status_code=201)
def create_job(
    payload: JobCreate,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    job = Job(**payload.model_dump(), owner_id=user.id)
    db.add(job)
    db.commit()
    db.refresh(job)
    logger.info("user %s created job %s ('%s')", user.id, job.id, job.title)
    audit_service.record(
        db, action=audit_service.JOB_CREATED, user=user,
        resource="job", resource_id=job.id,
        metadata={"title": job.title}, request=request,
    )
    return job


@router.get("", response_model=list[JobOut])
def list_jobs(
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    # Scoped to the caller — users never see other users' roles.
    return (
        db.query(Job)
        .filter(Job.owner_id == user.id)
        .order_by(Job.created_at.desc())
        .all()
    )


@router.get("/{job_id}", response_model=JobOut)
def get_job(
    job_id: uuid.UUID,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    job = db.get(Job, job_id)
    # 404 (not 403) on a non-owned job: don't leak that the id exists.
    if not job or job.owner_id != user.id:
        raise ResourceNotFoundError("Job not found.")
    return job
