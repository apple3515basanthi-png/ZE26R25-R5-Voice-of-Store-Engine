from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

CODE_DIR = Path(__file__).resolve().parents[1]
if str(CODE_DIR) not in sys.path:
    sys.path.insert(0, str(CODE_DIR))

from fastapi.testclient import TestClient
from api.config import APISettings
from api.engine import load_engine_without_rebuild
from api.main import create_app


ORIGIN = "http://localhost:3000"


class DashboardAPITests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.engine = load_engine_without_rebuild(APISettings())

    def make_app(self, directory: str):
        return create_app(
            settings=APISettings(application_data_dir=Path(directory)),
            engine_loader=lambda _settings: self.engine,
            local_client_check=lambda _request: True,
        )

    @staticmethod
    def login(client, app, *, role="administrator", region=None):
        email = f"{role}-{region or 'all'}@example.local"
        app.state.auth_service.create_user("Dashboard Test", email, "temporary-test-password-789", role, region)
        response = client.post("/v1/auth/login", json={
            "username": email, "password": "temporary-test-password-789",
        }, headers={"Origin": ORIGIN})
        if response.status_code != 200:
            raise AssertionError(response.text)
        return {"Origin": ORIGIN, "X-CSRF-Token": response.json()["csrf_token"]}

    def test_dashboard_endpoints_use_real_artifacts_and_require_auth(self):
        with tempfile.TemporaryDirectory() as directory, TestClient(self.make_app(directory)) as client:
            self.assertEqual(client.get("/v1/overview").status_code, 401)
            self.login(client, client.app)
            self.assertEqual(client.get("/v1/feedback?source=live").json()["total"], 0)
            self.assertEqual(client.get("/v1/overview?source=live").json()["total_feedback"], 0)
            self.assertEqual(client.get("/v1/overview?week_start=2026-12-18").status_code, 422)
            overview = client.get("/v1/overview").json()
            self.assertEqual(overview["total_feedback"], 39769)
            self.assertEqual(overview["emerging_alerts"], 78)
            self.assertEqual(overview["evaluation_scope"], "dashboard_counts_not_model_evaluation")
            self.assertTrue(overview["severity_distribution"])
            self.assertTrue(overview["department_distribution"])
            self.assertTrue(overview["alert_summary"])
            self.assertEqual(len(overview["recent_alerts"]), 5)

            feedback = client.get("/v1/feedback?source=historical&limit=3").json()
            self.assertEqual(feedback["total"], 39769)
            self.assertEqual(len(feedback["items"]), 3)
            self.assertTrue(all(item["source"] == "historical" for item in feedback["items"]))
            self.assertTrue(all(item["confidence"] is None for item in feedback["items"]))

            alerts = client.get("/v1/emerging-issues?limit=100").json()
            self.assertEqual(alerts["total"], 78)
            self.assertTrue(all(len(item["evidence_feedback_ids"]) >= 2 for item in alerts["items"]))
            self.assertTrue(all(item["confidence_type"] == "heuristic_not_probability" for item in alerts["items"]))

            routing = client.get("/v1/owner-routing?source=historical&limit=2").json()
            self.assertEqual(routing["total_records"], 39769)
            self.assertEqual(len(routing["items"]), 2)
            self.assertGreater(routing["actionable_tasks"], len(routing["items"]))
            self.assertIn("owner_function", routing["department_distribution"][0])
            self.assertIn("count", routing["priority_distribution"][0])

            briefs = client.get("/v1/weekly-briefs?region=East&limit=1").json()
            self.assertEqual(briefs["total"], 26)
            brief = briefs["items"][0]
            self.assertGreater(brief["stores_in_region"], 0)
            if brief["top_issues"]:
                issue = brief["top_issues"][0]
                self.assertEqual(len(issue["affected_store_ids"]), issue["affected_stores_count"])
                self.assertIn("actionable_count", issue)
                self.assertIn("wow_delta", issue)
                self.assertIn("quotes", issue)
                self.assertIn("owner_function", issue)
            self.assertEqual(client.get(brief["preview_url"]).status_code, 200)
            download = client.get(brief["download_url"])
            self.assertEqual(download.status_code, 200)
            self.assertIn("attachment; filename=", download.headers["content-disposition"])

            performance = client.get("/v1/model-performance").json()
            self.assertFalse(performance["freshly_computed"])
            self.assertEqual(performance["hidden_test"], "unknown")
            self.assertIsInstance(performance["temporal_oof"]["combined_classification_score"], (int, float))
            self.assertIsInstance(performance["official_public_causal"]["primary_score"], (int, float))
            self.assertIsInstance(performance["official_public_causal"]["classification_score"], (int, float))
            self.assertIsInstance(performance["official_public_causal"]["lead_score"], (int, float))
            self.assertIsInstance(performance["public_incident_detection"]["public_incident_lead_weeks"], (int, float))
            self.assertIsInstance(performance["full_public_in_sample"]["classification_score"], (int, float))
            self.assertIsInstance(performance["full_public_in_sample"]["primary_score"], (int, float))
            self.assertIn("metric_name", performance["baseline_comparison"][0])
            self.assertIn("baseline_value", performance["baseline_comparison"][0])
            self.assertIn("final_value", performance["baseline_comparison"][0])
            self.assertEqual(client.get("/v1/stores").status_code, 200)

    def test_live_submission_updates_live_and_combined_dashboards_without_recounting_history(self):
        with tempfile.TemporaryDirectory() as directory, TestClient(self.make_app(directory)) as client:
            csrf = self.login(client, client.app)
            before = client.get("/v1/overview?source=all").json()
            created = client.post("/v1/feedback", json={
                "text": "Unique canary zebra feedback phrase for live API refresh.",
                "channel": "in_app", "rating": 2,
            }, headers=csrf)
            self.assertEqual(created.status_code, 201, created.text)
            feedback_id = created.json()["feedback_id"]

            live = client.get("/v1/overview?source=live").json()
            combined = client.get("/v1/overview?source=all").json()
            self.assertEqual(live["live_feedback_count"], 1)
            self.assertEqual(live["emerging_alerts"], 0)
            self.assertEqual(combined["historical_feedback_count"], 39769)
            self.assertEqual(combined["live_feedback_count"], 1)
            self.assertEqual(combined["total_feedback"], before["total_feedback"] + 1)
            page = client.get("/v1/feedback?source=all&search=canary%20zebra").json()
            self.assertEqual(page["total"], 1)
            self.assertEqual(page["items"][0]["feedback_id"], feedback_id)
            self.assertEqual(client.get("/v1/emerging-issues?source=live").json()["total"], 0)

    def test_regional_manager_is_server_scoped_for_dashboards_and_briefs(self):
        with tempfile.TemporaryDirectory() as directory, TestClient(self.make_app(directory)) as client:
            self.login(client, client.app, role="regional_manager", region="East")
            overview = client.get("/v1/overview").json()
            self.assertTrue(all(item["region"] == "East" for item in overview["regional_comparison"]))
            feedback = client.get("/v1/feedback?source=historical&limit=20").json()
            self.assertGreater(feedback["total"], 0)
            self.assertTrue(all(item["region"] == "East" for item in feedback["items"]))
            alerts = client.get("/v1/emerging-issues?limit=100").json()
            self.assertTrue(all(item["region"] == "East" for item in alerts["items"]))
            routing = client.get("/v1/owner-routing?source=historical&limit=20").json()
            self.assertTrue(all(item["region"] == "East" for item in routing["items"]))
            self.assertEqual(client.get("/v1/overview?region=West").status_code, 403)
            self.assertEqual(client.get("/v1/feedback?region=West").status_code, 403)
            self.assertEqual(client.get("/v1/emerging-issues?region=West").status_code, 403)
            self.assertEqual(client.get("/v1/owner-routing?region=West").status_code, 403)
            self.assertEqual(client.get("/v1/weekly-briefs?region=West").status_code, 403)
            self.assertEqual(client.get("/v1/weekly-briefs/West/2026-03-30/preview").status_code, 403)
            west_feedback_id = client.app.state.dashboard_data_service.records("historical").loc[
                lambda frame: frame["region"].eq("West"), "feedback_id"
            ].iloc[0]
            cross_region = client.get(f"/v1/feedback/{west_feedback_id}")
            unknown = client.get("/v1/feedback/not-a-real-feedback-id")
            self.assertEqual(cross_region.status_code, 404)
            self.assertEqual(cross_region.json()["error"]["code"], unknown.json()["error"]["code"])
            self.assertEqual(cross_region.json()["error"]["message"], unknown.json()["error"]["message"])


if __name__ == "__main__":
    unittest.main()
