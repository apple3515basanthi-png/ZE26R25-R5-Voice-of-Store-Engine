from pathlib import Path

from detection.ranking import rank_from_saved_artifacts


if __name__ == "__main__":
    root = Path(__file__).resolve().parents[1]
    result = rank_from_saved_artifacts(root, root / "reports" / "detection" / "ranking")
    print(f"ranked saved artifacts in {result['runtime_seconds']:.2f}s")
    print(f"summary: {root / 'reports' / 'detection' / 'ranking' / 'ranking_comparison_summary.csv'}")
