"""Authentication APIRouter: Registration, JWT Login, Session Profile & Logout."""

from fastapi import APIRouter, status

from src.api.dependencies import CurrentUserDep, DbSessionDep
from src.models.schemas import (
    LogoutResponse,
    RegisterResponse,
    TokenResponse,
    UserLoginRequest,
    UserRegisterRequest,
    UserResponse,
)
from src.services.auth_service import AuthService
from src.utils.logger import get_logger

logger = get_logger("api.auth")
router = APIRouter(prefix="/auth", tags=["Authentication"])


@router.post(
    "/register",
    status_code=status.HTTP_201_CREATED,
    response_model=RegisterResponse,
)
def register(req: UserRegisterRequest, db: DbSessionDep):
    """Register a new candidate account with bcrypt password hashing and return an initial JWT."""
    user = AuthService.register_user(
        db=db,
        full_name=req.full_name,
        email=str(req.email),
        password=req.password,
    )
    token, expires_in = AuthService.issue_token_for_user(user)
    return RegisterResponse(
        success=True,
        message="Account registered successfully.",
        access_token=token,
        token_type="bearer",
        expires_in=expires_in,
        user=UserResponse.model_validate(user),
    )


@router.post("/login", response_model=TokenResponse)
def login(req: UserLoginRequest, db: DbSessionDep):
    """Authenticate email & password and issue a signed JWT access token."""
    user = AuthService.authenticate_user(
        db=db,
        email=str(req.email),
        password=req.password,
    )
    token, expires_in = AuthService.issue_token_for_user(user)
    return TokenResponse(
        access_token=token,
        token_type="bearer",
        expires_in=expires_in,
        user=UserResponse.model_validate(user),
    )


@router.post("/logout", response_model=LogoutResponse)
def logout():
    """Confirm client session termination (stateless JWT cleared on client)."""
    logger.info("User logout endpoint called.")
    return LogoutResponse(
        success=True,
        message="Logged out successfully. Please clear your access token on the client.",
    )


@router.get("/me", response_model=UserResponse)
def get_me(current_user: CurrentUserDep):
    """Return the authenticated user's profile from the validated JWT token."""
    return UserResponse.model_validate(current_user)
