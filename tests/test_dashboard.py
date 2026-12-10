"""Pytest suite verifying user-specific dashboard statistics, analytics, and CSV exports."""


class TestDashboardAndAnalytics:
    """User-isolated dashboard KPI and status breakdown tests."""

    @staticmethod
    def _add_app(client, headers, company, status):
        res = client.post(
            "/api/applications",
            headers=headers,
            json={
                "company_name": company,
                "job_role": "Software Engineer",
                "status": status,
            },
        )
        assert res.status_code == 201
        return res.json()["data"]

    def test_verify_total_application_count(self, client, user_a_auth):
        _, headers_a = user_a_auth

        self._add_app(client, headers_a, "Google", "Applied")
        self._add_app(client, headers_a, "Microsoft", "Interview")
        self._add_app(client, headers_a, "Stripe", "Offer Received")

        dash = client.get("/api/dashboard", headers=headers_a)
        assert dash.status_code == 200
        body = dash.json()
        assert body["kpis"]["total_applications"] == 3

    def test_verify_application_counts_by_status(self, client, user_a_auth):
        _, headers_a = user_a_auth

        self._add_app(client, headers_a, "Company 1", "Applied")
        self._add_app(client, headers_a, "Company 2", "Applied")
        self._add_app(client, headers_a, "Company 3", "Assessment")
        self._add_app(client, headers_a, "Company 4", "Interview")
        self._add_app(client, headers_a, "Company 5", "Offer Received")
        self._add_app(client, headers_a, "Company 6", "Rejected")

        dash = client.get("/api/dashboard", headers=headers_a)
        assert dash.status_code == 200
        body = dash.json()
        assert body["status_distribution"] == {
            "Applied": 2,
            "Assessment": 1,
            "Interview": 1,
            "Offer Received": 1,
            "Rejected": 1,
        }
        assert body["kpis"]["offers_received"] == 1
        assert body["kpis"]["rejected_applications"] == 1

    def test_verify_user_specific_dashboard_statistics(self, client, user_a_auth, user_b_auth):
        _, headers_a = user_a_auth
        _, headers_b = user_b_auth

        # User A creates 3 applications (including 2 offers)
        self._add_app(client, headers_a, "AlphaCorp", "Offer Received")
        self._add_app(client, headers_a, "BetaCorp", "Selected")
        self._add_app(client, headers_a, "GammaCorp", "Applied")

        # User B creates 1 rejected application
        self._add_app(client, headers_b, "DeltaCorp", "Rejected")

        dash_a = client.get("/api/dashboard", headers=headers_a).json()
        dash_b = client.get("/api/dashboard", headers=headers_b).json()

        assert dash_a["applicant_name"] == "Alice Developer"
        assert dash_a["kpis"]["total_applications"] == 3
        assert dash_a["kpis"]["offers_received"] == 2
        assert dash_a["kpis"]["rejected_applications"] == 0
        assert "DeltaCorp" not in dash_a["company_distribution"]

        assert dash_b["applicant_name"] == "Bob Engineer"
        assert dash_b["kpis"]["total_applications"] == 1
        assert dash_b["kpis"]["offers_received"] == 0
        assert dash_b["kpis"]["rejected_applications"] == 1
        assert dash_b["status_distribution"] == {"Rejected": 1}
        assert "AlphaCorp" not in dash_b["company_distribution"]

    def test_csv_export_is_user_isolated(self, client, user_a_auth, user_b_auth):
        _, headers_a = user_a_auth
        _, headers_b = user_b_auth

        self._add_app(client, headers_a, "UserAOnlyCompany", "Applied")
        self._add_app(client, headers_b, "UserBOnlyCompany", "Applied")

        export_a = client.get("/api/export/applications", headers=headers_a)
        assert export_a.status_code == 200
        csv_text_a = export_a.text
        assert "UserAOnlyCompany" in csv_text_a
        assert "UserBOnlyCompany" not in csv_text_a
