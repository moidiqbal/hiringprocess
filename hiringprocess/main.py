from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from uuid import uuid4
from fastapi import Depends, FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel, EmailStr, Field as PydanticField
from pypdf import PdfReader
from sqlmodel import Session, select
from docx import Document as DocxDocument
from .agents import hiring_agent
from .config import settings
from .connectors import connectors
from .db import init_db, session_scope
from .models import (Application, ApplicationStatus, AuditEvent, Candidate,
                     CandidateDocument, Interview, Job, JobStatus)

ROOT = Path(__file__).parent
UPLOAD_ROOT = ROOT.parent / "uploads"
MAX_UPLOAD_BYTES = 10 * 1024 * 1024


@asynccontextmanager
async def lifespan(_: FastAPI):
    init_db()
    yield


app = FastAPI(title=settings.app_name, version="0.1.0", lifespan=lifespan)
app.mount("/static", StaticFiles(directory=ROOT / "static"), name="static")
templates = Jinja2Templates(directory=ROOT / "templates")


class JobInput(BaseModel):
    title: str
    department: str = ""
    location: str = ""
    description: str
    requirements: list[str] = PydanticField(default_factory=list)
    required_documents: list[str] = ["Resume"]
    interview_plan: list[dict[str, Any]] = PydanticField(default_factory=lambda: [
        {"name": "Recruiter screen", "duration_minutes": 30,
         "questions": ["Walk me through the experience most relevant to this role.",
                       "Tell me about a challenging project and how you handled it."]}
    ])


class ApplyInput(BaseModel):
    name: str
    email: EmailStr
    phone: str = ""
    resume_text: str = ""
    documents: list[dict[str, str]] = PydanticField(default_factory=list)


class InterviewCreate(BaseModel):
    stage: str | None = None
    scheduled_at: datetime | None = None
    confirm_calendar_booking: bool = False


class AnswerInput(BaseModel):
    answer: str = PydanticField(min_length=1, max_length=12000)


class StatusInput(BaseModel):
    status: ApplicationStatus


class InterviewReviewInput(BaseModel):
    scores: dict[str, int]
    notes: str = ""


def calendar_tool_arguments(tool: dict[str, Any], *, title: str, start: datetime,
                           duration_minutes: int, candidate_email: str,
                           description: str) -> tuple[dict[str, Any], list[str]]:
    """Map interview details to the connected calendar tool's declared schema.

    MCP tools use provider-specific names and shapes. Only declared properties are
    sent; a tool with unsupported required inputs is reported for configuration.
    """
    schema = tool.get("input_schema") or {}
    properties = schema.get("properties") or {}
    required = set(schema.get("required") or [])
    start_utc = start if start.tzinfo else start.replace(tzinfo=timezone.utc)
    start_iso = start_utc.isoformat()
    end_iso = (start_utc + timedelta(minutes=duration_minutes)).isoformat()
    normalized = {name: "".join(ch for ch in name.casefold() if ch.isalnum()): name
                  for name in properties}
    args: dict[str, Any] = {}
    mapped: set[str] = set()
    for key, original in normalized.items():
        prop = properties[original]
        kind = prop.get("type")
        if key in {"summary", "subject", "title", "eventtitle"}:
            args[original] = title
        elif key in {"description", "body", "bodycontent", "notes"}:
            args[original] = description
        elif key in {"start", "starttime", "startdatetime", "startdate", "datetime"}:
            args[original] = ({"dateTime": start_iso, "timeZone": str(start_utc.tzinfo)}
                              if kind == "object" else start_iso)
        elif key in {"end", "endtime", "enddatetime", "enddate"}:
            args[original] = ({"dateTime": end_iso, "timeZone": str(start_utc.tzinfo)}
                              if kind == "object" else end_iso)
        elif key in {"duration", "durationminutes", "lengthminutes"}:
            args[original] = duration_minutes
        elif key in {"attendees", "participants", "emails", "attendeeemails"}:
            item_schema = (prop.get("items") or {}).get("properties") or {}
            attendee = {"email": candidate_email} if "email" in item_schema else candidate_email
            args[original] = [attendee]
        elif key in {"attendeeemail", "candidateemail", "email"}:
            args[original] = candidate_email
        elif key in {"timezone", "timezoneid"}:
            args[original] = str(start_utc.tzinfo)
        else:
            continue
        mapped.add(original)
    missing = sorted(required - mapped)
    return args, missing


