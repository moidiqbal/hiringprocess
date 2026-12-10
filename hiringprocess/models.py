from datetime import datetime, timezone
import secrets
from enum import StrEnum
from typing import Any
from sqlmodel import Field, SQLModel, Column, JSON


def now_utc() -> datetime:
    return datetime.now(timezone.utc)


class JobStatus(StrEnum):
    DRAFT = "draft"
    PUBLISHED = "published"
    CLOSED = "closed"


class ApplicationStatus(StrEnum):
    NEW = "new"
    NEEDS_DOCUMENTS = "needs_documents"
    READY_FOR_REVIEW = "ready_for_review"
    INTERVIEW = "interview"
    OFFER = "offer"
    HIRED = "hired"
    REJECTED = "rejected"


class Job(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    title: str
    department: str = ""
    location: str = ""
    description: str
    requirements: list[str] = Field(default_factory=list, sa_column=Column(JSON))
    required_documents: list[str] = Field(default_factory=list, sa_column=Column(JSON))
    interview_plan: list[dict[str, Any]] = Field(default_factory=list, sa_column=Column(JSON))
    status: JobStatus = JobStatus.DRAFT
    created_at: datetime = Field(default_factory=now_utc)
    published_at: datetime | None = None


class Candidate(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    name: str
    email: str
    phone: str = ""
    created_at: datetime = Field(default_factory=now_utc)


class Application(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    job_id: int = Field(foreign_key="job.id", index=True)
    candidate_id: int = Field(foreign_key="candidate.id", index=True)
    resume_text: str = ""
    status: ApplicationStatus = ApplicationStatus.NEW
    screening: dict[str, Any] = Field(default_factory=dict, sa_column=Column(JSON))
    created_at: datetime = Field(default_factory=now_utc)


class CandidateDocument(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    application_id: int = Field(foreign_key="application.id", index=True)
    kind: str
    filename: str
    content_type: str = "application/octet-stream"
    storage_uri: str = ""
    uploaded_at: datetime = Field(default_factory=now_utc)


class Interview(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    access_token: str = Field(default_factory=lambda: secrets.token_urlsafe(32), unique=True, index=True)
    application_id: int = Field(foreign_key="application.id", index=True)
    stage: str
    scheduled_at: datetime | None = None
    calendar_event_id: str = ""
    status: str = "pending"
    transcript: list[dict[str, str]] = Field(default_factory=list, sa_column=Column(JSON))
    scorecard: dict[str, Any] = Field(default_factory=dict, sa_column=Column(JSON))
    created_at: datetime = Field(default_factory=now_utc)


class AuditEvent(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    entity_type: str
    entity_id: int
    action: str
    actor: str = "system"
    details: dict[str, Any] = Field(default_factory=dict, sa_column=Column(JSON))
    created_at: datetime = Field(default_factory=now_utc)
