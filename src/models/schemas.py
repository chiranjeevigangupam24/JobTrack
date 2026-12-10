"""Pydantic v2 Request & Response Schemas for JobTrack Pro REST API.

Demonstrates advanced Pydantic v2 features:
- ``ConfigDict`` (extra ignoring, whitespace stripping, OpenAPI examples)
- ``Field`` metadata, numeric bounds (``ge``, ``le``), and string constraints
- ``@field_validator`` (mode="before" & mode="after") for URL normalization,
  salary parsing, ISO date/time parsing, and domain enum coercion
- ``@model_validator(mode="after")`` for cross-field salary range checks
- ``@computed_field`` for derived response properties (e.g., ``salary_display``)
- Strongly typed ``response_model`` schemas for OpenAPI / Swagger UI documentation
"""

from datetime import datetime
from typing import Any, Dict, List, Literal, Optional, Union

from pydantic import BaseModel, ConfigDict, EmailStr, Field, computed_field, field_validator, model_validator

from src.models.application import (
    ApplicationStatus,
    InterviewMode,
    InterviewOutcome,
    InterviewStatus,
)
from src.utils.validators import ValidationError as DomainValidationError


def _normalize_optional_url(value: Any) -> Optional[str]:
    """Normalize empty strings to None and prepend https:// when missing a scheme."""
    if value is None:
        return None
    cleaned = str(value).strip()
    if not cleaned:
        return None
    if not cleaned.startswith(("http://", "https://")):
        cleaned = f"https://{cleaned}"
    return cleaned


def _parse_optional_salary(value: Any) -> Optional[float]:
    """Convert raw numeric/string salary input into a non-negative float or None."""
    if value in (None, "", "null"):
        return None
    try:
        parsed = float(value)
    except (ValueError, TypeError) as exc:
        raise ValueError(f"Salary must be a valid number (received: {value!r}).") from exc
    if parsed < 0:
        raise ValueError("Salary cannot be negative.")
    return round(parsed, 2)


def _validate_iso_date(value: Any, field_label: str) -> Optional[str]:
    """Validate optional ISO date strings (YYYY-MM-DD)."""
    if value is None:
        return None
    cleaned = str(value).strip()
    if not cleaned:
        return None
    try:
        return datetime.strptime(cleaned, "%Y-%m-%d").strftime("%Y-%m-%d")
    except ValueError as exc:
        raise ValueError(f"{field_label} must follow YYYY-MM-DD format (received: {cleaned!r}).") from exc


# ==============================================================================
# 1. Request Schemas (Inbound Validation DTOs)
# ==============================================================================


class ApplicationCreateRequest(BaseModel):
    """Pydantic schema validating payload for creating a job application."""

    model_config = ConfigDict(
        str_strip_whitespace=True,
        json_schema_extra={
            "example": {
                "company_name": "Google",
                "job_role": "Backend Python Developer",
                "location": "Bengaluru, India",
                "job_type": "Full-time",
                "min_salary": 120000,
                "max_salary": 160000,
                "job_url": "https://careers.google.com/jobs/12345",
                "status": "Applied",
                "notes": "Applied with referral",
            }
        },
    )

    company_name: str = Field(..., min_length=1, max_length=120, description="Target company name")
    job_role: str = Field(..., min_length=1, max_length=150, description="Job role or title")
    location: Optional[str] = Field("Remote", max_length=120, description="Job location")
    job_type: Optional[str] = Field("Full-time", max_length=50, description="Employment type")
    job_description: Optional[str] = Field("", max_length=5000, description="Job description or stack")
    application_date: Optional[str] = Field(None, description="ISO date (YYYY-MM-DD); defaults to today")
    application_deadline: Optional[str] = Field(None, description="Optional deadline (YYYY-MM-DD)")
    job_url: Optional[str] = Field(None, description="Job posting URL")
    min_salary: Optional[Union[float, int, str]] = Field(None, description="Minimum expected salary")
    max_salary: Optional[Union[float, int, str]] = Field(None, description="Maximum expected salary")
    status: Optional[str] = Field("Applied", description="Initial application status")
    notes: Optional[str] = Field("", max_length=3000, description="Personal notes or recruiter info")
    applicant_name: Optional[str] = Field("Naga Chiranjeevi", max_length=100, description="Candidate name")

    @field_validator("job_url", mode="before")
    @classmethod
    def normalize_job_url(cls, v: Any) -> Optional[str]:
        return _normalize_optional_url(v)

    @field_validator("min_salary", "max_salary", mode="before")
    @classmethod
    def parse_salary_fields(cls, v: Any) -> Optional[float]:
        return _parse_optional_salary(v)

    @field_validator("application_date", mode="before")
    @classmethod
    def check_application_date(cls, v: Any) -> Optional[str]:
        return _validate_iso_date(v, "application_date")

    @field_validator("application_deadline", mode="before")
    @classmethod
    def check_application_deadline(cls, v: Any) -> Optional[str]:
        return _validate_iso_date(v, "application_deadline")

    @field_validator("status", mode="before")
    @classmethod
    def validate_status_value(cls, v: Any) -> str:
        if v is None or str(v).strip() == "":
            return ApplicationStatus.APPLIED.value
        try:
            return ApplicationStatus.from_string(str(v)).value
        except DomainValidationError as exc:
            raise ValueError(str(exc)) from exc

    @model_validator(mode="after")
    def validate_salary_range(self) -> "ApplicationCreateRequest":
        """Cross-field invariant: min_salary must not exceed max_salary."""
        if isinstance(self.min_salary, (int, float)) and isinstance(self.max_salary, (int, float)):
            if self.min_salary > self.max_salary:
                raise ValueError(
                    f"Minimum salary ({self.min_salary:,.0f}) cannot exceed maximum salary ({self.max_salary:,.0f})."
                )
        return self


