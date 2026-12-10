"""Pytest configuration and isolated SQLite test database fixtures.

Every test receives a fresh SQLite database file inside ``tmp_path`` and overrides
FastAPI's ``get_db`` dependency so production data is never touched.
"""

from pathlib import Path
from typing import Callable, Dict, Generator, Tuple

from fastapi.testclient import TestClient
import pytest
from sqlalchemy.orm import Session, sessionmaker

from server import app
from src.storage.database import Base, create_db_engine, get_db


@pytest.fixture(autouse=True)
def configure_test_env(monkeypatch: pytest.MonkeyPatch) -> None:
    """Provide deterministic environment variables for JWT during tests."""
    monkeypatch.setenv("JWT_SECRET_KEY", "pytest-ephemeral-signing-key-not-used-in-prod-987654321")
    monkeypatch.setenv("JWT_ALGORITHM", "HS256")
    monkeypatch.setenv("ACCESS_TOKEN_EXPIRE_MINUTES", "60")


@pytest.fixture()
def test_db_session_factory(tmp_path: Path) -> Generator[sessionmaker, None, None]:
    """Create a brand-new SQLite test database schema per test and drop it afterwards."""
    db_file = tmp_path / "test_jobtrack.db"
    test_engine = create_db_engine(f"sqlite:///{db_file.as_posix()}")
    TestingSessionLocal = sessionmaker(
        autocommit=False,
        autoflush=False,
        bind=test_engine,
        future=True,
    )
    Base.metadata.create_all(bind=test_engine)

    try:
        yield TestingSessionLocal
    finally:
        Base.metadata.drop_all(bind=test_engine)
        test_engine.dispose()


@pytest.fixture()
def db_session(test_db_session_factory: sessionmaker) -> Generator[Session, None, None]:
    """Provide a direct SQLAlchemy Session against the isolated test SQLite database."""
    session = test_db_session_factory()
    try:
        yield session
    finally:
        session.close()


@pytest.fixture()
def client(test_db_session_factory: sessionmaker) -> Generator[TestClient, None, None]:
    """Provide a FastAPI TestClient wired to the isolated SQLite test database."""

    def override_get_db() -> Generator[Session, None, None]:
        db = test_db_session_factory()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()


@pytest.fixture()
def create_test_user(client: TestClient) -> Callable[[str, str, str], Tuple[Dict, Dict[str, str]]]:
    """Factory fixture that registers a user and returns (payload, auth_headers)."""

    def _create(full_name: str, email: str, password: str = "StrongPass123!") -> Tuple[Dict, Dict[str, str]]:
        resp = client.post(
            "/api/auth/register",
            json={
                "full_name": full_name,
                "email": email,
                "password": password,
                "confirm_password": password,
            },
        )
        assert resp.status_code == 201, resp.text
        data = resp.json()
        headers = {"Authorization": f"Bearer {data['access_token']}"}
        return data, headers

    return _create


@pytest.fixture()
def user_a_auth(create_test_user) -> Tuple[Dict, Dict[str, str]]:
    """Pre-registered User A and Bearer auth headers."""
    return create_test_user("Alice Developer", "alice@example.com", "AlicePass123!")


@pytest.fixture()
def user_b_auth(create_test_user) -> Tuple[Dict, Dict[str, str]]:
    """Pre-registered User B and Bearer auth headers."""
    return create_test_user("Bob Engineer", "bob@example.com", "BobPass123!")
