"""Dashboard Overview APIRouter for JobTrack Pro."""

from fastapi import APIRouter

from src.api.dependencies import (
    AnalyticsServiceDep,
    AppServiceDep,
    ReminderServiceDep,
    StorageDep,
)
from src.models.schemas import DashboardResponse, KPIStats

router = APIRouter()


@router.get("/dashboard", response_model=DashboardResponse, tags=["Dashboard"])
def get_dashboard(
    storage: StorageDep,
    app_service: AppServiceDep,
    analytics_service: AnalyticsServiceDep,
    reminder_service: ReminderServiceDep,
):
    """Unified dashboard endpoint aggregating KPIs, pipeline distributions, alerts, and recent apps."""
    summary = analytics_service.calculate_summary()
    reminders = reminder_service.get_all_reminders_summary()
    apps = app_service.get_all_applications(sort_by_date_desc=True)
    settings = storage.load_settings()

    today_interviews = [
        {
            "application_id": app.application_id,
            "company_name": app.company_name,
            "job_role": app.job_role,
            "round_name": iv.round_name,
            "interview_time": iv.interview_time,
            "meeting_link": iv.meeting_link,
            "interview_mode": iv.interview_mode,
        }
        for app, iv in reminders["interviews_today"]
    ]

    upcoming_interviews = [
        {
            "application_id": app.application_id,
            "company_name": app.company_name,
            "job_role": app.job_role,
            "round_name": iv.round_name,
            "interview_date": iv.interview_date,
            "interview_time": iv.interview_time,
            "meeting_link": iv.meeting_link,
        }
        for app, iv in reminders["upcoming_interviews"]
    ]

    overdue_deadlines = [
        {
            "application_id": app.application_id,
            "company_name": app.company_name,
            "job_role": app.job_role,
            "deadline": app.application_deadline,
            "status": app.status.value,
        }
        for app in reminders["overdue_deadlines"]
    ]

    upcoming_deadlines = [
        {
            "application_id": app.application_id,
            "company_name": app.company_name,
            "job_role": app.job_role,
            "deadline": app.application_deadline,
            "status": app.status.value,
        }
        for app in reminders["upcoming_deadlines"]
    ]

    return DashboardResponse(
        applicant_name=settings.get("applicant_name", "Naga Chiranjeevi"),
        theme_mode=settings.get("theme_mode", "dark"),
        kpis=KPIStats(
            total_applications=summary.total_applications,
            offers_received=summary.offers_received,
            rejected_applications=summary.rejected_applications,
            withdrawn_applications=summary.withdrawn_applications,
            total_interviews=summary.total_interviews,
            scheduled_interviews=summary.scheduled_interviews,
            completed_interviews=summary.completed_interviews,
            interview_conversion_rate=summary.interview_conversion_rate,
            offer_conversion_rate=summary.offer_conversion_rate,
            interview_to_offer_rate=summary.interview_to_offer_rate,
        ),
        status_distribution=summary.status_counts,
        company_distribution=summary.company_counts,
        role_distribution=summary.role_counts,
        job_type_distribution=summary.job_type_counts,
        alerts={
            "total_alerts": reminders["total_reminders"],
            "interviews_today": today_interviews,
            "upcoming_interviews": upcoming_interviews,
            "overdue_deadlines": overdue_deadlines,
            "upcoming_deadlines": upcoming_deadlines,
        },
        recent_applications=[a.to_dict() for a in apps[:6]],  # type: ignore[arg-type]
    )