class ApplicationUpdateRequest(BaseModel):
    """Partial update schema for modifying an existing job application."""

    model_config = ConfigDict(str_strip_whitespace=True)

    company_name: Optional[str] = Field(None, min_length=1, max_length=120)
    job_role: Optional[str] = Field(None, min_length=1, max_length=150)
    location: Optional[str] = Field(None, max_length=120)
    job_type: Optional[str] = Field(None, max_length=50)
    job_description: Optional[str] = Field(None, max_length=5000)
    application_date: Optional[str] = None
    application_deadline: Optional[str] = None
    job_url: Optional[str] = None
    min_salary: Optional[Union[float, int, str]] = None
    max_salary: Optional[Union[float, int, str]] = None
    status: Optional[str] = None
    notes: Optional[str] = Field(None, max_length=3000)
    applicant_name: Optional[str] = Field(None, max_length=100)

    @field_validator("job_url", mode="before")
    @classmethod
    def normalize_job_url(cls, v: Any) -> Optional[str]:
        return _normalize_optional_url(v)

    @field_validator("min_salary", "max_salary", mode="before")
    @classmethod
    def parse_salary_fields(cls, v: Any) -> Optional[float]:
        return _parse_optional_salary(v)

    @field_validator("application_date", mode="before")
    @classmethod
    def check_application_date(cls, v: Any) -> Optional[str]:
        return _validate_iso_date(v, "application_date")

    @field_validator("application_deadline", mode="before")
    @classmethod
    def check_application_deadline(cls, v: Any) -> Optional[str]:
        return _validate_iso_date(v, "application_deadline")

    @field_validator("status", mode="before")
    @classmethod
    def check_status(cls, v: Any) -> Optional[str]:
        if v is None or str(v).strip() == "":
            return None
        try:
            return ApplicationStatus.from_string(str(v)).value
        except DomainValidationError as exc:
            raise ValueError(str(exc)) from exc

    @model_validator(mode="after")
    def validate_salary_range(self) -> "ApplicationUpdateRequest":
        if isinstance(self.min_salary, (int, float)) and isinstance(self.max_salary, (int, float)):
            if self.min_salary > self.max_salary:
                raise ValueError(
                    f"Minimum salary ({self.min_salary:,.0f}) cannot exceed maximum salary ({self.max_salary:,.0f})."
                )
        return self


