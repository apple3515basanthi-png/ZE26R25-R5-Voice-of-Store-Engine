"""Run Step 7.4 detection validation, budget audit, and official public evaluation."""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "FULL_CODE") not in sys.path:
    sys.path.insert(0, str(ROOT / "FULL_CODE"))

from detection.validation import run_detection_validation


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=ROOT)
    parser.add_argument("--out-dir", type=Path, default=ROOT / "reports" / "detection" / "validation")
    args = parser.parse_args()
    summary = run_detection_validation(args.root, args.out_dir)
    final_op = summary["official_public_evaluation"]["evaluations"]["final_submission/operational_priority"]
    ev = final_op["official_evaluator_output"]
    inc = ev["incidents"][0] if ev.get("incidents") else {}
    print(f"Step 7.4 validation complete in {summary['runtime_seconds']:.2f}s")
    print(
        f"final_submission/operational_priority -> "
        f"lead={inc.get('lead_weeks')} wk (first flag {inc.get('your_first_matching_flag')}), "
        f"lead_score={ev['lead_score']:.6f}, valid={ev['n_flags_valid']}/{ev['n_flags']}, "
        f"flood={ev['flood_factor']:.6f}, primary(in-sample)={ev['primary_score']:.6f}, "
        f"oof_plus_lead_ref={final_op['oof_classification_plus_official_lead_reference']}"
    )
    print(f"Reports written to: {args.out_dir}")


if __name__ == "__main__":
    main()
