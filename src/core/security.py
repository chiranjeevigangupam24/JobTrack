"""Cryptographic password hashing (bcrypt) and JWT token helpers."""

from datetime import datetime, timedelta, timezone
from typing import Any, Dict, Optional

import bcrypt
import jwt

from src.core.config import (
    get_access_token_expire_minutes,
    get_jwt_algorithm,
    get_jwt_secret_key,
)


class TokenValidationError(Exception):
    """Raised when a JWT access token is malformed, invalid, or expired."""
    pass


def hash_password(plain_password: str) -> str:
    """Hash a plain-text password using bcrypt with a fresh per-password salt."""
    password_bytes = plain_password.encode("utf-8")
    if len(password_bytes) > 72:
        # bcrypt truncates inputs beyond 72 bytes; enforce explicit limit cleanly
        raise ValueError("Password must not exceed 72 UTF-8 bytes.")
    salt = bcrypt.gensalt(rounds=12)
    return bcrypt.hashpw(password_bytes, salt).decode("utf-8")


def verify_password(plain_password: str, hashed_password: str) -> bool:
    """Verify a candidate plain-text password against its stored bcrypt hash."""
    if not plain_password or not hashed_password:
        return False
    try:
        return bcrypt.checkpw(
            plain_password.encode("utf-8"),
            hashed_password.encode("utf-8"),
        )
    except (ValueError, TypeError):
        return False


def create_access_token(
    subject: str,
    extra_claims: Optional[Dict[str, Any]] = None,
    expires_delta: Optional[timedelta] = None,
) -> str:
    """Create a signed JWT access token with issued-at and expiration claims."""
    now = datetime.now(timezone.utc)
    expire = now + (expires_delta or timedelta(minutes=get_access_token_expire_minutes()))

    payload: Dict[str, Any] = {
        "sub": subject,
        "iat": now,
        "exp": expire,
        "type": "access",
    }
    if extra_claims:
        payload.update(extra_claims)

    return jwt.encode(payload, get_jwt_secret_key(), algorithm=get_jwt_algorithm())


def decode_access_token(token: str) -> Dict[str, Any]:
    """Decode and validate a JWT access token's signature and expiration."""
    try:
        payload = jwt.decode(
            token,
            get_jwt_secret_key(),
            algorithms=[get_jwt_algorithm()],
        )
        if not payload.get("sub"):
            raise TokenValidationError("Token missing subject claim.")
        return payload
    except jwt.ExpiredSignatureError as exc:
        raise TokenValidationError("Authentication token has expired.") from exc
    except jwt.InvalidTokenError as exc:
        raise TokenValidationError("Invalid authentication token.") from exc
