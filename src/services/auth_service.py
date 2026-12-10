"""Authentication service handling user registration, login verification, and JWT issuance."""

from typing import Tuple
import uuid

from sqlalchemy.orm import Session

from src.core.config import get_access_token_expire_minutes
from src.core.security import create_access_token, hash_password, verify_password
from src.storage.database import UserORM, UserSettingsORM
from src.storage.json_storage import DEFAULT_SETTINGS
from src.utils.date_utils import get_current_datetime_iso
from src.utils.decorators import audit_action, measure_time
from src.utils.logger import get_logger

logger = get_logger("service.auth")


class DuplicateEmailError(Exception):
    """Raised when registering an email address that already exists."""
    pass


class InvalidCredentialsError(Exception):
    """Raised when email or password verification fails."""
    pass


class AuthService:
    """Service encapsulating candidate registration, credential checks, and JWT creation."""

    @staticmethod
    @audit_action("REGISTER_USER")
    @measure_time(slow_threshold_ms=250.0)
    def register_user(db: Session, full_name: str, email: str, password: str) -> UserORM:
        """Create a new user account with a bcrypt-hashed password and default settings."""
        normalized_email = email.strip().lower()
        clean_name = full_name.strip()

        existing = db.query(UserORM).filter(UserORM.email == normalized_email).first()
        if existing is not None:
            logger.warning("Duplicate registration attempt for email=%s", normalized_email)
            raise DuplicateEmailError(f"An account with email '{normalized_email}' already exists.")

        user = UserORM(
            id=f"USR-{uuid.uuid4().hex[:8].upper()}",
            full_name=clean_name,
            email=normalized_email,
            hashed_password=hash_password(password),
            is_active=True,
            created_at=get_current_datetime_iso(),
        )
        default_settings = UserSettingsORM(
            user_id=user.id,
            applicant_name=clean_name,
            theme_mode=DEFAULT_SETTINGS["theme_mode"],
            reminder_window_days=DEFAULT_SETTINGS["reminder_window_days"],
            default_application_status=DEFAULT_SETTINGS["default_application_status"],
            date_display_format=DEFAULT_SETTINGS["date_display_format"],
        )

        db.add(user)
        db.add(default_settings)
        db.commit()
        db.refresh(user)
        logger.info("Registered new user id=%s email=%s", user.id, user.email)
        return user

    @staticmethod
    @audit_action("LOGIN_USER")
    @measure_time(slow_threshold_ms=250.0)
    def authenticate_user(db: Session, email: str, password: str) -> UserORM:
        """Verify email and bcrypt password hash, returning the authenticated user."""
        normalized_email = email.strip().lower()
        user = db.query(UserORM).filter(UserORM.email == normalized_email).first()

        if user is None or not user.is_active or not verify_password(password, user.hashed_password):
            logger.warning("Failed login attempt for email=%s", normalized_email)
            raise InvalidCredentialsError("Invalid email address or password.")

        logger.info("Authenticated user id=%s email=%s", user.id, user.email)
        return user

    @staticmethod
    def issue_token_for_user(user: UserORM) -> Tuple[str, int]:
        """Generate a signed JWT access token and return (token, expires_in_seconds)."""
        expire_minutes = get_access_token_expire_minutes()
        token = create_access_token(
            subject=user.id,
            extra_claims={"email": user.email, "name": user.full_name},
        )
        return token, expire_minutes * 60
