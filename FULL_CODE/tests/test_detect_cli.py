from __future__ import annotations

import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT / "FULL_CODE") not in sys.path:
    sys.path.insert(0, str(ROOT / "FULL_CODE"))

import evaluate
from detect import OFFICIAL_FLAG_COLUMNS, detect_flags, normalize_as_of_monday


def _make_synthetic_dataset(data_dir: Path, include_future_spike: bool = False) -> None:
    data_dir.mkdir(parents=True, exist_ok=True)
    pd.DataFrame([
        {
            "store_id": "ST-ALPHA",
            "store_name": "Saffron Market Alpha",
            "city": "Pune",
            "state": "MH",
            "region": "West",
            "format": "Market",
            "size_sqft": "12000",
            "avg_weekly_footfall": "4000",
            "opened_date": "2025-01-01",
        },
        {
            "store_id": "ST-BETA",
            "store_name": "Saffron Express Beta",
            "city": "Pune",
            "state": "MH",
            "region": "West",
            "format": "Express",
            "size_sqft": "4000",
            "avg_weekly_footfall": "1500",
            "opened_date": "2025-01-01",
        },
    ]).to_csv(data_dir / "store_master.csv", index=False)

    tax_rows = []
    for i in range(1, 31):
        code = f"IT{i:02d}"
        floor = "high" if code in {"IT04", "IT06", "IT08", "IT10", "IT16", "IT17", "IT18"} else ("medium" if code == "IT27" else "low")
        tax_rows.append({
            "issue_type_id": code,
            "issue_type": f"Issue {code}",
            "description": code,
            "owner_function": "Store Ops",
            "policy_severity_floor": floor,
            "policy_reason": "",
            "is_actionable_category": 1,
            "examples": "",
        })
    for ni in ("NI01", "NI02", "NI03"):
        tax_rows.append({
            "issue_type_id": ni,
            "issue_type": ni,
            "description": ni,
            "owner_function": "None",
            "policy_severity_floor": "low",
            "policy_reason": "",
            "is_actionable_category": 0,
            "examples": "",
        })
    pd.DataFrame(tax_rows).to_csv(data_dir / "issue_taxonomy.csv", index=False)

    weeks = pd.date_range("2026-03-30", periods=10, freq="7D")
    cal_rows = [
        {
            "week_index": idx + 1,
            "week_start": w.strftime("%Y-%m-%d"),
            "week_end": (w + pd.Timedelta(days=6)).strftime("%Y-%m-%d"),
            "labelled_period": "train" if idx < 7 else "test",
        }
        for idx, w in enumerate(weeks)
    ]
    pd.DataFrame(cal_rows).to_csv(data_dir / "week_calendar.csv", index=False)

    fb_rows = []
    label_rows = []
    fid = 1
    for w_idx, w in enumerate(weeks[:9]):
        for store_id in ("ST-ALPHA", "ST-BETA"):
            # Background praise / normal volume
            for k in range(10):
                row_id = f"FB-{fid:05d}"
                fid += 1
                ts = (w + pd.Timedelta(hours=9 + k)).strftime("%Y-%m-%dT%H:%M:%S")
                fb_rows.append({
                    "feedback_id": row_id,
                    "channel": "in_app",
                    "created_at": ts,
                    "store_id": store_id,
                    "rating": "5",
                    "text": f"good fresh items at {store_id} batch {w_idx}_{k}",
                })
                if w_idx < 7 and k < 3:
                    label_rows.append({
                        "feedback_id": row_id,
                        "issue_type_id": "NI01",
                        "severity": "low",
                        "actionable": 0,
                    })
            # In week index 4 (2026-04-27), spike IT17 at ST-ALPHA with distinct texts
            if w_idx == 4 and store_id == "ST-ALPHA":
                for k, txt in enumerate([
                    "found worm inside rice packet at counter",
                    "dead insect inside dal packet yesterday",
                    "hair and stone piece in atta bag",
                    "metal pin inside biscuit packet",
                ]):
                    row_id = f"FB-{fid:05d}"
                    fid += 1
                    ts = (w + pd.Timedelta(days=1, hours=10 + k)).strftime("%Y-%m-%dT%H:%M:%S")
                    fb_rows.append({
                        "feedback_id": row_id,
                        "channel": "online_review",
                        "created_at": ts,
                        "store_id": store_id,
                        "rating": "1",
                        "text": txt,
                    })
                    label_rows.append({
                        "feedback_id": row_id,
                        "issue_type_id": "IT17",
                        "severity": "high",
                        "actionable": 1,
                    })
    # Quiet week 10 (index 9) intentionally has zero rows; optionally add future spike in week 8
    if include_future_spike:
        w_future = weeks[7]
        for k in range(15):
            row_id = f"FB-FUT-{k:03d}"
            fb_rows.append({
                "feedback_id": row_id,
                "channel": "online_review",
                "created_at": (w_future + pd.Timedelta(days=2, hours=k)).strftime("%Y-%m-%dT%H:%M:%S"),
                "store_id": "ST-BETA",
                "rating": "1",
                "text": f"freezer broken and melting ice cream {k}",
            })
    pd.DataFrame(fb_rows).to_csv(data_dir / "feedback.csv", index=False)
    pd.DataFrame(label_rows).to_csv(data_dir / "feedback_labels_train.csv", index=False)


