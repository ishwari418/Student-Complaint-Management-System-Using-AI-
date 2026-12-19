import uuid
from datetime import timedelta
from typing import Optional

import jwt
from fastapi import HTTPException, status
from sqlalchemy.orm import Session, joinedload

from app.core.config import get_settings
from app.core.constants import RoleName
from app.core.security import (
    create_access_token,
    create_refresh_token,
    decode_token,
    generate_secure_token,
    hash_password,
    hash_token,
    utcnow,
    verify_password,
)
from app.models import (
    Course,
    Department,
    EmailVerificationToken,
    Hostel,
    PasswordResetToken,
    RefreshToken,
    Role,
    StaffDepartment,
    StudentRoster,
    User,
)
from app.schemas.auth import (
    CourseBrief,
    DepartmentBrief,
    HostelBrief,
    StudentRegisterRequest,
    UserProfileResponse,
)
from app.services.audit_service import log_audit_event
from app.services.email_service import send_email
from app.services.seed_service import get_setting_value

settings = get_settings()


def build_user_profile(user: User) -> UserProfileResponse:
    staff_depts = [
        DepartmentBrief(id=sd.department.id, name=sd.department.name, code=sd.department.code)
        for sd in (user.staff_departments or [])
        if sd.department
    ]
    return UserProfileResponse(
        id=user.id,
        role=user.role.name,
        full_name=user.full_name,
        email=user.email,
        phone_number=user.phone_number,
        prn=user.prn,
        department=DepartmentBrief.model_validate(user.department) if user.department else None,
        course=CourseBrief.model_validate(user.course) if user.course else None,
        academic_year=user.academic_year,
        semester=user.semester,
        division=user.division,
        is_hostel_resident=user.is_hostel_resident,
        hostel=HostelBrief.model_validate(user.hostel) if user.hostel else None,
        room_number=user.room_number,
        is_email_verified=user.is_email_verified,
        is_roster_verified=user.is_roster_verified,
        is_super_admin=user.is_super_admin,
        can_view_confidential=user.can_view_confidential,
        can_view_disclosed_identity=user.can_view_disclosed_identity,
        staff_departments=staff_depts,
        last_login_at=user.last_login_at,
        created_at=user.created_at,
    )


