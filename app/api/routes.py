"""API routes for the job applications admin system."""
import csv
import io
import logging
import os
import uuid
from datetime import datetime, timedelta
from pathlib import Path
from typing import List, Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile, status
from fastapi.responses import FileResponse, RedirectResponse, StreamingResponse
from sqlalchemy import asc, desc, func, or_
from sqlalchemy.orm import Session, joinedload, selectinload

from app.database.database import get_db
from app.models.models import (
    STAGE_FLOWS,
    Application,
    ApplicationStage,
    ApplicationTag,
    EmailLog,
    Interview,
    InterviewStatus,
    InterviewType,
    Job,
    JobStageConfig,
    JobType,
    Note,
    StageHistory,
    Tag,
)
from app.schemas.schemas import (
    ApplicationCreate,
    ApplicationDetail,
    ApplicationListResponse,
    ApplicationResponse,
    ApplicationStageUpdate,
    ApplicationUpdate,
    BulkStageUpdate,
    BulkStatusUpdate,
    BulkTagUpdate,
    DashboardStats,
    EmailLogResponse,
    InterviewCreate,
    InterviewResponse,
    InterviewUpdate,
    JobCreate,
    JobListResponse,
    JobResponse,
    JobStagesUpdate,
    JobUpdate,
    JobWithStages,
    NoteCreate,
    NoteResponse,
    NoteUpdate,
    StageHistoryResponse,
    TagCreate,
    TagResponse,
    TagUpdate,
)

logger = logging.getLogger("loagma.api")
router = APIRouter()

UPLOAD_DIR = Path(os.getenv("UPLOAD_DIR", "uploads")).resolve()
UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
ALLOWED_RESUME_EXTENSIONS = {".pdf", ".doc", ".docx", ".txt"}
MAX_RESUME_BYTES = 5 * 1024 * 1024  # 5 MB


# ============ Internal Helpers ============

def _parse_tag_ids(raw_tag_ids: Optional[List[str]]) -> Optional[List[int]]:
    """Parse ?tag_ids=1,2 or ?tag_ids=1&tag_ids=2 into validated integer IDs."""
    if not raw_tag_ids:
        return None
    parsed: List[int] = []
    for item in raw_tag_ids:
        for token in item.split(","):
            token = token.strip()
            if not token:
                continue
            try:
                parsed.append(int(token))
            except ValueError as exc:
                raise HTTPException(
                    status_code=422,
                    detail=f"Invalid tag_ids value '{token}': must be integer",
                ) from exc
    return parsed or None


def _job_app_counts(db: Session, job_ids: Optional[List[int]] = None) -> dict[int, int]:
    """Fetch application counts per job in a single GROUP BY query."""
    q = db.query(Application.job_id, func.count(Application.id))
    if job_ids is not None:
        if not job_ids:
            return {}
        q = q.filter(Application.job_id.in_(job_ids))
    return dict(q.group_by(Application.job_id).all())


def _serialize_job(job: Job, app_count: int = 0) -> JobResponse:
    return JobResponse(
        id=job.id,
        title=job.title,
        department=job.department,
        job_type=job.job_type,
        description=job.description,
        requirements=job.requirements,
        is_active=bool(job.is_active),
        created_at=job.created_at,
        updated_at=job.updated_at,
        application_count=app_count,
    )


def _serialize_job_with_stages(job: Job, app_count: int = 0) -> JobWithStages:
    base = _serialize_job(job, app_count).model_dump()
    return JobWithStages(
        **base,
        stages=job.get_stage_flow(),
        valid_stages=job.get_valid_stages(),
        is_custom_pipeline=bool(job.stage_configs),
    )


def _serialize_tag(tag: Tag, app_count: int = 0) -> TagResponse:
    return TagResponse(
        id=tag.id,
        name=tag.name,
        color=tag.color,
        description=tag.description,
        created_at=tag.created_at,
        application_count=app_count,
    )


def _serialize_interview(interview: Interview) -> InterviewResponse:
    app = interview.application
    return InterviewResponse(
        id=interview.id,
        application_id=interview.application_id,
        interview_type=interview.interview_type,
        scheduled_at=interview.scheduled_at,
        duration_minutes=interview.duration_minutes,
        interviewer_name=interview.interviewer_name,
        meeting_link=interview.meeting_link,
        notes=interview.notes,
        status=interview.status,
        invitation_sent=bool(interview.invitation_sent),
        created_at=interview.created_at,
        updated_at=interview.updated_at,
        candidate_name=app.name if app else None,
        candidate_email=app.email if app else None,
        job_id=app.job_id if app else None,
        job_title=app.job.title if app and app.job else None,
        current_stage=app.current_stage if app else None,
    )


def _serialize_application(app: Application, job_count: int = 0) -> ApplicationResponse:
    tags = [_serialize_tag(at.tag) for at in app.tags if at.tag is not None]
    return ApplicationResponse(
        id=app.id,
        job_id=app.job_id,
        name=app.name,
        email=app.email,
        phone=app.phone,
        cover_letter=app.cover_letter,
        resume_filename=app.resume_filename,
        resume_path=app.resume_path,
        source=app.source,
        current_stage=app.current_stage,
        previous_stage=app.previous_stage,
        status=app.status,
        applied_at=app.applied_at,
        updated_at=app.updated_at,
        stage_changed_at=app.stage_changed_at,
        job=_serialize_job(app.job, job_count) if app.job else None,
        notes_count=len(app.notes) if app.notes is not None else 0,
        interviews_count=len(app.interviews) if app.interviews is not None else 0,
        tags=tags,
    )


