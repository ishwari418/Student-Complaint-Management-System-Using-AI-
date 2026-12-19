import uuid
from datetime import datetime, timedelta, timezone
from typing import Optional

from fastapi import HTTPException, status
from sqlalchemy import and_, or_
from sqlalchemy.orm import Session, joinedload

from app.core.constants import (
    ACTIVE_COMPLAINT_STATUSES,
    ADMIN_ALLOWED_TRANSITIONS,
    ComplaintPriority,
    ComplaintStatus,
    NotificationType,
    RoleName,
    STAFF_ALLOWED_TRANSITIONS,
)
from app.core.dependencies import get_staff_department_ids
from app.models import (
    Complaint,
    ComplaintAssignment,
    ComplaintAttachment,
    ComplaintCategory,
    ComplaintComment,
    ComplaintSequence,
    ComplaintStatusHistory,
    ConsentHistory,
    Department,
    StaffDepartment,
    User,
)
from app.services.audit_service import log_audit_event
from app.services.notification_service import create_notification, notify_admins
from app.services.privacy_service import can_user_view_disclosed_identity
from app.services.seed_service import get_setting_value
from app.services.storage_service import storage_service
from app.utils.similarity import compute_complaint_similarity, merge_similar_results, rule_based_priority_suggestion

CONSENT_DISCLOSED_STATEMENT = (
    "I explicitly consent to share my student identity (name, PRN, college email, department, and course details) "
    "with authorized college administration for resolving this complaint."
)
CONSENT_PROTECTED_STATEMENT = (
    "I chose NOT to share my identity with college administration. My complaint will be shown as "
    "'Anonymous / Identity Protected'. I understand CampusCare retains an internal creator link solely "
    "for tracking my complaint and preventing abuse."
)


def generate_complaint_code(db: Session) -> str:
    year = datetime.now(timezone.utc).year
    seq = db.query(ComplaintSequence).filter(ComplaintSequence.year == year).with_for_update().first()
    if not seq:
        seq = ComplaintSequence(year=year, last_number=1)
        db.add(seq)
        db.flush()
    else:
        seq.last_number += 1
        db.flush()
    return f"CC-{year}-{seq.last_number:06d}"


def load_complaint_full(db: Session, complaint_id: uuid.UUID) -> Optional[Complaint]:
    return (
        db.query(Complaint)
        .options(
            joinedload(Complaint.creator).joinedload(User.department),
            joinedload(Complaint.creator).joinedload(User.course),
            joinedload(Complaint.creator).joinedload(User.hostel),
            joinedload(Complaint.assigned_department),
            joinedload(Complaint.assigned_staff),
            joinedload(Complaint.attachments),
            joinedload(Complaint.status_history),
            joinedload(Complaint.comments),
            joinedload(Complaint.consent_history),
            joinedload(Complaint.ai_analyses),
            joinedload(Complaint.feedback),
        )
        .filter(Complaint.id == complaint_id)
        .first()
    )


def find_similar_complaints(db: Session, complaint: Complaint, top_k: int = 5) -> list[dict]:
    """Deterministic identity-free duplicate/similarity detector."""
    candidates = (
        db.query(Complaint)
        .options(joinedload(Complaint.assigned_department))
        .filter(
            Complaint.id != complaint.id,
            Complaint.is_confidential.is_(False),
            Complaint.main_category == complaint.main_category,
        )
        .order_by(Complaint.created_at.desc())
        .limit(100)
        .all()
    )
    target_text = f"{complaint.title} {complaint.description}"
    scored = []
    for cand in candidates:
        days_apart = abs((complaint.created_at - cand.created_at).total_seconds()) / 86400.0
        score = compute_complaint_similarity(
            target_text=target_text,
            target_category=complaint.main_category,
            target_subcategory=complaint.subcategory,
            target_location=complaint.location,
            candidate_text=f"{cand.title} {cand.description}",
            candidate_category=cand.main_category,
            candidate_subcategory=cand.subcategory,
            candidate_location=cand.location,
            days_apart=days_apart,
        )
        if score >= 0.35:
            scored.append(
                {
                    "id": str(cand.id),
                    "complaint_code": cand.complaint_code,
                    "title": cand.title,
                    "main_category": cand.main_category,
                    "subcategory": cand.subcategory,
                    "location": cand.location,
                    "status": cand.status,
                    "final_priority": cand.final_priority,
                    "similarity_score": score,
                    "created_at": cand.created_at.isoformat(),
                }
            )
    return merge_similar_results(scored, top_k=top_k)


