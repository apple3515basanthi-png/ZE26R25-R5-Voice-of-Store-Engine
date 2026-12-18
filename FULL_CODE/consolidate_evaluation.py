"""CLI to generate consolidated Step 10 evaluation artifacts for Streamlit & reporting."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "FULL_CODE") not in sys.path:
    sys.path.insert(0, str(ROOT / "FULL_CODE"))

from evaluation import consolidate_evaluation, render_evaluation_summary_markdown


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=ROOT)
    parser.add_argument("--out-dir", type=Path, default=ROOT / "reports" / "evaluation")
    parser.add_argument("--test-count", type=int, default=None, help="Optional verified unittest count to record")
    args = parser.parse_args()

    unit_info = None
    if args.test_count is not None:
        unit_info = {
            "command": ".\\.venv\\Scripts\\python.exe -m unittest discover -s FULL_CODE\\tests",
            "tests_passed": int(args.test_count),
            "status": "passed",
        }

    consolidated, comparison_df = consolidate_evaluation(args.root.resolve(), unit_test_summary=unit_info)
    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "consolidated_metrics.json").write_text(json.dumps(consolidated, indent=2), encoding="utf-8")
    comparison_df.to_csv(out_dir / "baseline_comparison.csv", index=False)
    (out_dir / "evaluation_summary.md").write_text(render_evaluation_summary_markdown(consolidated), encoding="utf-8")

    oof = consolidated["classification_temporal_oof"]
    det = consolidated["emerging_detection_and_official_evaluation"]
    print(
        f"Step 10 evaluation consolidated in {consolidated['consolidation_runtime_seconds']:.3f}s -> {out_dir}\n"
        f"OOF classification={oof['combined_classification_score']}, "
        f"EX-1 lead=+{det['public_incident_lead_weeks']}wk (lead_score={det['public_lead_score']}), "
        f"OOF+lead reference={det['cross_scope_reference_oof_plus_lead']['final_score']}, "
        f"official causal public primary={det['official_public_causal_submission']['primary_score']}"
    )


if __name__ == "__main__":
    main()
