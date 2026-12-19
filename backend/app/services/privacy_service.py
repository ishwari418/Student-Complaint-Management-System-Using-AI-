"""
Privacy & Identity Protection Service — Core Backend Security Boundary.

Enforces that student identity is NEVER leaked to unauthorized callers,
response schemas, AI prompts, MCP tools, search results, or exports.
"""

from datetime import datetime, timedelta, timezone
from typing import Any, Optional

from sqlalchemy.orm import Session

from app.core.constants import (
    ACTIVE_COMPLAINT_STATUSES,
    IDENTITY_PROTECTED_LABEL,
    ComplaintStatus,
    RoleName,
)
from app.core.dependencies import get_staff_department_ids
from app.models import Complaint, User
from app.schemas.complaints import (
    AIAnalysisSummary,
    AttachmentResponse,
    CommentResponse,
    ComplaintListBase,
    DisclosedStudentIdentity,
    FeedbackResponse,
    IdentityDisclosedComplaintDetail,
    IdentityProtectedComplaintDetail,
    StatusHistoryResponse,
    StudentOwnComplaintDetail,
)
from app.services.audit_service import log_audit_event


def _is_overdue(complaint: Complaint, sla_days: int = 7) -> bool:
    if complaint.status not in ACTIVE_COMPLAINT_STATUSES:
        return False
    now = datetime.now(timezone.utc)
    if complaint.due_at:
        return complaint.due_at < now
    return complaint.created_at < (now - timedelta(days=sla_days))


def can_user_access_complaint(user: User, complaint: Complaint) -> bool:
    role = user.role.name
    if role == RoleName.STUDENT.value:
        return complaint.created_by_user_id == user.id
    if role == RoleName.ADMIN.value:
        if complaint.is_confidential and not (user.is_super_admin or user.can_view_confidential):
            return False
        return True
    if role == RoleName.STAFF.value:
        if complaint.is_confidential:
            return False
        if complaint.assigned_staff_id == user.id:
            return True
        if complaint.assigned_department_id and complaint.assigned_department_id in get_staff_department_ids(user):
            return True
        return False
    return False


def can_user_view_disclosed_identity(user: User, complaint: Complaint) -> bool:
    """Strict gate: identity disclosure requires BOTH student consent AND role authorization."""
    if not complaint.share_identity:
        return False
    role = user.role.name
    if role == RoleName.STUDENT.value:
        return complaint.created_by_user_id == user.id
    if role == RoleName.ADMIN.value:
        if complaint.is_confidential and not (user.is_super_admin or user.can_view_confidential):
            return False
        return True
    if role == RoleName.STAFF.value:
        if complaint.is_confidential:
            return False
        if not complaint.staff_identity_authorized:
            return False
        if not user.can_view_disclosed_identity:
            return False
        return complaint.assigned_staff_id == user.id or (
            complaint.assigned_department_id in get_staff_department_ids(user)
        )
    return False


def safe_identity_display(viewer: User, complaint: Complaint) -> str:
    if viewer.role.name == RoleName.STUDENT.value and complaint.created_by_user_id == viewer.id:
        return "You (Identity Shared)" if complaint.share_identity else "You (Identity Protected from Admin)"
    if can_user_view_disclosed_identity(viewer, complaint) and complaint.creator:
        return complaint.creator.full_name
    return IDENTITY_PROTECTED_LABEL


def serialize_complaint_list_item(
    viewer: User,
    complaint: Complaint,
    sla_days: int = 7,
) -> ComplaintListBase:
    return ComplaintListBase(
        id=complaint.id,
        complaint_code=complaint.complaint_code,
        title=complaint.title,
        main_category=complaint.main_category,
        subcategory=complaint.subcategory,
        location=complaint.location,
        room_number=complaint.room_number,
        hostel_name=complaint.hostel_name,
        status=complaint.status,
        ai_priority=complaint.ai_priority,
        final_priority=complaint.final_priority,
        is_confidential=complaint.is_confidential,
        assigned_department_id=complaint.assigned_department_id,
        assigned_department_name=complaint.assigned_department.name if complaint.assigned_department else None,
        assigned_staff_id=complaint.assigned_staff_id,
        assigned_staff_name=complaint.assigned_staff.full_name if complaint.assigned_staff else None,
        resolution_verified=complaint.resolution_verified,
        is_overdue=_is_overdue(complaint, sla_days),
        share_identity=complaint.share_identity,
        identity_display=safe_identity_display(viewer, complaint),
        created_at=complaint.created_at,
        updated_at=complaint.updated_at,
        resolved_at=complaint.resolved_at,
        closed_at=complaint.closed_at,
    )


