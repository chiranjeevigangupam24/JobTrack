"""FastAPI Dependency Injection (DI) container and reusable dependencies.

Demonstrates FastAPI's ``Depends()`` system:
- Singleton service lifecycle management shared across routers
- ``Annotated[..., Depends(...)]`` modern dependency aliases
- Reusable query parameter class dependency (``ApplicationQueryParams``)
- Automatic storage reload dependency for stateless / serverless consistency
"""

from pathlib import Path
from typing import Annotated, Optional

from fastapi import Depends, Query

from src.reports.csv_exporter import CSVExporter
from src.services.analytics_service import AnalyticsService
from src.services.application_service import ApplicationService
from src.services.interview_service import InterviewService
from src.services.reminder_service import ReminderService
from src.storage.json_storage import JSONStorage

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent


class ServiceRegistry:
    """Central dependency container holding initialized JobTrack domain services."""

    def __init__(self, project_root: Path = PROJECT_ROOT):
        self.storage = JSONStorage(data_dir=project_root / "data")
        self.app_service = ApplicationService(storage=self.storage)
        self.interview_service = InterviewService(app_service=self.app_service)
        self.reminder_service = ReminderService(app_service=self.app_service)
        self.analytics_service = AnalyticsService(app_service=self.app_service)
        self.csv_exporter = CSVExporter(export_dir=project_root / "exports")


registry = ServiceRegistry()


def get_storage() -> JSONStorage:
    """Provide the shared JSONStorage engine."""
    return registry.storage


def get_app_service() -> ApplicationService:
    """Provide ApplicationService refreshed from persistent storage."""
    registry.app_service.reload()
    return registry.app_service


def get_interview_service(
    app_service: ApplicationService = Depends(get_app_service),
) -> InterviewService:
    """Provide InterviewService backed by a freshly reloaded ApplicationService."""
    return registry.interview_service


def get_reminder_service(
    app_service: ApplicationService = Depends(get_app_service),
) -> ReminderService:
    """Provide ReminderService synchronized with the latest applications and settings."""
    settings = registry.storage.load_settings()
    registry.reminder_service.default_window_days = settings.get("reminder_window_days", 7)
    return registry.reminder_service


def get_analytics_service(
    app_service: ApplicationService = Depends(get_app_service),
) -> AnalyticsService:
    """Provide AnalyticsService backed by a freshly reloaded ApplicationService."""
    return registry.analytics_service


def get_csv_exporter() -> CSVExporter:
    """Provide the spreadsheet-safe CSVExporter."""
    return registry.csv_exporter


class ApplicationQueryParams:
    """Reusable FastAPI query dependency encapsulating search & multi-filter options."""

    def __init__(
        self,
        search: Optional[str] = Query(None, description="Keyword across company, role, location, or ID"),
        status: Optional[str] = Query(None, description="Filter by status (e.g. Applied, Interview, Offer Received)"),
        job_type: Optional[str] = Query(None, description="Filter by job type (e.g. Full-time, Internship)"),
        start_date: Optional[str] = Query(None, description="Filter start date (YYYY-MM-DD)"),
        end_date: Optional[str] = Query(None, description="Filter end date (YYYY-MM-DD)"),
    ):
        self.search = search.strip() if search and search.strip() else None
        self.status = status.strip() if status and status.strip().lower() != "all" else None
        self.job_type = job_type.strip() if job_type and job_type.strip().lower() != "all" else None
        self.start_date = start_date.strip() if start_date and start_date.strip() else None
        self.end_date = end_date.strip() if end_date and end_date.strip() else None


StorageDep = Annotated[JSONStorage, Depends(get_storage)]
AppServiceDep = Annotated[ApplicationService, Depends(get_app_service)]
InterviewServiceDep = Annotated[InterviewService, Depends(get_interview_service)]
ReminderServiceDep = Annotated[ReminderService, Depends(get_reminder_service)]
AnalyticsServiceDep = Annotated[AnalyticsService, Depends(get_analytics_service)]
CSVExporterDep = Annotated[CSVExporter, Depends(get_csv_exporter)]
AppQueryDep = Annotated[ApplicationQueryParams, Depends()]