class InterviewCreateRequest(BaseModel):
    """Pydantic schema for scheduling a new interview round."""

    model_config = ConfigDict(str_strip_whitespace=True)

    application_id: str = Field(..., min_length=3, description="Parent application ID (e.g. APP-12345678)")
    round_name: str = Field(..., min_length=1, max_length=100, description="Round title (e.g. Technical)")
    interview_date: str = Field(..., description="Scheduled date in YYYY-MM-DD format")
    interview_time: str = Field(..., description="Scheduled 24-hour time in HH:MM format")
    interview_mode: Optional[str] = Field(InterviewMode.ONLINE.value, description="Online / Video, In-person, or Phone")
    meeting_link: Optional[str] = Field(None, description="Video link URL")
    prep_notes: Optional[str] = Field("", max_length=3000, description="Preparation topics or feedback")

    @field_validator("interview_date")
    @classmethod
    def validate_iv_date(cls, v: str) -> str:
        parsed = _validate_iso_date(v, "interview_date")
        if not parsed:
            raise ValueError("interview_date is required.")
        return parsed

    @field_validator("interview_time")
    @classmethod
    def validate_iv_time(cls, v: str) -> str:
        try:
            return datetime.strptime(v.strip(), "%H:%M").strftime("%H:%M")
        except ValueError as exc:
            raise ValueError(f"interview_time must be in HH:MM 24-hour format (received: {v!r}).") from exc

    @field_validator("meeting_link", mode="before")
    @classmethod
    def normalize_meeting_link(cls, v: Any) -> Optional[str]:
        return _normalize_optional_url(v)


class InterviewUpdateRequest(BaseModel):
    """Partial update schema for editing an interview round."""

    model_config = ConfigDict(str_strip_whitespace=True)

    round_name: Optional[str] = Field(None, min_length=1, max_length=100)
    interview_date: Optional[str] = None
    interview_time: Optional[str] = None
    interview_mode: Optional[str] = None
    meeting_link: Optional[str] = None
    interview_status: Optional[str] = None
    prep_notes: Optional[str] = Field(None, max_length=3000)
    outcome: Optional[str] = None

    @field_validator("interview_date", mode="before")
    @classmethod
    def check_iv_date(cls, v: Any) -> Optional[str]:
        return _validate_iso_date(v, "interview_date")

    @field_validator("interview_time", mode="before")
    @classmethod
    def check_iv_time(cls, v: Any) -> Optional[str]:
        if v is None or str(v).strip() == "":
            return None
        try:
            return datetime.strptime(str(v).strip(), "%H:%M").strftime("%H:%M")
        except ValueError as exc:
            raise ValueError(f"interview_time must be in HH:MM format (received: {v!r}).") from exc

    @field_validator("meeting_link", mode="before")
    @classmethod
    def normalize_meeting_link(cls, v: Any) -> Optional[str]:
        return _normalize_optional_url(v)

    @field_validator("interview_status", mode="before")
    @classmethod
    def check_iv_status(cls, v: Any) -> Optional[str]:
        if v is None or str(v).strip() == "":
            return None
        try:
            return InterviewStatus.from_string(str(v)).value
        except DomainValidationError as exc:
            raise ValueError(str(exc)) from exc

    @field_validator("outcome", mode="before")
    @classmethod
    def check_iv_outcome(cls, v: Any) -> Optional[str]:
        if v is None or str(v).strip() == "":
            return None
        try:
            return InterviewOutcome.from_string(str(v)).value
        except DomainValidationError as exc:
            raise ValueError(str(exc)) from exc


class InterviewOutcomeRequest(BaseModel):
    """Schema for recording the outcome of an interview round."""

    model_config = ConfigDict(str_strip_whitespace=True)

    outcome: str = Field(..., description="Passed, Failed, or Pending")
    notes: Optional[str] = Field("", max_length=3000, description="Feedback or reflections")

    @field_validator("outcome")
    @classmethod
    def validate_outcome_enum(cls, v: str) -> str:
        try:
            return InterviewOutcome.from_string(v).value
        except DomainValidationError as exc:
            raise ValueError(str(exc)) from exc


class InterviewCancelRequest(BaseModel):
    """Schema for cancelling a scheduled interview round."""

    model_config = ConfigDict(str_strip_whitespace=True)

    reason: Optional[str] = Field("", max_length=500, description="Reason for cancellation")


