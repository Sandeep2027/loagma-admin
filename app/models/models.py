"""SQLAlchemy models for the job applications admin system."""
import enum
from datetime import datetime
from typing import List

from sqlalchemy import (
    Boolean, Column, Integer, String, Text, DateTime, ForeignKey, Enum, Index, UniqueConstraint
)
from sqlalchemy.orm import relationship, validates

from app.database.database import Base


class ApplicationStage(str, enum.Enum):
    """Hiring pipeline stages - configurable per job type."""
    APPLIED = "applied"
    SCREENING = "screening"
    PHONE_INTERVIEW = "phone_interview"
    TECHNICAL_INTERVIEW = "technical_interview"
    ONSITE_INTERVIEW = "onsite_interview"
    HR_INTERVIEW = "hr_interview"
    OFFER = "offer"
    HIRED = "hired"
    REJECTED = "rejected"
    WITHDRAWN = "withdrawn"


class InterviewType(str, enum.Enum):
    """Supported interview types."""
    PHONE_INTERVIEW = "phone_interview"
    TECHNICAL_INTERVIEW = "technical_interview"
    ONSITE_INTERVIEW = "onsite_interview"
    HR_INTERVIEW = "hr_interview"


class InterviewStatus(str, enum.Enum):
    """Lifecycle states for a scheduled interview."""
    SCHEDULED = "scheduled"
    COMPLETED = "completed"
    CANCELED = "canceled"


TERMINAL_STAGES = (ApplicationStage.REJECTED, ApplicationStage.WITHDRAWN)


class JobType(str, enum.Enum):
    """Job categories with different stage flows."""
    SOFTWARE = "software"
    SALES = "sales"
    MARKETING = "marketing"
    DESIGN = "design"
    OPERATIONS = "operations"
    HR = "hr"
    FINANCE = "finance"
    PRODUCT = "product"
    DATA = "data"
    DEVOPS = "devops"
    SECURITY = "security"
    QA = "qa"
    SUPPORT = "support"
    OTHER = "other"


_STANDARD_FLOW = [
    ApplicationStage.APPLIED,
    ApplicationStage.SCREENING,
    ApplicationStage.PHONE_INTERVIEW,
    ApplicationStage.ONSITE_INTERVIEW,
    ApplicationStage.HR_INTERVIEW,
    ApplicationStage.OFFER,
    ApplicationStage.HIRED,
]

_TECHNICAL_FLOW = [
    ApplicationStage.APPLIED,
    ApplicationStage.SCREENING,
    ApplicationStage.PHONE_INTERVIEW,
    ApplicationStage.TECHNICAL_INTERVIEW,
    ApplicationStage.ONSITE_INTERVIEW,
    ApplicationStage.HR_INTERVIEW,
    ApplicationStage.OFFER,
    ApplicationStage.HIRED,
]

# Default stage flows per job type
STAGE_FLOWS = {
    JobType.SOFTWARE: list(_TECHNICAL_FLOW),
    JobType.DATA: list(_TECHNICAL_FLOW),
    JobType.DEVOPS: list(_TECHNICAL_FLOW),
    JobType.SECURITY: list(_TECHNICAL_FLOW),
    JobType.QA: list(_TECHNICAL_FLOW),
    JobType.DESIGN: list(_TECHNICAL_FLOW),
    JobType.PRODUCT: list(_TECHNICAL_FLOW),
    JobType.SALES: list(_STANDARD_FLOW),
    JobType.MARKETING: list(_STANDARD_FLOW),
    JobType.OPERATIONS: list(_STANDARD_FLOW),
    JobType.HR: list(_STANDARD_FLOW),
    JobType.FINANCE: list(_STANDARD_FLOW),
    JobType.SUPPORT: list(_STANDARD_FLOW),
    JobType.OTHER: list(_STANDARD_FLOW),
}


