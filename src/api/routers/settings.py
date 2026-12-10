"""Settings & User Preferences APIRouter for JobTrack Pro."""

from fastapi import APIRouter

from src.api.dependencies import CurrentUserDep, DbSessionDep, ReminderServiceDep, StorageDep
from src.models.schemas import (
    SettingsResponse,
    SettingsUpdateRequest,
    SettingsUpdateResponse,
)
from src.utils.logger import get_logger

logger = get_logger("api.settings")
router = APIRouter()


@router.get("/settings", response_model=SettingsResponse, tags=["Settings"])
def get_settings(storage: StorageDep):
    """Retrieve persisted user preferences."""
    return storage.load_settings()


@router.post("/settings", response_model=SettingsUpdateResponse, tags=["Settings"])
@router.put("/settings", response_model=SettingsUpdateResponse, tags=["Settings"])
def update_settings(
    req: SettingsUpdateRequest,
    storage: StorageDep,
    reminder_service: ReminderServiceDep,
    current_user: CurrentUserDep,
    db: DbSessionDep,
):
    """Validate and atomically persist user preferences."""
    settings = storage.load_settings()
    updates = req.model_dump(exclude_unset=True)

    for key, val in updates.items():
        if val is not None:
            settings[key] = val

    if req.applicant_name is not None and req.applicant_name.strip():
        current_user.full_name = req.applicant_name.strip()
        db.commit()

    if req.reminder_window_days is not None:
        reminder_service.default_window_days = req.reminder_window_days

    storage.save_settings(settings)
    logger.info("Updated user settings: keys=%s", list(updates.keys()))
    return SettingsUpdateResponse(success=True, settings=SettingsResponse(**settings))
