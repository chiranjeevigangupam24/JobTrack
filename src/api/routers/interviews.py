"""Interview Management APIRouter for JobTrack Pro."""

from typing import List

from fastapi import APIRouter, BackgroundTasks, status

from src.api.dependencies import InterviewServiceDep
from src.models.schemas import (
    FlattenedInterviewResponse,
    InterviewCancelRequest,
    InterviewCreateRequest,
    InterviewMutationResponse,
    InterviewOutcomeRequest,
    InterviewUpdateRequest,
)
from src.utils.logger import get_logger

logger = get_logger("api.interviews")
router = APIRouter()


def _log_interview_event(event: str, app_id: str, iv_id: str) -> None:
    logger.info("BackgroundTask | event=%s | app_id=%s | interview_id=%s", event, app_id, iv_id)


@router.get("/interviews", response_model=List[FlattenedInterviewResponse], tags=["Interviews"])
def list_all_interviews(interview_service: InterviewServiceDep):
    """Retrieve all interviews across applications sorted chronologically."""
    results = []
    for app_obj, iv in interview_service.get_all_interviews():
        results.append({
            "application_id": app_obj.application_id,
            "company_name": app_obj.company_name,
            "job_role": app_obj.job_role,
            "application_status": app_obj.status.value,
            **iv.to_dict(),
        })
    return results


@router.post(
    "/interviews",
    status_code=status.HTTP_201_CREATED,
    response_model=InterviewMutationResponse,
    tags=["Interviews"],
)
def schedule_interview(
    req: InterviewCreateRequest,
    interview_service: InterviewServiceDep,
    background_tasks: BackgroundTasks,
):
    """Schedule a new interview round; transitions Applied/Assessment status to Interview."""
    iv = interview_service.schedule_interview(
        application_id=req.application_id,
        round_name=req.round_name,
        interview_date=req.interview_date,
        interview_time=req.interview_time,
        interview_mode=req.interview_mode or "Online / Video",
        meeting_link=req.meeting_link,
        prep_notes=req.prep_notes or "",
    )
    background_tasks.add_task(_log_interview_event, "INTERVIEW_SCHEDULED", req.application_id, iv.interview_id)
    return InterviewMutationResponse(success=True, data=iv.to_dict())  # type: ignore[arg-type]


@router.put(
    "/interviews/{app_id}/{interview_id}",
    response_model=InterviewMutationResponse,
    tags=["Interviews"],
)
def update_interview(
    app_id: str,
    interview_id: str,
    req: InterviewUpdateRequest,
    interview_service: InterviewServiceDep,
):
    """Update date, time, mode, link, or notes on an existing interview round."""
    update_data = {k: v for k, v in req.model_dump(exclude_unset=True).items() if v is not None}
    iv = interview_service.update_interview(app_id, interview_id, **update_data)
    return InterviewMutationResponse(success=True, data=iv.to_dict())  # type: ignore[arg-type]


@router.post(
    "/interviews/{app_id}/{interview_id}/outcome",
    response_model=InterviewMutationResponse,
    tags=["Interviews"],
)
def record_interview_outcome(
    app_id: str,
    interview_id: str,
    req: InterviewOutcomeRequest,
    interview_service: InterviewServiceDep,
    background_tasks: BackgroundTasks,
):
    """Record Passed, Failed, or Pending outcome and mark interview as Completed."""
    iv = interview_service.record_outcome(
        application_id=app_id,
        interview_id=interview_id,
        outcome=req.outcome,
        notes=req.notes or "",
    )
    background_tasks.add_task(_log_interview_event, f"OUTCOME_{req.outcome.upper()}", app_id, interview_id)
    return InterviewMutationResponse(success=True, data=iv.to_dict())  # type: ignore[arg-type]


@router.post(
    "/interviews/{app_id}/{interview_id}/cancel",
    response_model=InterviewMutationResponse,
    tags=["Interviews"],
)
def cancel_interview(
    app_id: str,
    interview_id: str,
    req: InterviewCancelRequest,
    interview_service: InterviewServiceDep,
):
    """Mark an interview round as Cancelled with optional reason."""
    iv = interview_service.cancel_interview(
        application_id=app_id,
        interview_id=interview_id,
        cancellation_reason=req.reason or "",
    )
    return InterviewMutationResponse(success=True, data=iv.to_dict())  # type: ignore[arg-type]