def audit(session: Session, entity_type: str, entity_id: int, action: str,
          actor: str = "system", details: dict[str, Any] | None = None) -> None:
    session.add(AuditEvent(entity_type=entity_type, entity_id=entity_id,
                           action=action, actor=actor, details=details or {}))


@app.get("/", response_class=HTMLResponse)
def home(request: Request, session: Session = Depends(session_scope)):
    jobs = session.exec(select(Job).order_by(Job.created_at.desc())).all()
    applications = session.exec(select(Application).order_by(Application.created_at.desc())).all()
    candidates = {candidate.id: candidate for candidate in session.exec(select(Candidate)).all()}
    return templates.TemplateResponse(request, "dashboard.html", {
        "jobs": jobs, "applications": applications, "candidates": candidates,
    })


@app.get("/api/health")
def health():
    return {"status": "ok", "app": settings.app_name}


@app.get("/api/jobs")
def list_jobs(session: Session = Depends(session_scope)):
    return session.exec(select(Job).order_by(Job.created_at.desc())).all()


@app.post("/api/jobs", status_code=201)
def create_job(payload: JobInput, session: Session = Depends(session_scope)):
    job = Job(**payload.model_dump())
    session.add(job)
    session.commit()
    session.refresh(job)
    audit(session, "job", job.id, "created", actor="recruiter")
    session.commit()
    return job


@app.post("/api/jobs/{job_id}/publish")
def publish_job(job_id: int, session: Session = Depends(session_scope)):
    job = session.get(Job, job_id)
    if not job:
        raise HTTPException(404, "Job not found")
    job.status = JobStatus.PUBLISHED
    job.published_at = datetime.now(timezone.utc)
    session.add(job)
    audit(session, "job", job.id, "published", actor="recruiter")
    session.commit()
    return {"job": job, "application_url": f"/apply/{job.id}"}


@app.get("/api/jobs/{job_id}/applications")
def list_applications(job_id: int, session: Session = Depends(session_scope)):
    return session.exec(select(Application).where(Application.job_id == job_id)
                        .order_by(Application.created_at.desc())).all()


@app.get("/api/applications/{application_id}")
def get_application(application_id: int, session: Session = Depends(session_scope)):
    application = session.get(Application, application_id)
    if not application:
        raise HTTPException(404, "Application not found")
    candidate = session.get(Candidate, application.candidate_id)
    documents = session.exec(select(CandidateDocument).where(
        CandidateDocument.application_id == application.id)).all()
    interviews = session.exec(select(Interview).where(
        Interview.application_id == application.id)).all()
    return {"application": application, "candidate": candidate,
            "documents": documents, "interviews": interviews}


@app.get("/applications/{application_id}", response_class=HTMLResponse)
def application_page(application_id: int, request: Request, session: Session = Depends(session_scope)):
    application = session.get(Application, application_id)
    if not application:
        raise HTTPException(404, "Application not found")
    candidate = session.get(Candidate, application.candidate_id)
    job = session.get(Job, application.job_id)
    documents = session.exec(select(CandidateDocument).where(
        CandidateDocument.application_id == application_id)).all()
    interviews = session.exec(select(Interview).where(
        Interview.application_id == application_id).order_by(Interview.created_at.desc())).all()
    return templates.TemplateResponse(request, "application.html", {
        "application": application, "candidate": candidate, "job": job,
        "documents": documents, "interviews": interviews,
    })


@app.post("/api/interviews/{interview_id}/review")
def review_interview(interview_id: int, payload: InterviewReviewInput,
                     session: Session = Depends(session_scope)):
    interview = session.get(Interview, interview_id)
    if not interview or interview.status != "awaiting_recruiter_review":
        raise HTTPException(404, "Interview awaiting review not found")
    if any(score < 1 or score > 5 for score in payload.scores.values()):
        raise HTTPException(422, "Score values must be between 1 and 5")
    interview.scorecard = {"status": "recruiter_reviewed", "scores": payload.scores,
                           "notes": payload.notes, "reviewed_at": datetime.now(timezone.utc).isoformat()}
    interview.status = "reviewed"
    session.add(interview)
    audit(session, "interview", interview.id, "scorecard_reviewed", actor="recruiter",
          details={"score_count": len(payload.scores)})
    session.commit()
    return {"interview_id": interview.id, "status": interview.status, "scorecard": interview.scorecard}


