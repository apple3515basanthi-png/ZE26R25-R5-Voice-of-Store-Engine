"""Build causal weekly panels and audit baseline evidence without scoring alerts."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "FULL_CODE") not in sys.path:
    sys.path.insert(0, str(ROOT / "FULL_CODE"))

from detection.foundation import build_foundation_reports


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=ROOT)
    parser.add_argument("--out-dir", type=Path, default=ROOT / "reports" / "detection" / "foundation")
    parser.add_argument("--reuse-causal-predictions", action="store_true",
                        help="rebuild aggregates from existing causal predictions without refitting models")
    args = parser.parse_args()
    summary = build_foundation_reports(args.root, args.out_dir,
                                       run_causal_predictions=not args.reuse_causal_predictions)
    print(json.dumps(summary, indent=2, default=str))


if __name__ == "__main__":
    main()