def create_complaint(
    db: Session,
    student: User,
    title: str,
    main_category: str,
    subcategory: str,
    description: str,
    location: str,
    room_number: Optional[str],
    hostel_name: Optional[str],
    share_identity: bool,
    attachments_data: list[tuple[bytes, str, str, str]],
    ip_address: Optional[str] = None,
) -> Complaint:
    # Validate category & subcategory from DB
    category = (
        db.query(ComplaintCategory)
        .filter(
            ComplaintCategory.main_category == main_category,
            ComplaintCategory.subcategory == subcategory,
            ComplaintCategory.is_active.is_(True),
        )
        .first()
    )
    if not category:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid complaint category or subcategory selected.",
        )

    now = datetime.now(timezone.utc)
    sla_days = int(get_setting_value(db, "sla_days_overdue", "7"))
    baseline_priority, _ = rule_based_priority_suggestion(f"{title} {description}")

    code = generate_complaint_code(db)
    is_confidential = bool(category.is_sensitive_default)

    complaint = Complaint(
        complaint_code=code,
        created_by_user_id=student.id,
        title=title.strip(),
        description=description.strip(),
        category_id=category.id,
        main_category=category.main_category,
        subcategory=category.subcategory,
        location=location.strip(),
        room_number=room_number.strip() if room_number else None,
        hostel_name=hostel_name.strip() if hostel_name else None,
        share_identity=bool(share_identity),
        identity_consented_at=now if share_identity else None,
        is_confidential=is_confidential,
        staff_identity_authorized=False,
        status=ComplaintStatus.REGISTERED.value,
        ai_priority=None,
        final_priority=baseline_priority,
        assigned_department_id=None,  # Admin reviews & confirms assignment
        due_at=now + timedelta(days=sla_days),
    )
    db.add(complaint)
    db.flush()

    # Separate immutable consent audit record
    db.add(
        ConsentHistory(
            complaint_id=complaint.id,
            user_id=student.id,
            share_identity=bool(share_identity),
            consent_statement=CONSENT_DISCLOSED_STATEMENT if share_identity else CONSENT_PROTECTED_STATEMENT,
            ip_address=ip_address,
        )
    )

    # Initial status history entry (append-only)
    db.add(
        ComplaintStatusHistory(
            complaint_id=complaint.id,
            previous_status=None,
            new_status=ComplaintStatus.REGISTERED.value,
            changed_by_user_id=student.id,
            changed_by_role=RoleName.STUDENT.value,
            changed_by_label="Student (Identity Protected)" if not share_identity else "Student (Identity Shared)",
            remarks="Complaint registered via CampusCare portal.",
        )
    )

    # Store optional attachments safely using UUID keys (never student info)
    for data_bytes, content_type, safe_name, sha256_hex in attachments_data:
        ext = "." + safe_name.rsplit(".", 1)[-1].lower() if "." in safe_name else ""
        key = storage_service.generate_storage_key(complaint.id, ext)
        used_backend = storage_service.save_bytes(key, data_bytes, content_type)
        db.add(
            ComplaintAttachment(
                complaint_id=complaint.id,
                uploaded_by_user_id=student.id,
                uploaded_by_role=RoleName.STUDENT.value,
                kind="submission_evidence",
                storage_backend=used_backend,
                storage_key=key,
                safe_display_name=safe_name,
                content_type=content_type,
                file_size_bytes=len(data_bytes),
                sha256_hash=sha256_hex,
            )
        )

    # Notifications (student + authorized admins — NO student identity leaked in admin alert!)
    create_notification(
        db,
        user_id=student.id,
        complaint_id=complaint.id,
        notification_type=NotificationType.COMPLAINT_SUBMITTED.value,
        title=f"Complaint {code} submitted",
        message=f"Your {main_category} complaint '{title.strip()}' has been registered with ID {code}.",
    )

    notif_type = (
        NotificationType.CRITICAL_ALERT.value
        if baseline_priority == ComplaintPriority.CRITICAL.value
        else NotificationType.COMPLAINT_SUBMITTED.value
    )
    notify_admins(
        db,
        title=(
            f"URGENT ({baseline_priority}): {code}"
            if baseline_priority == ComplaintPriority.CRITICAL.value
            else f"New complaint {code}"
        ),
        message=f"[{main_category} / {subcategory}] {title.strip()} at {location.strip()}.",
        notification_type=notif_type,
        complaint_id=complaint.id,
        only_confidential_authorized=is_confidential,
    )

    # Check immediate similarity alert
    similar = find_similar_complaints(db, complaint, top_k=3)
    if similar and similar[0]["similarity_score"] >= 0.55 and not is_confidential:
        notify_admins(
            db,
            title=f"Similar complaints detected near {code}",
            message=f"{code} appears similar to {similar[0]['complaint_code']} ({int(similar[0]['similarity_score']*100)}% match).",
            notification_type=NotificationType.SIMILAR_DETECTED.value,
            complaint_id=complaint.id,
        )

    log_audit_event(
        db,
        action="COMPLAINT_CREATED",
        actor=student,
        entity_type="complaint",
        entity_id=complaint.id,
        ip_address=ip_address,
        details={
            "complaint_code": code,
            "main_category": main_category,
            "share_identity": bool(share_identity),
            "is_confidential": is_confidential,
            "attachment_count": len(attachments_data),
        },
    )
    db.commit()
    return load_complaint_full(db, complaint.id)  # type: ignore[return-value]


