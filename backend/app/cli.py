"""Setup commands: `python -m app.cli --help`."""

import argparse
import base64
import getpass
import secrets
import sys
from pathlib import Path

ENV_FILE = Path(__file__).resolve().parents[1] / ".env"


def init_env() -> None:
    if ENV_FILE.exists():
        raise SystemExit(f"{ENV_FILE} already exists. It was not changed.")
    ENV_FILE.write_text(
        "# Created by `python -m app.cli init-env`. Never commit this file.\n"
        "ENVIRONMENT=development\n"
        f"JWT_SECRET={secrets.token_urlsafe(48)}\n"
        "# Losing this key makes all stored evidence unreadable. Back it up.\n"
        f"EVIDENCE_KEY={base64.b64encode(secrets.token_bytes(32)).decode()}\n"
        f"PAYMENT_WEBHOOK_SECRET={secrets.token_urlsafe(48)}\n"
        "# yolo needs model weights, synthetic only understands the demo video.\n"
        "DETECTOR=synthetic\n"
        "# Used by docker compose only.\n"
        f"MYSQL_PASSWORD={secrets.token_hex(24)}\n"
        f"MYSQL_ROOT_PASSWORD={secrets.token_hex(24)}\n",
        encoding="utf-8",
    )
    ENV_FILE.chmod(0o600)
    print(f"Created {ENV_FILE}")


def init_db(demo: bool) -> None:
    from alembic import command
    from alembic.config import Config

    from app.core.config import BACKEND_DIR, get_settings
    from app.core.database import SessionLocal
    from app.seed import DEMO_USERS, seed_demo, seed_reference

    settings = get_settings()
    settings.data_dir.mkdir(parents=True, exist_ok=True)
    config = Config(BACKEND_DIR / "alembic.ini")
    config.set_main_option("script_location", str(BACKEND_DIR / "migrations"))
    command.upgrade(config, "head")
    with SessionLocal() as db:
        seed_reference(db)
        if demo:
            if settings.is_production:
                raise SystemExit("Demo accounts are not allowed in production.")
            password = seed_demo(db)
            if password:
                note = settings.data_dir / "demo-accounts.txt"
                emails = "\n".join(u[0] for u in DEMO_USERS)
                note.write_text(f"{emails}\nPassword for all: {password}\n", encoding="utf-8")
                print(f"Demo accounts and their password are in {note}")
            else:
                print("Demo data already exists.")
    print("Database is ready.")


def create_admin(email: str, name: str) -> None:
    from app.core.database import SessionLocal
    from app.models.enums import RoleName
    from app.seed import create_user
    from app.services import audit

    # Asked for here, so it does not end up in the shell history.
    password = getpass.getpass("Password (12 characters or more): ")
    if len(password) < 12:
        raise SystemExit("The password is too short.")
    if password != getpass.getpass("Repeat the password: "):
        raise SystemExit("The passwords do not match.")
    with SessionLocal() as db:
        user = create_user(db, email, name, RoleName.ADMIN, password)
        db.flush()
        audit.record(db, None, "user.created", "user", user.id, role=RoleName.ADMIN)
        db.commit()
    print(f"Administrator {email} created.")


def export_openapi() -> None:
    import json

    from app.main import app

    json.dump(app.openapi(), sys.stdout, indent=2)
    print()


def main() -> None:
    parser = argparse.ArgumentParser(prog="python -m app.cli")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("init-env", help="create .env with random secrets")
    database = commands.add_parser("init-db", help="create or update the database")
    database.add_argument("--demo", action="store_true", help="add demo accounts and a camera")
    admin = commands.add_parser("create-admin", help="create the first administrator")
    admin.add_argument("email")
    admin.add_argument("name")
    commands.add_parser("export-openapi", help="print the API description")
    args = parser.parse_args()
    if args.command == "init-env":
        init_env()
    elif args.command == "init-db":
        init_db(args.demo)
    elif args.command == "create-admin":
        create_admin(args.email, args.name)
    else:
        export_openapi()


if __name__ == "__main__":
    main()