def register_student(
    db: Session,
    payload: StudentRegisterRequest,
    ip_address: Optional[str] = None,
) -> tuple[User, Optional[str]]:
    # Optional college domain check
    if settings.ALLOWED_COLLEGE_EMAIL_DOMAIN:
        domain = settings.ALLOWED_COLLEGE_EMAIL_DOMAIN.lower().lstrip("@")
        if not payload.email.lower().endswith(f"@{domain}"):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Please register using your official @{domain} college email.",
            )

    if db.query(User).filter(User.email == payload.email).first():
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An account with this college email already exists.",
        )

    if db.query(User).filter(User.prn == payload.prn).first():
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An account with this PRN / Student ID already exists.",
        )

    dept = db.query(Department).filter(Department.id == payload.department_id, Department.is_active.is_(True)).first()
    if not dept:
        raise HTTPException(status_code=400, detail="Selected department is invalid.")

    course = db.query(Course).filter(Course.id == payload.course_id, Course.is_active.is_(True)).first()
    if not course:
        raise HTTPException(status_code=400, detail="Selected course is invalid.")

    hostel_id = None
    if payload.is_hostel_resident:
        if not payload.hostel_id:
            raise HTTPException(status_code=400, detail="Hostel name is required for hostel residents.")
        hostel = db.query(Hostel).filter(Hostel.id == payload.hostel_id, Hostel.is_active.is_(True)).first()
        if not hostel:
            raise HTTPException(status_code=400, detail="Selected hostel is invalid.")
        hostel_id = hostel.id

    # Optional administrator-controlled student roster verification
    enforce_roster = get_setting_value(db, "enforce_student_roster", "false").lower() == "true"
    roster_entry = (
        db.query(StudentRoster)
        .filter(StudentRoster.prn == payload.prn, StudentRoster.college_email == payload.email)
        .first()
    )
    if enforce_roster and not roster_entry:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Your PRN and college email were not found in the authorized student roster.",
        )

    # Always force STUDENT role — prevents self-registration as admin/staff!
    student_role = db.query(Role).filter(Role.name == RoleName.STUDENT.value).first()
    if not student_role:
        raise HTTPException(status_code=500, detail="System roles are not initialized.")

    user = User(
        role_id=student_role.id,
        full_name=payload.full_name.strip(),
        prn=payload.prn,
        email=payload.email,
        password_hash=hash_password(payload.password),
        phone_number=payload.phone_number.strip() if payload.phone_number else None,
        department_id=dept.id,
        course_id=course.id,
        academic_year=payload.academic_year.strip(),
        semester=payload.semester.strip(),
        division=payload.division.strip().upper(),
        is_hostel_resident=payload.is_hostel_resident,
        hostel_id=hostel_id,
        room_number=payload.room_number.strip() if payload.room_number else None,
        is_active=True,
        is_email_verified=False,
        is_roster_verified=bool(roster_entry),
        is_super_admin=False,
        can_view_confidential=False,
        can_view_disclosed_identity=False,
    )
    db.add(user)
    db.flush()

    if roster_entry:
        roster_entry.is_claimed = True

    raw_token = generate_secure_token(32)
    db.add(
        EmailVerificationToken(
            user_id=user.id,
            token_hash=hash_token(raw_token),
            expires_at=utcnow() + timedelta(hours=24),
        )
    )
    log_audit_event(
        db,
        action="STUDENT_REGISTERED",
        actor=user,
        entity_type="user",
        entity_id=user.id,
        ip_address=ip_address,
        details={"is_roster_verified": bool(roster_entry)},
    )
    db.commit()
    db.refresh(user)

    verify_url = f"{settings.FRONTEND_URL}/verify-email?token={raw_token}"
    email_sent = send_email(
        to_email=user.email,
        subject="Verify your CampusCare college email",
        body_text=(
            f"Hello {user.full_name},\n\n"
            f"Please verify your CampusCare account by opening:\n{verify_url}\n\n"
            "This link expires in 24 hours."
        ),
    )
    dev_token = raw_token if (not email_sent and not settings.is_production) else None
    return user, dev_token


def authenticate_user(
    db: Session,
    email: str,
    password: str,
    ip_address: Optional[str] = None,
) -> tuple[User, str, str]:
    user = (
        db.query(User)
        .options(
            joinedload(User.role),
            joinedload(User.department),
            joinedload(User.course),
            joinedload(User.hostel),
            joinedload(User.staff_departments).joinedload(StaffDepartment.department),
        )
        .filter(User.email == email.strip().lower())
        .first()
    )
    if not user or not verify_password(password, user.password_hash):
        log_audit_event(
            db,
            action="LOGIN_FAILED",
            entity_type="auth",
            ip_address=ip_address,
            details={"reason": "invalid_credentials"},
        )
        db.commit()
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password.",
        )
    if not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="This account has been deactivated. Contact the college administrator.",
        )
    if settings.REQUIRE_EMAIL_VERIFICATION and user.role.name == RoleName.STUDENT.value and not user.is_email_verified:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Please verify your college email address before signing in.",
        )

    user.last_login_at = utcnow()
    access_token = create_access_token(subject=str(user.id), role=user.role.name)
    refresh_token, refresh_exp = create_refresh_token(subject=str(user.id), role=user.role.name)
    db.add(
        RefreshToken(
            user_id=user.id,
            token_hash=hash_token(refresh_token),
            expires_at=refresh_exp,
        )
    )
    log_audit_event(
        db,
        action="LOGIN_SUCCESS",
        actor=user,
        entity_type="user",
        entity_id=user.id,
        ip_address=ip_address,
    )
    db.commit()
    return user, access_token, refresh_token


