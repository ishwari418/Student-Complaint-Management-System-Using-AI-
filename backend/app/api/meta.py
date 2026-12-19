from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.models import ComplaintCategory, Course, Department, Hostel
from app.services.seed_service import get_setting_value

router = APIRouter(prefix="/meta", tags=["Metadata"])


@router.get("/bootstrap")
def get_registration_metadata(db: Session = Depends(get_db)):
    departments = (
        db.query(Department)
        .filter(Department.is_active.is_(True))
        .order_by(Department.name.asc())
        .all()
    )
    courses = (
        db.query(Course)
        .filter(Course.is_active.is_(True))
        .order_by(Course.name.asc())
        .all()
    )
    hostels = (
        db.query(Hostel)
        .filter(Hostel.is_active.is_(True))
        .order_by(Hostel.name.asc())
        .all()
    )
    categories = (
        db.query(ComplaintCategory)
        .filter(ComplaintCategory.is_active.is_(True))
        .order_by(ComplaintCategory.main_category.asc(), ComplaintCategory.subcategory.asc())
        .all()
    )
    grouped: dict[str, list[dict]] = {}
    for c in categories:
        grouped.setdefault(c.main_category, []).append(
            {
                "id": str(c.id),
                "subcategory": c.subcategory,
                "is_sensitive_default": c.is_sensitive_default,
            }
        )

    return {
        "college_name": get_setting_value(db, "college_name", "CampusCare College"),
        "departments": [{"id": str(d.id), "name": d.name, "code": d.code} for d in departments],
        "courses": [
            {
                "id": str(c.id),
                "name": c.name,
                "code": c.code,
                "department_id": str(c.department_id) if c.department_id else None,
            }
            for c in courses
        ],
        "hostels": [{"id": str(h.id), "name": h.name, "code": h.code, "hostel_type": h.hostel_type} for h in hostels],
        "categories": grouped,
    }
