"""Resume upload — creates candidate + evaluation, queues the agent pipeline."""
import os
import uuid

from fastapi import APIRouter, Depends, File, Request, UploadFile
from sqlalchemy.orm import Session

from app.core.auth import get_current_user
from app.core.config import get_settings
from app.core.database import get_db
from app.core.events import publish_candidate_added, publish_queue_status
from app.core.exceptions import (
    EmptyResumeError, FileTooLargeError, FileUploadError,
    ResourceNotFoundError, UnsupportedFileTypeError,
)
from app.core.logging import get_logger
from app.core.metrics import METRICS, UPLOADS
from app.core.queue import get_task_queue
from app.core.storage import get_storage_provider, sanitize_key
from app.models.db_models import Candidate, Evaluation, EvaluationStatus, Job, User
from app.schemas.api import UploadAccepted
from app.services import audit_service
from app.services.resume_extractor import extract_text

router = APIRouter(prefix="/jobs/{job_id}/candidates", tags=["candidates"])
logger = get_logger("app.api.candidates")

# Only PDF and DOCX resumes are accepted.
ALLOWED_EXTENSIONS = {".pdf", ".docx"}
# Magic-byte signatures for the allowed types (defence beyond the extension).
#   PDF  -> "%PDF"            DOCX -> ZIP container "PK\x03\x04"
_SIGNATURES = {".pdf": b"%PDF", ".docx": b"PK\x03\x04"}
_CHUNK = 1024 * 1024  # 1 MiB


async def _read_within_limit(file: UploadFile, max_bytes: int) -> bytes:
    """Read the upload in chunks, rejecting it as soon as it exceeds the limit.

    Avoids buffering an arbitrarily large file fully into memory before checking
    its size.
    """
    chunks: list[bytes] = []
    total = 0
    while True:
        chunk = await file.read(_CHUNK)
        if not chunk:
            break
        total += len(chunk)
        if total > max_bytes:
            raise FileTooLargeError(
                f"File exceeds the {max_bytes // (1024 * 1024)}MB limit."
            )
        chunks.append(chunk)
    return b"".join(chunks)


@router.post("", response_model=UploadAccepted, status_code=202)
async def upload_resume(
    job_id: uuid.UUID,
    request: Request,
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    settings = get_settings()

    # 1. Validate file type by extension (cheap, no I/O).
    ext = os.path.splitext(file.filename or "")[1].lower()
    if ext not in ALLOWED_EXTENSIONS:
        raise UnsupportedFileTypeError(
            "Only PDF and DOCX resumes are supported."
        )

    # 2. Read within the size limit.
    max_bytes = settings.max_upload_mb * 1024 * 1024
    data = await _read_within_limit(file, max_bytes)

    # 3. Validate the content's magic bytes match the claimed type — an attacker
    #    can rename anything to .pdf; the signature is much harder to fake.
    signature = _SIGNATURES.get(ext)
    if signature and not data.startswith(signature):
        raise UnsupportedFileTypeError(
            "File content does not match its extension."
        )

    # 4. Confirm the job exists AND belongs to the caller (404 = no leak).
    job = db.get(Job, job_id)
    if not job or job.owner_id != user.id:
        raise ResourceNotFoundError("Job not found.")

    # 5. Extract text.
    try:
        text = extract_text(file.filename, data)
    except ValueError as e:
        raise UnsupportedFileTypeError(str(e))
    except Exception:
        logger.exception("resume extraction failed for %s", file.filename)
        raise FileUploadError("Could not read the uploaded file.")
    if not text.strip():
        raise EmptyResumeError("Could not extract any text from the resume.")

    # 6. Persist candidate + queued evaluation. The raw bytes go to the storage
    #    provider (abstraction — never local disk directly); the returned key is
    #    recorded on the candidate.
    safe_name = sanitize_key(os.path.basename(file.filename or "resume"))
    candidate = Candidate(resume_url=file.filename, raw_text=text)
    db.add(candidate)
    db.flush()  # get candidate.id

    try:
        storage_key = get_storage_provider().save(
            f"resumes/{candidate.id}/{safe_name}", data
        )
        candidate.storage_key = storage_key
    except Exception:
        # Storage is best-effort for the screening flow (text is already
        # extracted); log and continue rather than failing the upload.
        logger.exception("storage save failed for candidate %s", candidate.id)

    evaluation = Evaluation(
        job_id=job.id, candidate_id=candidate.id, status=EvaluationStatus.queued,
    )
    db.add(evaluation)
    db.commit()
    db.refresh(evaluation)
    logger.info(
        "accepted resume '%s' for job %s -> evaluation %s (queued)",
        file.filename, job_id, evaluation.id,
    )

    # 7. Queue the LangGraph pipeline off the request path.
    queue = get_task_queue()
    queue.enqueue("run_evaluation", {"evaluation_id": str(evaluation.id)})

    # 8. Observability, real-time fan-out, and audit (best-effort).
    METRICS.inc(UPLOADS)
    publish_candidate_added(
        evaluation_id=evaluation.id, candidate_id=candidate.id, job_id=job.id,
    )
    publish_queue_status(
        depth=queue.pending(), evaluation_id=evaluation.id,
        status=EvaluationStatus.queued.value,
    )
    audit_service.record(
        db, action=audit_service.RESUME_UPLOADED, user=user,
        resource="evaluation", resource_id=evaluation.id,
        metadata={"job_id": str(job.id), "filename": file.filename}, request=request,
    )

    return UploadAccepted(
        evaluation_id=evaluation.id,
        candidate_id=candidate.id,
        status=evaluation.status.value,
    )