def _serialize_attachments(complaint: Complaint) -> list[AttachmentResponse]:
    return [
        AttachmentResponse(
            id=att.id,
            kind=att.kind,
            safe_display_name=att.safe_display_name,
            content_type=att.content_type,
            file_size_bytes=att.file_size_bytes,
            uploaded_by_role=att.uploaded_by_role,
            created_at=att.created_at,
            download_url=f"/api/complaints/{complaint.id}/attachments/{att.id}/download",
        )
        for att in complaint.attachments
    ]


def _serialize_comments_for_viewer(viewer: User, complaint: Complaint) -> list[CommentResponse]:
    role = viewer.role.name
    results: list[CommentResponse] = []
    for c in complaint.comments:
        if role == RoleName.STUDENT.value and c.visibility != "public":
            continue
        if role == RoleName.STAFF.value and c.visibility == "internal_admin":
            continue
        # Ensure author label never leaks protected student name
        label = c.author_display_label
        if c.author_role == RoleName.STUDENT.value and role != RoleName.STUDENT.value:
            label = safe_identity_display(viewer, complaint)
        results.append(
            CommentResponse(
                id=c.id,
                author_role=c.author_role,
                author_display_label=label,
                visibility=c.visibility,
                body=c.body,
                created_at=c.created_at,
            )
        )
    return results


def _serialize_history_for_viewer(viewer: User, complaint: Complaint) -> list[StatusHistoryResponse]:
    role = viewer.role.name
    results: list[StatusHistoryResponse] = []
    for h in complaint.status_history:
        label = h.changed_by_label
        if h.changed_by_role == RoleName.STUDENT.value and role != RoleName.STUDENT.value:
            label = safe_identity_display(viewer, complaint)
        results.append(
            StatusHistoryResponse(
                id=h.id,
                previous_status=h.previous_status,
                new_status=h.new_status,
                changed_by_role=h.changed_by_role,
                changed_by_label=label,
                remarks=h.remarks,
                created_at=h.created_at,
            )
        )
    return results


def _serialize_latest_ai(complaint: Complaint) -> Optional[AIAnalysisSummary]:
    if not complaint.ai_analyses:
        return None
    latest = complaint.ai_analyses[0]
    return AIAnalysisSummary(
        id=latest.id,
        model_used=latest.model_used,
        summary=latest.summary,
        suggested_category=latest.suggested_category,
        suggested_subcategory=latest.suggested_subcategory,
        suggested_priority=latest.suggested_priority,
        suggested_department=latest.suggested_department,
        keywords=list(latest.keywords or []),
        reasoning=latest.reasoning,
        similar_complaint_ids=list(latest.similar_complaint_ids or []),
        recommended_actions=list(latest.recommended_actions or []),
        confidence=latest.confidence,
        status=latest.status,
        error_message=latest.error_message,
        created_at=latest.created_at,
    )


