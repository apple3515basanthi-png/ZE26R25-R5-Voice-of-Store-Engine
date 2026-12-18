"""Single-record inference and operational recommendation composition."""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Callable
from uuid import uuid4

import pandas as pd

from policy import OwnerRouter, recommend_for_issue

from ..schemas import (
    ConfidenceResponse,
    FeedbackCreateRequest,
    FeedbackPreviewResponse,
    PredictionConfidence,
)


class FeedbackInputError(ValueError):
    """A semantically invalid request that passed basic Pydantic validation."""


def _clean_optional(value: object) -> str | None:
    if value is None or pd.isna(value):
        return None
    text = str(value).strip()
    return text or None


class FeedbackPredictionService:
    """Predict one new feedback item and attach official routing and escalation."""

    def __init__(self, engine, id_factory: Callable[[], str] | None = None,
                 clock: Callable[[], datetime] | None = None):
        self.engine = engine
        self.router = OwnerRouter(engine.taxonomy)
        self.id_factory = id_factory or (lambda: str(uuid4()))
        self.clock = clock or (lambda: datetime.now(timezone.utc))
        self.store_lookup = {
            str(value).strip().casefold(): str(value).strip()
            for value in engine.stores.store_id.tolist()
            if str(value).strip()
        } if engine.stores is not None else {}
        self.store_regions = {}
        if engine.stores is not None:
            for _, store in engine.stores.iterrows():
                self.store_regions[str(store["store_id"]).strip()] = _clean_optional(store.get("region"))

    def preview(self, request: FeedbackCreateRequest) -> FeedbackPreviewResponse:
        """Return real model output without persisting or changing official data."""
        store_id = request.store_id
        if store_id and store_id.strip().casefold() not in self.store_lookup:
            raise FeedbackInputError("store_id is not present in store_master.csv")
        canonical_store_id = self.store_lookup.get(store_id.strip().casefold()) if store_id else None

        event_time = request.created_at or self.clock()
        if event_time.tzinfo is None:
            event_time = event_time.replace(tzinfo=timezone.utc)
        event_time = event_time.astimezone(timezone.utc)
        feedback_id = self.id_factory()
        row = {
            "feedback_id": feedback_id,
            "channel": request.channel or "",
            "created_at": event_time.isoformat(),
            "store_id": canonical_store_id or "",
            "rating": "" if request.rating is None else str(request.rating),
            "text": request.text,
        }

        prediction = self.engine.predict_one(row)
        diagnostics = prediction["diagnostics"]
        issue_id = str(prediction["issue_type_id"])
        resolved_store = _clean_optional(diagnostics.get("store_id_resolved"))
        recommendation = recommend_for_issue(
            router=self.router,
            issue_type_id=issue_id,
            severity=prediction["severity"],
            actionable=prediction["actionable"],
            store_id=resolved_store,
            supporting_feedback_ids=[feedback_id],
            is_emerging_alert=False,
        )

        confidence = PredictionConfidence(
            issue_type=ConfidenceResponse(
                type=str(diagnostics["issue_confidence_type"]),
                value=float(diagnostics["issue_confidence_value"]),
                calibrated=False,
            ),
            severity=ConfidenceResponse(
                type=str(diagnostics["severity_confidence_type"]),
                value=float(diagnostics["severity_confidence_value"]),
                calibrated=False,
            ),
            actionability=ConfidenceResponse(
                type=str(diagnostics["action_confidence_type"]),
                value=float(diagnostics["action_decision_score"]),
                calibrated=False,
            ),
        )

        return FeedbackPreviewResponse(
            feedback_id=feedback_id,
            issue_type_id=issue_id,
            issue_type=str(recommendation["issue_type"]),
            severity=str(recommendation["severity"]),
            actionable=bool(recommendation["actionable"]),
            owner_function=str(recommendation["owner_function"]),
            store_id_original=store_id,
            store_id_resolved=resolved_store,
            store_id_provenance=str(diagnostics.get("store_id_provenance", "no_store_master")),
            escalation_level=str(recommendation["escalation_level"]),
            priority_rank=int(recommendation["escalation_priority_rank"]),
            operational_task_created=bool(recommendation["operational_task_created"]),
            recommended_action=str(recommendation["recommended_action"]),
            suggested_response_target=str(recommendation["suggested_response_target"]),
            confidence=confidence,
            text=request.text,
            channel=request.channel,
            rating=request.rating,
            created_at=event_time,
            created_by=None,
            persisted=False,
            preview_only=True,
        )

    def predict_record(self, request: FeedbackCreateRequest) -> dict:
        """Return a storage-ready prediction while retaining the same frozen logic."""
        result = self.preview(request).model_dump(mode="json")
        result.pop("preview_only", None)
        result["region"] = self.region_for_store(result.get("store_id_resolved"))
        return result

    def region_for_store(self, store_id: str | None) -> str | None:
        """Map a resolved store to its official region; unresolved stays None."""
        canonical = self.store_lookup.get(store_id.strip().casefold()) if store_id else None
        return self.store_regions.get(canonical) if canonical else None
