"""Environment-backed configuration for the local API service."""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[2]


@dataclass(frozen=True)
class APISettings:
    """Runtime paths and network policy; no secrets are stored in source."""

    project_root: Path = PROJECT_ROOT
    host: str = "127.0.0.1"
    port: int = 8000
    allowed_origins: tuple[str, ...] = ("http://localhost:3000",)
    application_data_dir: Path | None = None
    session_max_age_seconds: int = 8 * 60 * 60
    session_cookie_secure: bool = False
    session_cookie_samesite: str = "lax"
    login_fail_threshold: int = 5
    login_window_seconds: int = 900
    login_lockout_seconds: int = 900

    def __post_init__(self) -> None:
        if not 1 <= self.session_max_age_seconds <= 24 * 60 * 60:
            raise ValueError("Session lifetime must be between 1 second and 24 hours")
        if self.login_fail_threshold < 1 or self.login_window_seconds < 1 or self.login_lockout_seconds < 1:
            raise ValueError("Login rate-limit settings must be positive")
        if self.session_cookie_samesite not in {"lax", "strict", "none"}:
            raise ValueError("Session cookie SameSite must be lax, strict, or none")
        if self.session_cookie_samesite == "none" and not self.session_cookie_secure:
            raise ValueError("SameSite=None cookies require Secure")

    @property
    def data_dir(self) -> Path:
        return self.project_root / "data"

    @property
    def model_dir(self) -> Path:
        return self.project_root / "models"

    @property
    def app_data_dir(self) -> Path:
        """Private writable application data, separate from organiser inputs."""
        if self.application_data_dir is not None:
            return self.application_data_dir.expanduser().resolve()
        configured = os.getenv("ZENITH_APP_DATA_DIR")
        if configured:
            return Path(configured).expanduser().resolve()
        return self.project_root / "app_data"

    @classmethod
    def from_environment(cls) -> "APISettings":
        """Load settings from ZENITH_API_* variables, rejecting wildcard CORS."""
        root = Path(os.getenv("ZENITH_PROJECT_ROOT", str(PROJECT_ROOT))).expanduser().resolve()
        origins = tuple(
            item.strip().rstrip("/")
            for item in os.getenv("ZENITH_API_CORS_ORIGINS", "http://localhost:3000").split(",")
            if item.strip()
        )
        if not origins or "*" in origins:
            raise ValueError("ZENITH_API_CORS_ORIGINS must contain explicit origins; '*' is not allowed")
        same_site = os.getenv("ZENITH_SESSION_COOKIE_SAMESITE", "lax").casefold()
        if same_site not in {"lax", "strict", "none"}:
            raise ValueError("ZENITH_SESSION_COOKIE_SAMESITE must be lax, strict, or none")
        secure = os.getenv("ZENITH_SESSION_COOKIE_SECURE", "false").casefold() in {"1", "true", "yes"}
        if same_site == "none" and not secure:
            raise ValueError("SameSite=None cookies require ZENITH_SESSION_COOKIE_SECURE=true")
        max_age = int(os.getenv("ZENITH_SESSION_MAX_AGE_SECONDS", str(8 * 60 * 60)))
        if not 1 <= max_age <= 24 * 60 * 60:
            raise ValueError("ZENITH_SESSION_MAX_AGE_SECONDS must be between 1 second and 24 hours")
        return cls(
            project_root=root,
            host=os.getenv("ZENITH_API_HOST", "127.0.0.1"),
            port=int(os.getenv("ZENITH_API_PORT", "8000")),
            allowed_origins=origins,
            session_max_age_seconds=max_age,
            session_cookie_secure=secure,
            session_cookie_samesite=same_site,
            login_fail_threshold=int(os.getenv("ZENITH_LOGIN_FAIL_THRESHOLD", "5")),
            login_window_seconds=int(os.getenv("ZENITH_LOGIN_WINDOW_SECONDS", "900")),
            login_lockout_seconds=int(os.getenv("ZENITH_LOGIN_LOCKOUT_SECONDS", "900")),
        )
