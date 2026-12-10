"""System, Metadata, Live Diagnostics Logs & Demo Seeder Router."""

from typing import Optional

from fastapi import APIRouter, Query
from sqlalchemy.engine import make_url

from src.api.dependencies import (
    AppServiceDep,
    CurrentUserDep,
    DbSessionDep,
    InterviewServiceDep,
)
from src.core.config import get_database_url
from src.models.application import (
    ApplicationStatus,
    InterviewMode,
    InterviewOutcome,
    InterviewRound,
    InterviewStatus,
    JobType,
)
from src.models.schemas import (
    DeleteResponse,
    HealthResponse,
    LogsResponse,
    MetadataResponse,
)
from src.storage.database import ApplicationORM
from src.utils.date_utils import get_current_date
from src.utils.logger import get_active_log_file, get_logger, get_recent_logs

logger = get_logger("api.system")
router = APIRouter()


@router.get("/health", response_model=HealthResponse, tags=["System"])
def health_check(db: DbSessionDep):
    """Public health check endpoint confirming backend availability and database readiness."""
    total_apps = db.query(ApplicationORM).count()
    masked_db_url = make_url(get_database_url()).render_as_string(hide_password=True)
    return HealthResponse(
        status="online",
        service="JobTrack Pro API",
        version="2.2.0",
        storage_dir=masked_db_url,
        log_file=get_active_log_file(),
        applications_loaded=total_apps,
    )


@router.get("/meta", response_model=MetadataResponse, tags=["System"])
def get_metadata():
    """Return standard domain enum dropdown choices for frontend forms."""
    return MetadataResponse(
        application_statuses=ApplicationStatus.list_values(),
        job_types=JobType.list_values(),
        interview_rounds=InterviewRound.list_values(),
        interview_modes=InterviewMode.list_values(),
        interview_statuses=InterviewStatus.list_values(),
        interview_outcomes=InterviewOutcome.list_values(),
    )


@router.get("/logs", response_model=LogsResponse, tags=["System"])
def view_recent_logs(
    _current_user: CurrentUserDep,
    limit: int = Query(50, ge=1, le=250, description="Maximum number of recent log records to return"),
    level: Optional[str] = Query(None, description="Optional level filter: DEBUG, INFO, WARNING, ERROR"),
):
    """Inspect recent structured application logs captured by the in-memory ring buffer."""
    entries = get_recent_logs(limit=limit, level=level)
    return LogsResponse(
        total_returned=len(entries),
        log_file=get_active_log_file(),
        logs=entries,  # type: ignore[arg-type]
    )


