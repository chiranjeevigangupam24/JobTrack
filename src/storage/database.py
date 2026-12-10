"""SQLAlchemy 2.0 SQLite Database Engine, Session Management & ORM Models.

Provides relational persistence for:
- ``users``: Registered candidate accounts with bcrypt password hashes
- ``applications``: User-owned job applications (``user_id`` foreign key)
- ``interviews``: Interview rounds linked to parent applications (cascade delete)
- ``user_settings``: Per-user dashboard & reminder preferences

Exports ``get_db()`` for FastAPI Dependency Injection and Pytest test-database overrides.
"""

from typing import Generator, List, Optional

from sqlalchemy import Boolean, Float, ForeignKey, Integer, String, Text, create_engine, event
from sqlalchemy.engine import Engine
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column, relationship, sessionmaker

from src.core.config import get_database_url
from src.utils.date_utils import get_current_datetime_iso


class Base(DeclarativeBase):
    """Declarative SQLAlchemy base class for all JobTrack ORM models."""
    pass


class UserORM(Base):
    """Registered user account stored in SQLite."""

    __tablename__ = "users"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    full_name: Mapped[str] = mapped_column(String(120), nullable=False)
    email: Mapped[str] = mapped_column(String(255), unique=True, index=True, nullable=False)
    hashed_password: Mapped[str] = mapped_column(String(255), nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_at: Mapped[str] = mapped_column(String(32), default=get_current_datetime_iso, nullable=False)

    applications: Mapped[List["ApplicationORM"]] = relationship(
        "ApplicationORM",
        back_populates="owner",
        cascade="all, delete-orphan",
    )
    settings: Mapped[Optional["UserSettingsORM"]] = relationship(
        "UserSettingsORM",
        back_populates="owner",
        uselist=False,
        cascade="all, delete-orphan",
    )


class ApplicationORM(Base):
    """User-scoped job application table."""

    __tablename__ = "applications"

    application_id: Mapped[str] = mapped_column(String(32), primary_key=True)
    user_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("users.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    company_name: Mapped[str] = mapped_column(String(120), nullable=False)
    job_role: Mapped[str] = mapped_column(String(150), nullable=False)
    location: Mapped[str] = mapped_column(String(120), default="Remote", nullable=False)
    job_type: Mapped[str] = mapped_column(String(50), default="Full-time", nullable=False)
    job_description: Mapped[str] = mapped_column(Text, default="", nullable=False)
    application_date: Mapped[str] = mapped_column(String(20), nullable=False)
    application_deadline: Mapped[Optional[str]] = mapped_column(String(20), nullable=True)
    job_url: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    min_salary: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    max_salary: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    status: Mapped[str] = mapped_column(String(40), default="Applied", nullable=False)
    notes: Mapped[str] = mapped_column(Text, default="", nullable=False)
    applicant_name: Mapped[str] = mapped_column(String(100), nullable=False)
    created_at: Mapped[str] = mapped_column(String(32), nullable=False)
    updated_at: Mapped[str] = mapped_column(String(32), nullable=False)

    owner: Mapped["UserORM"] = relationship("UserORM", back_populates="applications")
    interviews: Mapped[List["InterviewORM"]] = relationship(
        "InterviewORM",
        back_populates="application",
        cascade="all, delete-orphan",
    )


class InterviewORM(Base):
    """Interview round linked to a user-owned job application."""

    __tablename__ = "interviews"

    interview_id: Mapped[str] = mapped_column(String(32), primary_key=True)
    application_id: Mapped[str] = mapped_column(
        String(32),
        ForeignKey("applications.application_id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    user_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("users.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    round_name: Mapped[str] = mapped_column(String(100), nullable=False)
    interview_date: Mapped[str] = mapped_column(String(20), nullable=False)
    interview_time: Mapped[str] = mapped_column(String(10), nullable=False)
    interview_mode: Mapped[str] = mapped_column(String(40), default="Online / Video", nullable=False)
    meeting_link: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    interview_status: Mapped[str] = mapped_column(String(40), default="Scheduled", nullable=False)
    prep_notes: Mapped[str] = mapped_column(Text, default="", nullable=False)
    outcome: Mapped[str] = mapped_column(String(40), default="Pending", nullable=False)
    created_at: Mapped[str] = mapped_column(String(32), nullable=False)
    updated_at: Mapped[str] = mapped_column(String(32), nullable=False)

    application: Mapped["ApplicationORM"] = relationship("ApplicationORM", back_populates="interviews")


class UserSettingsORM(Base):
    """Per-user UI and reminder preferences."""

    __tablename__ = "user_settings"

    user_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("users.id", ondelete="CASCADE"),
        primary_key=True,
    )
    applicant_name: Mapped[str] = mapped_column(String(100), nullable=False)
    theme_mode: Mapped[str] = mapped_column(String(16), default="dark", nullable=False)
    reminder_window_days: Mapped[int] = mapped_column(Integer, default=7, nullable=False)
    default_application_status: Mapped[str] = mapped_column(String(40), default="Applied", nullable=False)
    date_display_format: Mapped[str] = mapped_column(String(24), default="%Y-%m-%d", nullable=False)

    owner: Mapped["UserORM"] = relationship("UserORM", back_populates="settings")


@event.listens_for(Engine, "connect")
def _enable_sqlite_foreign_keys(dbapi_connection, _connection_record) -> None:
    """Enforce foreign-key cascade rules on every SQLite connection."""
    module_name = type(dbapi_connection).__module__
    if "sqlite3" in module_name:
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()


def create_db_engine(database_url: Optional[str] = None) -> Engine:
    """Create a SQLAlchemy engine configured for SQLite or external SQL URLs."""
    url = database_url or get_database_url()
    connect_args = {"check_same_thread": False} if url.startswith("sqlite") else {}
    return create_engine(url, connect_args=connect_args, pool_pre_ping=True, future=True)


engine = create_db_engine()
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine, future=True)


def init_db(target_engine: Optional[Engine] = None) -> None:
    """Create all database tables if they do not yet exist."""
    Base.metadata.create_all(bind=target_engine or engine)


def get_db() -> Generator[Session, None, None]:
    """FastAPI database session dependency (easily overridden in Pytest)."""
    init_db()
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
