import math
import uuid
from datetime import datetime, timedelta, timezone
from typing import Optional

from fastapi import APIRouter, BackgroundTasks, Depends, File, Form, HTTPException, Query, Request, UploadFile, status
from sqlalchemy import or_
from sqlalchemy.orm import Session, joinedload

from app.agents.classifier_agent import analyze_complaint
from app.core.constants import ComplaintStatus, NotificationType, RoleName
from app.core.database import SessionLocal, get_db
from app.core.dependencies import get_client_ip, require_student
from app.models import (
    Complaint,
    ComplaintFeedback,
    ComplaintStatusHistory,
    User,
)
from app.schemas.common import PaginatedResponse
from app.schemas.complaints import (
    ComplaintListBase,
    FeedbackCreateRequest,
    FeedbackResponse,
    ReopenComplaintRequest,
    StudentDashboardStats,
)
from app.services.audit_service import log_audit_event
from app.services.complaint_service import create_complaint, load_complaint_full
from app.services.notification_service import notify_admins
from app.services.privacy_service import serialize_complaint_list_item
from app.services.seed_service import get_setting_value
from app.utils.file_validation import validate_and_read_upload

router = APIRouter(prefix="/student", tags=["Student"])


def _run_ai_classification_bg(complaint_id: uuid.UUID) -> None:
    db = SessionLocal()
    try:
        complaint = load_complaint_full(db, complaint_id)
        if complaint:
            analyze_complaint(db, complaint, include_image=True)
    except Exception:
        pass
    finally:
        db.close()


@router.get("/dashboard", response_model=StudentDashboardStats)
def student_dashboard(
    student: User = Depends(require_student),
    db: Session = Depends(get_db),
):
    sla_days = int(get_setting_value(db, "sla_days_overdue", "7"))
    rows = (
        db.query(Complaint)
        .options(joinedload(Complaint.assigned_department), joinedload(Complaint.assigned_staff))
        .filter(Complaint.created_by_user_id == student.id)
        .order_by(Complaint.created_at.desc())
        .all()
    )
    counts = {s.value: 0 for s in ComplaintStatus}
    for c in rows:
        counts[c.status] = counts.get(c.status, 0) + 1

    return StudentDashboardStats(
        total=len(rows),
        pending=counts[ComplaintStatus.REGISTERED.value] + counts[ComplaintStatus.REOPENED.value],
        under_review=counts[ComplaintStatus.UNDER_REVIEW.value],
        assigned=counts[ComplaintStatus.ASSIGNED.value],
        in_progress=counts[ComplaintStatus.IN_PROGRESS.value],
        waiting_for_student=counts[ComplaintStatus.WAITING_FOR_STUDENT.value],
        resolved=counts[ComplaintStatus.RESOLVED.value],
        closed=counts[ComplaintStatus.CLOSED.value],
        rejected=counts[ComplaintStatus.REJECTED.value],
        reopened=counts[ComplaintStatus.REOPENED.value],
        recent_complaints=[serialize_complaint_list_item(student, c, sla_days) for c in rows[:8]],
    )


