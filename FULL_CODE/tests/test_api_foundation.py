from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
import sys

CODE_DIR = Path(__file__).resolve().parents[1]
if str(CODE_DIR) not in sys.path:
    sys.path.insert(0, str(CODE_DIR))

from fastapi import Request
from fastapi.testclient import TestClient

from api.config import APISettings
from api.engine import load_engine_without_rebuild
from api.main import create_app
from api.schemas import FeedbackCreateRequest, LoginRequest


class APIFoundationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()

    def tearDown(self):
        self.temp.cleanup()

    def settings(self):
        return APISettings(application_data_dir=Path(self.temp.name) / "app_data")

    def test_app_starts_with_loaded_engine_and_health_routes(self):
        settings = self.settings()
        app = create_app(settings=settings, engine_loader=lambda _settings: object())
        with TestClient(app) as client:
            self.assertEqual(client.get("/health/live").json()["status"], "alive")
            ready = client.get("/health/ready")
            self.assertEqual(ready.status_code, 200)
            self.assertFalse(ready.json()["auto_rebuild_enabled"])
            paths = {route.path for route in app.routes if getattr(route, "methods", None)}
            self.assertTrue({"/health/live", "/health/ready"}.issubset(paths))
            self.assertIn("/v1/feedback/preview", paths)
            self.assertIn("/v1/feedback", paths)

    def test_default_engine_artifact_check_refuses_missing_files_without_retraining(self):
        with tempfile.TemporaryDirectory() as temp:
            app = create_app(settings=APISettings(project_root=Path(temp), application_data_dir=Path(temp) / "app_data"), engine_loader=load_engine_without_rebuild)
            with TestClient(app) as client:
                self.assertEqual(client.get("/health/live").status_code, 200)
                response = client.get("/health/ready")
                self.assertEqual(response.status_code, 503)
                self.assertEqual(response.json()["error"]["code"], "engine_not_ready")
                self.assertIn("issue_type_classifier.joblib", response.json()["error"]["message"])

    def test_real_saved_engine_loads_without_rebuild(self):
        app = create_app(settings=self.settings(), engine_loader=load_engine_without_rebuild)
        with TestClient(app) as client:
            self.assertEqual(client.get("/health/ready").status_code, 200)
            self.assertIsNotNone(app.state.engine_manager.engine)

    def test_preview_endpoint_returns_model_output_without_registering_persistence(self):
        app = create_app(
            settings=self.settings(),
            engine_loader=load_engine_without_rebuild,
            local_client_check=lambda _request: True,
        )
        with TestClient(app) as client:
            app.state.auth_service.create_user("Test Administrator", "test@example.local", "temporary-password-123", "administrator", None)
            login = client.post("/v1/auth/login", json={"username": "test@example.local", "password": "temporary-password-123"}, headers={"Origin": "http://localhost:3000"})
            csrf_headers = {"Origin": "http://localhost:3000", "X-CSRF-Token": login.json()["csrf_token"]}
            response = client.post("/v1/feedback/preview", json={
                "text": "The freezer is warm and dairy products are soft.",
                "channel": "in_app",
                "rating": 1,
            }, headers=csrf_headers)
            self.assertEqual(response.status_code, 200, response.text)
            body = response.json()
            self.assertTrue(body["preview_only"])
            self.assertFalse(body["persisted"])
            self.assertEqual(body["text"], "The freezer is warm and dairy products are soft.")
            self.assertNotEqual(body["feedback_id"], "__single__")
            self.assertFalse(body["confidence"]["issue_type"]["calibrated"])
            self.assertFalse(body["confidence"]["severity"]["calibrated"])
            self.assertFalse(body["confidence"]["actionability"]["calibrated"])
            invalid_store = client.post("/v1/feedback/preview", json={"text": "Warm freezer", "store_id": "NOT-A-STORE"}, headers=csrf_headers)
            self.assertEqual(invalid_store.status_code, 422)
            self.assertEqual(invalid_store.json()["error"]["code"], "validation_error")
            empty = client.post("/v1/feedback/preview", json={"text": "   "}, headers=csrf_headers)
            self.assertEqual(empty.status_code, 422)
            self.assertEqual(empty.json()["error"]["code"], "validation_error")
            # The persistent route stores separately from organiser files.
            persisted = client.post("/v1/feedback", json={"text": "not persistent"}, headers=csrf_headers)
            self.assertEqual(persisted.status_code, 201, persisted.text)
            self.assertTrue(persisted.json()["persisted"])

    def test_local_frontend_cors_is_allowed_and_other_origin_is_not(self):
        app = create_app(settings=self.settings(), engine_loader=lambda _settings: object(), local_client_check=lambda _request: True)
        with TestClient(app) as client:
            allowed = client.options(
                "/health/live",
                headers={
                    "Origin": "http://localhost:3000",
                    "Access-Control-Request-Method": "GET",
                    "Access-Control-Request-Headers": "content-type",
                },
            )
            self.assertEqual(allowed.status_code, 200)
            self.assertEqual(allowed.headers.get("access-control-allow-origin"), "http://localhost:3000")
            blocked = client.get("/health/live", headers={"Origin": "http://evil.example"})
            self.assertNotIn("access-control-allow-origin", blocked.headers)

    def test_feedback_post_preflights_allow_frontend_csrf_and_idempotency_headers(self):
        app = create_app(settings=self.settings(), engine_loader=lambda _settings: object(), local_client_check=lambda _request: True)
        requested_headers = "content-type,x-csrf-token,idempotency-key"
        with TestClient(app) as client:
            for path in ("/v1/feedback/preview", "/v1/feedback", "/v1/feedback/upload"):
                with self.subTest(path=path):
                    response = client.options(path, headers={
                        "Origin": "http://localhost:3000",
                        "Access-Control-Request-Method": "POST",
                        "Access-Control-Request-Headers": requested_headers,
                    })
                    self.assertEqual(response.status_code, 200, response.text)
                    self.assertEqual(response.headers.get("access-control-allow-origin"), "http://localhost:3000")
                    self.assertEqual(response.headers.get("access-control-allow-credentials"), "true")
                    self.assertIn("POST", response.headers.get("access-control-allow-methods", ""))
                    allowed = {header.strip().lower() for header in response.headers.get("access-control-allow-headers", "").split(",")}
                    self.assertTrue({"content-type", "x-csrf-token", "idempotency-key"}.issubset(allowed))

    def test_request_id_and_consistent_validation_error(self):
        app = create_app(settings=self.settings(), engine_loader=lambda _settings: object(), local_client_check=lambda _request: True)

        # Test-only route validates the contract type; no business route is added to the shipped app.
        @app.post("/_test/feedback-contract")
        async def validate_feedback_contract(payload: FeedbackCreateRequest, request: Request):
            return {"text": payload.text, "request_id": request.state.request_id}

        with TestClient(app) as client:
            response = client.post(
                "/_test/feedback-contract",
                json={"text": "   "},
                headers={"X-Request-ID": "trace-123"},
            )
            self.assertEqual(response.status_code, 422)
            self.assertEqual(response.json()["error"]["code"], "validation_error")
            self.assertEqual(response.headers["x-request-id"], "trace-123")
            self.assertEqual(response.json()["error"]["request_id"], "trace-123")
            self.assertNotIn("input", response.json()["error"]["details"][0])
            missing = client.get("/v1/feedback?source=historical")
            self.assertEqual(missing.status_code, 401)
            self.assertEqual(missing.json()["error"]["code"], "unauthenticated")

    def test_preview_denies_non_loopback_client(self):
        app = create_app(settings=self.settings(), engine_loader=lambda _settings: object())
        with TestClient(app) as client:
            response = client.post("/v1/feedback/preview", json={"text": "A local-only preview."})
            self.assertEqual(response.status_code, 403)
            self.assertEqual(response.json()["error"]["code"], "forbidden")

    def test_contract_schema_constraints_and_no_password_echo(self):
        payload = FeedbackCreateRequest(text="  English, தமிழ் and emoji 🙂  ", rating=5, channel="new_channel")
        self.assertEqual(payload.text, "  English, தமிழ் and emoji 🙂  ")
        self.assertEqual(payload.rating, 5)
        login = LoginRequest(username="operator", password="private")
        self.assertNotIn("private", str(login.model_dump(exclude={"password"})))
        with self.assertRaises(ValueError):
            FeedbackCreateRequest(text="valid text", rating=6)


if __name__ == "__main__":
    unittest.main()