class SettingsUpdateRequest(BaseModel):
    """Schema for updating candidate preferences with strict bounds checking."""

    model_config = ConfigDict(str_strip_whitespace=True)

    applicant_name: Optional[str] = Field(None, min_length=1, max_length=100)
    theme_mode: Optional[Literal["light", "dark"]] = None
    reminder_window_days: Optional[int] = Field(None, ge=1, le=90)
    default_application_status: Optional[str] = None
    date_display_format: Optional[str] = None

    @field_validator("theme_mode", mode="before")
    @classmethod
    def normalize_theme(cls, v: Any) -> Optional[str]:
        if v is None or str(v).strip() == "":
            return None
        return str(v).strip().lower()

    @field_validator("default_application_status", mode="before")
    @classmethod
    def check_default_status(cls, v: Any) -> Optional[str]:
        if v is None or str(v).strip() == "":
            return None
        try:
            return ApplicationStatus.from_string(str(v)).value
        except DomainValidationError as exc:
            raise ValueError(str(exc)) from exc


# ==============================================================================
# 2. Response Schemas (Outbound Serialization & OpenAPI Contracts)
# ==============================================================================


class InterviewResponse(BaseModel):
    """Serialized representation of an interview round."""

    interview_id: str
    application_id: str
    round_name: str
    interview_date: str
    interview_time: str
    interview_mode: str
    meeting_link: Optional[str] = None
    interview_status: str
    prep_notes: str = ""
    outcome: str
    created_at: str
    updated_at: str


class FlattenedInterviewResponse(InterviewResponse):
    """Interview enriched with parent application company & role metadata."""

    company_name: str
    job_role: str
    application_status: str


class ApplicationResponse(BaseModel):
    """Serialized representation of a job application with computed salary summary."""

    application_id: str
    company_name: str
    job_role: str
    location: str
    job_type: str
    job_description: str = ""
    application_date: str
    application_deadline: Optional[str] = None
    job_url: Optional[str] = None
    min_salary: Optional[float] = None
    max_salary: Optional[float] = None
    status: str
    notes: str = ""
    applicant_name: str = "Naga Chiranjeevi"
    user_id: Optional[str] = None
    created_at: str
    updated_at: str
    interviews: List[InterviewResponse] = Field(default_factory=list)

    @computed_field  # type: ignore[prop-decorator]
    @property
    def salary_display(self) -> str:
        """Human-friendly salary string derived automatically by Pydantic."""
        if self.min_salary is not None and self.max_salary is not None:
            if self.min_salary == self.max_salary:
                return f"${self.min_salary:,.0f}"
            return f"${self.min_salary:,.0f} - ${self.max_salary:,.0f}"
        if self.min_salary is not None:
            return f"From ${self.min_salary:,.0f}"
        if self.max_salary is not None:
            return f"Up to ${self.max_salary:,.0f}"
        return "Not Disclosed"


class ApplicationMutationResponse(BaseModel):
    """Standard mutation envelope returning the created or updated application."""

    success: bool = True
    data: ApplicationResponse


class InterviewMutationResponse(BaseModel):
    """Standard mutation envelope returning the created or updated interview."""

    success: bool = True
    data: InterviewResponse


class DeleteResponse(BaseModel):
    """Confirmation envelope for deletions and seed actions."""

    success: bool = True
    message: str


class HealthResponse(BaseModel):
    """System health & observability check response."""

    status: str
    service: str
    version: str
    storage_dir: str
    log_file: Optional[str] = None
    applications_loaded: int


class MetadataResponse(BaseModel):
    """Lookup lists used to populate frontend dropdown menus."""

    application_statuses: List[str]
    job_types: List[str]
    interview_rounds: List[str]
    interview_modes: List[str]
    interview_statuses: List[str]
    interview_outcomes: List[str]


class KPIStats(BaseModel):
    """Key performance indicators for the dashboard summary."""

    total_applications: int
    offers_received: int
    rejected_applications: int
    withdrawn_applications: int
    total_interviews: int
    scheduled_interviews: int
    completed_interviews: int
    interview_conversion_rate: float
    offer_conversion_rate: float
    interview_to_offer_rate: float


class DashboardResponse(BaseModel):
    """Unified dashboard payload combining KPIs, distributions, alerts, and recent rows."""

    applicant_name: str
    theme_mode: str
    kpis: KPIStats
    status_distribution: Dict[str, int]
    company_distribution: Dict[str, int]
    role_distribution: Dict[str, int]
    job_type_distribution: Dict[str, int]
    alerts: Dict[str, Any]
    recent_applications: List[ApplicationResponse]