class DetectCliTests(unittest.TestCase):
    def test_normalize_as_of_monday(self):
        self.assertEqual(normalize_as_of_monday("2026-04-27").strftime("%Y-%m-%d"), "2026-04-27")
        self.assertEqual(normalize_as_of_monday("2026-05-03").strftime("%Y-%m-%d"), "2026-04-27")

    def test_cli_fresh_checkout_as_of_and_future_perturbation(self):
        with tempfile.TemporaryDirectory() as tmp:
            tdir = Path(tmp)
            # Isolated checkout: only FULL_CODE and synthetic data/ (no models/ or reports/)
            checkout = tdir / "fresh_repo"
            shutil.copytree(
                ROOT / "FULL_CODE",
                checkout / "FULL_CODE",
                ignore=shutil.ignore_patterns("__pycache__", "tests", "*.pyc"),
            )
            data_dir = checkout / "data"
            _make_synthetic_dataset(data_dir, include_future_spike=False)

            out_a = tdir / "flags_a.csv"
            out_b = tdir / "flags_b.csv"
            cmd_a = [
                sys.executable,
                str(checkout / "FULL_CODE" / "detect.py"),
                "--feedback",
                str(data_dir / "feedback.csv"),
                "--as-of",
                "2026-04-29",  # mid-week for 2026-04-27
                "--out",
                str(out_a),
            ]
            proc_a = subprocess.run(cmd_a, cwd=checkout, capture_output=True, text=True, check=False)
            self.assertEqual(proc_a.returncode, 0, msg=proc_a.stderr)

            # Determinism: run a second time on identical inputs
            proc_b = subprocess.run(
                [*cmd_a[:-1], str(out_b)],
                cwd=checkout,
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc_b.returncode, 0, msg=proc_b.stderr)
            self.assertEqual(out_a.read_text(encoding="utf-8"), out_b.read_text(encoding="utf-8"))

            flags_a = pd.read_csv(out_a, dtype=str, keep_default_na=False)
            self.assertEqual(list(flags_a.columns), OFFICIAL_FLAG_COLUMNS)
            self.assertGreaterEqual(len(flags_a), 1)
            self.assertLessEqual(len(flags_a), 3)
            self.assertTrue((flags_a["as_of_week_start"] == "2026-04-27").all())
            self.assertIn("IT17", set(flags_a["issue_type_id"]))
            for ev_str in flags_a["evidence_feedback_ids"]:
                self.assertGreaterEqual(len([x for x in ev_str.split(";") if x]), 2)
            for conf in flags_a["confidence"].astype(float):
                self.assertGreaterEqual(conf, 0.0)
                self.assertLessEqual(conf, 1.0)

            # Future perturbation: rewrite data/ with a huge spike in a later week
            _make_synthetic_dataset(data_dir, include_future_spike=True)
            out_pert = tdir / "flags_pert.csv"
            proc_p = subprocess.run(
                [*cmd_a[:-1], str(out_pert)],
                cwd=checkout,
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc_p.returncode, 0, msg=proc_p.stderr)
            self.assertEqual(out_a.read_text(encoding="utf-8"), out_pert.read_text(encoding="utf-8"))

    def test_quiet_and_out_of_calendar_weeks_emit_valid_empty_csv(self):
        with tempfile.TemporaryDirectory() as tmp:
            data_dir = Path(tmp) / "data"
            _make_synthetic_dataset(data_dir, include_future_spike=False)
            # Week 10 (2026-06-01) has zero feedback rows
            quiet_flags, meta_q = detect_flags(data_dir / "feedback.csv", as_of="2026-06-01")
            self.assertEqual(list(quiet_flags.columns), OFFICIAL_FLAG_COLUMNS)
            self.assertEqual(len(quiet_flags), 0)
            self.assertEqual(meta_q["flags_emitted"], 0)

            # Date outside calendar
            outside_flags, meta_o = detect_flags(data_dir / "feedback.csv", as_of="2026-01-05")
            self.assertEqual(list(outside_flags.columns), OFFICIAL_FLAG_COLUMNS)
            self.assertEqual(len(outside_flags), 0)
            self.assertEqual(meta_o["flags_emitted"], 0)

    def test_all_weeks_matches_as_of_and_passes_evaluator_evidence(self):
        with tempfile.TemporaryDirectory() as tmp:
            data_dir = Path(tmp) / "data"
            _make_synthetic_dataset(data_dir, include_future_spike=False)
            all_flags, _ = detect_flags(data_dir / "feedback.csv", as_of=None)
            w5_flags, _ = detect_flags(data_dir / "feedback.csv", as_of="2026-04-27")
            slice_w5 = all_flags[all_flags["as_of_week_start"] == "2026-04-27"].reset_index(drop=True)
            pd.testing.assert_frame_equal(slice_w5, w5_flags)
            if not all_flags.empty:
                per_week = all_flags.groupby("as_of_week_start").size()
                self.assertTrue((per_week <= 3).all())
                self.assertFalse(all_flags.duplicated(["as_of_week_start", "store_id", "issue_type_id"]).any())

                # Verify official loader accepts the emitted flags
                flags_csv = Path(tmp) / "flags.csv"
                all_flags.to_csv(flags_csv, index=False)
                loaded = evaluate.load_flags(flags_csv)
                self.assertEqual(len(loaded), len(all_flags))

    def test_missing_reference_file_raises_clear_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            fb_path = Path(tmp) / "feedback.csv"
            pd.DataFrame(columns=["feedback_id", "channel", "created_at", "store_id", "rating", "text"]).to_csv(
                fb_path, index=False
            )
            with self.assertRaises(FileNotFoundError):
                detect_flags(fb_path, as_of="2026-04-27")


if __name__ == "__main__":
    unittest.main()