@app.patch("/api/applications/{application_id}/status")
def update_application_status(application_id: int, payload: StatusInput,
                              session: Session = Depends(session_scope)):
    application = session.get(Application, application_id)
    if not application:
        raise HTTPException(404, "Application not found")
    application.status = payload.status
    session.add(application)
    audit(session, "application", application.id, "status_changed", actor="recruiter",
          details={"status": payload.status.value})
    session.commit()
    return {"application_id": application.id, "status": application.status}


@app.post("/api/jobs/{job_id}/apply", status_code=201)
def apply(job_id: int, payload: ApplyInput, session: Session = Depends(session_scope)):
    job = session.get(Job, job_id)
    if not job or job.status != JobStatus.PUBLISHED:
        raise HTTPException(404, "Published job not found")
    candidate = session.exec(select(Candidate).where(Candidate.email == str(payload.email))).first()
    if candidate is None:
        candidate = Candidate(name=payload.name, email=str(payload.email), phone=payload.phone)
    else:
        candidate.name, candidate.phone = payload.name, payload.phone
    session.add(candidate)
    session.commit()
    session.refresh(candidate)
    application = Application(job_id=job.id, candidate_id=candidate.id,
                              resume_text=payload.resume_text)
    session.add(application)
    session.commit()
    session.refresh(application)
    for document in payload.documents:
        session.add(CandidateDocument(application_id=application.id, **document))
    audit(session, "application", application.id, "submitted", details={"job_id": job.id})
    session.commit()
    return {"application_id": application.id, "status": application.status,
            "required_documents": job.required_documents}


@app.post("/api/applications/{application_id}/documents", status_code=201)
async def upload_document(application_id: int, kind: str = Form(...),
                          file: UploadFile = File(...), session: Session = Depends(session_scope)):
    application = session.get(Application, application_id)
    if not application:
        raise HTTPException(404, "Application not found")
    if not kind.strip() or len(kind) > 120:
        raise HTTPException(422, "Document type is invalid")
    content = await file.read(MAX_UPLOAD_BYTES + 1)
    if len(content) > MAX_UPLOAD_BYTES:
        raise HTTPException(413, "Documents must be 10 MB or smaller")
    suffix = Path(file.filename or "document").suffix[:12]
    if suffix.casefold() not in {".pdf", ".docx", ".txt"}:
        raise HTTPException(415, "Upload a PDF, DOCX, or TXT file")
    UPLOAD_ROOT.mkdir(parents=True, exist_ok=True)
    destination = UPLOAD_ROOT / f"{uuid4().hex}{suffix}"
    destination.write_bytes(content)
    if kind.strip().casefold() in {"resume", "cv"}:
        try:
            if suffix.casefold() == ".pdf":
                extracted_text = "\n".join(page.extract_text() or "" for page in PdfReader(destination).pages)
            elif suffix.casefold() == ".docx":
                extracted_text = "\n".join(paragraph.text for paragraph in DocxDocument(destination).paragraphs)
            else:
                extracted_text = content.decode("utf-8", errors="replace")
            application.resume_text = extracted_text[:200_000]
        except Exception as exc:
            destination.unlink(missing_ok=True)
            raise HTTPException(422, "Could not read the resume. Upload a text-based PDF, DOCX, or TXT.") from exc
    document = CandidateDocument(application_id=application.id, kind=kind.strip(),
                                 filename=file.filename or "document",
                                 content_type=file.content_type or "application/octet-stream",
                                 storage_uri=str(destination))
    session.add(document)
    audit(session, "application", application.id, "document_uploaded",
          details={"kind": kind.strip(), "size_bytes": len(content)})
    session.commit()
    session.refresh(document)
    return {"id": document.id, "kind": document.kind, "filename": document.filename}


