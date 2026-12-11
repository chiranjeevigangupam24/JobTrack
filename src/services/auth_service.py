"""JSON-backed authentication service for user registration, login, and JWT issuance."""

from dataclasses import dataclass
from typing import Any, Dict, Tuple
import uuid

from src.core.config import get_access_token_expire_minutes
from src.core.security import create_access_token, hash_password, verify_password
from src.storage.json_storage import DEFAULT_SETTINGS, JSONStorage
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


@dataclass
class UserAccount:
    """Domain representation of a registered user persisted in ``users.json``."""

    id: str
    full_name: str
    email: str
    hashed_password: str
    is_active: bool = True
    created_at: str = ""

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "UserAccount":
        return cls(
            id=str(data["id"]),
            full_name=str(data["full_name"]),
            email=str(data["email"]),
            hashed_password=str(data["hashed_password"]),
            is_active=bool(data.get("is_active", True)),
            created_at=str(data.get("created_at", "")),
        )

    def to_dict(self) -> Dict[str, Any]:
        return {
            "id": self.id,
            "full_name": self.full_name,
            "email": self.email,
            "hashed_password": self.hashed_password,
            "is_active": self.is_active,
            "created_at": self.created_at,
        }


class AuthService:
    """Service encapsulating JSON user registration, bcrypt login checks, and JWT creation."""

    @staticmethod
    @audit_action("REGISTER_USER")
    @measure_time(slow_threshold_ms=250.0)
    def register_user(
        storage: JSONStorage,
        full_name: str,
        email: str,
        password: str,
    ) -> UserAccount:
        """Register a new user in ``users.json`` with a bcrypt-hashed password."""
        normalized_email = email.strip().lower()
        clean_name = full_name.strip()

        if storage.get_user_by_email(normalized_email) is not None:
            logger.warning("Duplicate registration attempt for email=%s", normalized_email)
            raise DuplicateEmailError(f"An account with email '{normalized_email}' already exists.")

        user = UserAccount(
            id=f"USR-{uuid.uuid4().hex[:8].upper()}",
            full_name=clean_name,
            email=normalized_email,
            hashed_password=hash_password(password),
            is_active=True,
            created_at=get_current_datetime_iso(),
        )
        storage.create_user(user.to_dict())

        user_defaults = DEFAULT_SETTINGS.copy()
        user_defaults["applicant_name"] = clean_name
        storage.save_user_settings(user.id, user_defaults)

        logger.info("Registered new user id=%s email=%s", user.id, user.email)
        return user

    @staticmethod
    @audit_action("LOGIN_USER")
    @measure_time(slow_threshold_ms=250.0)
    def authenticate_user(storage: JSONStorage, email: str, password: str) -> UserAccount:
        """Verify email and bcrypt password hash against ``users.json``."""
        normalized_email = email.strip().lower()
        record = storage.get_user_by_email(normalized_email)

        if record is None:
            logger.warning("Failed login attempt for unregistered email=%s", normalized_email)
            raise InvalidCredentialsError("Invalid email address or password.")

        user = UserAccount.from_dict(record)
        if not user.is_active or not verify_password(password, user.hashed_password):
            logger.warning("Failed login attempt for email=%s", normalized_email)
            raise InvalidCredentialsError("Invalid email address or password.")

        logger.info("Authenticated user id=%s email=%s", user.id, user.email)
        return user

    @staticmethod
    def issue_token_for_user(user: UserAccount) -> Tuple[str, int]:
        """Generate a signed JWT access token and return ``(token, expires_in_seconds)``."""
        expire_minutes = get_access_token_expire_minutes()
        token = create_access_token(
            subject=user.id,
            extra_claims={"email": user.email, "name": user.full_name},
        )
        return token, expire_minutes * 60