class AnalyticsResponse(BaseModel):
    """Complete funnel analytics breakdown."""

    total_applications: int
    status_counts: Dict[str, int]
    company_counts: Dict[str, int]
    role_counts: Dict[str, int]
    job_type_counts: Dict[str, int]
    total_interviews: int
    scheduled_interviews: int
    completed_interviews: int
    cancelled_interviews: int
    rescheduled_interviews: int
    offers_received: int
    rejected_applications: int
    withdrawn_applications: int
    interview_conversion_rate: float
    offer_conversion_rate: float
    interview_to_offer_rate: float


class ReminderPairResponse(BaseModel):
    """Paired application + interview reminder payload."""

    application: ApplicationResponse
    interview: InterviewResponse


class RemindersResponse(BaseModel):
    """Reminders overview grouped into today, upcoming, and overdue buckets."""

    reference_date: str
    window_days: int
    total_reminders: int
    interviews_today: List[ReminderPairResponse]
    upcoming_interviews: List[ReminderPairResponse]
    upcoming_deadlines: List[ApplicationResponse]
    overdue_deadlines: List[ApplicationResponse]


class SettingsResponse(BaseModel):
    """Current candidate settings configuration."""

    applicant_name: str
    theme_mode: str
    reminder_window_days: int
    default_application_status: str
    date_display_format: str


class SettingsUpdateResponse(BaseModel):
    """Response wrapper returned after saving user preferences."""

    success: bool = True
    settings: SettingsResponse


class LogEntryResponse(BaseModel):
    """Single structured log record from the in-memory ring buffer."""

    timestamp: str
    level: str
    logger: str
    request_id: str
    module: str
    function: str
    line: int
    message: str


class LogsResponse(BaseModel):
    """Live runtime log diagnostics response."""

    total_returned: int
    log_file: Optional[str] = None
    logs: List[LogEntryResponse]


class APIErrorResponse(BaseModel):
    """Consistent error envelope returned by FastAPI exception handlers."""

    success: bool = False
    error_code: str
    detail: str
    request_id: Optional[str] = None


# ==============================================================================
# 3. Authentication & User Schemas
# ==============================================================================


class UserRegisterRequest(BaseModel):
    """Pydantic schema validating candidate registration payloads."""

    model_config = ConfigDict(str_strip_whitespace=True)

    full_name: str = Field(..., min_length=2, max_length=100, description="Full name of the user")
    email: EmailStr = Field(..., description="Unique email address")
    password: str = Field(..., min_length=6, max_length=72, description="Account password (6-72 chars)")
    confirm_password: str = Field(..., min_length=6, max_length=72, description="Password confirmation")

    @field_validator("email", mode="before")
    @classmethod
    def normalize_email(cls, v: Any) -> Any:
        if isinstance(v, str):
            return v.strip().lower()
        return v

    @model_validator(mode="after")
    def validate_passwords_match(self) -> "UserRegisterRequest":
        """Cross-field validation ensuring password and confirm_password match."""
        if self.password != self.confirm_password:
            raise ValueError("Password and confirm password do not match.")
        return self


class UserLoginRequest(BaseModel):
    """Pydantic schema validating user login credentials."""

    model_config = ConfigDict(str_strip_whitespace=True)

    email: EmailStr = Field(..., description="Registered email address")
    password: str = Field(..., min_length=1, max_length=72, description="Account password")

    @field_validator("email", mode="before")
    @classmethod
    def normalize_email(cls, v: Any) -> Any:
        if isinstance(v, str):
            return v.strip().lower()
        return v


class UserResponse(BaseModel):
    """Safe public representation of a user (never exposes hashed passwords)."""

    model_config = ConfigDict(from_attributes=True)

    id: str
    full_name: str
    email: EmailStr
    is_active: bool
    created_at: str


class TokenResponse(BaseModel):
    """JWT access token response returned upon login."""

    access_token: str
    token_type: str = "bearer"
    expires_in: int
    user: UserResponse


class RegisterResponse(BaseModel):
    """Registration confirmation payload including user details and initial token."""

    success: bool = True
    message: str
    access_token: str
    token_type: str = "bearer"
    expires_in: int
    user: UserResponse


class LogoutResponse(BaseModel):
    """Confirmation payload returned upon logout."""

    success: bool = True
    message: str