@app.post("/api/applications/{application_id}/screen")
async def screen_application(application_id: int, session: Session = Depends(session_scope)):
    application = session.get(Application, application_id)
    if not application:
        raise HTTPException(404, "Application not found")
    job = session.get(Job, application.job_id)
    documents = session.exec(select(CandidateDocument).where(
        CandidateDocument.application_id == application.id)).all()
    application.screening = await hiring_agent.assess_application(
        job.requirements, application.resume_text, job.required_documents, [doc.kind for doc in documents])
    missing = application.screening["missing_documents"]
    application.status = ApplicationStatus.NEEDS_DOCUMENTS if missing else ApplicationStatus.READY_FOR_REVIEW
    session.add(application)
    audit(session, "application", application.id, "screened",
          details={"missing_document_count": len(missing), "decision": "human_review_required"})
    session.commit()
    return {"application_id": application.id, "status": application.status,
            "screening": application.screening}


@app.post("/api/applications/{application_id}/interviews", status_code=201)
async def create_interview(application_id: int, payload: InterviewCreate,
                           request: Request, session: Session = Depends(session_scope)):
    application = session.get(Application, application_id)
    if not application:
        raise HTTPException(404, "Application not found")
    job = session.get(Job, application.job_id)
    stage_data = next((stage for stage in job.interview_plan
                       if not payload.stage or stage.get("name") == payload.stage), None)
    if not stage_data:
        raise HTTPException(422, "No matching interview stage is configured for this job")
    interview = Interview(application_id=application.id, stage=stage_data["name"],
                          scheduled_at=payload.scheduled_at, status="scheduled" if payload.scheduled_at else "pending")
    candidate_interview_url = f"{str(request.base_url).rstrip('/')}/interview/{interview.access_token}"
    calendar_status = "not_requested"
    if payload.scheduled_at and payload.confirm_calendar_booking:
        # Calendar booking is an external side effect and runs only after recruiter confirmation.
        tools = await connectors.discover()
        calendar_tool = next((tool for tool in tools
                              if "calendar" in f"{tool.get('server', '')} {tool.get('name', '')} {tool.get('description', '')}".casefold()
                              and any(term in f"{tool.get('name', '')} {tool.get('description', '')}".casefold()
                                      for term in ("create", "event", "book"))), None)
        if calendar_tool:
            candidate = session.get(Candidate, application.candidate_id)
            args, missing = calendar_tool_arguments(
                calendar_tool, title=f"{job.title} interview: application {application.id}",
                start=payload.scheduled_at,
                duration_minutes=int(stage_data.get("duration_minutes", 30)),
                candidate_email=candidate.email,
                description=f"Interview stage: {stage_data['name']}\nCandidate interview link: {candidate_interview_url}")
            if missing:
                calendar_status = "needs_configuration"
            else:
                result = await connectors.call(calendar_tool["server"], calendar_tool["name"], args)
                calendar_status = "created"
                if isinstance(result, dict):
                    interview.calendar_event_id = str(result.get("id") or result.get("event_id") or "")
        else:
            calendar_status = "not_configured"
    session.add(interview)
    application.status = ApplicationStatus.INTERVIEW
    audit(session, "application", application.id, "interview_created", actor="recruiter",
          details={"stage": interview.stage, "calendar_confirmed": payload.confirm_calendar_booking})
    session.commit()
    session.refresh(interview)
    return {"interview": interview, "calendar_status": calendar_status,
            "candidate_interview_url": candidate_interview_url}


@app.get("/interview/{access_token}", response_class=HTMLResponse)
def candidate_interview(access_token: str, request: Request, session: Session = Depends(session_scope)):
    interview = session.exec(select(Interview).where(Interview.access_token == access_token)).first()
    if not interview:
        raise HTTPException(404, "Interview link not found")
    application = session.get(Application, interview.application_id)
    job = session.get(Job, application.job_id)
    return templates.TemplateResponse(request, "interview.html", {
        "interview": interview, "job": job,
    })