def rotate_refresh_token(db: Session, raw_refresh_token: str) -> tuple[User, str, str]:
    try:
        payload = decode_token(raw_refresh_token, expected_type="refresh")
        user_id = uuid.UUID(payload["sub"])
    except (jwt.PyJWTError, KeyError, ValueError):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid or expired refresh token.")

    hashed = hash_token(raw_refresh_token)
    stored = db.query(RefreshToken).filter(RefreshToken.token_hash == hashed).first()
    if not stored or stored.revoked_at is not None or stored.expires_at < utcnow():
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Refresh session has expired or been revoked.")

    user = (
        db.query(User)
        .options(
            joinedload(User.role),
            joinedload(User.department),
            joinedload(User.course),
            joinedload(User.hostel),
            joinedload(User.staff_departments).joinedload(StaffDepartment.department),
        )
        .filter(User.id == user_id, User.is_active.is_(True))
        .first()
    )
    if not user:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Account unavailable.")

    stored.revoked_at = utcnow()
    new_access = create_access_token(subject=str(user.id), role=user.role.name)
    new_refresh, new_exp = create_refresh_token(subject=str(user.id), role=user.role.name)
    db.add(RefreshToken(user_id=user.id, token_hash=hash_token(new_refresh), expires_at=new_exp))
    db.commit()
    return user, new_access, new_refresh


def revoke_refresh_token(db: Session, raw_refresh_token: Optional[str]) -> None:
    if not raw_refresh_token:
        return
    hashed = hash_token(raw_refresh_token)
    stored = db.query(RefreshToken).filter(RefreshToken.token_hash == hashed, RefreshToken.revoked_at.is_(None)).first()
    if stored:
        stored.revoked_at = utcnow()
        db.commit()


def verify_email_token(db: Session, raw_token: str) -> None:
    hashed = hash_token(raw_token)
    row = db.query(EmailVerificationToken).filter(EmailVerificationToken.token_hash == hashed).first()
    if not row or row.used_at is not None or row.expires_at < utcnow():
        raise HTTPException(status_code=400, detail="Invalid or expired verification link.")
    user = db.query(User).filter(User.id == row.user_id).first()
    if not user:
        raise HTTPException(status_code=400, detail="Account not found.")
    user.is_email_verified = True
    row.used_at = utcnow()
    log_audit_event(db, action="EMAIL_VERIFIED", actor=user, entity_type="user", entity_id=user.id)
    db.commit()


def create_password_reset_token(db: Session, email: str) -> Optional[str]:
    user = db.query(User).filter(User.email == email.strip().lower(), User.is_active.is_(True)).first()
    if not user:
        return None
    raw_token = generate_secure_token(32)
    db.add(
        PasswordResetToken(
            user_id=user.id,
            token_hash=hash_token(raw_token),
            expires_at=utcnow() + timedelta(hours=1),
        )
    )
    log_audit_event(db, action="PASSWORD_RESET_REQUESTED", actor=user, entity_type="user", entity_id=user.id)
    db.commit()
    reset_url = f"{settings.FRONTEND_URL}/reset-password?token={raw_token}"
    sent = send_email(
        to_email=user.email,
        subject="CampusCare password reset",
        body_text=(
            f"Hello {user.full_name},\n\n"
            f"Use this link to reset your CampusCare password:\n{reset_url}\n\n"
            "This link expires in 1 hour. If you did not request this, ignore this message."
        ),
    )
    return raw_token if (not sent and not settings.is_production) else None


def reset_password_with_token(db: Session, raw_token: str, new_password: str) -> None:
    hashed = hash_token(raw_token)
    row = db.query(PasswordResetToken).filter(PasswordResetToken.token_hash == hashed).first()
    if not row or row.used_at is not None or row.expires_at < utcnow():
        raise HTTPException(status_code=400, detail="Invalid or expired password reset token.")
    user = db.query(User).filter(User.id == row.user_id).first()
    if not user:
        raise HTTPException(status_code=400, detail="Account not found.")
    user.password_hash = hash_password(new_password)
    row.used_at = utcnow()
    # Revoke all active refresh tokens on password reset
    db.query(RefreshToken).filter(RefreshToken.user_id == user.id, RefreshToken.revoked_at.is_(None)).update(
        {"revoked_at": utcnow()}
    )
    log_audit_event(db, action="PASSWORD_RESET_COMPLETED", actor=user, entity_type="user", entity_id=user.id)
    db.commit()