def add_attachment_to_complaint(
    db: Session,
    complaint: Complaint,
    uploader: User,
    kind: str,
    data_bytes: bytes,
    content_type: str,
    safe_name: str,
    sha256_hex: str,
) -> ComplaintAttachment:
    ext = "." + safe_name.rsplit(".", 1)[-1].lower() if "." in safe_name else ""
    key = storage_service.generate_storage_key(complaint.id, ext)
    used_backend = storage_service.save_bytes(key, data_bytes, content_type)
    att = ComplaintAttachment(
        complaint_id=complaint.id,
        uploaded_by_user_id=uploader.id,
        uploaded_by_role=uploader.role.name,
        kind=kind,
        storage_backend=used_backend,
        storage_key=key,
        safe_display_name=safe_name,
        content_type=content_type,
        file_size_bytes=len(data_bytes),
        sha256_hash=sha256_hex,
    )
    db.add(att)
    complaint.updated_at = datetime.now(timezone.utc)
    log_audit_event(
        db,
        action="ATTACHMENT_UPLOADED",
        actor=uploader,
        entity_type="complaint",
        entity_id=complaint.id,
        details={"kind": kind, "content_type": content_type, "size": len(data_bytes)},
    )
    db.commit()
    db.refresh(att)
    return att


def admin_assign_complaint(
    db: Session,
    complaint: Complaint,
    admin: User,
    department_id: Optional[uuid.UUID],
    staff_user_id: Optional[uuid.UUID],
    allow_staff_identity: bool = False,
    remarks: Optional[str] = None,
    ip_address: Optional[str] = None,
) -> Complaint:
    if complaint.is_confidential and not (admin.is_super_admin or admin.can_view_confidential):
        raise HTTPException(status_code=403, detail="Not authorized to manage this confidential complaint.")

    dept = None
    if department_id:
        dept = db.query(Department).filter(Department.id == department_id, Department.is_active.is_(True)).first()
        if not dept:
            raise HTTPException(status_code=400, detail="Department not found.")

    staff = None
    if staff_user_id:
        staff = (
            db.query(User)
            .options(joinedload(User.role), joinedload(User.staff_departments))
            .filter(User.id == staff_user_id, User.is_active.is_(True))
            .first()
        )
        if not staff or staff.role.name != RoleName.STAFF.value:
            raise HTTPException(status_code=400, detail="Assigned user must be an active department staff member.")
        if not dept and staff.department_id:
            dept = db.query(Department).filter(Department.id == staff.department_id).first()

    # Deactivate prior current assignment flags
    db.query(ComplaintAssignment).filter(
        ComplaintAssignment.complaint_id == complaint.id,
        ComplaintAssignment.is_current.is_(True),
    ).update({"is_current": False})

    # Staff identity disclosure is strictly impossible unless student consented!
    effective_allow_identity = bool(allow_staff_identity and complaint.share_identity and not complaint.is_confidential)

    db.add(
        ComplaintAssignment(
            complaint_id=complaint.id,
            department_id=dept.id if dept else None,
            staff_user_id=staff.id if staff else None,
            assigned_by_user_id=admin.id,
            allow_staff_identity=effective_allow_identity,
            remarks=remarks,
            is_current=True,
        )
    )

    prev_status = complaint.status
    complaint.assigned_department_id = dept.id if dept else complaint.assigned_department_id
    complaint.assigned_staff_id = staff.id if staff else None
    complaint.staff_identity_authorized = effective_allow_identity
    if complaint.status in (ComplaintStatus.REGISTERED.value, ComplaintStatus.UNDER_REVIEW.value, ComplaintStatus.REOPENED.value):
        complaint.status = ComplaintStatus.ASSIGNED.value
    complaint.updated_at = datetime.now(timezone.utc)

    target_desc = " / ".join(filter(None, [dept.name if dept else None, staff.full_name if staff else None])) or "Department"
    db.add(
        ComplaintStatusHistory(
            complaint_id=complaint.id,
            previous_status=prev_status,
            new_status=complaint.status,
            changed_by_user_id=admin.id,
            changed_by_role=RoleName.ADMIN.value,
            changed_by_label=admin.full_name,
            remarks=remarks or f"Assigned to {target_desc}.",
        )
    )

    # Notify student
    create_notification(
        db,
        user_id=complaint.created_by_user_id,
        complaint_id=complaint.id,
        notification_type=NotificationType.COMPLAINT_ASSIGNED.value,
        title=f"Complaint {complaint.complaint_code} assigned",
        message=f"Your complaint has been assigned to {dept.name if dept else 'the relevant team'}.",
    )

    # Notify assigned staff
    if staff:
        create_notification(
            db,
            user_id=staff.id,
            complaint_id=complaint.id,
            notification_type=NotificationType.COMPLAINT_ASSIGNED.value,
            title=f"New assignment: {complaint.complaint_code}",
            message=f"You have been assigned [{complaint.main_category}] {complaint.title} ({complaint.final_priority} priority).",
        )
    elif dept:
        dept_staff_ids = [
            row.user_id for row in db.query(StaffDepartment).filter(StaffDepartment.department_id == dept.id).all()
        ]
        for sid in dept_staff_ids:
            create_notification(
                db,
                user_id=sid,
                complaint_id=complaint.id,
                notification_type=NotificationType.COMPLAINT_ASSIGNED.value,
                title=f"Department assignment: {complaint.complaint_code}",
                message=f"Assigned to {dept.name}: {complaint.title}.",
            )

    log_audit_event(
        db,
        action="COMPLAINT_ASSIGNED",
        actor=admin,
        entity_type="complaint",
        entity_id=complaint.id,
        ip_address=ip_address,
        details={
            "complaint_code": complaint.complaint_code,
            "department": dept.name if dept else None,
            "staff_user_id": str(staff.id) if staff else None,
            "allow_staff_identity": effective_allow_identity,
        },
    )
    db.commit()
    return load_complaint_full(db, complaint.id)  # type: ignore[return-value]