@app.post("/api/public/interviews/{access_token}/start")
def start_candidate_interview(access_token: str, session: Session = Depends(session_scope)):
    interview = session.exec(select(Interview).where(Interview.access_token == access_token)).first()
    if not interview:
        raise HTTPException(404, "Interview link not found")
    if interview.status not in {"scheduled", "pending", "in_progress"}:
        raise HTTPException(409, "This interview is no longer active")
    application = session.get(Application, interview.application_id)
    job = session.get(Job, application.job_id)
    stage_plan = [stage for stage in job.interview_plan if stage.get("name") == interview.stage]
    interview.status = "in_progress"
    if not interview.transcript:
        interview.transcript = [{"role": "assistant", "kind": "planned",
                                 "content": hiring_agent.next_interview_question(stage_plan, [])}]
    session.add(interview)
    audit(session, "interview", interview.id, "candidate_session_started")
    session.commit()
    return {"question": interview.transcript[-1]["content"], "transcript": interview.transcript}


@app.post("/api/public/interviews/{access_token}/answer")
async def submit_candidate_answer(access_token: str, payload: AnswerInput,
                                  session: Session = Depends(session_scope)):
    interview = session.exec(select(Interview).where(Interview.access_token == access_token)).first()
    if not interview or interview.status != "in_progress":
        raise HTTPException(404, "Active interview link not found")
    application = session.get(Application, interview.application_id)
    job = session.get(Job, application.job_id)
    stage_plan = [stage for stage in job.interview_plan if stage.get("name") == interview.stage]
    previous_question = next((turn for turn in reversed(interview.transcript)
                              if turn.get("role") == "assistant"), {})
    transcript = [*interview.transcript, {"role": "user", "content": payload.answer}]
    next_question = hiring_agent.next_interview_question(stage_plan, transcript)
    asked = sum(turn.get("role") == "assistant" and turn.get("kind") != "follow_up"
                for turn in transcript)
    total = sum(len(stage.get("questions", [])) for stage in stage_plan)
    complete = asked >= total
    if not complete:
        question_kind = "planned"
        if previous_question.get("kind", "planned") != "follow_up":
            follow_up = await hiring_agent.adapt_follow_up(job.title, stage_plan, transcript, next_question)
            if follow_up and follow_up != next_question:
                next_question = follow_up
                question_kind = "follow_up"
        transcript.append({"role": "assistant", "kind": question_kind, "content": next_question})
    else:
        interview.status = "awaiting_recruiter_review"
        interview.scorecard = {"status": "recruiter_review_required",
                               "rubric": ["role_relevant_evidence", "communication", "problem_solving"],
                               "note": "Review candidate answers and record an independent assessment."}
    interview.transcript = transcript
    session.add(interview)
    audit(session, "interview", interview.id, "candidate_answer_recorded", details={"complete": complete})
    session.commit()
    return {"complete": complete, "next_question": None if complete else next_question,
            "scorecard": interview.scorecard if complete else None}


@app.get("/api/integrations/tools")
async def list_integration_tools():
    return {"tools": await connectors.discover()}


@app.get("/api/jobs/{job_id}/audit")
def get_job_audit(job_id: int, session: Session = Depends(session_scope)):
    job = session.get(Job, job_id)
    if not job:
        raise HTTPException(404, "Job not found")
    applications = session.exec(select(Application).where(Application.job_id == job_id)).all()
    events = session.exec(select(AuditEvent).where(
        AuditEvent.entity_type == "application",
        AuditEvent.entity_id.in_([item.id for item in applications] or [-1]),
    ).order_by(AuditEvent.created_at)).all()
    return {
        "job_id": job.id,
        "criteria": job.requirements,
        "application_count": len(applications),
        "stage_counts": {status.value: sum(item.status == status for item in applications)
                         for status in ApplicationStatus},
        "event_log": events,
        "fairness_note": "Protected traits are not used for screening. This log supports process review; it is not a legal compliance certification or a disparate-impact analysis.",
    }


@app.get("/apply/{job_id}", response_class=HTMLResponse)
def public_application_form(job_id: int, request: Request, session: Session = Depends(session_scope)):
    job = session.get(Job, job_id)
    if not job or job.status != JobStatus.PUBLISHED:
        raise HTTPException(404, "Published job not found")
    return templates.TemplateResponse(request, "apply.html", {"job": job})