def _log_stage_email(
    db: Session,
    app: Application,
    from_stage: Optional[ApplicationStage],
    to_stage: ApplicationStage,
    sent_by: str = "System",
) -> EmailLog:
    """Persist and log simulated stage-change notification email."""
    stage_label = to_stage.value.replace("_", " ").title()
    job_title = app.job.title if app.job else "your application"
    subject = f"Loagma Application Update: {job_title} ({stage_label})"
    body = (
        f"Hi {app.name},\n\n"
        f"Your application for {job_title} has moved to the '{stage_label}' stage.\n\n"
        f"Best regards,\nLoagma Hiring Team"
    )
    log_entry = EmailLog(
        application_id=app.id,
        recipient_email=app.email,
        subject=subject,
        body=body,
        stage_from=from_stage,
        stage_to=to_stage,
        sent_by=sent_by,
    )
    db.add(log_entry)
    logger.info("[EMAIL] To=%s | Subject=%s | %s -> %s", app.email, subject, from_stage, to_stage)
    print(f"[EMAIL] Would notify candidate {app.email} about stage change: {from_stage} -> {to_stage}")
    return log_entry


def _log_interview_email(
    db: Session,
    app: Application,
    interview: Interview,
    action_label: str = "Invitation",
    sent_by: str = "Admin",
) -> EmailLog:
    """Persist and log simulated interview invitation/update email directly to applicant."""
    type_label = interview.interview_type.value.replace("_", " ").title()
    job_title = app.job.title if app.job else "your role"
    when_str = interview.scheduled_at.strftime("%b %d, %Y at %I:%M %p UTC")
    stage_enum = ApplicationStage(interview.interview_type.value)

    subject = f"Interview {action_label}: {type_label} for {job_title}"
    link_line = f"Meeting Link: {interview.meeting_link}\n" if interview.meeting_link else ""
    notes_line = f"Notes: {interview.notes}\n" if interview.notes else ""
    body = (
        f"Hi {app.name},\n\n"
        f"You are invited to a {type_label} for {job_title} at Loagma.\n\n"
        f"Date & Time: {when_str}\n"
        f"Duration: {interview.duration_minutes} minutes\n"
        f"Interviewer: {interview.interviewer_name}\n"
        f"Status: {interview.status.value.title()}\n"
        f"{link_line}{notes_line}\n"
        f"Best regards,\nLoagma Hiring Team"
    )
    log_entry = EmailLog(
        application_id=app.id,
        recipient_email=app.email,
        subject=subject,
        body=body,
        stage_from=app.previous_stage,
        stage_to=stage_enum,
        sent_by=sent_by,
    )
    db.add(log_entry)
    logger.info("[EMAIL] Interview %s To=%s | %s @ %s", action_label, app.email, type_label, when_str)
    print(f"[EMAIL] Would send interview {action_label.lower()} to {app.email}: {type_label} on {when_str}")
    return log_entry


def _create_application_record(
    db: Session,
    *,
    job: Job,
    name: str,
    email: str,
    phone: Optional[str] = None,
    cover_letter: Optional[str] = None,
    resume_filename: Optional[str] = None,
    resume_path: Optional[str] = None,
    source: Optional[str] = "website",
) -> Application:
    """Create application after validating job status & duplicates, with initial history and email log."""
    if not job.is_active:
        raise HTTPException(status_code=400, detail="This job is no longer accepting applications")

    normalized_email = email.lower().strip()
    existing = db.query(Application).filter(
        Application.job_id == job.id,
        Application.email == normalized_email,
        Application.status == "active",
    ).first()
    if existing:
        raise HTTPException(
            status_code=409,
            detail="An active application with this email already exists for this job",
        )

    db_app = Application(
        job_id=job.id,
        name=name.strip(),
        email=normalized_email,
        phone=phone.strip() if phone else None,
        cover_letter=cover_letter,
        resume_filename=resume_filename,
        resume_path=resume_path,
        source=source or "website",
    )
    db.add(db_app)
    db.flush()

    db.add(
        StageHistory(
            application_id=db_app.id,
            from_stage=None,
            to_stage=ApplicationStage.APPLIED,
            changed_by="System",
            reason="Application submitted",
        )
    )
    db_app.job = job
    _log_stage_email(db, db_app, None, ApplicationStage.APPLIED, sent_by="System")
    db.commit()
    db.refresh(db_app)
    return db_app


def _apply_stage_transition(
    db: Session,
    app: Application,
    new_stage: ApplicationStage,
    *,
    reason: Optional[str] = None,
    changed_by: str = "Admin",
    notify_candidate: bool = True,
) -> None:
    """Validate and apply a stage transition with StageHistory and optional EmailLog."""
    valid_stages = app.job.get_valid_stages()
    if new_stage not in valid_stages:
        raise HTTPException(
            status_code=400,
            detail=f"Invalid stage for this job type. Valid stages: {[s.value for s in valid_stages]}",
        )

    old_stage = app.current_stage
    if old_stage == new_stage:
        raise HTTPException(status_code=400, detail="Application already in this stage")

    now = datetime.utcnow()
    app.previous_stage = old_stage
    app.current_stage = new_stage
    app.stage_changed_at = now
    app.updated_at = now

    db.add(
        StageHistory(
            application_id=app.id,
            from_stage=old_stage,
            to_stage=new_stage,
            changed_by=changed_by,
            reason=reason.strip() if reason else None,
        )
    )
    if notify_candidate:
        _log_stage_email(db, app, old_stage, new_stage, sent_by=changed_by)


async def _save_uploaded_resume(upload: UploadFile) -> tuple[str, str]:
    """Validate and store an uploaded resume file, returning (original_filename, stored_filename)."""
    original_name = Path(upload.filename or "resume.pdf").name
    ext = Path(original_name).suffix.lower()
    if ext not in ALLOWED_RESUME_EXTENSIONS:
        raise HTTPException(
            status_code=422,
            detail=f"Unsupported resume file type '{ext}'. Allowed: {', '.join(sorted(ALLOWED_RESUME_EXTENSIONS))}",
        )
    content = await upload.read()
    if not content:
        raise HTTPException(status_code=422, detail="Uploaded resume file is empty")
    if len(content) > MAX_RESUME_BYTES:
        raise HTTPException(status_code=422, detail="Resume exceeds maximum size of 5 MB")

    stored_name = f"{uuid.uuid4().hex}{ext}"
    (UPLOAD_DIR / stored_name).write_bytes(content)
    return original_name, stored_name


