import uuid
from datetime import datetime
from typing import Any, List, Optional

from pydantic import BaseModel, ConfigDict, Field


class AttachmentResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    kind: str
    safe_display_name: str
    content_type: str
    file_size_bytes: int
    uploaded_by_role: str
    created_at: datetime
    download_url: str


class StatusHistoryResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    previous_status: Optional[str] = None
    new_status: str
    changed_by_role: str
    changed_by_label: str
    remarks: Optional[str] = None
    created_at: datetime


class CommentResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    author_role: str
    author_display_label: str
    visibility: str
    body: str
    created_at: datetime


class AIAnalysisSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    model_used: str
    summary: Optional[str] = None
    suggested_category: Optional[str] = None
    suggested_subcategory: Optional[str] = None
    suggested_priority: Optional[str] = None
    suggested_department: Optional[str] = None
    keywords: List[str] = []
    reasoning: Optional[str] = None
    similar_complaint_ids: List[str] = []
    recommended_actions: List[str] = []
    confidence: Optional[float] = None
    status: str
    error_message: Optional[str] = None
    created_at: datetime


class FeedbackCreateRequest(BaseModel):
    rating: int = Field(..., ge=1, le=5)
    comment: Optional[str] = Field(default=None, max_length=1500)
    is_satisfied: bool = True


class FeedbackResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    rating: int
    comment: Optional[str] = None
    is_satisfied: bool
    created_at: datetime


class DisclosedStudentIdentity(BaseModel):
    """ONLY attached when share_identity=True AND requester is explicitly authorized."""

    full_name: str
    prn: Optional[str] = None
    email: str
    department: Optional[str] = None
    course: Optional[str] = None
    academic_year: Optional[str] = None
    semester: Optional[str] = None
    division: Optional[str] = None
    is_hostel_resident: bool = False
    hostel_name: Optional[str] = None
    room_number: Optional[str] = None
    consented_at: Optional[datetime] = None


class ComplaintListBase(BaseModel):
    id: uuid.UUID
    complaint_code: str
    title: str
    main_category: str
    subcategory: str
    location: str
    room_number: Optional[str] = None
    hostel_name: Optional[str] = None
    status: str
    ai_priority: Optional[str] = None
    final_priority: str
    is_confidential: bool
    assigned_department_id: Optional[uuid.UUID] = None
    assigned_department_name: Optional[str] = None
    assigned_staff_id: Optional[uuid.UUID] = None
    assigned_staff_name: Optional[str] = None
    resolution_verified: bool
    is_overdue: bool = False
    share_identity: bool
    identity_display: str  # "Anonymous / Identity Protected" OR safe student name when disclosed & authorized
    created_at: datetime
    updated_at: datetime
    resolved_at: Optional[datetime] = None
    closed_at: Optional[datetime] = None


class IdentityProtectedComplaintDetail(ComplaintListBase):
    """Strict schema that physically CANNOT carry protected student identity fields."""

    description: str
    resolution_summary: Optional[str] = None
    rejection_reason: Optional[str] = None
    due_at: Optional[datetime] = None
    reopened_count: int
    attachments: List[AttachmentResponse] = []
    status_history: List[StatusHistoryResponse] = []
    comments: List[CommentResponse] = []
    latest_ai_analysis: Optional[AIAnalysisSummary] = None
    feedback: Optional[FeedbackResponse] = None
    similar_complaints: List[dict[str, Any]] = []


class IdentityDisclosedComplaintDetail(IdentityProtectedComplaintDetail):
    """Only returned when share_identity=True AND requester is authorized."""

    identity_consented_at: Optional[datetime] = None
    staff_identity_authorized: bool = False
    disclosed_student: Optional[DisclosedStudentIdentity] = None


class StudentOwnComplaintDetail(IdentityProtectedComplaintDetail):
    """Always returned to the authenticated student who owns the complaint."""

    identity_consented_at: Optional[datetime] = None
    consent_statement: Optional[str] = None
    can_reopen: bool = False
    can_submit_feedback: bool = False


class CommentCreateRequest(BaseModel):
    body: str = Field(..., min_length=1, max_length=3000)
    visibility: str = Field(default="public")  # public, internal_admin, staff_and_admin


class ReopenComplaintRequest(BaseModel):
    reason: str = Field(..., min_length=5, max_length=1500)


class StudentDashboardStats(BaseModel):
    total: int
    pending: int
    under_review: int
    assigned: int
    in_progress: int
    waiting_for_student: int
    resolved: int
    closed: int
    rejected: int
    reopened: int
    recent_complaints: List[ComplaintListBase]
