"""Environment-driven application configuration for JobTrack Pro.

Loads configuration from environment variables (and an optional local ``.env``
file via ``python-dotenv``). Never hardcodes secrets or credentials.
"""

import os
from pathlib import Path
import secrets
import tempfile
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


def get_database_url() -> str:
    """Resolve the database connection URL from environment or safe local SQLite path."""
    env_url = os.environ.get("DATABASE_URL", "").strip()
    if env_url:
        if env_url.startswith("postgres://"):
            env_url = env_url.replace("postgres://", "postgresql://", 1)
        return env_url

    is_serverless = bool(os.environ.get("VERCEL") or os.environ.get("AWS_LAMBDA_FUNCTION_NAME"))
    if is_serverless:
        db_dir = Path(tempfile.gettempdir()) / "jobtrack_data"
    else:
        db_dir = PROJECT_ROOT / "data"

    try:
        db_dir.mkdir(parents=True, exist_ok=True)
        probe = db_dir / f".db_probe_{os.getpid()}.tmp"
        probe.write_text("ok", encoding="utf-8")
        probe.unlink(missing_ok=True)
    except OSError:
        db_dir = Path(tempfile.gettempdir()) / "jobtrack_data"
        db_dir.mkdir(parents=True, exist_ok=True)

    db_path = (db_dir / "jobtrack.db").resolve()
    return f"sqlite:///{db_path.as_posix()}"
