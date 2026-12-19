from sqlalchemy.orm import Session

from app.core.constants import (
    DEFAULT_CATEGORIES,
    DEFAULT_COURSES,
    DEFAULT_DEPARTMENTS,
    DEFAULT_HOSTELS,
    DEFAULT_SYSTEM_SETTINGS,
    RoleName,
)
from app.core.security import hash_password
from app.models import (
    ComplaintCategory,
    Course,
    Department,
    Hostel,
    Role,
    SystemSetting,
    User,
)


def seed_reference_data(db: Session) -> None:
    """Idempotently initializes roles, departments, courses, hostels, categories, and settings."""
    # Roles
    role_descriptions = {
        RoleName.STUDENT.value: "College student account for submitting and tracking complaints.",
        RoleName.ADMIN.value: "College administrator / super admin with authorized oversight.",
        RoleName.STAFF.value: "Department staff member handling assigned complaints.",
    }
    for name, desc in role_descriptions.items():
        if not db.query(Role).filter(Role.name == name).first():
            db.add(Role(name=name, description=desc))
    db.flush()

    # Departments
    dept_map: dict[str, Department] = {}
    for name, code, desc in DEFAULT_DEPARTMENTS:
        existing = db.query(Department).filter(Department.name == name).first()
        if not existing:
            existing = Department(name=name, code=code, description=desc)
            db.add(existing)
            db.flush()
        dept_map[name] = existing

    # Courses
    for name, code, dept_name, duration in DEFAULT_COURSES:
        if not db.query(Course).filter(Course.code == code).first():
            dept = dept_map.get(dept_name)
            db.add(
                Course(
                    name=name,
                    code=code,
                    department_id=dept.id if dept else None,
                    duration_years=duration,
                )
            )

    # Hostels
    for name, code, htype, cap in DEFAULT_HOSTELS:
        if not db.query(Hostel).filter(Hostel.code == code).first():
            db.add(Hostel(name=name, code=code, hostel_type=htype, capacity=cap))

    # Complaint categories & subcategories
    for main_cat, subs in DEFAULT_CATEGORIES.items():
        for sub_name, is_sensitive, dept_name in subs:
            exists = (
                db.query(ComplaintCategory)
                .filter(
                    ComplaintCategory.main_category == main_cat,
                    ComplaintCategory.subcategory == sub_name,
                )
                .first()
            )
            if not exists:
                dept = dept_map.get(dept_name)
                db.add(
                    ComplaintCategory(
                        main_category=main_cat,
                        subcategory=sub_name,
                        is_sensitive_default=is_sensitive,
                        default_department_id=dept.id if dept else None,
                    )
                )

    # System settings
    setting_descriptions = {
        "sla_days_overdue": "Number of days before an unresolved complaint is marked overdue.",
        "reopen_window_days": "Number of days after resolution a student can reopen a complaint.",
        "require_admin_evidence_verification": "Require admin verification before final complaint closure.",
        "enforce_student_roster": "Require registering students to exist in the authorized student roster.",
        "allow_staff_identity_by_default": "Allow disclosed identity visibility to assigned staff by default.",
        "college_name": "Institution display name shown in CampusCare.",
    }
    for key, value in DEFAULT_SYSTEM_SETTINGS.items():
        if not db.query(SystemSetting).filter(SystemSetting.key == key).first():
            db.add(SystemSetting(key=key, value=value, description=setting_descriptions.get(key)))

    db.commit()


def create_super_admin(
    db: Session,
    email: str,
    password: str,
    full_name: str = "College Super Admin",
) -> User:
    seed_reference_data(db)
    admin_role = db.query(Role).filter(Role.name == RoleName.ADMIN.value).one()
    existing = db.query(User).filter(User.email == email.lower().strip()).first()
    if existing:
        raise ValueError(f"A user with email '{email}' already exists.")
    admin_dept = db.query(Department).filter(Department.code == "ADMIN").first()
    user = User(
        role_id=admin_role.id,
        full_name=full_name.strip(),
        email=email.lower().strip(),
        password_hash=hash_password(password),
        department_id=admin_dept.id if admin_dept else None,
        is_active=True,
        is_email_verified=True,
        is_super_admin=True,
        can_view_confidential=True,
        can_view_disclosed_identity=True,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


def get_setting_value(db: Session, key: str, default: str = "") -> str:
    row = db.query(SystemSetting).filter(SystemSetting.key == key).first()
    return row.value if row else default
