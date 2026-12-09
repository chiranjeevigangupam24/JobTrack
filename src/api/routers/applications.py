"""Job Applications CRUD & Search APIRouter for JobTrack Pro."""

from typing import List

from fastapi import APIRouter, BackgroundTasks, Path as PathParam, status

from src.api.dependencies import AppQueryDep, AppServiceDep
from src.models.schemas import (
    ApplicationCreateRequest,
    ApplicationMutationResponse,
    ApplicationResponse,
    ApplicationUpdateRequest,
    DeleteResponse,
)
from src.services.application_service import RecordNotFoundError
from src.utils.logger import get_logger

logger = get_logger("api.applications")
router = APIRouter()


def _log_mutation_background(event: str, app_id: str, details: str) -> None:
    """FastAPI BackgroundTask callback executed asynchronously after response flush."""
    logger.info("BackgroundTask | event=%s | app_id=%s | %s", event, app_id, details)


@router.get("/applications", response_model=List[ApplicationResponse], tags=["Applications"])
def list_applications(app_service: AppServiceDep, filters: AppQueryDep):
    """Retrieve applications with optional real-time keyword search and multi-criteria filters."""
    if filters.search:
        apps = app_service.search_applications(filters.search)
        if filters.status:
            apps = [a for a in apps if a.status.value.lower() == filters.status.lower()]
        if filters.job_type:
            apps = [a for a in apps if a.job_type.lower() == filters.job_type.lower()]
        return [a.to_dict() for a in apps]

    if filters.status or filters.job_type or (filters.start_date and filters.end_date):
        apps = app_service.filter_applications(
            status=filters.status,
            job_type=filters.job_type,
            start_date=filters.start_date,
            end_date=filters.end_date,
        )
        return [a.to_dict() for a in apps]

    apps = app_service.get_all_applications(sort_by_date_desc=True)
    return [a.to_dict() for a in apps]


@router.post(
    "/applications",
    status_code=status.HTTP_201_CREATED,
    response_model=ApplicationMutationResponse,
    tags=["Applications"],
)
def create_application(
    req: ApplicationCreateRequest,
    app_service: AppServiceDep,
    background_tasks: BackgroundTasks,
):
    """Validate via Pydantic, persist atomically, and log audit event in background."""
    app_obj = app_service.add_application(
        company_name=req.company_name,
        job_role=req.job_role,
        location=req.location or "Remote",
        job_type=req.job_type or "Full-time",
        job_description=req.job_description or "",
        application_date=req.application_date,
        application_deadline=req.application_deadline,
        job_url=req.job_url,
        min_salary=req.min_salary if isinstance(req.min_salary, (int, float)) else None,
        max_salary=req.max_salary if isinstance(req.max_salary, (int, float)) else None,
        status=req.status or "Applied",
        notes=req.notes or "",
        applicant_name=req.applicant_name or "Naga Chiranjeevi",
    )
    background_tasks.add_task(
        _log_mutation_background,
        "APPLICATION_CREATED",
        app_obj.application_id,
        f"{app_obj.company_name} ({app_obj.job_role})",
    )
    return ApplicationMutationResponse(success=True, data=app_obj.to_dict())  # type: ignore[arg-type]


@router.get("/applications/{app_id}", response_model=ApplicationResponse, tags=["Applications"])
def get_application_by_id(
    app_service: AppServiceDep,
    app_id: str = PathParam(..., description="Unique application ID (e.g. APP-12345678)"),
):
    """Retrieve complete details of a single application including interview history."""
    app_obj = app_service.get_application_by_id(app_id)
    if not app_obj:
        raise RecordNotFoundError(f"Application with ID '{app_id}' was not found. Please verify the ID.")
    return app_obj.to_dict()


@router.put("/applications/{app_id}", response_model=ApplicationMutationResponse, tags=["Applications"])
def update_application(
    req: ApplicationUpdateRequest,
    app_service: AppServiceDep,
    background_tasks: BackgroundTasks,
    app_id: str = PathParam(..., description="Unique application ID"),
):
    """Partially update an application while preserving interview history."""
    update_data = {k: v for k, v in req.model_dump(exclude_unset=True).items() if v is not None}
    updated_app = app_service.update_application(app_id, **update_data)
    background_tasks.add_task(
        _log_mutation_background,
        "APPLICATION_UPDATED",
        updated_app.application_id,
        f"fields={list(update_data.keys())}",
    )
    return ApplicationMutationResponse(success=True, data=updated_app.to_dict())  # type: ignore[arg-type]


@router.delete("/applications/{app_id}", response_model=DeleteResponse, tags=["Applications"])
def delete_application(
    app_service: AppServiceDep,
    background_tasks: BackgroundTasks,
    app_id: str = PathParam(..., description="Unique application ID"),
):
    """Permanently delete a job application and associated interview rounds (idempotent)."""
    try:
        app_service.delete_application(app_id)
        background_tasks.add_task(_log_mutation_background, "APPLICATION_DELETED", app_id, "removed")
        return DeleteResponse(success=True, message=f"Application '{app_id}' has been permanently deleted.")
    except RecordNotFoundError:
        logger.warning("Idempotent delete requested for absent application %s", app_id)
        return DeleteResponse(success=True, message=f"Application '{app_id}' was already deleted.")
