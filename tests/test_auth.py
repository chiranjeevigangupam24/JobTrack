"""Pytest suite covering registration, password hashing, login, JWT tokens, and route protection."""

from datetime import timedelta

import pytest

from src.core.security import create_access_token, decode_access_token
from src.storage.database import UserORM


class TestAuthentication:
    """Authentication & JWT authorization test cases."""

    def test_register_user_success(self, client, db_session):
        response = client.post(
            "/api/auth/register",
            json={
                "full_name": "Naga Chiranjeevi",
                "email": "Chiru@Example.com",
                "password": "SecurePassword123!",
                "confirm_password": "SecurePassword123!",
            },
        )
        assert response.status_code == 201
        body = response.json()
        assert body["success"] is True
        assert body["token_type"] == "bearer"
        assert body["access_token"]
        assert body["user"]["email"] == "chiru@example.com"
        assert body["user"]["full_name"] == "Naga Chiranjeevi"
        assert "hashed_password" not in body["user"]
        assert "password" not in body["user"]

        # Verify password was securely hashed in SQLite (never plain-text)
        stored_user = db_session.query(UserORM).filter(UserORM.email == "chiru@example.com").first()
        assert stored_user is not None
        assert stored_user.hashed_password != "SecurePassword123!"
        assert stored_user.hashed_password.startswith("$2")

    def test_register_duplicate_email_fails(self, client):
        payload = {
            "full_name": "First User",
            "email": "duplicate@example.com",
            "password": "Password123!",
            "confirm_password": "Password123!",
        }
        first = client.post("/api/auth/register", json=payload)
        assert first.status_code == 201

        second = client.post("/api/auth/register", json=payload)
        assert second.status_code == 409
        assert second.json()["error_code"] == "DUPLICATE_EMAIL"

    @pytest.mark.parametrize(
        "payload",
        [
            {
                "full_name": "User One",
                "email": "not-an-email",
                "password": "Password123!",
                "confirm_password": "Password123!",
            },
            {
                "full_name": "User Two",
                "email": "mismatch@example.com",
                "password": "Password123!",
                "confirm_password": "DifferentPassword!",
            },
            {
                "full_name": "User Three",
                "email": "short@example.com",
                "password": "123",
                "confirm_password": "123",
            },
            {
                "full_name": "A",
                "email": "shortname@example.com",
                "password": "Password123!",
                "confirm_password": "Password123!",
            },
        ],
    )
    def test_register_invalid_input_returns_422(self, client, payload):
        response = client.post("/api/auth/register", json=payload)
        assert response.status_code == 422
        assert response.json()["error_code"] == "PYDANTIC_VALIDATION_ERROR"

    def test_login_success(self, client, user_a_auth):
        response = client.post(
            "/api/auth/login",
            json={"email": "alice@example.com", "password": "AlicePass123!"},
        )
        assert response.status_code == 200
        body = response.json()
        assert body["token_type"] == "bearer"
        assert body["access_token"]
        assert body["expires_in"] > 0
        assert body["user"]["email"] == "alice@example.com"
        assert body["user"]["full_name"] == "Alice Developer"

    def test_login_incorrect_password_returns_401(self, client, user_a_auth):
        response = client.post(
            "/api/auth/login",
            json={"email": "alice@example.com", "password": "WrongPassword!"},
        )
        assert response.status_code == 401
        assert response.json()["error_code"] == "INVALID_CREDENTIALS"

    def test_login_unregistered_email_returns_401(self, client):
        response = client.post(
            "/api/auth/login",
            json={"email": "unknown@example.com", "password": "SomePassword123!"},
        )
        assert response.status_code == 401
        assert response.json()["error_code"] == "INVALID_CREDENTIALS"

    def test_jwt_token_generation_and_claims(self, client, user_a_auth):
        reg_data, _ = user_a_auth
        token = reg_data["access_token"]
        claims = decode_access_token(token)
        assert claims["sub"] == reg_data["user"]["id"]
        assert claims["email"] == "alice@example.com"
        assert claims["type"] == "access"
        assert "exp" in claims and "iat" in claims

    @pytest.mark.parametrize(
        "endpoint",
        [
            "/api/auth/me",
            "/api/applications",
            "/api/dashboard",
            "/api/interviews",
            "/api/reminders",
            "/api/analytics",
            "/api/settings",
        ],
    )
    def test_access_protected_endpoint_without_token_returns_401(self, client, endpoint):
        response = client.get(endpoint)
        assert response.status_code == 401

    def test_access_protected_endpoint_with_valid_token(self, client, user_a_auth):
        reg_data, headers = user_a_auth
        me_res = client.get("/api/auth/me", headers=headers)
        assert me_res.status_code == 200
        assert me_res.json()["id"] == reg_data["user"]["id"]

        apps_res = client.get("/api/applications", headers=headers)
        assert apps_res.status_code == 200
        assert apps_res.json() == []

    def test_access_protected_endpoint_with_invalid_token_returns_401(self, client, user_a_auth):
        bad_headers = {"Authorization": "Bearer this.is.not.a.valid.jwt"}
        res_bad = client.get("/api/applications", headers=bad_headers)
        assert res_bad.status_code == 401

        reg_data, _ = user_a_auth
        expired_token = create_access_token(
            subject=reg_data["user"]["id"],
            expires_delta=timedelta(minutes=-5),
        )
        res_expired = client.get(
            "/api/applications",
            headers={"Authorization": f"Bearer {expired_token}"},
        )
        assert res_expired.status_code == 401

    def test_logout_endpoint(self, client):
        res = client.post("/api/auth/logout")
        assert res.status_code == 200
        assert res.json()["success"] is True
