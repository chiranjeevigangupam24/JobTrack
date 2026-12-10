"""FastAPI Dependency Injection (DI) container, JWT authentication, and DB dependencies.

Demonstrates FastAPI's ``Depends()`` system:
- ``get_db``: SQLAlchemy ``Session`` dependency (cleanly overridden in Pytest)
- ``get_current_user``: JWT Bearer authentication enforcing HTTP 401 on invalid/missing tokens
- Request-scoped ``SQLiteStorage`` and domain services isolated to ``current_user.id``
- Reusable query parameter dependency (``ApplicationQueryParams``)
"""

from pathlib import Path
from typing import Annotated, Optional

from fastapi import Depends, HTTPException, Query, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from src.core.security import TokenValidationError, decode_access_token
from src.reports.csv_exporter import CSVExporter
from src.services.analytics_service import AnalyticsService
from src.services.application_service import ApplicationService
from src.services.interview_service import InterviewService
from src.services.reminder_service import ReminderService
from src.storage.database import UserORM, get_db
from src.storage.sqlite_storage import SQLiteStorage

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
bearer_scheme = HTTPBearer(auto_error=False)

_csv_exporter_instance = CSVExporter(export_dir=PROJECT_ROOT / "exports")


def get_current_user(
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(bearer_scheme),
    db: Session = Depends(get_db),
) -> UserORM:
    """Validate Bearer JWT token and return the authenticated active user (or HTTP 401)."""
    if credentials is None or credentials.scheme.lower() != "bearer" or not credentials.credentials:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication credentials were not provided.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    try:
        payload = decode_access_token(credentials.credentials)
    except TokenValidationError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=str(exc),
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc

    user_id = payload.get("sub")
    user = db.query(UserORM).filter(UserORM.id == user_id).first()
    if user is None or not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authenticated user account was not found or is inactive.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return user


def get_storage(
    db: Session = Depends(get_db),
    current_user: UserORM = Depends(get_current_user),
) -> SQLiteStorage:
    """Provide a user-scoped SQLiteStorage adapter for the authenticated candidate."""
    return SQLiteStorage(db=db, user_id=current_user.id, user_name=current_user.full_name)


def get_app_service(storage: SQLiteStorage = Depends(get_storage)) -> ApplicationService:
    """Provide ApplicationService scoped strictly to the authenticated user."""
    return ApplicationService(storage=storage, user_id=storage.user_id)


def get_interview_service(
    app_service: ApplicationService = Depends(get_app_service),
) -> InterviewService:
    """Provide InterviewService operating only on the authenticated user's applications."""
    return InterviewService(app_service=app_service)


def get_reminder_service(
    storage: SQLiteStorage = Depends(get_storage),
    app_service: ApplicationService = Depends(get_app_service),
) -> ReminderService:
    """Provide ReminderService synchronized with the user's preferences and applications."""
    settings = storage.load_settings()
    return ReminderService(
        app_service=app_service,
        default_window_days=settings.get("reminder_window_days", 7),
    )


def get_analytics_service(
    app_service: ApplicationService = Depends(get_app_service),
) -> AnalyticsService:
    """Provide AnalyticsService computing metrics exclusively over the user's pipeline."""
    return AnalyticsService(app_service=app_service)


def get_csv_exporter() -> CSVExporter:
    """Provide the spreadsheet-safe CSVExporter."""
    return _csv_exporter_instance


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


DbSessionDep = Annotated[Session, Depends(get_db)]
CurrentUserDep = Annotated[UserORM, Depends(get_current_user)]
StorageDep = Annotated[SQLiteStorage, Depends(get_storage)]
AppServiceDep = Annotated[ApplicationService, Depends(get_app_service)]
InterviewServiceDep = Annotated[InterviewService, Depends(get_interview_service)]
ReminderServiceDep = Annotated[ReminderService, Depends(get_reminder_service)]
AnalyticsServiceDep = Annotated[AnalyticsService, Depends(get_analytics_service)]
CSVExporterDep = Annotated[CSVExporter, Depends(get_csv_exporter)]
AppQueryDep = Annotated[ApplicationQueryParams, Depends()]
