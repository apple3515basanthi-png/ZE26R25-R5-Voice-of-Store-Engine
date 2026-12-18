"""Export the actual FastAPI route and Pydantic contract to the docs folder."""
from __future__ import annotations

import json
import sys
from pathlib import Path

CODE_DIR = Path(__file__).resolve().parents[1]
if str(CODE_DIR) not in sys.path:
    sys.path.insert(0, str(CODE_DIR))

from api.main import app


def main() -> None:
    """Write the current application's OpenAPI schema without starting services."""
    destination = CODE_DIR / "docs" / "openapi.json"
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(json.dumps(app.openapi(), indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(f"Exported {len(app.openapi().get('paths', {}))} paths to {destination}")


if __name__ == "__main__":
    main()
