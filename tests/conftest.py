"""Pytest configuration and isolated temporary JSON test storage fixtures.

Every test receives an isolated temporary ``data/`` directory inside ``tmp_path`` and
overrides FastAPI's ``get_base_storage`` dependency so production JSON files are never touched.
"""

from pathlib import Path
from typing import Callable, Dict, Generator, Tuple

from fastapi.testclient import TestClient
import pytest

from server import app
from src.api.dependencies import get_base_storage
from src.storage.json_storage import JSONStorage


@pytest.fixture(autouse=True)
def configure_test_env(monkeypatch: pytest.MonkeyPatch) -> None:
    """Provide deterministic environment variables for JWT during tests."""
    monkeypatch.setenv("JWT_SECRET_KEY", "pytest-ephemeral-signing-key-not-used-in-prod-987654321")
    monkeypatch.setenv("JWT_ALGORITHM", "HS256")
    monkeypatch.setenv("ACCESS_TOKEN_EXPIRE_MINUTES", "60")


@pytest.fixture()
def test_storage(tmp_path: Path) -> JSONStorage:
    """Create a fresh isolated JSONStorage directory per test."""
    data_dir = tmp_path / "test_data"
    storage = JSONStorage(data_dir=data_dir)
    storage.save_users([])
    return storage


@pytest.fixture()
def client(test_storage: JSONStorage) -> Generator[TestClient, None, None]:
    """Provide a FastAPI TestClient wired to isolated JSON test storage."""
    app.dependency_overrides[get_base_storage] = lambda: test_storage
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
