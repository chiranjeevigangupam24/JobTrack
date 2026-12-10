"""User-scoped SQLite persistence adapter compatible with JobTrack Domain Services.

Implements the same storage contract as ``JSONStorage`` (``load_applications``,
``save_applications``, ``load_settings``, ``save_settings``), while isolating every
query strictly to ``user_id`` and enforcing explicit ownership verification.
"""

from typing import Any, Dict, List

from sqlalchemy.orm import Session, selectinload

from src.models.application import ApplicationStatus, Interview, JobApplication
from src.storage.database import ApplicationORM, InterviewORM, UserSettingsORM
from src.storage.json_storage import DEFAULT_SETTINGS
from src.utils.decorators import measure_time
from src.utils.logger import get_logger

logger = get_logger("storage.sqlite")


class UnauthorizedAccessError(Exception):
    """Raised when an authenticated user attempts to access another user's record."""
    pass


class SQLiteStorage:
    """User-scoped SQLite storage adapter backed by a SQLAlchemy ``Session``."""

    def __init__(self, db: Session, user_id: str, user_name: str = "Candidate"):
        self.db = db
        self.user_id = user_id
        self.user_name = user_name
        self.data_dir = "sqlite"

    @staticmethod
    def _orm_to_domain(row: ApplicationORM) -> JobApplication:
        """Convert an ``ApplicationORM`` row + child interviews into a domain ``JobApplication``."""
        interviews = [
            Interview(
                interview_id=iv.interview_id,
                application_id=iv.application_id,
                round_name=iv.round_name,
                interview_date=iv.interview_date,
                interview_time=iv.interview_time,
                interview_mode=iv.interview_mode,
                meeting_link=iv.meeting_link,
                interview_status=iv.interview_status,
                prep_notes=iv.prep_notes,
                outcome=iv.outcome,
                created_at=iv.created_at,
                updated_at=iv.updated_at,
            )
            for iv in row.interviews
        ]

        return JobApplication(
            application_id=row.application_id,
            company_name=row.company_name,
            job_role=row.job_role,
            location=row.location,
            job_type=row.job_type,
            job_description=row.job_description,
            application_date=row.application_date,
            application_deadline=row.application_deadline,
            job_url=row.job_url,
            min_salary=row.min_salary,
            max_salary=row.max_salary,
            status=row.status,
            notes=row.notes,
            applicant_name=row.applicant_name,
            user_id=row.user_id,
            created_at=row.created_at,
            updated_at=row.updated_at,
            interviews=interviews,
        )

    def check_application_ownership(self, application_id: str) -> None:
        """Raise ``UnauthorizedAccessError`` if ``application_id`` belongs to another user."""
        target = application_id.strip().upper()
        existing = (
            self.db.query(ApplicationORM)
            .filter(ApplicationORM.application_id == target)
            .first()
        )
        if existing is not None and existing.user_id != self.user_id:
            logger.warning(
                "Ownership violation: user=%s attempted to access app=%s owned by user=%s",
                self.user_id,
                target,
                existing.user_id,
            )
            raise UnauthorizedAccessError(
                "You do not have permission to access or modify this job application."
            )

    @measure_time(slow_threshold_ms=100.0)
    def load_applications(self) -> List[JobApplication]:
        """Load only the authenticated user's job applications and interviews."""
        rows = (
            self.db.query(ApplicationORM)
            .options(selectinload(ApplicationORM.interviews))
            .filter(ApplicationORM.user_id == self.user_id)
            .all()
        )
        return [self._orm_to_domain(row) for row in rows]

    @measure_time(slow_threshold_ms=100.0)
    def save_applications(self, applications: List[JobApplication]) -> bool:
        """Persist only the authenticated user's applications and interview rounds atomically."""
        existing_rows = (
            self.db.query(ApplicationORM)
            .options(selectinload(ApplicationORM.interviews))
            .filter(ApplicationORM.user_id == self.user_id)
            .all()
        )
        existing_by_id = {row.application_id: row for row in existing_rows}
        target_ids = {app.application_id for app in applications}

        # Delete applications removed by this user
        for app_id, row in existing_by_id.items():
            if app_id not in target_ids:
                self.db.delete(row)

        # Upsert applications & synchronize their interview rounds
        for app in applications:
            row = existing_by_id.get(app.application_id)
            if row is None:
                row = ApplicationORM(
                    application_id=app.application_id,
                    user_id=self.user_id,
                )
                self.db.add(row)

            row.company_name = app.company_name
            row.job_role = app.job_role
            row.location = app.location
            row.job_type = app.job_type
            row.job_description = app.job_description
            row.application_date = app.application_date
            row.application_deadline = app.application_deadline
            row.job_url = app.job_url
            row.min_salary = app.min_salary
            row.max_salary = app.max_salary
            row.status = app.status.value
            row.notes = app.notes
            row.applicant_name = app.applicant_name
            row.created_at = app.created_at
            row.updated_at = app.updated_at

            existing_ivs = {iv.interview_id: iv for iv in row.interviews}
            target_iv_ids = {iv.interview_id for iv in app.interviews}

            for iv_id, iv_row in list(existing_ivs.items()):
                if iv_id not in target_iv_ids:
                    row.interviews.remove(iv_row)

            for iv in app.interviews:
                iv_row = existing_ivs.get(iv.interview_id)
                if iv_row is None:
                    iv_row = InterviewORM(
                        interview_id=iv.interview_id,
                        application_id=app.application_id,
                        user_id=self.user_id,
                    )
                    row.interviews.append(iv_row)

                iv_row.round_name = iv.round_name
                iv_row.interview_date = iv.interview_date
                iv_row.interview_time = iv.interview_time
                iv_row.interview_mode = iv.interview_mode
                iv_row.meeting_link = iv.meeting_link
                iv_row.interview_status = iv.interview_status.value
                iv_row.prep_notes = iv.prep_notes
                iv_row.outcome = iv.outcome.value
                iv_row.created_at = iv.created_at
                iv_row.updated_at = iv.updated_at

        self.db.commit()
        return True

    def load_settings(self) -> Dict[str, Any]:
        """Load per-user preferences, creating defaults on first access."""
        row = (
            self.db.query(UserSettingsORM)
            .filter(UserSettingsORM.user_id == self.user_id)
            .first()
        )
        if row is None:
            row = UserSettingsORM(
                user_id=self.user_id,
                applicant_name=self.user_name or DEFAULT_SETTINGS["applicant_name"],
                theme_mode=DEFAULT_SETTINGS["theme_mode"],
                reminder_window_days=DEFAULT_SETTINGS["reminder_window_days"],
                default_application_status=DEFAULT_SETTINGS["default_application_status"],
                date_display_format=DEFAULT_SETTINGS["date_display_format"],
            )
            self.db.add(row)
            self.db.commit()
            self.db.refresh(row)

        return {
            "applicant_name": row.applicant_name,
            "theme_mode": row.theme_mode,
            "reminder_window_days": row.reminder_window_days,
            "default_application_status": row.default_application_status,
            "date_display_format": row.date_display_format,
        }

    def save_settings(self, settings: Dict[str, Any]) -> bool:
        """Persist validated user preferences."""
        clean = self.load_settings()

        if "applicant_name" in settings and str(settings["applicant_name"]).strip():
            clean["applicant_name"] = str(settings["applicant_name"]).strip()
        if "theme_mode" in settings and str(settings["theme_mode"]).strip().lower() in ("light", "dark"):
            clean["theme_mode"] = str(settings["theme_mode"]).strip().lower()
        if "reminder_window_days" in settings:
            try:
                days = int(settings["reminder_window_days"])
                if 1 <= days <= 365:
                    clean["reminder_window_days"] = days
            except (ValueError, TypeError):
                pass
        if "default_application_status" in settings:
            try:
                clean["default_application_status"] = ApplicationStatus.from_string(
                    str(settings["default_application_status"])
                ).value
            except Exception:
                pass
        if "date_display_format" in settings and "%" in str(settings["date_display_format"]):
            clean["date_display_format"] = str(settings["date_display_format"]).strip()

        row = (
            self.db.query(UserSettingsORM)
            .filter(UserSettingsORM.user_id == self.user_id)
            .first()
        )
        if row is None:
            row = UserSettingsORM(user_id=self.user_id, **clean)
            self.db.add(row)
        else:
            row.applicant_name = clean["applicant_name"]
            row.theme_mode = clean["theme_mode"]
            row.reminder_window_days = clean["reminder_window_days"]
            row.default_application_status = clean["default_application_status"]
            row.date_display_format = clean["date_display_format"]

        self.db.commit()
        return True