def _build_application_query(
    db: Session,
    *,
    job_id: Optional[int] = None,
    stage: Optional[ApplicationStage] = None,
    status_filter: Optional[str] = None,
    tag_ids: Optional[List[int]] = None,
    search: Optional[str] = None,
    date_from: Optional[datetime] = None,
    date_to: Optional[datetime] = None,
    sort_by: str = "applied_at",
    sort_order: str = "desc",
):
    """Build filtered and sorted SQLAlchemy query for applications."""
    query = (
        db.query(Application)
        .outerjoin(Job, Application.job_id == Job.id)
        .options(
            joinedload(Application.job).selectinload(Job.stage_configs),
            selectinload(Application.tags).joinedload(ApplicationTag.tag),
            selectinload(Application.notes),
            selectinload(Application.interviews),
        )
    )

    if job_id:
        query = query.filter(Application.job_id == job_id)
    if stage:
        query = query.filter(Application.current_stage == stage)
    if status_filter:
        query = query.filter(Application.status == status_filter)
    if tag_ids:
        query = query.filter(Application.tags.any(ApplicationTag.tag_id.in_(tag_ids)))
    if search and search.strip():
        search_term = f"%{search.strip()}%"
        query = query.filter(
            or_(
                Application.name.ilike(search_term),
                Application.email.ilike(search_term),
                Application.phone.ilike(search_term),
                Job.title.ilike(search_term),
            )
        )
    if date_from:
        query = query.filter(Application.applied_at >= date_from)
    if date_to:
        if (date_to.hour, date_to.minute, date_to.second, date_to.microsecond) == (0, 0, 0, 0):
            date_to = date_to + timedelta(days=1) - timedelta(microseconds=1)
        query = query.filter(Application.applied_at <= date_to)

    sort_column = getattr(Application, sort_by, Application.applied_at)
    query = query.order_by(desc(sort_column) if sort_order == "desc" else asc(sort_column))
    return query


# ============ Dashboard Routes ============

@router.get("/dashboard/stats", response_model=DashboardStats)
def get_dashboard_stats(db: Session = Depends(get_db)):
    """Get dashboard statistics including avg_time_to_hire and upcoming interviews."""
    total = db.query(func.count(Application.id)).scalar() or 0
    active_jobs = db.query(func.count(Job.id)).filter(Job.is_active == True).scalar() or 0  # noqa: E712

    stage_counts = db.query(
        Application.current_stage, func.count(Application.id)
    ).group_by(Application.current_stage).all()
    by_stage = {stage.value: count for stage, count in stage_counts}

    job_counts = (
        db.query(Job.title, func.count(Application.id))
        .outerjoin(Application, Job.id == Application.job_id)
        .group_by(Job.id, Job.title)
        .all()
    )
    by_job = [{"job": title, "count": count} for title, count in job_counts]

    status_counts = db.query(
        Application.status, func.count(Application.id)
    ).group_by(Application.status).all()
    by_status = {st: count for st, count in status_counts}

    now = datetime.utcnow()
    week_ago = now - timedelta(days=7)
    recent = db.query(func.count(Application.id)).filter(Application.applied_at >= week_ago).scalar() or 0

    hired_rows = (
        db.query(Application.applied_at, Application.stage_changed_at)
        .filter(Application.current_stage == ApplicationStage.HIRED)
        .all()
    )
    avg_time_to_hire = None
    if hired_rows:
        total_days = sum(max(0.0, (changed - applied).total_seconds() / 86400.0) for applied, changed in hired_rows)
        avg_time_to_hire = round(total_days / len(hired_rows), 1)

    emails_logged = db.query(func.count(EmailLog.id)).scalar() or 0
    upcoming_interviews_count = (
        db.query(func.count(Interview.id))
        .filter(Interview.status == InterviewStatus.SCHEDULED, Interview.scheduled_at >= now)
        .scalar()
        or 0
    )

    return DashboardStats(
        total_applications=total,
        active_jobs=active_jobs,
        by_stage=by_stage,
        by_job=by_job,
        by_status=by_status,
        recent_applications=recent,
        avg_time_to_hire=avg_time_to_hire,
        emails_logged=emails_logged,
        upcoming_interviews_count=upcoming_interviews_count,
    )


# ============ Job Routes ============

@router.get("/jobs/types")
def list_job_types():
    """Return supported JobType options and their default stage pipelines."""
    return [
        {
            "value": jt.value,
            "label": jt.value.upper() if len(jt.value) <= 3 else jt.value.title(),
            "default_stages": [s.value for s in STAGE_FLOWS[jt]],
        }
        for jt in JobType
    ]


@router.get("/jobs/paged", response_model=JobListResponse)
def list_jobs_paged(
    active_only: Optional[bool] = None,
    search: Optional[str] = None,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    db: Session = Depends(get_db),
):
    """Paginated jobs list for the Jobs management UI (includes stage flows and counts)."""
    query = db.query(Job).options(selectinload(Job.stage_configs))
    if active_only is True:
        query = query.filter(Job.is_active == True)  # noqa: E712
    elif active_only is False:
        query = query.filter(Job.is_active == False)  # noqa: E712
    if search and search.strip():
        term = f"%{search.strip()}%"
        query = query.filter(or_(Job.title.ilike(term), Job.department.ilike(term)))

    total = query.count()
    jobs = query.order_by(Job.created_at.desc()).offset((page - 1) * page_size).limit(page_size).all()
    counts = _job_app_counts(db, [j.id for j in jobs])
    total_pages = (total + page_size - 1) // page_size if total else 0

    return JobListResponse(
        jobs=[_serialize_job_with_stages(j, counts.get(j.id, 0)) for j in jobs],
        total=total,
        page=page,
        page_size=page_size,
        total_pages=total_pages,
    )


