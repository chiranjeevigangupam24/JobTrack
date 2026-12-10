"""Pytest suite verifying job application CRUD, interviews, and strict multi-user isolation."""


class TestJobApplications:
    """User-owned job application CRUD and cross-user isolation tests."""

    @staticmethod
    def _create_app(client, headers, company="Google", role="Backend Engineer", status="Applied"):
        return client.post(
            "/api/applications",
            headers=headers,
            json={
                "company_name": company,
                "job_role": role,
                "location": "Remote",
                "job_type": "Full-time",
                "status": status,
                "min_salary": 100000,
                "max_salary": 140000,
                "job_url": "careers.google.com/jobs/123",
            },
        )

    def test_create_job_application(self, client, user_a_auth):
        user_data, headers = user_a_auth
        res = self._create_app(client, headers, company="Stripe", role="API Engineer")
        assert res.status_code == 201
        body = res.json()
        assert body["success"] is True
        app_obj = body["data"]
        assert app_obj["company_name"] == "Stripe"
        assert app_obj["job_role"] == "API Engineer"
        assert app_obj["user_id"] == user_data["user"]["id"]
        assert app_obj["job_url"] == "https://careers.google.com/jobs/123"
        assert app_obj["salary_display"] == "$100,000 - $140,000"

    def test_retrieve_all_applications_is_user_scoped(self, client, user_a_auth, user_b_auth):
        _, headers_a = user_a_auth
        _, headers_b = user_b_auth

        self._create_app(client, headers_a, company="Google")
        self._create_app(client, headers_a, company="Microsoft")
        self._create_app(client, headers_b, company="Netflix")

        res_a = client.get("/api/applications", headers=headers_a)
        assert res_a.status_code == 200
        companies_a = {a["company_name"] for a in res_a.json()}
        assert companies_a == {"Google", "Microsoft"}

        res_b = client.get("/api/applications", headers=headers_b)
        assert res_b.status_code == 200
        companies_b = {a["company_name"] for a in res_b.json()}
        assert companies_b == {"Netflix"}

    def test_retrieve_specific_application(self, client, user_a_auth):
        _, headers_a = user_a_auth
        created = self._create_app(client, headers_a, company="Amazon").json()["data"]
        app_id = created["application_id"]

        res = client.get(f"/api/applications/{app_id}", headers=headers_a)
        assert res.status_code == 200
        assert res.json()["company_name"] == "Amazon"

        missing = client.get("/api/applications/APP-DOESNOTEXIST", headers=headers_a)
        assert missing.status_code == 404

    def test_update_application(self, client, user_a_auth):
        _, headers_a = user_a_auth
        created = self._create_app(client, headers_a, company="Apple", status="Applied").json()["data"]
        app_id = created["application_id"]

        upd = client.put(
            f"/api/applications/{app_id}",
            headers=headers_a,
            json={"status": "Interview", "notes": "Recruiter call went great"},
        )
        assert upd.status_code == 200
        updated_data = upd.json()["data"]
        assert updated_data["status"] == "Interview"
        assert updated_data["notes"] == "Recruiter call went great"

    def test_delete_application(self, client, user_a_auth):
        _, headers_a = user_a_auth
        created = self._create_app(client, headers_a, company="Meta").json()["data"]
        app_id = created["application_id"]

        delete_res = client.delete(f"/api/applications/{app_id}", headers=headers_a)
        assert delete_res.status_code == 200
        assert delete_res.json()["success"] is True

        fetch_after = client.get(f"/api/applications/{app_id}", headers=headers_a)
        assert fetch_after.status_code == 404

    def test_prevent_access_to_another_users_application(self, client, user_a_auth, user_b_auth):
        _, headers_a = user_a_auth
        _, headers_b = user_b_auth

        app_a = self._create_app(client, headers_a, company="SecretCorp").json()["data"]
        app_id = app_a["application_id"]

        res = client.get(f"/api/applications/{app_id}", headers=headers_b)
        assert res.status_code == 403
        assert res.json()["error_code"] == "FORBIDDEN"

    def test_prevent_modification_of_another_users_application(self, client, user_a_auth, user_b_auth):
        _, headers_a = user_a_auth
        _, headers_b = user_b_auth

        app_a = self._create_app(client, headers_a, company="OpenAI", status="Applied").json()["data"]
        app_id = app_a["application_id"]

        res = client.put(
            f"/api/applications/{app_id}",
            headers=headers_b,
            json={"status": "Rejected", "notes": "Unauthorized edit attempt"},
        )
        assert res.status_code == 403

        # Confirm User A's record was untouched
        verify_a = client.get(f"/api/applications/{app_id}", headers=headers_a)
        assert verify_a.status_code == 200
        assert verify_a.json()["status"] == "Applied"

    def test_prevent_deletion_of_another_users_application(self, client, user_a_auth, user_b_auth):
        _, headers_a = user_a_auth
        _, headers_b = user_b_auth

        app_a = self._create_app(client, headers_a, company="Anthropic").json()["data"]
        app_id = app_a["application_id"]

        res = client.delete(f"/api/applications/{app_id}", headers=headers_b)
        assert res.status_code == 403

        # Confirm User A's record still exists
        verify_a = client.get(f"/api/applications/{app_id}", headers=headers_a)
        assert verify_a.status_code == 200

    def test_prevent_interview_scheduling_on_another_users_application(self, client, user_a_auth, user_b_auth):
        _, headers_a = user_a_auth
        _, headers_b = user_b_auth

        app_a = self._create_app(client, headers_a, company="Google").json()["data"]
        app_id = app_a["application_id"]

        res = client.post(
            "/api/interviews",
            headers=headers_b,
            json={
                "application_id": app_id,
                "round_name": "Technical",
                "interview_date": "2026-12-20",
                "interview_time": "11:00",
            },
        )
        assert res.status_code == 403