@router.get("/complaints", response_model=PaginatedResponse[ComplaintListBase])
def list_my_complaints(
    search: Optional[str] = Query(default=None),
    main_category: Optional[str] = Query(default=None),
    status_filter: Optional[str] = Query(default=None, alias="status"),
    date_from: Optional[str] = Query(default=None),
    date_to: Optional[str] = Query(default=None),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=15, ge=1, le=100),
    student: User = Depends(require_student),
    db: Session = Depends(get_db),
):
    sla_days = int(get_setting_value(db, "sla_days_overdue", "7"))
    q = (
        db.query(Complaint)
        .options(joinedload(Complaint.assigned_department), joinedload(Complaint.assigned_staff))
        .filter(Complaint.created_by_user_id == student.id)
    )
    if main_category:
        q = q.filter(Complaint.main_category == main_category)
    if status_filter:
        q = q.filter(Complaint.status == status_filter)
    if search and search.strip():
        term = f"%{search.strip()}%"
        q = q.filter(
            or_(
                Complaint.complaint_code.ilike(term),
                Complaint.title.ilike(term),
                Complaint.location.ilike(term),
                Complaint.subcategory.ilike(term),
            )
        )
    if date_from:
        try:
            dt = datetime.fromisoformat(date_from).replace(tzinfo=timezone.utc)
            q = q.filter(Complaint.created_at >= dt)
        except ValueError:
            pass
    if date_to:
        try:
            dt = datetime.fromisoformat(date_to).replace(tzinfo=timezone.utc) + timedelta(days=1)
            q = q.filter(Complaint.created_at < dt)
        except ValueError:
            pass

    total = q.count()
    items = (
        q.order_by(Complaint.created_at.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
        .all()
    )
    return PaginatedResponse(
        items=[serialize_complaint_list_item(student, c, sla_days) for c in items],
        total=total,
        page=page,
        page_size=page_size,
        total_pages=max(1, math.ceil(total / page_size)),
    )


@router.post("/complaints", status_code=status.HTTP_201_CREATED)
async def submit_complaint(
    background_tasks: BackgroundTasks,
    request: Request,
    title: str = Form(..., min_length=4, max_length=200),
    main_category: str = Form(...),
    subcategory: str = Form(...),
    description: str = Form(..., min_length=10, max_length=5000),
    location: str = Form(..., min_length=2, max_length=200),
    room_number: Optional[str] = Form(default=None),
    hostel_name: Optional[str] = Form(default=None),
    share_identity: bool = Form(default=False),  # DEFAULT: UNCHECKED!
    image: Optional[UploadFile] = File(default=None),
    document: Optional[UploadFile] = File(default=None),
    student: User = Depends(require_student),
    db: Session = Depends(get_db),
):
    attachments_data: list[tuple[bytes, str, str, str]] = []
    if image and image.filename:
        data, ctype, safe_name, sha = await validate_and_read_upload(image)
        if not ctype.startswith("image/"):
            raise HTTPException(status_code=400, detail="Image attachment must be JPEG, PNG, or WebP.")
        attachments_data.append((data, ctype, safe_name, sha))
    if document and document.filename:
        data, ctype, safe_name, sha = await validate_and_read_upload(document)
        if ctype != "application/pdf":
            raise HTTPException(status_code=400, detail="Document attachment must be a PDF file.")
        attachments_data.append((data, ctype, safe_name, sha))

    complaint = create_complaint(
        db=db,
        student=student,
        title=title,
        main_category=main_category,
        subcategory=subcategory,
        description=description,
        location=location,
        room_number=room_number,
        hostel_name=hostel_name,
        share_identity=share_identity,
        attachments_data=attachments_data,
        ip_address=get_client_ip(request),
    )

    # Trigger AI analysis asynchronously (does not block submission; never sends protected identity)
    background_tasks.add_task(_run_ai_classification_bg, complaint.id)

    return {
        "id": str(complaint.id),
        "complaint_code": complaint.complaint_code,
        "status": complaint.status,
        "share_identity": complaint.share_identity,
        "message": f"Complaint {complaint.complaint_code} registered successfully.",
    }


@router.post("/complaints/{complaint_id}/reopen")
def reopen_complaint(
    complaint_id: uuid.UUID,
    payload: ReopenComplaintRequest,
    request: Request,
    student: User = Depends(require_student),
    db: Session = Depends(get_db),
):
    complaint = load_complaint_full(db, complaint_id)
    if not complaint or complaint.created_by_user_id != student.id:
        raise HTTPException(status_code=404, detail="Complaint not found.")
    if complaint.status not in (ComplaintStatus.RESOLVED.value, ComplaintStatus.CLOSED.value):
        raise HTTPException(status_code=400, detail="Only resolved or closed complaints can be reopened.")

    reopen_days = int(get_setting_value(db, "reopen_window_days", "7"))
    ref_time = complaint.resolved_at or complaint.updated_at
    if (datetime.now(timezone.utc) - ref_time) > timedelta(days=reopen_days):
        raise HTTPException(
            status_code=400,
            detail=f"The reopen window ({reopen_days} days after resolution) has expired.",
        )

    prev = complaint.status
    complaint.status = ComplaintStatus.REOPENED.value
    complaint.reopened_count += 1
    complaint.resolution_verified = False
    complaint.updated_at = datetime.now(timezone.utc)
    db.add(
        ComplaintStatusHistory(
            complaint_id=complaint.id,
            previous_status=prev,
            new_status=ComplaintStatus.REOPENED.value,
            changed_by_user_id=student.id,
            changed_by_role=RoleName.STUDENT.value,
            changed_by_label="Student (Identity Shared)" if complaint.share_identity else "Student (Identity Protected)",
            remarks=payload.reason.strip(),
        )
    )
    notify_admins(
        db,
        title=f"Complaint reopened: {complaint.complaint_code}",
        message=f"Student reopened {complaint.complaint_code}: {payload.reason.strip()[:160]}",
        notification_type=NotificationType.COMPLAINT_REOPENED.value,
        complaint_id=complaint.id,
        only_confidential_authorized=complaint.is_confidential,
    )
    log_audit_event(
        db,
        action="COMPLAINT_REOPENED",
        actor=student,
        entity_type="complaint",
        entity_id=complaint.id,
        ip_address=get_client_ip(request),
    )
    db.commit()
    return {"message": f"Complaint {complaint.complaint_code} has been reopened.", "status": complaint.status}


@router.post("/complaints/{complaint_id}/feedback", response_model=FeedbackResponse)
def submit_feedback(
    complaint_id: uuid.UUID,
    payload: FeedbackCreateRequest,
    student: User = Depends(require_student),
    db: Session = Depends(get_db),
):
    complaint = load_complaint_full(db, complaint_id)
    if not complaint or complaint.created_by_user_id != student.id:
        raise HTTPException(status_code=404, detail="Complaint not found.")
    if complaint.status not in (ComplaintStatus.RESOLVED.value, ComplaintStatus.CLOSED.value):
        raise HTTPException(status_code=400, detail="Feedback can only be submitted after resolution.")
    if complaint.feedback:
        raise HTTPException(status_code=409, detail="Feedback has already been submitted for this complaint.")

    fb = ComplaintFeedback(
        complaint_id=complaint.id,
        user_id=student.id,
        rating=payload.rating,
        comment=payload.comment.strip() if payload.comment else None,
        is_satisfied=payload.is_satisfied,
    )
    db.add(fb)
    db.commit()
    db.refresh(fb)
    return FeedbackResponse.model_validate(fb)