def change_complaint_status(
    db: Session,
    complaint: Complaint,
    actor: User,
    new_status: str,
    remarks: Optional[str] = None,
    rejection_reason: Optional[str] = None,
    resolution_summary: Optional[str] = None,
    verify_resolution: bool = False,
    ip_address: Optional[str] = None,
) -> Complaint:
    valid_statuses = {s.value for s in ComplaintStatus}
    if new_status not in valid_statuses:
        raise HTTPException(status_code=400, detail=f"Invalid status '{new_status}'.")

    role = actor.role.name
    prev_status = complaint.status
    now = datetime.now(timezone.utc)

    if role == RoleName.ADMIN.value:
        if complaint.is_confidential and not (actor.is_super_admin or actor.can_view_confidential):
            raise HTTPException(status_code=403, detail="Not authorized for this confidential complaint.")
        if new_status == prev_status and not verify_resolution:
            raise HTTPException(status_code=400, detail=f"Complaint is already in '{new_status}' status.")
        if new_status == ComplaintStatus.REJECTED.value and not (rejection_reason or remarks):
            raise HTTPException(status_code=400, detail="A rejection reason is required when rejecting a complaint.")
        if new_status == ComplaintStatus.CLOSED.value:
            require_verify = get_setting_value(db, "require_admin_evidence_verification", "true").lower() == "true"
            if require_verify and prev_status == ComplaintStatus.RESOLVED.value and not (
                complaint.resolution_verified or verify_resolution
            ):
                raise HTTPException(
                    status_code=400,
                    detail="Please verify resolution evidence before closing this complaint.",
                )
        if verify_resolution:
            complaint.resolution_verified = True
            complaint.resolution_verified_by_id = actor.id
            complaint.resolution_verified_at = now
    elif role == RoleName.STAFF.value:
        allowed = STAFF_ALLOWED_TRANSITIONS.get(prev_status, [])
        if new_status not in allowed:
            raise HTTPException(
                status_code=400,
                detail=f"Staff cannot transition a complaint from '{prev_status}' to '{new_status}'.",
            )
    else:
        raise HTTPException(status_code=403, detail="Not authorized to update complaint status.")

    complaint.status = new_status
    complaint.updated_at = now
    if new_status == ComplaintStatus.REJECTED.value:
        complaint.rejection_reason = (rejection_reason or remarks or "").strip()
    if new_status == ComplaintStatus.RESOLVED.value:
        complaint.resolved_at = now
        if resolution_summary:
            complaint.resolution_summary = resolution_summary.strip()
        if role == RoleName.ADMIN.value and verify_resolution:
            complaint.resolution_verified = True
            complaint.resolution_verified_by_id = actor.id
            complaint.resolution_verified_at = now
    if new_status == ComplaintStatus.CLOSED.value:
        complaint.closed_at = now

    db.add(
        ComplaintStatusHistory(
            complaint_id=complaint.id,
            previous_status=prev_status,
            new_status=new_status,
            changed_by_user_id=actor.id,
            changed_by_role=role,
            changed_by_label=actor.full_name,
            remarks=remarks or resolution_summary or rejection_reason or f"Status changed to {new_status}.",
        )
    )

    # Map notification type
    notif_map = {
        ComplaintStatus.UNDER_REVIEW.value: NotificationType.COMPLAINT_REVIEWED.value,
        ComplaintStatus.WAITING_FOR_STUDENT.value: NotificationType.INFO_REQUESTED.value,
        ComplaintStatus.RESOLVED.value: NotificationType.COMPLAINT_RESOLVED.value,
        ComplaintStatus.REJECTED.value: NotificationType.COMPLAINT_REJECTED.value,
        ComplaintStatus.REOPENED.value: NotificationType.COMPLAINT_REOPENED.value,
    }
    ntype = notif_map.get(new_status, NotificationType.STATUS_CHANGED.value)
    create_notification(
        db,
        user_id=complaint.created_by_user_id,
        complaint_id=complaint.id,
        notification_type=ntype,
        title=f"{complaint.complaint_code} status: {new_status}",
        message=(remarks or resolution_summary or rejection_reason or f"Status updated from {prev_status} to {new_status}."),
    )
    if role == RoleName.STAFF.value and new_status == ComplaintStatus.RESOLVED.value:
        notify_admins(
            db,
            title=f"Ready for verification: {complaint.complaint_code}",
            message=f"Department staff marked {complaint.complaint_code} as Resolved for admin verification.",
            notification_type=NotificationType.COMPLAINT_RESOLVED.value,
            complaint_id=complaint.id,
        )

    log_audit_event(
        db,
        action="COMPLAINT_STATUS_CHANGED",
        actor=actor,
        entity_type="complaint",
        entity_id=complaint.id,
        ip_address=ip_address,
        details={
            "complaint_code": complaint.complaint_code,
            "previous_status": prev_status,
            "new_status": new_status,
            "verified": verify_resolution,
        },
    )
    db.commit()
    return load_complaint_full(db, complaint.id)  # type: ignore[return-value]


