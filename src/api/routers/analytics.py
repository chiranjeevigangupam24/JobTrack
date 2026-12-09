"""Reminders, Funnel Analytics & CSV Streaming Export APIRouter."""

from datetime import datetime
from pathlib import Path
from typing import Optional

from fastapi import APIRouter, BackgroundTasks, HTTPException, Query
from fastapi.responses import Response

from src.api.dependencies import (
    AnalyticsServiceDep,
    AppServiceDep,
    CSVExporterDep,
    InterviewServiceDep,
    ReminderServiceDep,
)
from src.models.schemas import AnalyticsResponse, RemindersResponse
from src.utils.logger import get_logger

logger = get_logger("api.analytics")
router = APIRouter()


def _archive_export_background(export_dir: Path, filename: str, content: str) -> None:
    """Best-effort async archival of generated CSVs to local exports/ directory."""
    try:
        (export_dir / filename).write_text(content, encoding="utf-8")
        logger.debug("Archived CSV snapshot to %s", export_dir / filename)
    except Exception as exc:
        logger.debug("Skipped disk CSV archival (read-only or ephemeral env): %s", exc)


@router.get("/reminders", response_model=RemindersResponse, tags=["Reminders"])
def get_reminders(
    reminder_service: ReminderServiceDep,
    days: Optional[int] = Query(None, ge=1, le=90, description="Lookahead window in days (1-90)"),
):
    """Return today's interviews, upcoming interviews, approaching deadlines, and overdue alerts."""
    reminders = reminder_service.get_all_reminders_summary(days=days)
    return RemindersResponse(
        reference_date=reminders["reference_date"],
        window_days=reminders["window_days"],
        total_reminders=reminders["total_reminders"],
        interviews_today=[
            {"application": app.to_dict(), "interview": iv.to_dict()}  # type: ignore[misc]
            for app, iv in reminders["interviews_today"]
        ],
        upcoming_interviews=[
            {"application": app.to_dict(), "interview": iv.to_dict()}  # type: ignore[misc]
            for app, iv in reminders["upcoming_interviews"]
        ],
        upcoming_deadlines=[app.to_dict() for app in reminders["upcoming_deadlines"]],  # type: ignore[misc]
        overdue_deadlines=[app.to_dict() for app in reminders["overdue_deadlines"]],  # type: ignore[misc]
    )


@router.get("/analytics", response_model=AnalyticsResponse, tags=["Analytics"])
def get_analytics(analytics_service: AnalyticsServiceDep):
    """Compute funnel conversion rates, status counts, company, and role distributions."""
    return analytics_service.calculate_summary().to_dict()


@router.get("/export/{export_type}", tags=["Exports"])
def export_csv(
    export_type: str,
    app_service: AppServiceDep,
    interview_service: InterviewServiceDep,
    analytics_service: AnalyticsServiceDep,
    csv_exporter: CSVExporterDep,
    background_tasks: BackgroundTasks,
    status_filter: Optional[str] = Query(None, description="Optional application status filter"),
):
    """Stream spreadsheet-safe CSV export with formula injection defense (`=`, `+`, `-`, `@`)."""
    clean_type = export_type.strip().lower()
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")

    if clean_type == "applications":
        apps = app_service.get_all_applications()
        if status_filter:
            csv_content = csv_exporter.export_applications_by_status_to_string(apps, status=status_filter)
            filename = f"applications_{status_filter.lower().replace(' ', '_')}_{ts}.csv"
        else:
            csv_content = csv_exporter.export_applications_to_string(apps)
            filename = f"applications_export_{ts}.csv"
    elif clean_type == "interviews":
        ivs = interview_service.get_all_interviews()
        csv_content = csv_exporter.export_interviews_to_string(ivs)
        filename = f"interviews_export_{ts}.csv"
    elif clean_type == "analytics":
        summary = analytics_service.calculate_summary()
        csv_content = csv_exporter.export_analytics_to_string(summary)
        filename = f"analytics_summary_{ts}.csv"
    else:
        raise HTTPException(
            status_code=400,
            detail=f"Unknown export type '{export_type}'. Choose 'applications', 'interviews', or 'analytics'.",
        )

    background_tasks.add_task(_archive_export_background, csv_exporter.export_dir, filename, csv_content)
    logger.info("Streaming CSV export filename=%s bytes=%d", filename, len(csv_content))

    return Response(
        content=csv_content,
        media_type="text/csv",
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "Cache-Control": "no-cache, no-store, must-revalidate",
        },
    )
