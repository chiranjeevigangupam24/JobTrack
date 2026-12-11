"""Environment-driven application configuration for JobTrack Pro.

Loads JWT configuration from environment variables (and an optional local ``.env``
file via ``python-dotenv``). Never hardcodes secrets or credentials.
"""

import os
from pathlib import Path
import secrets
from typing import Optional

from dotenv import load_dotenv

from src.utils.logger import get_logger

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
load_dotenv(dotenv_path=PROJECT_ROOT / ".env")

logger = get_logger("core.config")

_EPHEMERAL_FALLBACK_KEY: Optional[str] = None


def get_jwt_secret_key() -> str:
    """Return the JWT signing secret from environment variables.

    Falls back to a dynamically generated per-process CSPRNG key if ``JWT_SECRET_KEY``
    is not defined in the environment (never a hardcoded string literal).
    """
    global _EPHEMERAL_FALLBACK_KEY
    env_secret = os.environ.get("JWT_SECRET_KEY", "").strip()
    if env_secret:
        return env_secret

    if _EPHEMERAL_FALLBACK_KEY is None:
        _EPHEMERAL_FALLBACK_KEY = secrets.token_urlsafe(48)
        logger.warning(
            "JWT_SECRET_KEY environment variable is not set; using an ephemeral "
            "runtime secret key. Set JWT_SECRET_KEY in .env for persistent sessions."
        )
    return _EPHEMERAL_FALLBACK_KEY


def get_jwt_algorithm() -> str:
    """Return the JWT signing algorithm configured in environment variables."""
    return os.environ.get("JWT_ALGORITHM", "HS256").strip() or "HS256"


def get_access_token_expire_minutes() -> int:
    """Return access token lifetime in minutes (default 60)."""
    raw = os.environ.get("ACCESS_TOKEN_EXPIRE_MINUTES", "60").strip()
    try:
        minutes = int(raw)
        return max(1, minutes)
    except ValueError:
        return 60