@router.post("/jobs", response_model=JobResponse, status_code=status.HTTP_201_CREATED)
def create_job(job: JobCreate, db: Session = Depends(get_db)):
    """Create a new job posting."""
    db_job = Job(**job.model_dump())
    db.add(db_job)
    db.commit()
    db.refresh(db_job)
    return _serialize_job(db_job, 0)


@router.get("/jobs", response_model=List[JobResponse])
def list_jobs(
    active_only: bool = True,
    db: Session = Depends(get_db),
):
    """List job postings (backwards-compatible list response)."""
    query = db.query(Job)
    if active_only:
        query = query.filter(Job.is_active == True)  # noqa: E712
    jobs = query.order_by(Job.created_at.desc()).all()
    counts = _job_app_counts(db, [j.id for j in jobs])
    return [_serialize_job(j, counts.get(j.id, 0)) for j in jobs]


@router.get("/jobs/{job_id}", response_model=JobWithStages)
def get_job(job_id: int, db: Session = Depends(get_db)):
    """Get job with its stage flow."""
    job = db.query(Job).options(selectinload(Job.stage_configs)).filter(Job.id == job_id).first()
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")
    count = db.query(func.count(Application.id)).filter(Application.job_id == job.id).scalar() or 0
    return _serialize_job_with_stages(job, count)


@router.patch("/jobs/{job_id}", response_model=JobResponse)
@router.put("/jobs/{job_id}", response_model=JobResponse)
def update_job(job_id: int, job_update: JobUpdate, db: Session = Depends(get_db)):
    """Update a job posting."""
    job = db.query(Job).filter(Job.id == job_id).first()
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")

    for field, value in job_update.model_dump(exclude_unset=True).items():
        setattr(job, field, value)

    job.updated_at = datetime.utcnow()
    db.commit()
    db.refresh(job)
    count = db.query(func.count(Application.id)).filter(Application.job_id == job.id).scalar() or 0
    return _serialize_job(job, count)


