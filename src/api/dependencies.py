"""FastAPI Dependency Injection (DI) container, JWT authentication, and JSON storage DI.

Demonstrates FastAPI's ``Depends()`` system:
- ``get_base_storage``: Shared ``JSONStorage`` engine (overridden in Pytest for isolated temp files)
- ``get_current_user``: JWT Bearer authentication validating users from ``users.json``
- ``UserScopedJSONStorage`` & domain services isolated strictly to ``current_user.id``
- Reusable query parameter dependency (``ApplicationQueryParams``)
"""

from pathlib import Path
from typing import Annotated, Optional

from fastapi import Depends, HTTPException, Query, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from src.core.security import TokenValidationError, decode_access_token
from src.reports.csv_exporter import CSVExporter
from src.services.analytics_service import AnalyticsService
from src.services.application_service import ApplicationService
from src.services.auth_service import UserAccount
from src.services.interview_service import InterviewService
from src.services.reminder_service import ReminderService
from src.storage.json_storage import JSONStorage, UserScopedJSONStorage

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
bearer_scheme = HTTPBearer(auto_error=False)

_base_storage_instance = JSONStorage(data_dir=PROJECT_ROOT / "data")
_csv_exporter_instance = CSVExporter(export_dir=PROJECT_ROOT / "exports")


def get_base_storage() -> JSONStorage:
    """Provide the shared JSONStorage engine (easily overridden in Pytest)."""
    return _base_storage_instance


def get_current_user(
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(bearer_scheme),
    base_storage: JSONStorage = Depends(get_base_storage),
) -> UserAccount:
    """Validate Bearer JWT token and load the active user from ``users.json`` (or HTTP 401)."""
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

    user_id = str(payload.get("sub", ""))
    record = base_storage.get_user_by_id(user_id)
    if record is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authenticated user account was not found or is inactive.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    user = UserAccount.from_dict(record)
    if not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authenticated user account is inactive.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return user


def get_storage(
    base_storage: JSONStorage = Depends(get_base_storage),
    current_user: UserAccount = Depends(get_current_user),
) -> UserScopedJSONStorage:
    """Provide a user-scoped JSON storage adapter for the authenticated candidate."""
    return UserScopedJSONStorage(
        base_storage=base_storage,
        user_id=current_user.id,
        user_name=current_user.full_name,
    )


def get_app_service(storage: UserScopedJSONStorage = Depends(get_storage)) -> ApplicationService:
    """Provide ApplicationService scoped strictly to the authenticated user."""
    return ApplicationService(storage=storage, user_id=storage.user_id)


def get_interview_service(
    app_service: ApplicationService = Depends(get_app_service),
) -> InterviewService:
    """Provide InterviewService operating only on the authenticated user's applications."""
    return InterviewService(app_service=app_service)


def get_reminder_service(
    storage: UserScopedJSONStorage = Depends(get_storage),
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


BaseStorageDep = Annotated[JSONStorage, Depends(get_base_storage)]
CurrentUserDep = Annotated[UserAccount, Depends(get_current_user)]
StorageDep = Annotated[UserScopedJSONStorage, Depends(get_storage)]
AppServiceDep = Annotated[ApplicationService, Depends(get_app_service)]
InterviewServiceDep = Annotated[InterviewService, Depends(get_interview_service)]
ReminderServiceDep = Annotated[ReminderService, Depends(get_reminder_service)]
AnalyticsServiceDep = Annotated[AnalyticsService, Depends(get_analytics_service)]
CSVExporterDep = Annotated[CSVExporter, Depends(get_csv_exporter)]
AppQueryDep = Annotated[ApplicationQueryParams, Depends()]
