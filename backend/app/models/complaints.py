import uuid

from sqlalchemy import (
    Boolean,
    Column,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import relationship

from app.core.constants import ComplaintPriority, ComplaintStatus
from app.models.base import Base, GUID, UTCDateTime, utcnow


class ComplaintCategory(Base):
    __tablename__ = "complaint_categories"
    __table_args__ = (
        UniqueConstraint("main_category", "subcategory", name="uq_main_subcategory"),
    )

    id = Column(GUID(), primary_key=True, default=uuid.uuid4)
    main_category = Column(String(64), nullable=False, index=True)  # Campus, Department, Hostel
    subcategory = Column(String(120), nullable=False)
    is_sensitive_default = Column(Boolean, default=False, nullable=False)
    default_department_id = Column(GUID(), ForeignKey("departments.id", ondelete="SET NULL"), nullable=True)
    is_active = Column(Boolean, default=True, nullable=False)
    created_at = Column(UTCDateTime(), default=utcnow, nullable=False)

    default_department = relationship("Department", foreign_keys=[default_department_id])


class ComplaintSequence(Base):
    """Atomic per-year sequence counter for CC-YYYY-NNNNNN complaint codes."""

    __tablename__ = "complaint_sequences"

    year = Column(Integer, primary_key=True)
    last_number = Column(Integer, default=0, nullable=False)


class Complaint(Base):
    __tablename__ = "complaints"
    __table_args__ = (
        Index("ix_complaints_status_created", "status", "created_at"),
        Index("ix_complaints_cat_created", "main_category", "created_at"),
        Index("ix_complaints_dept_status", "assigned_department_id", "status"),
        Index("ix_complaints_priority_status", "final_priority", "status"),
    )

    id = Column(GUID(), primary_key=True, default=uuid.uuid4)
    complaint_code = Column(String(32), unique=True, nullable=False, index=True)  # CC-2026-000001

    # INTERNAL creator association — NEVER expose directly in non-owner API schemas or AI tools.
    created_by_user_id = Column(GUID(), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False, index=True)

    title = Column(String(200), nullable=False)
    description = Column(Text, nullable=False)

    category_id = Column(GUID(), ForeignKey("complaint_categories.id", ondelete="SET NULL"), nullable=True)
    main_category = Column(String(64), nullable=False, index=True)
    subcategory = Column(String(120), nullable=False, index=True)

    location = Column(String(200), nullable=False, index=True)
    room_number = Column(String(64), nullable=True)
    hostel_name = Column(String(120), nullable=True)

    # Privacy controls (separate consent_history table maintains immutable audit trail)
    share_identity = Column(Boolean, default=False, nullable=False, index=True)
    identity_consented_at = Column(UTCDateTime(), nullable=True)
    is_confidential = Column(Boolean, default=False, nullable=False, index=True)
    staff_identity_authorized = Column(Boolean, default=False, nullable=False)

    # Workflow status & priorities
    status = Column(String(40), default=ComplaintStatus.REGISTERED.value, nullable=False, index=True)
    ai_priority = Column(String(24), nullable=True)
    final_priority = Column(String(24), default=ComplaintPriority.MEDIUM.value, nullable=False, index=True)

    assigned_department_id = Column(GUID(), ForeignKey("departments.id", ondelete="SET NULL"), nullable=True, index=True)
    assigned_staff_id = Column(GUID(), ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True)

    # Resolution & verification
    resolution_summary = Column(Text, nullable=True)
    resolution_verified = Column(Boolean, default=False, nullable=False)
    resolution_verified_by_id = Column(GUID(), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    resolution_verified_at = Column(UTCDateTime(), nullable=True)
    rejection_reason = Column(Text, nullable=True)

    due_at = Column(UTCDateTime(), nullable=True)
    resolved_at = Column(UTCDateTime(), nullable=True)
    closed_at = Column(UTCDateTime(), nullable=True)
    reopened_count = Column(Integer, default=0, nullable=False)
    created_at = Column(UTCDateTime(), default=utcnow, nullable=False, index=True)
    updated_at = Column(UTCDateTime(), default=utcnow, onupdate=utcnow, nullable=False)

    # Relationships
    creator = relationship("User", foreign_keys=[created_by_user_id])
    category = relationship("ComplaintCategory", foreign_keys=[category_id])
    assigned_department = relationship("Department", foreign_keys=[assigned_department_id])
    assigned_staff = relationship("User", foreign_keys=[assigned_staff_id])
    attachments = relationship("ComplaintAttachment", back_populates="complaint", cascade="all, delete-orphan")
    assignments = relationship("ComplaintAssignment", back_populates="complaint", cascade="all, delete-orphan")
    status_history = relationship(
        "ComplaintStatusHistory",
        back_populates="complaint",
        cascade="all, delete-orphan",
        order_by="ComplaintStatusHistory.created_at.asc()",
    )
    comments = relationship(
        "ComplaintComment",
        back_populates="complaint",
        cascade="all, delete-orphan",
        order_by="ComplaintComment.created_at.asc()",
    )
    consent_history = relationship(
        "ConsentHistory",
        back_populates="complaint",
        cascade="all, delete-orphan",
        order_by="ConsentHistory.created_at.asc()",
    )
    ai_analyses = relationship(
        "AIAnalysis",
        back_populates="complaint",
        cascade="all, delete-orphan",
        order_by="AIAnalysis.created_at.desc()",
    )
    feedback = relationship("ComplaintFeedback", back_populates="complaint", uselist=False, cascade="all, delete-orphan")


class ConsentHistory(Base):
    """Immutable record of student identity-sharing consent separate from public complaint view."""

    __tablename__ = "consent_history"

    id = Column(GUID(), primary_key=True, default=uuid.uuid4)
    complaint_id = Column(GUID(), ForeignKey("complaints.id", ondelete="CASCADE"), nullable=False, index=True)
    user_id = Column(GUID(), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    share_identity = Column(Boolean, nullable=False)
    consent_statement = Column(Text, nullable=False)
    ip_address = Column(String(64), nullable=True)
    created_at = Column(UTCDateTime(), default=utcnow, nullable=False)

    complaint = relationship("Complaint", back_populates="consent_history")


class ComplaintAttachment(Base):
    __tablename__ = "complaint_attachments"

    id = Column(GUID(), primary_key=True, default=uuid.uuid4)
    complaint_id = Column(GUID(), ForeignKey("complaints.id", ondelete="CASCADE"), nullable=False, index=True)
    uploaded_by_user_id = Column(GUID(), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    uploaded_by_role = Column(String(32), nullable=False)  # student, admin, staff
    kind = Column(String(40), nullable=False)  # submission_evidence, resolution_evidence, student_followup
    storage_backend = Column(String(16), nullable=False)  # local, s3
    storage_key = Column(String(255), unique=True, nullable=False)  # UUID-based key, never student info
    safe_display_name = Column(String(120), nullable=False)
    content_type = Column(String(100), nullable=False)
    file_size_bytes = Column(Integer, nullable=False)
    sha256_hash = Column(String(64), nullable=True)
    created_at = Column(UTCDateTime(), default=utcnow, nullable=False)

    complaint = relationship("Complaint", back_populates="attachments")


class ComplaintAssignment(Base):
    __tablename__ = "complaint_assignments"

    id = Column(GUID(), primary_key=True, default=uuid.uuid4)
    complaint_id = Column(GUID(), ForeignKey("complaints.id", ondelete="CASCADE"), nullable=False, index=True)
    department_id = Column(GUID(), ForeignKey("departments.id", ondelete="SET NULL"), nullable=True)
    staff_user_id = Column(GUID(), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    assigned_by_user_id = Column(GUID(), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    allow_staff_identity = Column(Boolean, default=False, nullable=False)
    remarks = Column(Text, nullable=True)
    is_current = Column(Boolean, default=True, nullable=False, index=True)
    created_at = Column(UTCDateTime(), default=utcnow, nullable=False)

    complaint = relationship("Complaint", back_populates="assignments")
    department = relationship("Department", foreign_keys=[department_id])
    staff_user = relationship("User", foreign_keys=[staff_user_id])


class ComplaintStatusHistory(Base):
    """Append-only status history; never overwrite."""

    __tablename__ = "complaint_status_history"

    id = Column(GUID(), primary_key=True, default=uuid.uuid4)
    complaint_id = Column(GUID(), ForeignKey("complaints.id", ondelete="CASCADE"), nullable=False, index=True)
    previous_status = Column(String(40), nullable=True)
    new_status = Column(String(40), nullable=False)
    changed_by_user_id = Column(GUID(), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    changed_by_role = Column(String(32), nullable=False)
    changed_by_label = Column(String(120), nullable=False)  # Safe label (never exposes protected student name)
    remarks = Column(Text, nullable=True)
    created_at = Column(UTCDateTime(), default=utcnow, nullable=False)

    complaint = relationship("Complaint", back_populates="status_history")


class ComplaintComment(Base):
    __tablename__ = "complaint_comments"

    id = Column(GUID(), primary_key=True, default=uuid.uuid4)
    complaint_id = Column(GUID(), ForeignKey("complaints.id", ondelete="CASCADE"), nullable=False, index=True)
    author_user_id = Column(GUID(), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    author_role = Column(String(32), nullable=False)
    author_display_label = Column(String(120), nullable=False)
    visibility = Column(String(24), default="public", nullable=False)  # public, internal_admin, staff_and_admin
    body = Column(Text, nullable=False)
    created_at = Column(UTCDateTime(), default=utcnow, nullable=False)

    complaint = relationship("Complaint", back_populates="comments")


class ComplaintFeedback(Base):
    __tablename__ = "complaint_feedback"

    id = Column(GUID(), primary_key=True, default=uuid.uuid4)
    complaint_id = Column(GUID(), ForeignKey("complaints.id", ondelete="CASCADE"), unique=True, nullable=False)
    user_id = Column(GUID(), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    rating = Column(Integer, nullable=False)  # 1-5
    comment = Column(Text, nullable=True)
    is_satisfied = Column(Boolean, default=True, nullable=False)
    created_at = Column(UTCDateTime(), default=utcnow, nullable=False)

    complaint = relationship("Complaint", back_populates="feedback")
