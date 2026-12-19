import uuid

from sqlalchemy import Boolean, Column, ForeignKey, Index, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import relationship

from app.models.base import Base, GUID, UTCDateTime, utcnow


class Role(Base):
    __tablename__ = "roles"

    id = Column(GUID(), primary_key=True, default=uuid.uuid4)
    name = Column(String(32), unique=True, nullable=False, index=True)  # student, admin, staff
    description = Column(String(255), nullable=True)
    created_at = Column(UTCDateTime(), default=utcnow, nullable=False)

    users = relationship("User", back_populates="role")


class Department(Base):
    __tablename__ = "departments"

    id = Column(GUID(), primary_key=True, default=uuid.uuid4)
    name = Column(String(120), unique=True, nullable=False, index=True)
    code = Column(String(32), unique=True, nullable=False)
    description = Column(Text, nullable=True)
    is_active = Column(Boolean, default=True, nullable=False)
    created_at = Column(UTCDateTime(), default=utcnow, nullable=False)

    courses = relationship("Course", back_populates="department")
    staff_links = relationship("StaffDepartment", back_populates="department", cascade="all, delete-orphan")


class Course(Base):
    __tablename__ = "courses"

    id = Column(GUID(), primary_key=True, default=uuid.uuid4)
    name = Column(String(150), unique=True, nullable=False)
    code = Column(String(32), unique=True, nullable=False)
    department_id = Column(GUID(), ForeignKey("departments.id", ondelete="SET NULL"), nullable=True)
    duration_years = Column(Integer, default=4, nullable=False)
    is_active = Column(Boolean, default=True, nullable=False)
    created_at = Column(UTCDateTime(), default=utcnow, nullable=False)

    department = relationship("Department", back_populates="courses")


class Hostel(Base):
    __tablename__ = "hostels"

    id = Column(GUID(), primary_key=True, default=uuid.uuid4)
    name = Column(String(120), unique=True, nullable=False)
    code = Column(String(32), unique=True, nullable=False)
    hostel_type = Column(String(32), default="Co-ed", nullable=False)
    capacity = Column(Integer, default=100, nullable=False)
    is_active = Column(Boolean, default=True, nullable=False)
    created_at = Column(UTCDateTime(), default=utcnow, nullable=False)


class User(Base):
    __tablename__ = "users"

    id = Column(GUID(), primary_key=True, default=uuid.uuid4)
    role_id = Column(GUID(), ForeignKey("roles.id", ondelete="RESTRICT"), nullable=False, index=True)

    full_name = Column(String(150), nullable=False)
    email = Column(String(255), unique=True, nullable=False, index=True)
    password_hash = Column(String(255), nullable=False)
    phone_number = Column(String(32), nullable=True)

    # Student-specific profile fields (internal; NEVER leaked when share_identity=False)
    prn = Column(String(64), unique=True, nullable=True, index=True)
    department_id = Column(GUID(), ForeignKey("departments.id", ondelete="SET NULL"), nullable=True, index=True)
    course_id = Column(GUID(), ForeignKey("courses.id", ondelete="SET NULL"), nullable=True)
    academic_year = Column(String(32), nullable=True)
    semester = Column(String(32), nullable=True)
    division = Column(String(50), nullable=True)
    is_hostel_resident = Column(Boolean, default=False, nullable=False)
    hostel_id = Column(GUID(), ForeignKey("hostels.id", ondelete="SET NULL"), nullable=True)
    room_number = Column(String(32), nullable=True)

    # Account security & verification state
    is_active = Column(Boolean, default=True, nullable=False)
    is_email_verified = Column(Boolean, default=False, nullable=False)
    is_roster_verified = Column(Boolean, default=False, nullable=False)
    is_super_admin = Column(Boolean, default=False, nullable=False)
    can_view_confidential = Column(Boolean, default=False, nullable=False)
    can_view_disclosed_identity = Column(Boolean, default=False, nullable=False)
    last_login_at = Column(UTCDateTime(), nullable=True)
    created_at = Column(UTCDateTime(), default=utcnow, nullable=False)
    updated_at = Column(UTCDateTime(), default=utcnow, onupdate=utcnow, nullable=False)

    role = relationship("Role", back_populates="users")
    department = relationship("Department", foreign_keys=[department_id])
    course = relationship("Course", foreign_keys=[course_id])
    hostel = relationship("Hostel", foreign_keys=[hostel_id])
    staff_departments = relationship("StaffDepartment", back_populates="staff_user", cascade="all, delete-orphan")


class StaffDepartment(Base):
    __tablename__ = "staff_departments"
    __table_args__ = (
        UniqueConstraint("user_id", "department_id", name="uq_staff_department"),
    )

    id = Column(GUID(), primary_key=True, default=uuid.uuid4)
    user_id = Column(GUID(), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    department_id = Column(GUID(), ForeignKey("departments.id", ondelete="CASCADE"), nullable=False, index=True)
    is_primary = Column(Boolean, default=True, nullable=False)
    created_at = Column(UTCDateTime(), default=utcnow, nullable=False)

    staff_user = relationship("User", back_populates="staff_departments")
    department = relationship("Department", back_populates="staff_links")


class StudentRoster(Base):
    """Optional administrator-controlled authorized student roster for verification."""

    __tablename__ = "student_roster"

    id = Column(GUID(), primary_key=True, default=uuid.uuid4)
    prn = Column(String(64), unique=True, nullable=False, index=True)
    college_email = Column(String(255), unique=True, nullable=False, index=True)
    full_name = Column(String(150), nullable=False)
    department_id = Column(GUID(), ForeignKey("departments.id", ondelete="SET NULL"), nullable=True)
    is_claimed = Column(Boolean, default=False, nullable=False)
    created_at = Column(UTCDateTime(), default=utcnow, nullable=False)


class EmailVerificationToken(Base):
    __tablename__ = "email_verification_tokens"

    id = Column(GUID(), primary_key=True, default=uuid.uuid4)
    user_id = Column(GUID(), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    token_hash = Column(String(128), unique=True, nullable=False, index=True)
    expires_at = Column(UTCDateTime(), nullable=False)
    used_at = Column(UTCDateTime(), nullable=True)
    created_at = Column(UTCDateTime(), default=utcnow, nullable=False)


class PasswordResetToken(Base):
    __tablename__ = "password_reset_tokens"

    id = Column(GUID(), primary_key=True, default=uuid.uuid4)
    user_id = Column(GUID(), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    token_hash = Column(String(128), unique=True, nullable=False, index=True)
    expires_at = Column(UTCDateTime(), nullable=False)
    used_at = Column(UTCDateTime(), nullable=True)
    created_at = Column(UTCDateTime(), default=utcnow, nullable=False)


class RefreshToken(Base):
    __tablename__ = "refresh_tokens"
    __table_args__ = (
        Index("ix_refresh_tokens_user_active", "user_id", "revoked_at"),
    )

    id = Column(GUID(), primary_key=True, default=uuid.uuid4)
    user_id = Column(GUID(), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    token_hash = Column(String(128), unique=True, nullable=False, index=True)
    expires_at = Column(UTCDateTime(), nullable=False)
    revoked_at = Column(UTCDateTime(), nullable=True)
    created_at = Column(UTCDateTime(), default=utcnow, nullable=False)