@router.delete("/jobs/{job_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_job(job_id: int, db: Session = Depends(get_db)):
    """Delete a job posting (cascades to applications)."""
    job = db.query(Job).filter(Job.id == job_id).first()
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")
    db.delete(job)
    db.commit()


@router.get("/jobs/{job_id}/stages")
def get_job_stages(job_id: int, db: Session = Depends(get_db)):
    """Get active stage pipeline (custom or default) for a job."""
    job = db.query(Job).options(selectinload(Job.stage_configs)).filter(Job.id == job_id).first()
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")
    return {
        "job_id": job.id,
        "job_type": job.job_type.value,
        "is_custom": bool(job.stage_configs),
        "stages": [
            {"stage": cfg.stage.value, "order": cfg.order, "is_required": bool(cfg.is_required)}
            for cfg in job.stage_configs
        ]
        if job.stage_configs
        else [
            {"stage": st.value, "order": idx + 1, "is_required": True}
            for idx, st in enumerate(job.get_stage_flow())
        ],
        "valid_stages": [s.value for s in job.get_valid_stages()],
    }


@router.put("/jobs/{job_id}/stages")
def update_job_stages(job_id: int, payload: JobStagesUpdate, db: Session = Depends(get_db)):
    """Override a job's default stage pipeline using JobStageConfig."""
    job = db.query(Job).options(selectinload(Job.stage_configs)).filter(Job.id == job_id).first()
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")

    seen = set()
    for item in payload.stages:
        if item.stage in seen:
            raise HTTPException(status_code=400, detail=f"Duplicate stage '{item.stage.value}' in configuration")
        seen.add(item.stage)

    db.query(JobStageConfig).filter(JobStageConfig.job_id == job_id).delete()
    for idx, item in enumerate(payload.stages, start=1):
        db.add(
            JobStageConfig(
                job_id=job_id,
                stage=item.stage,
                order=idx,
                is_required=item.is_required,
            )
        )
    db.commit()
    db.refresh(job)
    return _serialize_job_with_stages(job)


@router.delete("/jobs/{job_id}/stages", status_code=status.HTTP_204_NO_CONTENT)
def reset_job_stages(job_id: int, db: Session = Depends(get_db)):
    """Reset a job's stage pipeline back to its JobType default."""
    job = db.query(Job).filter(Job.id == job_id).first()
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")
    db.query(JobStageConfig).filter(JobStageConfig.job_id == job_id).delete()
    db.commit()


# ============ Application Routes ============

@router.post("/applications", response_model=ApplicationResponse, status_code=status.HTTP_201_CREATED)
def create_application(app: ApplicationCreate, db: Session = Depends(get_db)):
    """Create a new application from JSON payload."""
    job = db.query(Job).filter(Job.id == app.job_id).first()
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")

    db_app = _create_application_record(
        db,
        job=job,
        name=app.name,
        email=str(app.email),
        phone=app.phone,
        cover_letter=app.cover_letter,
        resume_filename=app.resume_filename,
        resume_path=app.resume_path,
        source=app.source,
    )
    return _serialize_application(db_app)


@router.post("/applications/apply", response_model=ApplicationResponse, status_code=status.HTTP_201_CREATED)
async def submit_public_application(
    job_id: int = Form(...),
    name: str = Form(..., min_length=1, max_length=255),
    email: str = Form(...),
    phone: Optional[str] = Form(None),
    cover_letter: Optional[str] = Form(None),
    source: str = Form("website"),
    resume: Optional[UploadFile] = File(None),
    db: Session = Depends(get_db),
):
    """Public multipart/form-data application submission with real resume file upload."""
    if "@" not in email:
        raise HTTPException(status_code=422, detail="Enter a valid email address")

    job = db.query(Job).filter(Job.id == job_id).first()
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")

    resume_filename = resume_path = None
    if resume and resume.filename:
        resume_filename, resume_path = await _save_uploaded_resume(resume)

    try:
        db_app = _create_application_record(
            db,
            job=job,
            name=name,
            email=email,
            phone=phone,
            cover_letter=cover_letter,
            resume_filename=resume_filename,
            resume_path=resume_path,
            source=source,
        )
    except Exception:
        if resume_path:
            (UPLOAD_DIR / resume_path).unlink(missing_ok=True)
        raise
    return _serialize_application(db_app)


@router.get("/applications/export")
def export_applications(
    job_id: Optional[int] = None,
    stage: Optional[ApplicationStage] = None,
    status_filter: Optional[str] = Query(None, alias="status", pattern="^(active|archived|spam)$"),
    tag_ids: Optional[List[str]] = Query(None),
    search: Optional[str] = None,
    date_from: Optional[datetime] = None,
    date_to: Optional[datetime] = None,
    sort_by: str = Query("applied_at", pattern="^(applied_at|updated_at|stage_changed_at|name|email|current_stage)$"),
    sort_order: str = Query("desc", pattern="^(asc|desc)$"),
    db: Session = Depends(get_db),
):
    """Export filtered applications as CSV with spreadsheet formula-injection protection."""
    parsed_tags = _parse_tag_ids(tag_ids)
    apps = _build_application_query(
        db,
        job_id=job_id,
        stage=stage,
        status_filter=status_filter,
        tag_ids=parsed_tags,
        search=search,
        date_from=date_from,
        date_to=date_to,
        sort_by=sort_by,
        sort_order=sort_order,
    ).all()

    def safe_cell(val: Optional[str]) -> str:
        s = val or ""
        return "'" + s if s[:1] in ("=", "+", "-", "@", "\t", "\r") else s

    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["ID", "Name", "Email", "Phone", "Job", "Department", "Stage", "Status", "Tags", "Source", "Resume", "Applied At"])
    for a in apps:
        tag_names = ", ".join(at.tag.name for at in a.tags if at.tag)
        writer.writerow([
            a.id,
            safe_cell(a.name),
            safe_cell(a.email),
            safe_cell(a.phone),
            safe_cell(a.job.title if a.job else ""),
            safe_cell(a.job.department if a.job else ""),
            a.current_stage.value,
            a.status,
            safe_cell(tag_names),
            safe_cell(a.source),
            safe_cell(a.resume_filename),
            a.applied_at.isoformat(timespec="seconds"),
        ])

    return StreamingResponse(
        iter([buf.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition": 'attachment; filename="loagma_applications.csv"'},
    )


@router.post("/applications/bulk/stage")
def bulk_update_stage(payload: BulkStageUpdate, db: Session = Depends(get_db)):
    """Move multiple applications to a stage with per-item validation."""
    apps = (
        db.query(Application)
        .options(joinedload(Application.job).selectinload(Job.stage_configs))
        .filter(Application.id.in_(payload.application_ids))
        .all()
    )
    updated = 0
    skipped = []
    for app in apps:
        try:
            _apply_stage_transition(db, app, payload.new_stage, reason=payload.reason)
            updated += 1
        except HTTPException as exc:
            skipped.append({"id": app.id, "name": app.name, "reason": exc.detail})
    db.commit()
    return {"updated": updated, "skipped": skipped}


@router.post("/applications/bulk/status")
def bulk_update_status(payload: BulkStatusUpdate, db: Session = Depends(get_db)):
    """Update status (active/archived/spam) for multiple applications."""
    now = datetime.utcnow()
    updated = (
        db.query(Application)
        .filter(Application.id.in_(payload.application_ids))
        .update({"status": payload.status, "updated_at": now}, synchronize_session=False)
    )
    db.commit()
    return {"updated": updated}


@router.post("/applications/bulk/tags")
def bulk_update_tags(payload: BulkTagUpdate, db: Session = Depends(get_db)):
    """Add or remove a tag across multiple applications."""
    tag = db.query(Tag).filter(Tag.id == payload.tag_id).first()
    if not tag:
        raise HTTPException(status_code=404, detail="Tag not found")

    apps = db.query(Application).filter(Application.id.in_(payload.application_ids)).all()
    changed = 0
    for app in apps:
        existing = db.query(ApplicationTag).filter(
            ApplicationTag.application_id == app.id,
            ApplicationTag.tag_id == payload.tag_id,
        ).first()
        if payload.action == "add" and not existing:
            db.add(ApplicationTag(application_id=app.id, tag_id=payload.tag_id))
            changed += 1
        elif payload.action == "remove" and existing:
            db.delete(existing)
            changed += 1
    db.commit()
    return {"updated": changed}


@router.get("/applications", response_model=ApplicationListResponse)
def list_applications(
    job_id: Optional[int] = None,
    stage: Optional[ApplicationStage] = None,
    status_filter: Optional[str] = Query(None, alias="status", pattern="^(active|archived|spam)$"),
    tag_ids: Optional[List[str]] = Query(None),
    search: Optional[str] = None,
    date_from: Optional[datetime] = None,
    date_to: Optional[datetime] = None,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    sort_by: str = Query("applied_at", pattern="^(applied_at|updated_at|stage_changed_at|name|email|current_stage)$"),
    sort_order: str = Query("desc", pattern="^(asc|desc)$"),
    db: Session = Depends(get_db),
):
    """List applications with filtering, search (including job title & tag_ids), and pagination."""
    parsed_tags = _parse_tag_ids(tag_ids)
    query = _build_application_query(
        db,
        job_id=job_id,
        stage=stage,
        status_filter=status_filter,
        tag_ids=parsed_tags,
        search=search,
        date_from=date_from,
        date_to=date_to,
        sort_by=sort_by,
        sort_order=sort_order,
    )

    total = query.count()
    offset = (page - 1) * page_size
    applications = query.offset(offset).limit(page_size).all()
    job_counts = _job_app_counts(db, list({a.job_id for a in applications}))

    result = [_serialize_application(a, job_counts.get(a.job_id, 0)) for a in applications]
    total_pages = (total + page_size - 1) // page_size if total else 0

    return ApplicationListResponse(
        applications=result,
        total=total,
        page=page,
        page_size=page_size,
        total_pages=total_pages,
    )


@router.get("/applications/{app_id}", response_model=ApplicationDetail)
def get_application(app_id: int, db: Session = Depends(get_db)):
    """Get application detail with notes, tags, stage history, email logs, interviews, and valid stages."""
    app = (
        db.query(Application)
        .options(
            joinedload(Application.job).selectinload(Job.stage_configs),
            selectinload(Application.notes),
            selectinload(Application.stage_history),
            selectinload(Application.email_logs),
            selectinload(Application.interviews),
            selectinload(Application.tags).joinedload(ApplicationTag.tag),
        )
        .filter(Application.id == app_id)
        .first()
    )
    if not app:
        raise HTTPException(status_code=404, detail="Application not found")

    base = _serialize_application(app).model_dump()
    return ApplicationDetail(
        **base,
        notes=[NoteResponse.model_validate(n) for n in app.notes],
        stage_history=[StageHistoryResponse.model_validate(h) for h in app.stage_history],
        email_logs=[EmailLogResponse.model_validate(e) for e in app.email_logs],
        interviews=[_serialize_interview(iv) for iv in app.interviews],
        valid_stages=app.job.get_valid_stages() if app.job else list(ApplicationStage),
    )


@router.get("/applications/{app_id}/resume")
def download_resume(app_id: int, db: Session = Depends(get_db)):
    """Serve stored resume file (or redirect for external URLs)."""
    app = db.query(Application).filter(Application.id == app_id).first()
    if not app:
        raise HTTPException(status_code=404, detail="Application not found")
    if not app.resume_path:
        raise HTTPException(status_code=404, detail="No resume attached to this application")
    if app.resume_path.startswith(("http://", "https://")):
        return RedirectResponse(app.resume_path)

    candidate_path = (UPLOAD_DIR / Path(app.resume_path).name).resolve()
    if candidate_path.parent != UPLOAD_DIR or not candidate_path.is_file():
        raise HTTPException(status_code=404, detail="Resume file not found on disk")

    return FileResponse(
        path=candidate_path,
        filename=app.resume_filename or candidate_path.name,
        content_disposition_type="inline" if candidate_path.suffix.lower() == ".pdf" else "attachment",
    )


@router.patch("/applications/{app_id}", response_model=ApplicationResponse)
def update_application(app_id: int, app_update: ApplicationUpdate, db: Session = Depends(get_db)):
    """Update editable candidate details or administrative status (not stage)."""
    app = (
        db.query(Application)
        .options(
            joinedload(Application.job),
            selectinload(Application.tags).joinedload(ApplicationTag.tag),
            selectinload(Application.notes),
            selectinload(Application.interviews),
        )
        .filter(Application.id == app_id)
        .first()
    )
    if not app:
        raise HTTPException(status_code=404, detail="Application not found")

    for field, value in app_update.model_dump(exclude_unset=True).items():
        setattr(app, field, value)

    app.updated_at = datetime.utcnow()
    db.commit()
    db.refresh(app)
    return _serialize_application(app)


@router.patch("/applications/{app_id}/stage", response_model=ApplicationResponse)
def update_application_stage(app_id: int, stage_update: ApplicationStageUpdate, db: Session = Depends(get_db)):
    """Move application to a new stage with StageHistory audit trail and simulated email log."""
    app = (
        db.query(Application)
        .options(
            joinedload(Application.job).selectinload(Job.stage_configs),
            selectinload(Application.tags).joinedload(ApplicationTag.tag),
            selectinload(Application.notes),
            selectinload(Application.interviews),
        )
        .filter(Application.id == app_id)
        .first()
    )
    if not app:
        raise HTTPException(status_code=404, detail="Application not found")

    _apply_stage_transition(
        db,
        app,
        stage_update.new_stage,
        reason=stage_update.reason,
        notify_candidate=stage_update.notify_candidate,
    )
    db.commit()
    db.refresh(app)
    return _serialize_application(app)


@router.delete("/applications/{app_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_application(app_id: int, db: Session = Depends(get_db)):
    """Delete an application and clean up uploaded resume if local."""
    app = db.query(Application).filter(Application.id == app_id).first()
    if not app:
        raise HTTPException(status_code=404, detail="Application not found")
    stored = app.resume_path
    db.delete(app)
    db.commit()
    if stored and not stored.startswith(("http://", "https://")):
        (UPLOAD_DIR / Path(stored).name).unlink(missing_ok=True)


# ============ Interview Scheduling Routes ============

@router.post("/applications/{app_id}/interviews", response_model=InterviewResponse, status_code=status.HTTP_201_CREATED)
def schedule_interview(app_id: int, payload: InterviewCreate, db: Session = Depends(get_db)):
    """Schedule an interview, optionally sync stage, and send direct invitation email log."""
    app = (
        db.query(Application)
        .options(joinedload(Application.job).selectinload(Job.stage_configs))
        .filter(Application.id == app_id)
        .first()
    )
    if not app:
        raise HTTPException(status_code=404, detail="Application not found")

    target_stage = ApplicationStage(payload.interview_type.value)
    if payload.sync_stage and app.current_stage != target_stage:
        if target_stage in app.job.get_valid_stages():
            _apply_stage_transition(
                db,
                app,
                target_stage,
                reason=f"Scheduled {payload.interview_type.value.replace('_', ' ').title()} with {payload.interviewer_name.strip()}",
                notify_candidate=False,
            )

    interview = Interview(
        application_id=app_id,
        interview_type=payload.interview_type,
        scheduled_at=payload.scheduled_at.replace(tzinfo=None) if payload.scheduled_at.tzinfo else payload.scheduled_at,
        duration_minutes=payload.duration_minutes,
        interviewer_name=payload.interviewer_name.strip(),
        meeting_link=payload.meeting_link.strip() if payload.meeting_link else None,
        notes=payload.notes.strip() if payload.notes else None,
        status=InterviewStatus.SCHEDULED,
        invitation_sent=payload.send_invitation,
    )
    db.add(interview)
    db.flush()

    if payload.send_invitation:
        _log_interview_email(db, app, interview, action_label="Invitation", sent_by="Admin")

    db.commit()
    db.refresh(interview)
    interview.application = app
    return _serialize_interview(interview)


@router.get("/applications/{app_id}/interviews", response_model=List[InterviewResponse])
def list_application_interviews(app_id: int, db: Session = Depends(get_db)):
    """List all interviews scheduled for a specific application."""
    if not db.query(Application.id).filter(Application.id == app_id).first():
        raise HTTPException(status_code=404, detail="Application not found")
    interviews = (
        db.query(Interview)
        .options(joinedload(Interview.application).joinedload(Application.job))
        .filter(Interview.application_id == app_id)
        .order_by(Interview.scheduled_at.asc())
        .all()
    )
    return [_serialize_interview(iv) for iv in interviews]


@router.get("/interviews", response_model=List[InterviewResponse])
def list_interviews(
    job_id: Optional[int] = None,
    application_id: Optional[int] = None,
    status_filter: Optional[InterviewStatus] = Query(None, alias="status"),
    interview_type: Optional[InterviewType] = None,
    upcoming_only: bool = False,
    limit: int = Query(default=100, ge=1, le=500),
    db: Session = Depends(get_db),
):
    """List interviews across applications with filters for dashboard and scheduling hub."""
    query = (
        db.query(Interview)
        .join(Application, Interview.application_id == Application.id)
        .options(joinedload(Interview.application).joinedload(Application.job))
    )
    if job_id:
        query = query.filter(Application.job_id == job_id)
    if application_id:
        query = query.filter(Interview.application_id == application_id)
    if status_filter:
        query = query.filter(Interview.status == status_filter)
    if interview_type:
        query = query.filter(Interview.interview_type == interview_type)
    if upcoming_only:
        query = query.filter(
            Interview.status == InterviewStatus.SCHEDULED,
            Interview.scheduled_at >= datetime.utcnow(),
        )

    order = Interview.scheduled_at.asc() if upcoming_only else Interview.scheduled_at.desc()
    rows = query.order_by(order).limit(limit).all()
    return [_serialize_interview(iv) for iv in rows]


@router.patch("/interviews/{interview_id}", response_model=InterviewResponse)
def update_interview(interview_id: int, payload: InterviewUpdate, db: Session = Depends(get_db)):
    """Update interview details or status (scheduled/completed/canceled)."""
    interview = (
        db.query(Interview)
        .options(joinedload(Interview.application).joinedload(Application.job))
        .filter(Interview.id == interview_id)
        .first()
    )
    if not interview:
        raise HTTPException(status_code=404, detail="Interview not found")

    update_data = payload.model_dump(exclude_unset=True)
    notify = update_data.pop("notify_candidate", False)
    for field, value in update_data.items():
        if field == "scheduled_at" and value is not None and value.tzinfo:
            value = value.replace(tzinfo=None)
        elif field in ("interviewer_name", "meeting_link", "notes") and isinstance(value, str):
            value = value.strip() or None
        setattr(interview, field, value)

    interview.updated_at = datetime.utcnow()
    if notify and interview.application:
        action_label = "Canceled" if interview.status == InterviewStatus.CANCELED else "Updated"
        _log_interview_email(db, interview.application, interview, action_label=action_label, sent_by="Admin")

    db.commit()
    db.refresh(interview)
    return _serialize_interview(interview)


@router.delete("/interviews/{interview_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_interview(interview_id: int, db: Session = Depends(get_db)):
    """Delete an interview."""
    interview = db.query(Interview).filter(Interview.id == interview_id).first()
    if not interview:
        raise HTTPException(status_code=404, detail="Interview not found")
    db.delete(interview)
    db.commit()


# ============ Note Routes ============

@router.post("/applications/{app_id}/notes", response_model=NoteResponse, status_code=status.HTTP_201_CREATED)
def create_note(app_id: int, note: NoteCreate, db: Session = Depends(get_db)):
    """Add a note to an application."""
    app = db.query(Application).filter(Application.id == app_id).first()
    if not app:
        raise HTTPException(status_code=404, detail="Application not found")

    db_note = Note(
        application_id=app_id,
        content=note.content.strip(),
        is_internal=note.is_internal,
        author="Admin",
    )
    db.add(db_note)
    db.commit()
    db.refresh(db_note)
    return db_note


@router.get("/applications/{app_id}/notes", response_model=List[NoteResponse])
def list_notes(app_id: int, db: Session = Depends(get_db)):
    """List notes for an application."""
    app = db.query(Application).filter(Application.id == app_id).first()
    if not app:
        raise HTTPException(status_code=404, detail="Application not found")
    return db.query(Note).filter(Note.application_id == app_id).order_by(Note.created_at.desc()).all()


@router.patch("/notes/{note_id}", response_model=NoteResponse)
def update_note(note_id: int, note_update: NoteUpdate, db: Session = Depends(get_db)):
    """Update a note."""
    note = db.query(Note).filter(Note.id == note_id).first()
    if not note:
        raise HTTPException(status_code=404, detail="Note not found")

    for field, value in note_update.model_dump(exclude_unset=True).items():
        if field == "content" and value is not None:
            value = value.strip()
        setattr(note, field, value)

    note.updated_at = datetime.utcnow()
    db.commit()
    db.refresh(note)
    return note


@router.delete("/notes/{note_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_note(note_id: int, db: Session = Depends(get_db)):
    """Delete a note."""
    note = db.query(Note).filter(Note.id == note_id).first()
    if not note:
        raise HTTPException(status_code=404, detail="Note not found")
    db.delete(note)
    db.commit()


# ============ Tag Routes ============

@router.post("/tags", response_model=TagResponse, status_code=status.HTTP_201_CREATED)
def create_tag(tag: TagCreate, db: Session = Depends(get_db)):
    """Create a new tag."""
    existing = db.query(Tag).filter(func.lower(Tag.name) == tag.name.strip().lower()).first()
    if existing:
        raise HTTPException(status_code=400, detail="Tag with this name already exists")

    payload = tag.model_dump()
    payload["name"] = payload["name"].strip()
    db_tag = Tag(**payload)
    db.add(db_tag)
    db.commit()
    db.refresh(db_tag)
    return _serialize_tag(db_tag, 0)


@router.get("/tags", response_model=List[TagResponse])
def list_tags(db: Session = Depends(get_db)):
    """List all tags with application counts in one aggregate query."""
    rows = (
        db.query(Tag, func.count(ApplicationTag.id))
        .outerjoin(ApplicationTag, Tag.id == ApplicationTag.tag_id)
        .group_by(Tag.id)
        .order_by(Tag.name)
        .all()
    )
    return [_serialize_tag(tag, count) for tag, count in rows]


@router.get("/tags/{tag_id}", response_model=TagResponse)
def get_tag(tag_id: int, db: Session = Depends(get_db)):
    """Get a single tag by ID."""
    tag = db.query(Tag).filter(Tag.id == tag_id).first()
    if not tag:
        raise HTTPException(status_code=404, detail="Tag not found")
    count = db.query(func.count(ApplicationTag.id)).filter(ApplicationTag.tag_id == tag_id).scalar() or 0
    return _serialize_tag(tag, count)


@router.patch("/tags/{tag_id}", response_model=TagResponse)
@router.put("/tags/{tag_id}", response_model=TagResponse)
def update_tag(tag_id: int, tag_update: TagUpdate, db: Session = Depends(get_db)):
    """Update a tag with duplicate-name protection."""
    tag = db.query(Tag).filter(Tag.id == tag_id).first()
    if not tag:
        raise HTTPException(status_code=404, detail="Tag not found")

    update_data = tag_update.model_dump(exclude_unset=True)
    if "name" in update_data and update_data["name"] is not None:
        new_name = update_data["name"].strip()
        dup = (
            db.query(Tag)
            .filter(func.lower(Tag.name) == new_name.lower(), Tag.id != tag_id)
            .first()
        )
        if dup:
            raise HTTPException(status_code=400, detail="Tag with this name already exists")
        update_data["name"] = new_name

    for field, value in update_data.items():
        setattr(tag, field, value)

    db.commit()
    db.refresh(tag)
    count = db.query(func.count(ApplicationTag.id)).filter(ApplicationTag.tag_id == tag_id).scalar() or 0
    return _serialize_tag(tag, count)


@router.delete("/tags/{tag_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_tag(tag_id: int, db: Session = Depends(get_db)):
    """Delete a tag (removes from all applications)."""
    tag = db.query(Tag).filter(Tag.id == tag_id).first()
    if not tag:
        raise HTTPException(status_code=404, detail="Tag not found")
    db.delete(tag)
    db.commit()


@router.post("/applications/{app_id}/tags/{tag_id}", status_code=status.HTTP_201_CREATED)
def add_tag_to_application(app_id: int, tag_id: int, db: Session = Depends(get_db)):
    """Add a tag to an application."""
    if not db.query(Application.id).filter(Application.id == app_id).first():
        raise HTTPException(status_code=404, detail="Application not found")
    if not db.query(Tag.id).filter(Tag.id == tag_id).first():
        raise HTTPException(status_code=404, detail="Tag not found")

    existing = db.query(ApplicationTag).filter(
        ApplicationTag.application_id == app_id,
        ApplicationTag.tag_id == tag_id,
    ).first()
    if existing:
        raise HTTPException(status_code=400, detail="Application already has this tag")

    db.add(ApplicationTag(application_id=app_id, tag_id=tag_id))
    db.commit()
    return {"message": "Tag added successfully"}


@router.delete("/applications/{app_id}/tags/{tag_id}", status_code=status.HTTP_204_NO_CONTENT)
def remove_tag_from_application(app_id: int, tag_id: int, db: Session = Depends(get_db)):
    """Remove a tag from an application."""
    app_tag = db.query(ApplicationTag).filter(
        ApplicationTag.application_id == app_id,
        ApplicationTag.tag_id == tag_id,
    ).first()
    if not app_tag:
        raise HTTPException(status_code=404, detail="Tag not found on this application")
    db.delete(app_tag)
    db.commit()


# ============ History & Email Log Routes ============

@router.get("/applications/{app_id}/history", response_model=List[StageHistoryResponse])
def get_stage_history(app_id: int, db: Session = Depends(get_db)):
    """Get stage change history for an application."""
    if not db.query(Application.id).filter(Application.id == app_id).first():
        raise HTTPException(status_code=404, detail="Application not found")
    return db.query(StageHistory).filter(StageHistory.application_id == app_id).order_by(StageHistory.changed_at.desc()).all()


@router.get("/emails", response_model=List[EmailLogResponse])
def list_email_logs(
    application_id: Optional[int] = None,
    limit: int = Query(default=100, ge=1, le=500),
    db: Session = Depends(get_db),
):
    """List persisted simulated candidate notification emails."""
    query = db.query(EmailLog)
    if application_id is not None:
        query = query.filter(EmailLog.application_id == application_id)
    return query.order_by(EmailLog.created_at.desc()).limit(limit).all()
