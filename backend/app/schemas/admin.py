import uuid
from datetime import datetime
from typing import Any, List, Optional

from pydantic import BaseModel, EmailStr, Field


class AdminStatusUpdateRequest(BaseModel):
    new_status: str
    remarks: Optional[str] = Field(default=None, max_length=2000)
    rejection_reason: Optional[str] = Field(default=None, max_length=2000)
    resolution_summary: Optional[str] = Field(default=None, max_length=3000)
    verify_resolution: bool = False


class AdminAssignRequest(BaseModel):
    department_id: Optional[uuid.UUID] = None
    staff_user_id: Optional[uuid.UUID] = None
    allow_staff_identity: bool = False
    remarks: Optional[str] = Field(default=None, max_length=1500)


class AdminPriorityUpdateRequest(BaseModel):
    priority: str
    remarks: Optional[str] = Field(default=None, max_length=1000)


class DepartmentCreateRequest(BaseModel):
    name: str = Field(..., min_length=2, max_length=120)
    code: str = Field(..., min_length=2, max_length=32)
    description: Optional[str] = Field(default=None, max_length=1000)


class StaffCreateRequest(BaseModel):
    full_name: str = Field(..., min_length=2, max_length=150)
    email: EmailStr
    password: str = Field(..., min_length=8, max_length=128)
    phone_number: Optional[str] = Field(default=None, max_length=32)
    department_ids: List[uuid.UUID] = Field(..., min_length=1)
    can_view_disclosed_identity: bool = False


class StaffUpdateRequest(BaseModel):
    full_name: Optional[str] = Field(default=None, min_length=2, max_length=150)
    phone_number: Optional[str] = Field(default=None, max_length=32)
    department_ids: Optional[List[uuid.UUID]] = None
    is_active: Optional[bool] = None
    can_view_disclosed_identity: Optional[bool] = None


class RosterEntryCreateRequest(BaseModel):
    prn: str = Field(..., min_length=3, max_length=64)
    college_email: EmailStr
    full_name: str = Field(..., min_length=2, max_length=150)
    department_id: Optional[uuid.UUID] = None


class IncidentCreateRequest(BaseModel):
    title: str = Field(..., min_length=3, max_length=200)
    main_category: str
    location: Optional[str] = None
    notes: Optional[str] = None
    complaint_ids: List[uuid.UUID] = []


class SettingUpdateRequest(BaseModel):
    value: str = Field(..., max_length=500)


class AdminDashboardResponse(BaseModel):
    total_complaints: int
    registered_today: int
    pending: int
    under_review: int
    in_progress: int
    high_priority: int
    resolved: int
    overdue: int
    daily_trends: List[dict[str, Any]]
    category_distribution: List[dict[str, Any]]
    department_distribution: List[dict[str, Any]]
    status_distribution: List[dict[str, Any]]
    monthly_resolution_trends: List[dict[str, Any]]
    priority_distribution: List[dict[str, Any]]
    recent_complaints: List[dict[str, Any]]
    urgent_complaints: List[dict[str, Any]]


class AuditLogResponse(BaseModel):
    id: uuid.UUID
    actor_user_id: Optional[uuid.UUID] = None
    actor_role: Optional[str] = None
    action: str
    entity_type: Optional[str] = None
    entity_id: Optional[str] = None
    ip_address: Optional[str] = None
    details: Optional[dict[str, Any]] = None
    created_at: datetime


class StaffProgressUpdateRequest(BaseModel):
    new_status: str
    remarks: Optional[str] = Field(default=None, max_length=2000)
    resolution_summary: Optional[str] = Field(default=None, max_length=3000)