@router.post("/seed-sample-data", response_model=DeleteResponse, tags=["Demo"])
@router.post("/seed", response_model=DeleteResponse, include_in_schema=False)
def seed_sample_data(app_service: AppServiceDep, interview_service: InterviewServiceDep):
    """Populate realistic sample applications & interviews for demos."""
    sample_records = [
        {
            "company_name": "Google",
            "job_role": "Full Stack Software Engineer",
            "location": "Bengaluru, India (Hybrid)",
            "job_type": "Full-time",
            "job_description": "Building cloud-native web applications with Python, FastAPI, and React.",
            "application_date": "2026-10-15",
            "application_deadline": "2026-11-15",
            "job_url": "https://careers.google.com/jobs/results/12345",
            "min_salary": 120000.0,
            "max_salary": 160000.0,
            "status": "Interview",
            "notes": "Referred by senior software engineer. Round 1 coding passed.",
            "interviews": [
                {
                    "round_name": "Technical Assessment",
                    "interview_date": "2026-10-22",
                    "interview_time": "15:00",
                    "interview_mode": "Online / Video",
                    "meeting_link": "https://meet.google.com/abc-defg-hij",
                    "prep_notes": "Focused on dynamic programming and graph algorithms.",
                    "interview_status": "Completed",
                    "outcome": "Passed",
                },
                {
                    "round_name": "System Design",
                    "interview_date": get_current_date().strftime("%Y-%m-%d"),
                    "interview_time": "17:30",
                    "interview_mode": "Online / Video",
                    "meeting_link": "https://meet.google.com/xyz-uvwx-rst",
                    "prep_notes": "Distributed caching, rate limiters, and microservice communication.",
                    "interview_status": "Scheduled",
                    "outcome": "Pending",
                },
            ],
        },
        {
            "company_name": "Microsoft",
            "job_role": "Backend Cloud Developer",
            "location": "Hyderabad, India",
            "job_type": "Full-time",
            "job_description": "Azure cloud services, scalable REST APIs, and event-driven architectures.",
            "application_date": "2026-10-10",
            "application_deadline": "2026-10-30",
            "job_url": "https://careers.microsoft.com/us/en/job/67890",
            "min_salary": 110000.0,
            "max_salary": 145000.0,
            "status": "Offer Received",
            "notes": "Official offer letter received! Base: $135k + stock options.",
            "interviews": [
                {
                    "round_name": "Screening / HR",
                    "interview_date": "2026-10-14",
                    "interview_time": "11:00",
                    "interview_mode": "Online / Video",
                    "meeting_link": "https://teams.microsoft.com/l/meetup-join/123",
                    "prep_notes": "HR background discussion and salary expectations.",
                    "interview_status": "Completed",
                    "outcome": "Passed",
                },
                {
                    "round_name": "Final Round",
                    "interview_date": "2026-10-25",
                    "interview_time": "14:00",
                    "interview_mode": "Online / Video",
                    "meeting_link": "https://teams.microsoft.com/l/meetup-join/456",
                    "prep_notes": "Engineering Director cultural and architectural fit.",
                    "interview_status": "Completed",
                    "outcome": "Passed",
                },
            ],
        },
        {
            "company_name": "Amazon",
            "job_role": "Frontend React Engineer",
            "location": "Remote",
            "job_type": "Full-time",
            "job_description": "Crafting responsive, accessible user interfaces with React, Tailwind CSS, and TypeScript.",
            "application_date": "2026-10-20",
            "application_deadline": "2026-11-20",
            "job_url": "https://amazon.jobs/en/jobs/998877",
            "min_salary": 95000.0,
            "max_salary": 130000.0,
            "status": "Assessment",
            "notes": "HackerRank OA link received. 90 minutes test.",
            "interviews": [],
        },
        {
            "company_name": "Stripe",
            "job_role": "API Platform Engineer",
            "location": "Remote",
            "job_type": "Full-time",
            "job_description": "Designing high-reliability payment processing pipelines and developer APIs.",
            "application_date": "2026-10-18",
            "application_deadline": "2026-11-10",
            "job_url": "https://stripe.com/jobs/api-eng",
            "min_salary": 130000.0,
            "max_salary": 175000.0,
            "status": "Applied",
            "notes": "Applied via company portal after recruiter reach-out on LinkedIn.",
            "interviews": [],
        },
        {
            "company_name": "Codegnan",
            "job_role": "Python Full-Stack Instructor & Developer",
            "location": "Hyderabad, India",
            "job_type": "Full-time",
            "job_description": "Developing modern web apps with FastAPI, React, and mentoring students.",
            "application_date": "2026-10-01",
            "application_deadline": "2026-10-20",
            "job_url": "https://codegnan.com/careers",
            "min_salary": 50000.0,
            "max_salary": 80000.0,
            "status": "Selected",
            "notes": "Offer accepted! Excited to mentor budding engineers.",
            "interviews": [
                {
                    "round_name": "Technical Assessment",
                    "interview_date": "2026-10-05",
                    "interview_time": "10:00",
                    "interview_mode": "In-person",
                    "meeting_link": None,
                    "prep_notes": "Live coding demonstration in Python & JavaScript.",
                    "interview_status": "Completed",
                    "outcome": "Passed",
                }
            ],
        },
    ]

    created = []
    for item in sample_records:
        interviews_to_add = item.pop("interviews", [])
        app_obj = app_service.add_application(**item)
        for iv_data in interviews_to_add:
            interview_service.schedule_interview(
                application_id=app_obj.application_id,
                round_name=iv_data["round_name"],
                interview_date=iv_data["interview_date"],
                interview_time=iv_data["interview_time"],
                interview_mode=iv_data.get("interview_mode", "Online / Video"),
                meeting_link=iv_data.get("meeting_link"),
                prep_notes=iv_data.get("prep_notes", ""),
            )
            if iv_data.get("interview_status") == "Completed":
                iv_obj = app_obj.interviews[-1]
                interview_service.record_outcome(
                    application_id=app_obj.application_id,
                    interview_id=iv_obj.interview_id,
                    outcome=iv_data.get("outcome", "Passed"),
                    notes="Completed during sample seed.",
                )
        created.append(app_obj.company_name)

    logger.info("Seeded %d sample applications: %s", len(created), ", ".join(created))
    return DeleteResponse(
        success=True,
        message=f"Successfully seeded {len(created)} applications: {', '.join(created)}",
    )
