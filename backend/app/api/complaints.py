import uuid

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import RedirectResponse, Response
from sqlalchemy.orm import Session

from app.core.constants import RoleName
from app.core.database import get_db
from app.core.dependencies import get_client_ip, get_current_user
from app.models import ComplaintAttachment, User
from app.schemas.complaints import CommentCreateRequest, CommentResponse
from app.services.audit_service import log_audit_event
from app.services.complaint_service import (
    add_attachment_to_complaint,
    add_comment,
    find_similar_complaints,
    load_complaint_full,
)
from app.services.privacy_service import (
    build_complaint_detail_for_viewer,
    can_user_access_complaint,
)
from app.services.seed_service import get_setting_value
from app.services.storage_service import storage_service
from app.utils.file_validation import validate_and_read_upload

router = APIRouter(prefix="/complaints", tags=["Complaints (Authorized Access)"])


@router.get("/{complaint_id}")
def get_complaint_detail(
    complaint_id: uuid.UUID,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    complaint = load_complaint_full(db, complaint_id)
    if not complaint or not can_user_access_complaint(current_user, complaint):
        raise HTTPException(status_code=404, detail="Complaint not found.")

    sla_days = int(get_setting_value(db, "sla_days_overdue", "7"))
    reopen_days = int(get_setting_value(db, "reopen_window_days", "7"))
    similar = (
        find_similar_complaints(db, complaint, top_k=5)
        if current_user.role.name == RoleName.ADMIN.value and not complaint.is_confidential
        else []
    )
    return build_complaint_detail_for_viewer(
        db=db,
        viewer=current_user,
        complaint=complaint,
        ip_address=get_client_ip(request),
        similar_complaints=similar,
        sla_days=sla_days,
        reopen_window_days=reopen_days,
    )


@router.post("/{complaint_id}/comments", response_model=CommentResponse)
def post_comment(
    complaint_id: uuid.UUID,
    payload: CommentCreateRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    complaint = load_complaint_full(db, complaint_id)
    if not complaint or not can_user_access_complaint(current_user, complaint):
        raise HTTPException(status_code=404, detail="Complaint not found.")

    comment = add_comment(db, complaint, current_user, payload.body, payload.visibility)
    return CommentResponse(
        id=comment.id,
        author_role=comment.author_role,
        author_display_label=comment.author_display_label,
        visibility=comment.visibility,
        body=comment.body,
        created_at=comment.created_at,
    )


@router.post("/{complaint_id}/attachments")
async def upload_complaint_attachment(
    complaint_id: uuid.UUID,
    kind: str = Form(default="student_followup"),
    file: UploadFile = File(...),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    complaint = load_complaint_full(db, complaint_id)
    if not complaint or not can_user_access_complaint(current_user, complaint):
        raise HTTPException(status_code=404, detail="Complaint not found.")

    if current_user.role.name == RoleName.STUDENT.value:
        kind = "student_followup"
    elif kind not in ("resolution_evidence", "submission_evidence", "student_followup"):
        kind = "resolution_evidence"

    data, ctype, safe_name, sha = await validate_and_read_upload(file)
    att = add_attachment_to_complaint(
        db, complaint, current_user, kind, data, ctype, safe_name, sha
    )
    return {
        "id": str(att.id),
        "kind": att.kind,
        "safe_display_name": att.safe_display_name,
        "content_type": att.content_type,
        "file_size_bytes": att.file_size_bytes,
        "download_url": f"/api/complaints/{complaint.id}/attachments/{att.id}/download",
    }


@router.get("/{complaint_id}/attachments/{attachment_id}/download")
def download_attachment(
    complaint_id: uuid.UUID,
    attachment_id: uuid.UUID,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    complaint = load_complaint_full(db, complaint_id)
    if not complaint or not can_user_access_complaint(current_user, complaint):
        raise HTTPException(status_code=404, detail="Attachment not found.")

    att = (
        db.query(ComplaintAttachment)
        .filter(
            ComplaintAttachment.id == attachment_id,
            ComplaintAttachment.complaint_id == complaint.id,
        )
        .first()
    )
    if not att:
        raise HTTPException(status_code=404, detail="Attachment not found.")

    log_audit_event(
        db,
        action="ATTACHMENT_ACCESSED",
        actor=current_user,
        entity_type="attachment",
        entity_id=att.id,
        ip_address=get_client_ip(request),
        details={"complaint_id": str(complaint.id)},
    )
    db.commit()

    if att.storage_backend == "s3":
        url = storage_service.generate_s3_presigned_url(
            att.storage_key, att.safe_display_name, att.content_type
        )
        return RedirectResponse(url=url, status_code=307)

    raw = storage_service.read_bytes(att.storage_key, backend_name="local")
    return Response(
        content=raw,
        media_type=att.content_type,
        headers={
            "Content-Disposition": f'inline; filename="{att.safe_display_name}"',
            "X-Content-Type-Options": "nosniff",
        },
    )