def build_complaint_detail_for_viewer(
    db: Session,
    viewer: User,
    complaint: Complaint,
    ip_address: Optional[str] = None,
    similar_complaints: Optional[list[dict[str, Any]]] = None,
    sla_days: int = 7,
    reopen_window_days: int = 7,
):
    base_data = serialize_complaint_list_item(viewer, complaint, sla_days).model_dump()
    common_kwargs = {
        **base_data,
        "description": complaint.description,
        "resolution_summary": complaint.resolution_summary,
        "rejection_reason": complaint.rejection_reason,
        "due_at": complaint.due_at,
        "reopened_count": complaint.reopened_count,
        "attachments": _serialize_attachments(complaint),
        "status_history": _serialize_history_for_viewer(viewer, complaint),
        "comments": _serialize_comments_for_viewer(viewer, complaint),
        "latest_ai_analysis": _serialize_latest_ai(complaint) if viewer.role.name != RoleName.STUDENT.value else None,
        "feedback": FeedbackResponse.model_validate(complaint.feedback) if complaint.feedback else None,
        "similar_complaints": (similar_complaints or []) if viewer.role.name == RoleName.ADMIN.value else [],
    }

    # Case 1: Authenticated student viewing their own complaint
    if viewer.role.name == RoleName.STUDENT.value:
        latest_consent = complaint.consent_history[-1] if complaint.consent_history else None
        now = datetime.now(timezone.utc)
        can_reopen = False
        if complaint.status in (ComplaintStatus.RESOLVED.value, ComplaintStatus.CLOSED.value):
            ref_time = complaint.resolved_at or complaint.updated_at
            if ref_time and (now - ref_time) <= timedelta(days=reopen_window_days):
                can_reopen = True
        can_feedback = (
            complaint.status in (ComplaintStatus.RESOLVED.value, ComplaintStatus.CLOSED.value)
            and complaint.feedback is None
        )
        return StudentOwnComplaintDetail(
            **common_kwargs,
            identity_consented_at=complaint.identity_consented_at,
            consent_statement=latest_consent.consent_statement if latest_consent else None,
            can_reopen=can_reopen,
            can_submit_feedback=can_feedback,
        )

    # Case 2: Authorized admin/staff viewing a complaint where student explicitly disclosed identity
    if can_user_view_disclosed_identity(viewer, complaint) and complaint.creator:
        student = complaint.creator
        log_audit_event(
            db,
            action="VIEW_DISCLOSED_IDENTITY",
            actor=viewer,
            entity_type="complaint",
            entity_id=complaint.id,
            ip_address=ip_address,
            details={"complaint_code": complaint.complaint_code, "share_identity": True},
        )
        db.commit()
        disclosed = DisclosedStudentIdentity(
            full_name=student.full_name,
            prn=student.prn,
            email=student.email,
            department=student.department.name if student.department else None,
            course=student.course.name if student.course else None,
            academic_year=student.academic_year,
            semester=student.semester,
            division=student.division,
            is_hostel_resident=student.is_hostel_resident,
            hostel_name=student.hostel.name if student.hostel else None,
            room_number=student.room_number,
            consented_at=complaint.identity_consented_at,
        )
        return IdentityDisclosedComplaintDetail(
            **common_kwargs,
            identity_consented_at=complaint.identity_consented_at,
            staff_identity_authorized=complaint.staff_identity_authorized,
            disclosed_student=disclosed,
        )

    # Case 3: Identity Protected (DEFAULT) — strictly omit all student fields!
    return IdentityProtectedComplaintDetail(**common_kwargs)


def redact_complaint_for_ai(complaint: Complaint) -> dict[str, Any]:
    """
    Strictly identity-free representation safe for OpenAI prompts and MCP tool outputs.
    NEVER includes student name, PRN, email, phone, or creator user ID.
    """
    return {
        "complaint_id": str(complaint.id),
        "complaint_code": complaint.complaint_code,
        "title": complaint.title,
        "description": complaint.description,
        "main_category": complaint.main_category,
        "subcategory": complaint.subcategory,
        "location": complaint.location,
        "room_number": complaint.room_number,
        "hostel_name": complaint.hostel_name,
        "status": complaint.status,
        "ai_priority": complaint.ai_priority,
        "final_priority": complaint.final_priority,
        "assigned_department": complaint.assigned_department.name if complaint.assigned_department else None,
        "identity_status": "Identity Shared (Authorized)" if complaint.share_identity else IDENTITY_PROTECTED_LABEL,
        "is_confidential": complaint.is_confidential,
        "created_at": complaint.created_at.isoformat() if complaint.created_at else None,
        "updated_at": complaint.updated_at.isoformat() if complaint.updated_at else None,
    }
