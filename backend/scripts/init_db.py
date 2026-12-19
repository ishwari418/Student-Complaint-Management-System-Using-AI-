"""Initialize CampusCare database schema and idempotent reference data."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.core.database import SessionLocal, engine
from app.models import Base
from app.services.seed_service import seed_reference_data


def main() -> None:
    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    try:
        seed_reference_data(db)
        print("CampusCare database tables and reference data initialized successfully.")
    finally:
        db.close()


if __name__ == "__main__":
    main()
