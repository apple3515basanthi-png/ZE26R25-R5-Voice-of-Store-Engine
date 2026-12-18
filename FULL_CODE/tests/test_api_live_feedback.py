from __future__ import annotations

import sqlite3
import tempfile
import unittest
from pathlib import Path
import sys

CODE_DIR = Path(__file__).resolve().parents[1]
if str(CODE_DIR) not in sys.path:
    sys.path.insert(0, str(CODE_DIR))

from fastapi.testclient import TestClient
from api.config import APISettings
from api.engine import load_engine_without_rebuild
from api.main import create_app
from api.services.live_aggregation import summarize_live_feedback
from api.storage import SQLiteFeedbackStore


class LiveFeedbackAPITests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.engine = load_engine_without_rebuild(APISettings())

    def make_app(self, directory: str, *, local=True):
        return create_app(
            settings=APISettings(application_data_dir=Path(directory)),
            engine_loader=lambda _settings: self.engine,
            local_client_check=lambda _request: local,
        )

    def create_payload(self, text="Freezer is warm and dairy products feel soft.", **extra):
        return {"text": text, "channel": "in_app", "rating": 1, **extra}

    def login_admin(self, client, app):
        app.state.auth_service.create_user("Test Admin", "admin@example.local", "test-admin-password-123", "administrator", None)
        response = client.post("/v1/auth/login", json={
            "username": "admin@example.local", "password": "test-admin-password-123",
        }, headers={"Origin": "http://localhost:3000"})
        self.assertEqual(response.status_code, 200, response.text)
        return {"Origin": "http://localhost:3000", "X-CSRF-Token": response.json()["csrf_token"]}

    def test_create_idempotency_conflict_and_retrieval(self):
        with tempfile.TemporaryDirectory() as directory:
            app = self.make_app(directory)
            with TestClient(app) as client:
                csrf = self.login_admin(client, app)
                first = client.post("/v1/feedback", json=self.create_payload(), headers={**csrf, "Idempotency-Key": "case-1"})
                self.assertEqual(first.status_code, 201, first.text)
                record = first.json()
                self.assertTrue(record["persisted"])
                self.assertEqual(record["provenance"], "live_unscored")
                self.assertEqual(record["text"], "Freezer is warm and dairy products feel soft.")
                replay = client.post("/v1/feedback", json=self.create_payload(), headers={**csrf, "Idempotency-Key": "case-1"})
                self.assertEqual(replay.json()["feedback_id"], record["feedback_id"])
                conflict = client.post("/v1/feedback", json=self.create_payload("Different text"), headers={**csrf, "Idempotency-Key": "case-1"})
                self.assertEqual(conflict.status_code, 409)
                self.assertEqual(client.get(f"/v1/feedback/{record['feedback_id']}").json()["feedback_id"], record["feedback_id"])

    def test_persistence_survives_application_restart(self):
        with tempfile.TemporaryDirectory() as directory:
            first_app = self.make_app(directory)
            with TestClient(first_app) as client:
                csrf = self.login_admin(client, first_app)
                created_response = client.post("/v1/feedback", json=self.create_payload(), headers=csrf)
                self.assertEqual(created_response.status_code, 201, created_response.text)
                created = created_response.json()
                session_cookie = client.cookies.get("zenith_session")
                csrf_cookie = client.cookies.get("zenith_csrf")
            second_app = self.make_app(directory)
            with TestClient(second_app) as restarted:
                restarted.cookies.set("zenith_session", session_cookie)
                restarted.cookies.set("zenith_csrf", csrf_cookie)
                found = restarted.get(f"/v1/feedback/{created['feedback_id']}")
                self.assertEqual(found.status_code, 200, found.text)
                self.assertEqual(found.json()["text"], created["text"])
                self.assertEqual(found.json()["source"], "live")

    def test_csv_upload_accepts_valid_and_reports_bad_rows(self):
        with tempfile.TemporaryDirectory() as directory, TestClient(self.make_app(directory)) as client:
            csv_body = "text,channel,rating,store_id\nWarm freezer,in_app,1,\n,call_centre_ticket,2,\nValid text,in_app,9,\n"
            csrf = self.login_admin(client, client.app)
            response = client.post(
                "/v1/feedback/upload",
                files={"file": ("feedback.csv", csv_body.encode(), "text/csv")},
                headers={**csrf, "Idempotency-Key": "batch-1"},
            )
            self.assertEqual(response.status_code, 200, response.text)
            body = response.json()
            self.assertEqual((body["accepted"], body["rejected"]), (1, 2))
            self.assertEqual([error["row"] for error in body["errors"]], [3, 4])
            repeat = client.post(
                "/v1/feedback/upload",
                files={"file": ("feedback.csv", csv_body.encode(), "text/csv")},
                headers={**csrf, "Idempotency-Key": "batch-1"},
            )
            self.assertEqual(repeat.json()["items"][0]["feedback_id"], body["items"][0]["feedback_id"])

    def test_input_validation_filters_pagination_and_source_boundary(self):
        with tempfile.TemporaryDirectory() as directory, TestClient(self.make_app(directory)) as client:
            csrf = self.login_admin(client, client.app)
            blank = client.post("/v1/feedback", json={"text": "  "}, headers=csrf)
            self.assertEqual(blank.status_code, 422)
            invalid_store = client.post("/v1/feedback", json=self.create_payload(store_id="NOT-A-STORE"), headers=csrf)
            self.assertEqual(invalid_store.status_code, 422)
            a = client.post("/v1/feedback", json=self.create_payload("Warm freezer issue"), headers=csrf).json()
            b = client.post("/v1/feedback", json=self.create_payload("Checkout queue is very long", rating=2), headers=csrf).json()
            page = client.get("/v1/feedback?limit=1&offset=0&source=live")
            self.assertEqual(page.status_code, 200)
            self.assertEqual(page.json()["total"], 2)
            self.assertEqual(len(page.json()["items"]), 1)
            filtered = client.get(f"/v1/feedback?store_id=ST-000-NONE")
            self.assertEqual(filtered.json()["total"], 0)
            combined = client.get("/v1/feedback?source=all&limit=10")
            self.assertEqual(combined.status_code, 200, combined.text)
            self.assertEqual(combined.json()["total"], 39771)
            self.assertEqual(client.get("/v1/feedback?week_start=2026-12-18").status_code, 422)

    def test_routes_are_loopback_guarded_and_preview_is_unchanged(self):
        with tempfile.TemporaryDirectory() as directory, TestClient(self.make_app(directory, local=False)) as client:
            self.assertEqual(client.post("/v1/feedback", json=self.create_payload()).status_code, 403)
            self.assertEqual(client.get("/v1/feedback").status_code, 403)
        with tempfile.TemporaryDirectory() as directory, TestClient(self.make_app(directory)) as client:
            csrf = self.login_admin(client, client.app)
            preview = client.post("/v1/feedback/preview", json=self.create_payload(), headers=csrf)
            self.assertTrue(preview.json()["preview_only"])
            self.assertFalse(preview.json()["persisted"])

    def test_transaction_failure_rolls_back_and_live_summary_is_separate(self):
        with tempfile.TemporaryDirectory() as directory:
            store = SQLiteFeedbackStore(Path(directory) / "db.sqlite3")
            store.initialize()
            connection = sqlite3.connect(store.database_path)
            try:
                connection.execute("CREATE TRIGGER fail_live_insert BEFORE INSERT ON live_feedback BEGIN SELECT RAISE(ABORT, 'forced'); END")
                connection.commit()
            finally:
                connection.close()
            with self.assertRaises(sqlite3.IntegrityError):
                store.insert({
                    "feedback_id": "f", "text": "x", "created_at": "2026-01-01T00:00:00+00:00",
                    "store_id_provenance": "no_locality_match", "issue_type_id": "IT01", "issue_type": "x",
                    "severity": "low", "actionable": False, "owner_function": "None (not actionable)",
                    "escalation_level": "no_action", "priority_rank": 0, "operational_task_created": False,
                    "recommended_action": "", "suggested_response_target": "", "confidence": {},
                }, None, "fp")
            self.assertEqual(store.list({}, 10, 0)[1], 0)
        summary = summarize_live_feedback([
            {"issue_type_id": "IT10", "actionable": True, "severity": "high", "owner_function": "Store Ops", "priority_rank": 3, "store_id_resolved": "S1"},
            {"issue_type_id": "NI01", "actionable": False, "severity": "low", "owner_function": "None (not actionable)", "priority_rank": 0, "store_id_resolved": None},
        ])
        self.assertEqual(summary["total_new_feedback"], 2)
        self.assertEqual(summary["operational_issues"], 1)
        self.assertEqual(summary["actionable_feedback"], 1)
        self.assertEqual(summary["high_critical_feedback"], 1)
        self.assertEqual(summary["affected_stores"], 1)
        self.assertEqual(summary["source"], "live_unscored")


if __name__ == "__main__":
    unittest.main()
