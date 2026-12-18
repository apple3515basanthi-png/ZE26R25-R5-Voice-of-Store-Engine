from __future__ import annotations

import sys
import unittest
from pathlib import Path

from pydantic import ValidationError
from starlette.requests import Request

ROOT = Path(__file__).resolve().parents[2]
CODE = ROOT / "FULL_CODE"
if str(CODE) not in sys.path:
    sys.path.insert(0, str(CODE))

from api.main import is_loopback_request
from api.schemas import FeedbackCreateRequest
from api.services import FeedbackInputError, FeedbackPredictionService
from policy.escalation import SEVERITY_ORDER
from predict import PredictionEngine
from preprocessing.locality import locality_from_store_name
from preprocessing.text import normalize_text


EXAMPLES = {
    "hygiene": "Staff reports the washroom is dirty and smells bad; the floor is sticky.",
    "refrigeration": "The freezer is not cooling and milk and dairy products are warm.",
    "billing_queue": "The checkout queue took 25 minutes and only one register was open.",
    "stock_shortage": "Milk, eggs and bread were missing from the shelves this morning.",
    "delivery_delay": "My grocery delivery arrived 90 minutes late and several items were missing.",
    "app_payment": "The app crashes after OTP and the payment was debited twice.",
    "positive": "The staff were kind, helpful, and the store was clean. Thank you!",
    "nonissue": "Could you tell me what time the store closes on Sunday?",
    "missing_store": "The freezer in my local branch is warm and food has started to thaw.",
}


class FeedbackPredictionServiceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.engine, _ = PredictionEngine.load(ROOT / "data", rebuild_missing=False)
        cls.service = FeedbackPredictionService(cls.engine)
        cls.store_id = str(cls.engine.stores.iloc[0].store_id)

    def test_fresh_scenarios_return_valid_policy_compliant_real_predictions(self):
        ids = set()
        floors = dict(zip(
            self.engine.taxonomy.issue_type_id.astype(str),
            self.engine.taxonomy.policy_severity_floor.astype(str).str.lower(),
        ))
        nonactionable = set(self.engine.taxonomy.loc[
            self.engine.taxonomy.is_actionable_category.astype(str).eq("0"), "issue_type_id"
        ].astype(str))
        for name, text in EXAMPLES.items():
            with self.subTest(scenario=name):
                output = self.service.preview(FeedbackCreateRequest(
                    text=text,
                    channel="in_app",
                    rating=2,
                    store_id=None if name == "missing_store" else self.store_id,
                ))
                ids.add(output.feedback_id)
                self.assertIn(output.issue_type_id, self.engine.issue_model.classes_)
                self.assertIn(output.severity, SEVERITY_ORDER)
                self.assertGreaterEqual(SEVERITY_ORDER[output.severity], SEVERITY_ORDER[floors[output.issue_type_id]])
                if output.issue_type_id in nonactionable:
                    self.assertFalse(output.actionable)
                self.assertIn(output.owner_function, {
                    "Store Ops", "HR", "Supply Chain", "Merchandising", "Digital", "None (not actionable)"
                })
                self.assertIn(output.escalation_level, {
                    "no_action", "monitor_only", "watch_only_safety_review", "L1_routine_weekly_action",
                    "L2_priority_queue", "L3_urgent_functional_escalation", "L4_immediate_incident_command",
                })
                self.assertTrue(output.preview_only)
                self.assertFalse(output.persisted)
                self.assertFalse(output.confidence.issue_type.calibrated)
                self.assertFalse(output.confidence.severity.calibrated)
                self.assertFalse(output.confidence.actionability.calibrated)
        self.assertEqual(len(ids), len(EXAMPLES))

    def test_missing_store_remains_unresolved_and_text_is_preserved(self):
        text = EXAMPLES["missing_store"]
        output = self.service.preview(FeedbackCreateRequest(text=text))
        self.assertEqual(output.text, text)
        self.assertIsNone(output.store_id_original)
        self.assertIsNone(output.store_id_resolved)
        self.assertEqual(output.store_id_provenance, "no_locality_match")

    def test_unique_and_ambiguous_locality_provenance(self):
        locality_to_stores: dict[str, set[str]] = {}
        for row in self.engine.stores[["store_id", "store_name"]].itertuples(index=False):
            locality = normalize_text(locality_from_store_name(row.store_name))
            if locality:
                locality_to_stores.setdefault(locality, set()).add(str(row.store_id))
        unique = next((loc, next(iter(ids))) for loc, ids in locality_to_stores.items() if len(ids) == 1)
        unique_loc, unique_store = unique
        unique_result = self.service.preview(FeedbackCreateRequest(
            text=f"Freezer failure reported at the branch in {unique_loc}."
        ))
        self.assertEqual(unique_result.store_id_resolved, unique_store)
        self.assertEqual(unique_result.store_id_provenance, "exact_locality_name")

        locs = list(locality_to_stores)
        first_pair = next(
            ((a, b) for i, a in enumerate(locs) for b in locs[i + 1:]
             if locality_to_stores[a] | locality_to_stores[b]),
            None,
        )
        self.assertIsNotNone(first_pair)
        ambiguous_text = f"Freezer failure near {first_pair[0]} and {first_pair[1]}."
        ambiguous_result = self.service.preview(FeedbackCreateRequest(text=ambiguous_text))
        self.assertIsNone(ambiguous_result.store_id_resolved)
        self.assertEqual(ambiguous_result.store_id_provenance, "ambiguous_exact_locality")

    def test_invalid_store_and_empty_feedback_are_rejected(self):
        with self.assertRaises(FeedbackInputError):
            self.service.preview(FeedbackCreateRequest(text="Freezer is warm.", store_id="NOT-A-STORE"))
        with self.assertRaises(ValidationError):
            FeedbackCreateRequest(text="   ")
        with self.assertRaises(ValidationError):
            FeedbackCreateRequest(text="valid", rating=6)
        with self.assertRaises(ValidationError):
            FeedbackCreateRequest(text="valid", rating=True)

    def test_loopback_guard_accepts_loopback_and_rejects_remote_client(self):
        def request_for(host):
            return Request({"type": "http", "method": "GET", "path": "/", "headers": [],
                            "query_string": b"", "server": ("127.0.0.1", 8000),
                            "client": (host, 1000), "scheme": "http"})

        self.assertTrue(is_loopback_request(request_for("127.0.0.1")))
        self.assertTrue(is_loopback_request(request_for("::1")))
        self.assertFalse(is_loopback_request(request_for("203.0.113.10")))


if __name__ == "__main__":
    unittest.main()
