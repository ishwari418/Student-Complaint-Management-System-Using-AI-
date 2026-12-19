import math
import uuid
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy import or_
from sqlalchemy.orm import Session, joinedload

from app.core.constants import ComplaintStatus
from app.core.database import get_db
from app.core.dependencies import get_client_ip, get_staff_department_ids, require_staff
from app.models import Complaint, User
from app.schemas.admin import StaffProgressUpdateRequest
from app.schemas.common import PaginatedResponse
from app.schemas.complaints import ComplaintListBase
from app.services.complaint_service import change_complaint_status, load_complaint_full
from app.services.privacy_service import can_user_access_complaint, serialize_complaint_list_item
from app.services.seed_service import get_setting_value

router = APIRouter(prefix="/staff", tags=["Department Staff"])


def _staff_complaints_query(db: Session, staff: User):
    dept_ids = get_staff_department_ids(staff)
    filters = [Complaint.assigned_staff_id == staff.id]
    if dept_ids:
        filters.append(Complaint.assigned_department_id.in_(list(dept_ids)))

    return (
        db.query(Complaint)
        .options(
            joinedload(Complaint.assigned_department),
            joinedload(Complaint.assigned_staff),
            joinedload(Complaint.creator),
        )
        .filter(
            Complaint.is_confidential.is_(False),
            or_(*filters),
        )
    )


@router.get("/dashboard")
def staff_dashboard(
    staff: User = Depends(require_staff),
    db: Session = Depends(get_db),
):
    sla_days = int(get_setting_value(db, "sla_days_overdue", "7"))
    rows = _staff_complaints_query(db, staff).order_by(Complaint.updated_at.desc()).all()
    counts = {
        "total_assigned": len(rows),
        "assigned": sum(1 for c in rows if c.status == ComplaintStatus.ASSIGNED.value),
        "in_progress": sum(1 for c in rows if c.status == ComplaintStatus.IN_PROGRESS.value),
        "waiting_for_student": sum(1 for c in rows if c.status == ComplaintStatus.WAITING_FOR_STUDENT.value),
        "resolved": sum(1 for c in rows if c.status in (ComplaintStatus.RESOLVED.value, ComplaintStatus.CLOSED.value)),
        "reopened": sum(1 for c in rows if c.status == ComplaintStatus.REOPENED.value),
    }
    return {
        **counts,
        "recent_complaints": [serialize_complaint_list_item(staff, c, sla_days).model_dump() for c in rows[:8]],
    }


@router.get("/complaints", response_model=PaginatedResponse[ComplaintListBase])
def list_staff_complaints(
    status_filter: Optional[str] = Query(default=None, alias="status"),
    search: Optional[str] = Query(default=None),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=15, ge=1, le=100),
    staff: User = Depends(require_staff),
    db: Session = Depends(get_db),
):
    sla_days = int(get_setting_value(db, "sla_days_overdue", "7"))
    q = _staff_complaints_query(db, staff)
    if status_filter:
        q = q.filter(Complaint.status == status_filter)
    if search and search.strip():
        term = f"%{search.strip()}%"
        q = q.filter(
            or_(
                Complaint.complaint_code.ilike(term),
                Complaint.title.ilike(term),
                Complaint.location.ilike(term),
            )
        )
    total = q.count()
    items = q.order_by(Complaint.updated_at.desc()).offset((page - 1) * page_size).limit(page_size).all()
    return PaginatedResponse(
        items=[serialize_complaint_list_item(staff, c, sla_days) for c in items],
        total=total,
        page=page,
        page_size=page_size,
        total_pages=max(1, math.ceil(total / page_size)),
    )


@router.post("/complaints/{complaint_id}/progress")
def update_staff_progress(
    complaint_id: uuid.UUID,
    payload: StaffProgressUpdateRequest,
    request: Request,
    staff: User = Depends(require_staff),
    db: Session = Depends(get_db),
):
    complaint = load_complaint_full(db, complaint_id)
    if not complaint or not can_user_access_complaint(staff, complaint):
        raise HTTPException(status_code=404, detail="Complaint not found.")

    updated = change_complaint_status(
        db=db,
        complaint=complaint,
        actor=staff,
        new_status=payload.new_status,
        remarks=payload.remarks,
        resolution_summary=payload.resolution_summary,
        verify_resolution=False,  # Staff can never self-verify final closure
        ip_address=get_client_ip(request),
    )
    return {
        "message": f"Complaint {updated.complaint_code} updated to {updated.status}.",
        "status": updated.status,
    }