def add_comment(
    db: Session,
    complaint: Complaint,
    author: User,
    body: str,
    visibility: str = "public",
) -> ComplaintComment:
    role = author.role.name
    if role == RoleName.STUDENT.value:
        visibility = "public"
        label = "Student (Identity Shared)" if complaint.share_identity else "Student (Identity Protected)"
    elif role == RoleName.STAFF.value:
        if visibility == "internal_admin":
            visibility = "staff_and_admin"
        label = f"{author.full_name} (Staff)"
    else:
        if visibility not in ("public", "internal_admin", "staff_and_admin"):
            visibility = "public"
        label = f"{author.full_name} (Admin)"

    comment = ComplaintComment(
        complaint_id=complaint.id,
        author_user_id=author.id,
        author_role=role,
        author_display_label=label,
        visibility=visibility,
        body=body.strip(),
    )
    db.add(comment)
    complaint.updated_at = datetime.now(timezone.utc)

    # Notify relevant party when student replies to Waiting for Student
    if role == RoleName.STUDENT.value:
        notify_admins(
            db,
            title=f"Student reply on {complaint.complaint_code}",
            message="The student added follow-up information to their complaint.",
            notification_type=NotificationType.STATUS_CHANGED.value,
            complaint_id=complaint.id,
            only_confidential_authorized=complaint.is_confidential,
        )
        if complaint.assigned_staff_id:
            create_notification(
                db,
                user_id=complaint.assigned_staff_id,
                complaint_id=complaint.id,
                notification_type=NotificationType.STATUS_CHANGED.value,
                title=f"Student reply on {complaint.complaint_code}",
                message="The student posted an update on your assigned complaint.",
            )
    elif visibility == "public":
        create_notification(
            db,
            user_id=complaint.created_by_user_id,
            complaint_id=complaint.id,
            notification_type=NotificationType.STATUS_CHANGED.value,
            title=f"New response on {complaint.complaint_code}",
            message=body.strip()[:200],
        )

    db.commit()
    db.refresh(comment)
    return comment


