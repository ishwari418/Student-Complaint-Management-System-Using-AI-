"""Secure CLI script to create a CampusCare Super Admin account (no public admin registration)."""

import argparse
import getpass
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.core.database import SessionLocal, engine
from app.models import Base
from app.services.seed_service import create_super_admin


def main() -> None:
    parser = argparse.ArgumentParser(description="Create a CampusCare Super Admin account.")
    parser.add_argument("--email", required=True, help="Admin email address")
    parser.add_argument("--name", default="College Super Admin", help="Full name")
    parser.add_argument("--password", help="Admin password (omit to prompt securely)")
    args = parser.parse_args()

    password = args.password or getpass.getpass("Enter Super Admin password (min 8 chars): ")
    if len(password) < 8:
        raise SystemExit("Password must be at least 8 characters long.")

    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    try:
        admin = create_super_admin(db, email=args.email, password=password, full_name=args.name)
        print(f"Super Admin created: {admin.email} (id={admin.id})")
    finally:
        db.close()


if __name__ == "__main__":
    main()
