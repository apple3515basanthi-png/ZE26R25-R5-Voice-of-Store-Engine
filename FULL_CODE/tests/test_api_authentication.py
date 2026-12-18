from __future__ import annotations

import sqlite3
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
import sys

CODE_DIR = Path(__file__).resolve().parents[1]
if str(CODE_DIR) not in sys.path:
    sys.path.insert(0, str(CODE_DIR))

from fastapi.testclient import TestClient
from api.config import APISettings
from api.engine import load_engine_without_rebuild
from api.main import create_app
from api.services.authentication import AuthenticationService, InvalidSession, LoginRateLimited
from api.storage.auth_store import SQLiteAuthStore

ORIGIN = "http://localhost:3000"
ADMIN_EMAIL = "admin@example.local"
MANAGER_EMAIL = "east-manager@example.local"
PASSWORD = "temporary-password-456"


class AuthenticationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.engine = load_engine_without_rebuild(APISettings())

    def app(self, directory, *, threshold=5, max_age=8 * 60 * 60, engine=True):
        loader = (lambda _settings: self.engine) if engine else (lambda _settings: object())
        return create_app(
            settings=APISettings(
                application_data_dir=Path(directory),
                login_fail_threshold=threshold,
                session_max_age_seconds=max_age,
            ),
            engine_loader=loader,
            local_client_check=lambda _request: True,
        )

    @staticmethod
    def create_user(app, email, role="administrator", region=None):
        return app.state.auth_service.create_user("Demo User", email, PASSWORD, role, region)

    def login(self, client, email=ADMIN_EMAIL, password=PASSWORD):
        return client.post("/v1/auth/login", json={"username": email, "password": password}, headers={"Origin": ORIGIN})

    def csrf_headers(self, login_response):
        return {"Origin": ORIGIN, "X-CSRF-Token": login_response.json()["csrf_token"]}

    def test_hashing_login_response_and_cookie_security(self):
        with tempfile.TemporaryDirectory() as directory:
            app = self.app(directory)
            with TestClient(app) as client:
                user = self.create_user(app, ADMIN_EMAIL)
                self.assertTrue(user["password_hash"].startswith("$argon2id$"))
                self.assertNotIn(PASSWORD, user["password_hash"])
                response = self.login(client)
                self.assertEqual(response.status_code, 200, response.text)
                body = response.json()
                self.assertEqual(body["user"]["email"], ADMIN_EMAIL)
                self.assertEqual(body["user"]["role"], "administrator")
                self.assertIsNone(body["user"]["assigned_region"])
                self.assertNotIn("password", str(body).casefold())
                cookie = response.headers["set-cookie"].casefold()
                self.assertIn("httponly", cookie)
                self.assertIn("samesite=lax", cookie)
                self.assertNotIn(PASSWORD, response.text)
                me = client.get("/v1/auth/me")
                self.assertEqual(me.status_code, 200)
                self.assertEqual(me.json()["name"], "Demo User")
                self.assertEqual(me.json()["csrf_token"], body["csrf_token"])
            db = sqlite3.connect(Path(directory) / "zenith_live.sqlite3")
            try:
                stored = db.execute("SELECT password_hash FROM app_users WHERE email=?", (ADMIN_EMAIL,)).fetchone()[0]
                self.assertTrue(stored.startswith("$argon2id$"))
                self.assertNotIn(PASSWORD, stored)
                session_hash = db.execute("SELECT session_token_hash FROM app_sessions").fetchone()[0]
                self.assertEqual(len(session_hash), 64)
                self.assertNotEqual(session_hash, client.cookies.get("zenith_session"))
            finally:
                db.close()

    def test_wrong_unknown_and_disabled_users_are_generic(self):
        with tempfile.TemporaryDirectory() as directory, TestClient(self.app(directory)) as client:
            app = client.app
            user = self.create_user(app, ADMIN_EMAIL)
            wrong = self.login(client, ADMIN_EMAIL, "incorrect-password")
            unknown = self.login(client, "missing@example.local", "incorrect-password")
            self.assertEqual((wrong.status_code, unknown.status_code), (401, 401))
            self.assertEqual(wrong.json()["error"]["message"], unknown.json()["error"]["message"])
            app.state.auth_store.set_user_status(user["user_id"], "disabled")
            disabled = self.login(client, ADMIN_EMAIL)
            self.assertEqual(disabled.status_code, 401)
            self.assertEqual(disabled.json()["error"]["message"], "Invalid email or password")

    def test_failed_login_rate_limit(self):
        with tempfile.TemporaryDirectory() as directory, TestClient(self.app(directory, threshold=2)) as client:
            first = self.login(client, "absent@example.local", "wrong-password")
            second = self.login(client, "absent@example.local", "wrong-password")
            third = self.login(client, "absent@example.local", "wrong-password")
            self.assertEqual(first.status_code, 401)
            self.assertEqual(second.status_code, 429)
            self.assertEqual(third.status_code, 429)

    def test_csrf_and_origin_checks_and_unauthenticated_feedback(self):
        with tempfile.TemporaryDirectory() as directory, TestClient(self.app(directory)) as client:
            self.create_user(client.app, ADMIN_EMAIL)
            self.assertEqual(client.get("/v1/auth/me").status_code, 401)
            self.assertEqual(client.post("/v1/feedback", json={"text": "x"}).status_code, 401)
            login = self.login(client)
            self.assertEqual(login.status_code, 200)
            no_origin = client.post("/v1/feedback", json={"text": "new item"}, headers={"X-CSRF-Token": login.json()["csrf_token"]})
            bad_origin = client.post("/v1/feedback", json={"text": "new item"}, headers={"Origin": "https://evil.example", "X-CSRF-Token": login.json()["csrf_token"]})
            no_csrf = client.post("/v1/feedback", json={"text": "new item"}, headers={"Origin": ORIGIN})
            self.assertEqual((no_origin.status_code, bad_origin.status_code, no_csrf.status_code), (403, 403, 403))

    def test_logout_invalidates_session(self):
        with tempfile.TemporaryDirectory() as directory, TestClient(self.app(directory)) as client:
            self.create_user(client.app, ADMIN_EMAIL)
            login = self.login(client)
            logout = client.post("/v1/auth/logout", headers=self.csrf_headers(login))
            self.assertEqual(logout.status_code, 200, logout.text)
            self.assertTrue(logout.json()["logged_out"])
            self.assertEqual(client.get("/v1/auth/me").status_code, 401)

    def test_sessions_survive_restart_and_expire(self):
        with tempfile.TemporaryDirectory() as directory:
            first_app = self.app(directory, engine=False)
            with TestClient(first_app) as client:
                self.create_user(first_app, ADMIN_EMAIL)
                login = self.login(client)
                token = client.cookies.get("zenith_session")
                csrf = client.cookies.get("zenith_csrf")
            second_app = self.app(directory, engine=False)
            with TestClient(second_app) as restarted:
                restarted.cookies.set("zenith_session", token)
                restarted.cookies.set("zenith_csrf", csrf)
                self.assertEqual(restarted.get("/v1/auth/me").status_code, 200)

            auth_store = SQLiteAuthStore(Path(directory) / "zenith_live.sqlite3")
            current = [datetime(2026, 1, 1, tzinfo=timezone.utc)]
            auth = AuthenticationService(auth_store, session_lifetime_seconds=1, clock=lambda: current[0])
            session = auth.login(ADMIN_EMAIL, PASSWORD, "testclient")
            self.assertEqual(auth.authenticate(session.token)["email"], ADMIN_EMAIL)
            current[0] += timedelta(seconds=2)
            with self.assertRaises(InvalidSession):
                auth.authenticate(session.token)

    def test_role_scope_on_create_retrieval_and_csv_rows(self):
        with tempfile.TemporaryDirectory() as directory:
            app = self.app(directory)
            with TestClient(app) as admin_client:
                self.create_user(app, ADMIN_EMAIL)
                admin_login = self.login(admin_client)
                admin_headers = self.csrf_headers(admin_login)
                all_stores = admin_client.get("/v1/stores")
                self.assertGreater(all_stores.json()["total"], 0)
                self.assertGreater(len({item["region"] for item in all_stores.json()["items"]}), 1)
                west = admin_client.post("/v1/feedback", json={
                    "text": "Checkout queue is too long", "store_id": "ST-01XF3", "channel": "in_app",
                }, headers=admin_headers)
                self.assertEqual(west.status_code, 201, west.text)
                west_id = west.json()["feedback_id"]
            with TestClient(app) as manager_client:
                self.create_user(app, MANAGER_EMAIL, "regional_manager", "East")
                manager_login = self.login(manager_client, MANAGER_EMAIL)
                headers = self.csrf_headers(manager_login)
                visible_stores = manager_client.get("/v1/stores")
                self.assertEqual(visible_stores.status_code, 200)
                self.assertTrue(all(item["region"] == "East" for item in visible_stores.json()["items"]))
                self.assertEqual(manager_client.get("/v1/stores?region=West").status_code, 403)
                own = manager_client.post("/v1/feedback", json={
                    "text": "Long queue at the checkout", "store_id": "ST-001JY", "channel": "in_app",
                }, headers=headers)
                self.assertEqual(own.status_code, 201, own.text)
                other = manager_client.post("/v1/feedback", json={
                    "text": "Long queue at the checkout", "store_id": "ST-01XF3", "channel": "in_app",
                }, headers=headers)
                self.assertEqual(other.status_code, 403)
                unresolved = manager_client.post("/v1/feedback", json={
                    "text": "A complaint with no store location and no locality", "channel": "in_app",
                }, headers=headers)
                self.assertEqual(unresolved.status_code, 403)
                # Return not-found for cross-region record IDs to avoid disclosing existence.
                self.assertEqual(manager_client.get(f"/v1/feedback/{west_id}").status_code, 404)
                self.assertEqual(manager_client.get("/v1/feedback?region=West").status_code, 403)
                rows = "text,store_id\nLong queue at checkout,ST-001JY\nLong queue at checkout,ST-01XF3\nComplaint with no location,\n"
                upload = manager_client.post("/v1/feedback/upload", files={"file": ("rows.csv", rows.encode(), "text/csv")}, headers=headers)
                self.assertEqual(upload.status_code, 200, upload.text)
                self.assertEqual(upload.json()["accepted"], 1)
                self.assertEqual(upload.json()["rejected"], 2)
                page = manager_client.get("/v1/feedback?source=live")
                self.assertEqual(page.status_code, 200)
                self.assertTrue(all(item["region"] == "East" for item in page.json()["items"]))


if __name__ == "__main__":
    unittest.main()
