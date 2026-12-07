"""Pydantic schemas for request/response validation."""
from datetime import datetime
from typing import Optional, List
from pydantic import BaseModel, ConfigDict, EmailStr, Field

from app.models.models import ApplicationStage, InterviewStatus, InterviewType, JobType


# ============ Job Schemas ============

class JobBase(BaseModel):
    title: str = Field(..., min_length=1, max_length=255)
    department: str = Field(..., min_length=1, max_length=100)
    job_type: JobType = JobType.OTHER
    description: Optional[str] = None
    requirements: Optional[str] = None
    is_active: bool = True


class JobCreate(JobBase):
    pass


class JobUpdate(BaseModel):
    title: Optional[str] = Field(None, min_length=1, max_length=255)
    department: Optional[str] = Field(None, min_length=1, max_length=100)
    job_type: Optional[JobType] = None
    description: Optional[str] = None
    requirements: Optional[str] = None
    is_active: Optional[bool] = None


class JobResponse(JobBase):
    model_config = ConfigDict(from_attributes=True)

    id: int
    created_at: datetime
    updated_at: datetime
    application_count: int = 0


class JobWithStages(JobResponse):
    stages: List[ApplicationStage] = []
    valid_stages: List[ApplicationStage] = []
    is_custom_pipeline: bool = False


class JobListResponse(BaseModel):
    jobs: List[JobWithStages]
    total: int
    page: int
    page_size: int
    total_pages: int


class JobStageItem(BaseModel):
    stage: ApplicationStage
    is_required: bool = True


class JobStagesUpdate(BaseModel):
    stages: List[JobStageItem] = Field(..., min_length=1)


# ============ Application Schemas ============

class ApplicationBase(BaseModel):
    job_id: int
    name: str = Field(..., min_length=1, max_length=255)
    email: EmailStr
    phone: Optional[str] = Field(None, max_length=50)
    cover_letter: Optional[str] = None
    resume_filename: Optional[str] = None
    resume_path: Optional[str] = None
    source: Optional[str] = "website"


class ApplicationCreate(ApplicationBase):
    pass


class ApplicationUpdate(BaseModel):
    """Editable candidate/admin fields. Stage changes must go through /stage."""
    name: Optional[str] = Field(None, min_length=1, max_length=255)
    email: Optional[EmailStr] = None
    phone: Optional[str] = Field(None, max_length=50)
    cover_letter: Optional[str] = None
    status: Optional[str] = Field(None, pattern="^(active|archived|spam)$")


class ApplicationStageUpdate(BaseModel):
    new_stage: ApplicationStage
    reason: Optional[str] = None
    notify_candidate: bool = True


class ApplicationResponse(ApplicationBase):
    model_config = ConfigDict(from_attributes=True)

    id: int
    current_stage: ApplicationStage
    previous_stage: Optional[ApplicationStage]
    status: str
    applied_at: datetime
    updated_at: datetime
    stage_changed_at: datetime
    job: Optional[JobResponse] = None
    notes_count: int = 0
    interviews_count: int = 0
    tags: List["TagResponse"] = []


class ApplicationDetail(ApplicationResponse):
    model_config = ConfigDict(from_attributes=True)

    notes: List["NoteResponse"] = []
    stage_history: List["StageHistoryResponse"] = []
    email_logs: List["EmailLogResponse"] = []
    interviews: List["InterviewResponse"] = []
    valid_stages: List[ApplicationStage] = []


class ApplicationListResponse(BaseModel):
    applications: List[ApplicationResponse]
    total: int
    page: int
    page_size: int
    total_pages: int


# ============ Bulk Action Schemas ============

class BulkStageUpdate(BaseModel):
    application_ids: List[int] = Field(..., min_length=1, max_length=200)
    new_stage: ApplicationStage
    reason: Optional[str] = None


class BulkStatusUpdate(BaseModel):
    application_ids: List[int] = Field(..., min_length=1, max_length=200)
    status: str = Field(..., pattern="^(active|archived|spam)$")


class BulkTagUpdate(BaseModel):
    application_ids: List[int] = Field(..., min_length=1, max_length=200)
    tag_id: int
    action: str = Field(..., pattern="^(add|remove)$")


# ============ Interview Schemas ============

class InterviewCreate(BaseModel):
    interview_type: InterviewType
    scheduled_at: datetime
    duration_minutes: int = Field(default=45, ge=15, le=480)
    interviewer_name: str = Field(..., min_length=1, max_length=120)
    meeting_link: Optional[str] = Field(None, max_length=500)
    notes: Optional[str] = None
    send_invitation: bool = True
    sync_stage: bool = True


class InterviewUpdate(BaseModel):
    interview_type: Optional[InterviewType] = None
    scheduled_at: Optional[datetime] = None
    duration_minutes: Optional[int] = Field(None, ge=15, le=480)
    interviewer_name: Optional[str] = Field(None, min_length=1, max_length=120)
    meeting_link: Optional[str] = Field(None, max_length=500)
    notes: Optional[str] = None
    status: Optional[InterviewStatus] = None
    notify_candidate: bool = False


class InterviewResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    application_id: int
    interview_type: InterviewType
    scheduled_at: datetime
    duration_minutes: int
    interviewer_name: str
    meeting_link: Optional[str]
    notes: Optional[str]
    status: InterviewStatus
    invitation_sent: bool
    created_at: datetime
    updated_at: datetime
    candidate_name: Optional[str] = None
    candidate_email: Optional[str] = None
    job_id: Optional[int] = None
    job_title: Optional[str] = None
    current_stage: Optional[ApplicationStage] = None


# ============ Note Schemas ============

class NoteBase(BaseModel):
    content: str = Field(..., min_length=1)
    is_internal: bool = True


class NoteCreate(NoteBase):
    pass


class NoteUpdate(BaseModel):
    content: Optional[str] = Field(None, min_length=1)
    is_internal: Optional[bool] = None


class NoteResponse(NoteBase):
    model_config = ConfigDict(from_attributes=True)

    id: int
    application_id: int
    author: str
    created_at: datetime
    updated_at: datetime


# ============ Tag Schemas ============

class TagBase(BaseModel):
    name: str = Field(..., min_length=1, max_length=50)
    color: str = Field(default="#3B82F6", pattern="^#[0-9A-Fa-f]{6}$")
    description: Optional[str] = None


class TagCreate(TagBase):
    pass


class TagUpdate(BaseModel):
    name: Optional[str] = Field(None, min_length=1, max_length=50)
    color: Optional[str] = Field(None, pattern="^#[0-9A-Fa-f]{6}$")
    description: Optional[str] = None


class TagResponse(TagBase):
    model_config = ConfigDict(from_attributes=True)

    id: int
    created_at: datetime
    application_count: int = 0


# ============ Stage History & Email Log Schemas ============

class StageHistoryResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    application_id: int
    from_stage: Optional[ApplicationStage]
    to_stage: ApplicationStage
    changed_by: str
    reason: Optional[str]
    changed_at: datetime


class EmailLogResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    application_id: int
    recipient_email: str
    subject: str
    body: str
    stage_from: Optional[ApplicationStage]
    stage_to: ApplicationStage
    sent_by: str
    created_at: datetime


# ============ Dashboard Stats ============

class DashboardStats(BaseModel):
    total_applications: int
    active_jobs: int = 0
    by_stage: dict
    by_job: List[dict]
    by_status: dict
    recent_applications: int
    avg_time_to_hire: Optional[float] = None
    emails_logged: int = 0
    upcoming_interviews_count: int = 0


ApplicationResponse.model_rebuild()
ApplicationDetail.model_rebuild()