class Job(Base):
    """Job posting model."""
    __tablename__ = "jobs"

    id = Column(Integer, primary_key=True, index=True)
    title = Column(String(255), nullable=False, index=True)
    department = Column(String(100), nullable=False)
    job_type = Column(Enum(JobType), default=JobType.OTHER, nullable=False, index=True)
    description = Column(Text, nullable=True)
    requirements = Column(Text, nullable=True)
    is_active = Column(Boolean, default=True, nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False)

    applications = relationship("Application", back_populates="job", cascade="all, delete-orphan")
    stage_configs = relationship(
        "JobStageConfig",
        back_populates="job",
        cascade="all, delete-orphan",
        order_by="JobStageConfig.order",
    )

    def __repr__(self):
        return f"<Job(id={self.id}, title='{self.title}', type='{self.job_type}')>"

    def get_stage_flow(self) -> List[ApplicationStage]:
        """Get custom stage flow if configured for this job, else default flow for its job_type."""
        if self.stage_configs:
            return [cfg.stage for cfg in sorted(self.stage_configs, key=lambda c: c.order)]
        return list(STAGE_FLOWS.get(self.job_type, STAGE_FLOWS[JobType.OTHER]))

    def get_valid_stages(self) -> List[ApplicationStage]:
        """Get pipeline stages plus terminal stages (rejected, withdrawn)."""
        flow = self.get_stage_flow()
        for terminal in TERMINAL_STAGES:
            if terminal not in flow:
                flow.append(terminal)
        return flow


class JobStageConfig(Base):
    """Custom stage configuration per job (overrides default STAGE_FLOWS)."""
    __tablename__ = "job_stage_configs"

    id = Column(Integer, primary_key=True, index=True)
    job_id = Column(Integer, ForeignKey("jobs.id", ondelete="CASCADE"), nullable=False)
    stage = Column(Enum(ApplicationStage), nullable=False)
    order = Column(Integer, nullable=False)
    is_required = Column(Boolean, default=True, nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)

    job = relationship("Job", back_populates="stage_configs")

    __table_args__ = (
        UniqueConstraint("job_id", "stage", name="uq_job_stage"),
        Index("ix_job_stage_order", "job_id", "order"),
    )


class Application(Base):
    """Job application model - maps to public form fields."""
    __tablename__ = "applications"

    id = Column(Integer, primary_key=True, index=True)
    job_id = Column(Integer, ForeignKey("jobs.id", ondelete="CASCADE"), nullable=False, index=True)

    # Public form fields
    name = Column(String(255), nullable=False, index=True)
    email = Column(String(255), nullable=False, index=True)
    phone = Column(String(50), nullable=True)
    resume_filename = Column(String(500), nullable=True)
    resume_path = Column(String(500), nullable=True)
    cover_letter = Column(Text, nullable=True)

    # Admin fields
    current_stage = Column(Enum(ApplicationStage), default=ApplicationStage.APPLIED, nullable=False, index=True)
    previous_stage = Column(Enum(ApplicationStage), nullable=True)
    status = Column(String(50), default="active", nullable=False)  # active, archived, spam
    source = Column(String(100), default="website", nullable=True)

    # Metadata
    applied_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False)
    stage_changed_at = Column(DateTime, default=datetime.utcnow, nullable=False)

    job = relationship("Job", back_populates="applications")
    notes = relationship("Note", back_populates="application", cascade="all, delete-orphan", order_by="Note.created_at.desc()")
    tags = relationship("ApplicationTag", back_populates="application", cascade="all, delete-orphan")
    stage_history = relationship("StageHistory", back_populates="application", cascade="all, delete-orphan", order_by="StageHistory.changed_at.desc()")
    email_logs = relationship("EmailLog", back_populates="application", cascade="all, delete-orphan", order_by="EmailLog.created_at.desc()")
    interviews = relationship("Interview", back_populates="application", cascade="all, delete-orphan", order_by="Interview.scheduled_at.asc()")

    __table_args__ = (
        Index("ix_application_job_stage", "job_id", "current_stage"),
        Index("ix_application_email_job", "email", "job_id"),
        Index("ix_application_status_stage", "status", "current_stage"),
    )

    def __repr__(self):
        return f"<Application(id={self.id}, name='{self.name}', email='{self.email}', stage='{self.current_stage}')>"

    @validates("email")
    def validate_email(self, key, email):
        if email and "@" not in email:
            raise ValueError("Invalid email format")
        return email.lower().strip() if email else email


