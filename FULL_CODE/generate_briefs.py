"""CLI for generating one-page weekly regional HTML briefs and JSON bundles (Step 9)."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from time import perf_counter

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "FULL_CODE") not in sys.path:
    sys.path.insert(0, str(ROOT / "FULL_CODE"))

from briefs import build_regional_weekly_briefs, load_validated_oof_precision, write_brief_bundle


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=ROOT)
    parser.add_argument("--out-dir", type=Path, default=ROOT / "reports" / "briefs")
    parser.add_argument("--region", default=None, help="Optional single region (e.g. West)")
    parser.add_argument("--week", default=None, help="Optional single week_start YYYY-MM-DD")
    parser.add_argument("--all", action="store_true", help="Generate all regions and all weeks (default)")
    args = parser.parse_args()

    started = perf_counter()
    root = Path(args.root).resolve()
    data_dir = root / "data"
    sub_dir = root / "submission"
    out_dir = Path(args.out_dir)

    oof_prec = load_validated_oof_precision(root)
    regions = [args.region] if args.region else None
    weeks = [args.week] if args.week else None

    briefs, metadata = build_regional_weekly_briefs(
        feedback=data_dir / "feedback.csv",
        predictions=sub_dir / "R5_predictions.csv",
        flags=sub_dir / "R5_emerging_flags.csv",
        stores=data_dir / "store_master.csv",
        taxonomy=data_dir / "issue_taxonomy.csv",
        calendar=data_dir / "week_calendar.csv",
        oof_precision=oof_prec,
        regions=regions,
        weeks=weeks,
    )
    bundle_info = write_brief_bundle(briefs, metadata, out_dir)
    manifest_df = pd.DataFrame(bundle_info["manifest"])
    manifest_df.to_csv(out_dir / "briefs_manifest.csv", index=False)

    summary = {
        "step": "9",
        "regions": metadata["regions"],
        "weeks_count": len(metadata["weeks"]),
        "briefs_generated": len(briefs),
        "quiet_briefs": int(sum(1 for b in briefs if b["is_quiet_week"])),
        "ranking_methodology": metadata["ranking_methodology"],
        "precision_statement": metadata["precision_statement"],
        "outputs": {
            "json_bundle": bundle_info["json_bundle"],
            "index_html": bundle_info["index_html"],
            "manifest_csv": str(out_dir / "briefs_manifest.csv"),
        },
        "runtime_seconds": perf_counter() - started,
    }
    (out_dir / "briefs_generation_summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(
        f"Generated {len(briefs)} weekly regional briefs across {len(metadata['regions'])} region(s) "
        f"and {len(metadata['weeks'])} week(s) in {summary['runtime_seconds']:.2f}s -> {out_dir}"
    )


if __name__ == "__main__":
    main()