def apply_admin_complaint_filters(
    query,
    admin: User,
    date_preset: Optional[str] = None,
    date_from: Optional[datetime] = None,
    date_to: Optional[datetime] = None,
    main_category: Optional[str] = None,
    subcategory: Optional[str] = None,
    department_id: Optional[uuid.UUID] = None,
    priority: Optional[str] = None,
    status_filter: Optional[str] = None,
    assigned_staff_id: Optional[uuid.UUID] = None,
    overdue_only: bool = False,
    identity_filter: Optional[str] = None,  # protected, shared
    search: Optional[str] = None,
    sla_days: int = 7,
):
    # Confidential complaint boundary
    if not (admin.is_super_admin or admin.can_view_confidential):
        query = query.filter(Complaint.is_confidential.is_(False))

    now = datetime.now(timezone.utc)
    today_start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    if date_preset == "today":
        query = query.filter(Complaint.created_at >= today_start)
    elif date_preset == "yesterday":
        query = query.filter(
            Complaint.created_at >= (today_start - timedelta(days=1)),
            Complaint.created_at < today_start,
        )
    elif date_preset == "7d":
        query = query.filter(Complaint.created_at >= (now - timedelta(days=7)))
    elif date_preset == "30d":
        query = query.filter(Complaint.created_at >= (now - timedelta(days=30)))

    if date_from:
        query = query.filter(Complaint.created_at >= date_from)
    if date_to:
        query = query.filter(Complaint.created_at <= date_to)
    if main_category:
        query = query.filter(Complaint.main_category == main_category)
    if subcategory:
        query = query.filter(Complaint.subcategory == subcategory)
    if department_id:
        query = query.filter(Complaint.assigned_department_id == department_id)
    if priority:
        query = query.filter(Complaint.final_priority == priority)
    if status_filter:
        query = query.filter(Complaint.status == status_filter)
    if assigned_staff_id:
        query = query.filter(Complaint.assigned_staff_id == assigned_staff_id)
    if identity_filter == "protected":
        query = query.filter(Complaint.share_identity.is_(False))
    elif identity_filter == "shared":
        query = query.filter(Complaint.share_identity.is_(True))
    if overdue_only:
        cutoff = now - timedelta(days=sla_days)
        query = query.filter(
            Complaint.status.in_(ACTIVE_COMPLAINT_STATUSES),
            or_(
                and_(Complaint.due_at.isnot(None), Complaint.due_at < now),
                and_(Complaint.due_at.is_(None), Complaint.created_at < cutoff),
            ),
        )

    if search and search.strip():
        term = f"%{search.strip()}%"
        # IMPORTANT: PRN search ONLY matches complaints where share_identity=True!
        # Never allows inferring protected students by searching their PRN.
        query = query.outerjoin(User, Complaint.created_by_user_id == User.id).filter(
            or_(
                Complaint.complaint_code.ilike(term),
                Complaint.title.ilike(term),
                Complaint.main_category.ilike(term),
                Complaint.subcategory.ilike(term),
                Complaint.location.ilike(term),
                and_(Complaint.share_identity.is_(True), User.prn.ilike(term)),
            )
        )
    return query
