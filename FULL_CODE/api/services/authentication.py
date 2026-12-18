"""Offline Argon2id login, hashed bearer-cookie sessions, and role scopes."""
from __future__ import annotations

import hashlib
import hmac
import secrets
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError

from ..storage.auth_store import SQLiteAuthStore


class InvalidCredentials(Exception):
    """Generic login failure that does not disclose account existence."""


class LoginRateLimited(Exception):
    """Too many failed login attempts for a local account/IP bucket."""


class InvalidSession(Exception):
    """The cookie session is missing, revoked, expired, or no longer active."""


class InvalidCSRF(Exception):
    """A state-changing request lacks a valid session-bound CSRF token."""


@dataclass(frozen=True)
class SessionCredentials:
    token: str
    csrf_token: str
    user: dict
    expires_at: datetime


class AuthenticationService:
    """Hash passwords and random session tokens; persist only derived values."""

    def __init__(self, store: SQLiteAuthStore, session_lifetime_seconds: int = 8 * 60 * 60,
                 fail_threshold: int = 5, fail_window_seconds: int = 900,
                 lockout_seconds: int = 900, clock=None):
        if session_lifetime_seconds <= 0 or fail_threshold < 1:
            raise ValueError("Authentication durations and thresholds must be positive")
        self.store = store
        self.hasher = PasswordHasher()
        self.session_lifetime = timedelta(seconds=session_lifetime_seconds)
        self.fail_threshold = fail_threshold
        self.fail_window = timedelta(seconds=fail_window_seconds)
        self.lockout = timedelta(seconds=lockout_seconds)
        self.clock = clock or (lambda: datetime.now(timezone.utc))
        self._dummy_hash = self.hasher.hash(secrets.token_urlsafe(32))

    @staticmethod
    def hash_token(token: str) -> str:
        return hashlib.sha256(token.encode("utf-8")).hexdigest()

    @staticmethod
    def _safe_user(user: dict) -> dict:
        return {key: user[key] for key in ("user_id", "name", "email", "role", "assigned_region")}

    def create_user(self, name: str, email: str, password: str, role: str, assigned_region: str | None) -> dict:
        name = name.strip()
        email = email.strip()
        if not name:
            raise ValueError("Name is required")
        if "@" not in email or any(character.isspace() for character in email):
            raise ValueError("A valid email address is required")
        if len(password) < 12:
            raise ValueError("Password must contain at least 12 characters")
        return self.store.add_user(
            user_id=str(uuid.uuid4()), name=name, email=email,
            password_hash=self.hasher.hash(password), role=role,
            assigned_region=assigned_region, created_at=self.clock(),
        )

    def _rate_key(self, email: str, client_ip: str) -> str:
        return hashlib.sha256(f"{email.strip().casefold()}\0{client_ip}".encode("utf-8")).hexdigest()

    def login(self, email: str, password: str, client_ip: str) -> SessionCredentials:
        now = self.clock().astimezone(timezone.utc)
        rate_key = self._rate_key(email, client_ip)
        if self.store.is_rate_limited(rate_key, now):
            raise LoginRateLimited("Login temporarily unavailable; try again later")
        user = self.store.get_user_by_email(email)
        stored_hash = user["password_hash"] if user else self._dummy_hash
        valid = False
        try:
            valid = self.hasher.verify(stored_hash, password)
        except (VerificationError, InvalidHashError):
            valid = False
        if not valid or user is None or user["account_status"] != "active":
            limited = self.store.record_failure(rate_key, now, self.fail_threshold, self.fail_window, self.lockout)
            if limited:
                raise LoginRateLimited("Login temporarily unavailable; try again later")
            raise InvalidCredentials("Invalid email or password")
        self.store.clear_failures(rate_key)
        if self.hasher.check_needs_rehash(stored_hash):
            user["password_hash"] = self.hasher.hash(password)
            # Rehash only the known account after successful verification.
            self.store.update_password_hash(user["user_id"], user["password_hash"])
        raw_token = secrets.token_urlsafe(32)
        csrf_token = secrets.token_urlsafe(32)
        expires_at = now + self.session_lifetime
        self.store.create_session(self.hash_token(raw_token), self.hash_token(csrf_token), user["user_id"], now, expires_at)
        return SessionCredentials(raw_token, csrf_token, self._safe_user(user), expires_at)

    def authenticate(self, token: str | None) -> dict:
        if not token:
            raise InvalidSession("Authentication required")
        session = self.store.get_session(self.hash_token(token), self.clock().astimezone(timezone.utc))
        if session is None:
            raise InvalidSession("Authentication required")
        return {
            **self._safe_user(session),
            "csrf_token_hash": session["csrf_token_hash"],
            "expires_at": session["expires_at"],
        }

    def validate_csrf(self, session: dict, token: str | None) -> None:
        if not token or not hmac.compare_digest(self.hash_token(token), session["csrf_token_hash"]):
            raise InvalidCSRF("A valid CSRF token is required")

    def logout(self, token: str | None) -> None:
        if token:
            self.store.revoke_session(self.hash_token(token), self.clock().astimezone(timezone.utc))
