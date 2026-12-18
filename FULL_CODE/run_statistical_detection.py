"""Score statistical emerging-issue candidates from saved Step 7.1 artifacts."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "FULL_CODE") not in sys.path:
    sys.path.insert(0, str(ROOT / "FULL_CODE"))

from detection.statistical import run_statistical_analysis


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=ROOT)
    parser.add_argument("--out-dir", type=Path, default=ROOT / "reports" / "detection" / "statistical")
    args = parser.parse_args()
    summary = run_statistical_analysis(args.root, args.out_dir)
    print(json.dumps(summary, indent=2, default=str))


if __name__ == "__main__":
    main()
