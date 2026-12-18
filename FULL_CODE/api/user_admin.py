"""Interactive local administrator command; passwords are prompt-only."""
from __future__ import annotations

import argparse
import csv
import getpass
from pathlib import Path
import sys

CODE_DIR = Path(__file__).resolve().parents[1]
if str(CODE_DIR) not in sys.path:
    sys.path.insert(0, str(CODE_DIR))

from api.config import APISettings
from api.services.authentication import AuthenticationService
from api.storage.auth_store import SQLiteAuthStore, UserAlreadyExists


def known_regions(data_dir: Path) -> set[str]:
    with (data_dir / "store_master.csv").open(encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        if "region" not in (reader.fieldnames or []):
            raise RuntimeError("store_master.csv does not contain a region column")
        return {row["region"].strip() for row in reader if row.get("region", "").strip()}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Manage local Voice-of-Store accounts")
    subparsers = parser.add_subparsers(dest="command", required=True)
    create = subparsers.add_parser("create-user", help="Create an active user with an interactive password prompt")
    create.add_argument("--name", required=True)
    create.add_argument("--email", required=True)
    create.add_argument("--role", choices=("administrator", "regional_manager"), required=True)
    create.add_argument("--region", help="Required for regional_manager; forbidden for administrator")
    args = parser.parse_args(argv)

    settings = APISettings.from_environment()
    region = args.region.strip() if args.region else None
    if args.role == "regional_manager":
        if not region:
            parser.error("--region is required for regional_manager")
        regions = known_regions(settings.data_dir)
        if region not in regions:
            parser.error(f"Unknown region. Valid regions: {', '.join(sorted(regions))}")
    elif region is not None:
        parser.error("--region must not be supplied for administrator")

    password = getpass.getpass("New password (minimum 12 characters): ")
    confirm = getpass.getpass("Confirm password: ")
    if password != confirm:
        parser.error("Passwords do not match")
    if len(password) < 12:
        parser.error("Password must contain at least 12 characters")
    store = SQLiteAuthStore(settings.app_data_dir / "zenith_live.sqlite3")
    store.initialize()
    auth = AuthenticationService(store, session_lifetime_seconds=settings.session_max_age_seconds)
    try:
        user = auth.create_user(args.name, args.email, password, args.role, region)
    except UserAlreadyExists as exc:
        parser.error(str(exc))
    except ValueError as exc:
        parser.error(str(exc))
    print(f"Created {user['role']} account {user['email']} (user_id={user['user_id']}). Password hash stored; plaintext not retained.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
