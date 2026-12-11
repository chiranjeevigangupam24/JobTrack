"""Settings & User Preferences APIRouter for JobTrack Pro."""

from fastapi import APIRouter

from src.api.dependencies import BaseStorageDep, CurrentUserDep, ReminderServiceDep, StorageDep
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
    base_storage: BaseStorageDep,
    reminder_service: ReminderServiceDep,
    current_user: CurrentUserDep,
):
    """Validate and atomically persist user preferences in JSON."""
    settings = storage.load_settings()
    updates = req.model_dump(exclude_unset=True)

    for key, val in updates.items():
        if val is not None:
            settings[key] = val

    if req.applicant_name is not None and req.applicant_name.strip():
        base_storage.update_user_name(current_user.id, req.applicant_name.strip())

    if req.reminder_window_days is not None:
        reminder_service.default_window_days = req.reminder_window_days

    storage.save_settings(settings)
    logger.info("Updated user settings: keys=%s", list(updates.keys()))
    return SettingsUpdateResponse(success=True, settings=SettingsResponse(**settings))