class Note(Base):
    """Internal or candidate-facing notes on applications."""
    __tablename__ = "notes"

    id = Column(Integer, primary_key=True, index=True)
    application_id = Column(Integer, ForeignKey("applications.id", ondelete="CASCADE"), nullable=False, index=True)
    content = Column(Text, nullable=False)
    author = Column(String(100), default="Admin", nullable=False)
    is_internal = Column(Boolean, default=True, nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False)

    application = relationship("Application", back_populates="notes")

    def __repr__(self):
        return f"<Note(id={self.id}, application_id={self.application_id}, author='{self.author}')>"


class Tag(Base):
    """Tags for categorizing applications."""
    __tablename__ = "tags"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(50), unique=True, nullable=False, index=True)
    color = Column(String(7), default="#3B82F6", nullable=False)
    description = Column(Text, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)

    applications = relationship("ApplicationTag", back_populates="tag", cascade="all, delete-orphan")

    def __repr__(self):
        return f"<Tag(id={self.id}, name='{self.name}', color='{self.color}')>"


class ApplicationTag(Base):
    """Many-to-many relationship between applications and tags."""
    __tablename__ = "application_tags"

    id = Column(Integer, primary_key=True, index=True)
    application_id = Column(Integer, ForeignKey("applications.id", ondelete="CASCADE"), nullable=False, index=True)
    tag_id = Column(Integer, ForeignKey("tags.id", ondelete="CASCADE"), nullable=False, index=True)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)

    application = relationship("Application", back_populates="tags")
    tag = relationship("Tag", back_populates="applications")

    __table_args__ = (
        UniqueConstraint("application_id", "tag_id", name="uq_application_tag"),
    )


class StageHistory(Base):
    """Audit trail for stage changes."""
    __tablename__ = "stage_history"

    id = Column(Integer, primary_key=True, index=True)
    application_id = Column(Integer, ForeignKey("applications.id", ondelete="CASCADE"), nullable=False, index=True)
    from_stage = Column(Enum(ApplicationStage), nullable=True)
    to_stage = Column(Enum(ApplicationStage), nullable=False)
    changed_by = Column(String(100), default="Admin", nullable=False)
    reason = Column(Text, nullable=True)
    changed_at = Column(DateTime, default=datetime.utcnow, nullable=False)

    application = relationship("Application", back_populates="stage_history")

    def __repr__(self):
        return f"<StageHistory(id={self.id}, application_id={self.application_id}, {self.from_stage} -> {self.to_stage})>"


class EmailLog(Base):
    """Persisted log of simulated candidate notifications."""
    __tablename__ = "email_logs"

    id = Column(Integer, primary_key=True, index=True)
    application_id = Column(Integer, ForeignKey("applications.id", ondelete="CASCADE"), nullable=False, index=True)
    recipient_email = Column(String(255), nullable=False, index=True)
    subject = Column(String(255), nullable=False)
    body = Column(Text, nullable=False)
    stage_from = Column(Enum(ApplicationStage), nullable=True)
    stage_to = Column(Enum(ApplicationStage), nullable=False)
    sent_by = Column(String(100), default="System", nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)

    application = relationship("Application", back_populates="email_logs")


class Interview(Base):
    """Scheduled interviews and timeline entries per application."""
    __tablename__ = "interviews"

    id = Column(Integer, primary_key=True, index=True)
    application_id = Column(Integer, ForeignKey("applications.id", ondelete="CASCADE"), nullable=False, index=True)
    interview_type = Column(Enum(InterviewType), nullable=False, index=True)
    scheduled_at = Column(DateTime, nullable=False, index=True)
    duration_minutes = Column(Integer, default=45, nullable=False)
    interviewer_name = Column(String(120), nullable=False)
    meeting_link = Column(String(500), nullable=True)
    notes = Column(Text, nullable=True)
    status = Column(Enum(InterviewStatus), default=InterviewStatus.SCHEDULED, nullable=False, index=True)
    invitation_sent = Column(Boolean, default=True, nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False)

    application = relationship("Application", back_populates="interviews")

    __table_args__ = (
        Index("ix_interview_status_time", "status", "scheduled_at"),
    )
