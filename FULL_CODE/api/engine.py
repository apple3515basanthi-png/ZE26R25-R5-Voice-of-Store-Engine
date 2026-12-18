"""Explicit, no-retraining model availability checks and API lifecycle state."""
from __future__ import annotations

import logging
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from .config import APISettings

LOGGER = logging.getLogger("zenith.api.engine")
MODEL_FILENAMES = {
    "issue": "issue_type_classifier.joblib",
    "severity": "severity_classifier_critical_margin_0p10.joblib",
    "actionability": "actionability_classifier.joblib",
}
REQUIRED_DATA_FILES = ("issue_taxonomy.csv", "store_master.csv")


def required_engine_files(settings: APISettings) -> dict[str, Path]:
    """Return all model and metadata files needed to initialize inference."""
    paths = {key: settings.model_dir / name for key, name in MODEL_FILENAMES.items()}
    paths.update({name: settings.data_dir / name for name in REQUIRED_DATA_FILES})
    return paths


class EngineUnavailable(RuntimeError):
    """Raised when fixed model artifacts or inference metadata are unavailable."""

    def __init__(self, missing: list[str]):
        self.missing = missing
        super().__init__("Required inference files are missing: " + ", ".join(missing))


def load_engine_without_rebuild(settings: APISettings):
    """Load the frozen prediction engine, explicitly refusing automatic training."""
    files = required_engine_files(settings)
    missing = [str(path) for path in files.values() if not path.is_file()]
    if missing:
        raise EngineUnavailable(missing)

    import sys

    code_dir = settings.project_root / "FULL_CODE"
    if str(code_dir) not in sys.path:
        sys.path.insert(0, str(code_dir))
    from predict import PredictionEngine

    model_paths = {name: files[name] for name in MODEL_FILENAMES}
    engine, _ = PredictionEngine.load(
        data_dir=settings.data_dir,
        model_paths=model_paths,
        rebuild_missing=False,
    )
    return engine


@dataclass
class EngineManager:
    """One loaded engine plus a clear startup error for readiness reporting."""

    settings: APISettings
    loader: Callable[[APISettings], object] = load_engine_without_rebuild
    engine: object | None = None
    startup_error: str | None = None

    def initialize(self) -> None:
        try:
            self.engine = self.loader(self.settings)
            self.startup_error = None
            LOGGER.info("Prediction engine loaded; automatic model rebuilding is disabled")
        except Exception as exc:  # Keep liveness available; readiness explains the blocker.
            self.engine = None
            if isinstance(exc, EngineUnavailable):
                missing_names = ", ".join(Path(item).name for item in exc.missing)
                self.startup_error = f"Required model/data files missing: {missing_names}"
            else:
                self.startup_error = f"Prediction engine initialization failed ({type(exc).__name__})"
            LOGGER.exception("Prediction engine startup failed")

    @property
    def ready(self) -> bool:
        return self.engine is not None and self.startup_error is None
