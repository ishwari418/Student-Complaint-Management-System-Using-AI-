import csv
import io
import math
import uuid
from datetime import datetime, timezone
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session, joinedload

from app.agents.classifier_agent import analyze_complaint
from app.agents.intelligence_report import generate_daily_intelligence_report
from app.core.constants import ComplaintPriority, RoleName
from app.core.database import get_db
from app.core.dependencies import get_client_ip, require_admin
from app.core.security import hash_password
from app.models import (
    AuditLog,
    Complaint,
    ComplaintStatusHistory,
    Department,
    Incident,
    IncidentComplaint,
    Role,
    StaffDepartment,
    StudentRoster,
    SystemSetting,
    User,
)
from app.schemas.admin import (
    AdminAssignRequest,
    AdminDashboardResponse,
    AdminPriorityUpdateRequest,
    AdminStatusUpdateRequest,
    AuditLogResponse,
    DepartmentCreateRequest,
    IncidentCreateRequest,
    RosterEntryCreateRequest,
    SettingUpdateRequest,
    StaffCreateRequest,
    StaffUpdateRequest,
)
from app.schemas.common import PaginatedResponse
from app.schemas.complaints import ComplaintListBase
from app.services.analytics_service import build_admin_dashboard_data
from app.services.audit_service import log_audit_event
from app.services.auth_service import build_user_profile
from app.services.complaint_service import (
    admin_assign_complaint,
    apply_admin_complaint_filters,
    change_complaint_status,
    load_complaint_full,
)
from app.services.privacy_service import safe_identity_display, serialize_complaint_list_item
from app.services.seed_service import get_setting_value

router = APIRouter(prefix="/admin", tags=["Admin"])


@router.get("/dashboard", response_model=AdminDashboardResponse)
def get_admin_dashboard(
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    return build_admin_dashboard_data(db, admin)


@router.get("/complaints", response_model=PaginatedResponse[ComplaintListBase])
def list_admin_complaints(
    date_preset: Optional[str] = Query(default=None),
    date_from: Optional[str] = Query(default=None),
    date_to: Optional[str] = Query(default=None),
    main_category: Optional[str] = Query(default=None),
    subcategory: Optional[str] = Query(default=None),
    department_id: Optional[uuid.UUID] = Query(default=None),
    priority: Optional[str] = Query(default=None),
    status_filter: Optional[str] = Query(default=None, alias="status"),
    assigned_staff_id: Optional[uuid.UUID] = Query(default=None),
    overdue_only: bool = Query(default=False),
    identity_filter: Optional[str] = Query(default=None),
    search: Optional[str] = Query(default=None),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=15, ge=1, le=100),
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    sla_days = int(get_setting_value(db, "sla_days_overdue", "7"))
    df = None
    dt = None
    if date_from:
        try:
            df = datetime.fromisoformat(date_from).replace(tzinfo=timezone.utc)
        except ValueError:
            pass
    if date_to:
        try:
            from datetime import timedelta

            dt = datetime.fromisoformat(date_to).replace(tzinfo=timezone.utc) + timedelta(days=1)
        except ValueError:
            pass

    q = db.query(Complaint).options(
        joinedload(Complaint.assigned_department),
        joinedload(Complaint.assigned_staff),
        joinedload(Complaint.creator),
    )
    q = apply_admin_complaint_filters(
        q,
        admin=admin,
        date_preset=date_preset,
        date_from=df,
        date_to=dt,
        main_category=main_category,
        subcategory=subcategory,
        department_id=department_id,
        priority=priority,
        status_filter=status_filter,
        assigned_staff_id=assigned_staff_id,
        overdue_only=overdue_only,
        identity_filter=identity_filter,
        search=search,
        sla_days=sla_days,
    )
    total = q.count()
    items = (
        q.order_by(Complaint.created_at.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
        .all()
    )
    return PaginatedResponse(
        items=[serialize_complaint_list_item(admin, c, sla_days) for c in items],
        total=total,
        page=page,
        page_size=page_size,
        total_pages=max(1, math.ceil(total / page_size)),
    )


@router.get("/complaints/export")
def export_complaints_csv(
    main_category: Optional[str] = Query(default=None),
    status_filter: Optional[str] = Query(default=None, alias="status"),
    date_preset: Optional[str] = Query(default=None),
    request: Request = None,  # type: ignore[assignment]
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    """Exports authorized complaints to CSV — strictly redacts protected student identities!"""
    sla_days = int(get_setting_value(db, "sla_days_overdue", "7"))
    q = db.query(Complaint).options(
        joinedload(Complaint.assigned_department),
        joinedload(Complaint.assigned_staff),
        joinedload(Complaint.creator),
    )
    q = apply_admin_complaint_filters(
        q, admin=admin, date_preset=date_preset, main_category=main_category, status_filter=status_filter, sla_days=sla_days
    )
    rows = q.order_by(Complaint.created_at.desc()).all()

    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(
        [
            "Complaint ID",
            "Title",
            "Student Identity",
            "Category",
            "Subcategory",
            "Location",
            "AI Priority",
            "Final Priority",
            "Status",
            "Department",
            "Assigned Staff",
            "Submitted At (UTC)",
        ]
    )
    for c in rows:
        writer.writerow(
            [
                c.complaint_code,
                c.title,
                safe_identity_display(admin, c),
                c.main_category,
                c.subcategory,
                c.location,
                c.ai_priority or "",
                c.final_priority,
                c.status,
                c.assigned_department.name if c.assigned_department else "",
                c.assigned_staff.full_name if c.assigned_staff else "",
                c.created_at.isoformat(),
            ]
        )

    log_audit_event(
        db,
        action="COMPLAINTS_EXPORTED_CSV",
        actor=admin,
        entity_type="complaint",
        ip_address=get_client_ip(request) if request else None,
        details={"row_count": len(rows)},
    )
    db.commit()

    output.seek(0)
    return StreamingResponse(
        iter([output.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition": 'attachment; filename="campuscare-complaints.csv"'},
    )


@router.post("/complaints/{complaint_id}/assign")
def assign_complaint(
    complaint_id: uuid.UUID,
    payload: AdminAssignRequest,
    request: Request,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    complaint = load_complaint_full(db, complaint_id)
    if not complaint:
        raise HTTPException(status_code=404, detail="Complaint not found.")
    updated = admin_assign_complaint(
        db=db,
        complaint=complaint,
        admin=admin,
        department_id=payload.department_id,
        staff_user_id=payload.staff_user_id,
        allow_staff_identity=payload.allow_staff_identity,
        remarks=payload.remarks,
        ip_address=get_client_ip(request),
    )
    return {"message": f"Complaint {updated.complaint_code} assigned.", "status": updated.status}


@router.post("/complaints/{complaint_id}/status")
def update_status(
    complaint_id: uuid.UUID,
    payload: AdminStatusUpdateRequest,
    request: Request,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    complaint = load_complaint_full(db, complaint_id)
    if not complaint:
        raise HTTPException(status_code=404, detail="Complaint not found.")
    updated = change_complaint_status(
        db=db,
        complaint=complaint,
        actor=admin,
        new_status=payload.new_status,
        remarks=payload.remarks,
        rejection_reason=payload.rejection_reason,
        resolution_summary=payload.resolution_summary,
        verify_resolution=payload.verify_resolution,
        ip_address=get_client_ip(request),
    )
    return {"message": f"Status updated to {updated.status}.", "status": updated.status}


@router.post("/complaints/{complaint_id}/priority")
def override_priority(
    complaint_id: uuid.UUID,
    payload: AdminPriorityUpdateRequest,
    request: Request,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    valid = {p.value for p in ComplaintPriority}
    if payload.priority not in valid:
        raise HTTPException(status_code=400, detail="Priority must be Critical, High, Medium, or Low.")
    complaint = load_complaint_full(db, complaint_id)
    if not complaint:
        raise HTTPException(status_code=404, detail="Complaint not found.")
    if complaint.is_confidential and not (admin.is_super_admin or admin.can_view_confidential):
        raise HTTPException(status_code=403, detail="Not authorized for this confidential complaint.")

    old = complaint.final_priority
    complaint.final_priority = payload.priority
    complaint.updated_at = datetime.now(timezone.utc)
    db.add(
        ComplaintStatusHistory(
            complaint_id=complaint.id,
            previous_status=complaint.status,
            new_status=complaint.status,
            changed_by_user_id=admin.id,
            changed_by_role=RoleName.ADMIN.value,
            changed_by_label=admin.full_name,
            remarks=payload.remarks or f"Priority updated from {old} to {payload.priority}.",
        )
    )
    log_audit_event(
        db,
        action="PRIORITY_UPDATED",
        actor=admin,
        entity_type="complaint",
        entity_id=complaint.id,
        ip_address=get_client_ip(request),
        details={"old_priority": old, "new_priority": payload.priority},
    )
    db.commit()
    return {"message": f"Priority updated to {payload.priority}.", "final_priority": payload.priority}


@router.post("/complaints/{complaint_id}/analyze")
def rerun_ai_analysis(
    complaint_id: uuid.UUID,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    complaint = load_complaint_full(db, complaint_id)
    if not complaint:
        raise HTTPException(status_code=404, detail="Complaint not found.")
    if complaint.is_confidential and not (admin.is_super_admin or admin.can_view_confidential):
        raise HTTPException(status_code=403, detail="Not authorized for this confidential complaint.")
    record = analyze_complaint(db, complaint, include_image=True)
    return {
        "id": str(record.id),
        "status": record.status,
        "suggested_priority": record.suggested_priority,
        "summary": record.summary,
        "error_message": record.error_message,
    }


# --- Departments ---
@router.get("/departments")
def list_departments(admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    depts = db.query(Department).order_by(Department.name.asc()).all()
    results = []
    for d in depts:
        staff_count = db.query(StaffDepartment).filter(StaffDepartment.department_id == d.id).count()
        complaint_count = db.query(Complaint).filter(Complaint.assigned_department_id == d.id).count()
        results.append(
            {
                "id": str(d.id),
                "name": d.name,
                "code": d.code,
                "description": d.description,
                "is_active": d.is_active,
                "staff_count": staff_count,
                "complaint_count": complaint_count,
            }
        )
    return results


@router.post("/departments", status_code=status.HTTP_201_CREATED)
def create_department(
    payload: DepartmentCreateRequest,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    if db.query(Department).filter((Department.name == payload.name.strip()) | (Department.code == payload.code.strip().upper())).first():
        raise HTTPException(status_code=409, detail="Department with this name or code already exists.")
    dept = Department(
        name=payload.name.strip(),
        code=payload.code.strip().upper(),
        description=payload.description,
    )
    db.add(dept)
    log_audit_event(db, action="DEPARTMENT_CREATED", actor=admin, entity_type="department", details={"name": dept.name})
    db.commit()
    db.refresh(dept)
    return {"id": str(dept.id), "name": dept.name, "code": dept.code}


# --- Department Staff Management ---
@router.get("/staff")
def list_staff(admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    staff_role = db.query(Role).filter(Role.name == RoleName.STAFF.value).first()
    if not staff_role:
        return []
    users = (
        db.query(User)
        .options(joinedload(User.role), joinedload(User.department), joinedload(User.staff_departments).joinedload(StaffDepartment.department))
        .filter(User.role_id == staff_role.id)
        .order_by(User.full_name.asc())
        .all()
    )
    return [build_user_profile(u).model_dump() for u in users]


@router.post("/staff", status_code=status.HTTP_201_CREATED)
def create_staff_account(
    payload: StaffCreateRequest,
    request: Request,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    email = str(payload.email).strip().lower()
    if db.query(User).filter(User.email == email).first():
        raise HTTPException(status_code=409, detail="An account with this email already exists.")
    staff_role = db.query(Role).filter(Role.name == RoleName.STAFF.value).one()
    depts = db.query(Department).filter(Department.id.in_(payload.department_ids)).all()
    if not depts:
        raise HTTPException(status_code=400, detail="At least one valid department is required.")

    user = User(
        role_id=staff_role.id,
        full_name=payload.full_name.strip(),
        email=email,
        password_hash=hash_password(payload.password),
        phone_number=payload.phone_number,
        department_id=depts[0].id,
        is_active=True,
        is_email_verified=True,
        can_view_disclosed_identity=payload.can_view_disclosed_identity,
    )
    db.add(user)
    db.flush()
    for idx, d in enumerate(depts):
        db.add(StaffDepartment(user_id=user.id, department_id=d.id, is_primary=(idx == 0)))
    log_audit_event(
        db,
        action="STAFF_CREATED",
        actor=admin,
        entity_type="user",
        entity_id=user.id,
        ip_address=get_client_ip(request),
        details={"departments": [d.code for d in depts]},
    )
    db.commit()
    return {"id": str(user.id), "email": user.email, "full_name": user.full_name}


@router.patch("/staff/{staff_id}")
def update_staff_account(
    staff_id: uuid.UUID,
    payload: StaffUpdateRequest,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    user = db.query(User).options(joinedload(User.role)).filter(User.id == staff_id).first()
    if not user or user.role.name != RoleName.STAFF.value:
        raise HTTPException(status_code=404, detail="Staff member not found.")
    if payload.full_name is not None:
        user.full_name = payload.full_name.strip()
    if payload.phone_number is not None:
        user.phone_number = payload.phone_number
    if payload.is_active is not None:
        user.is_active = payload.is_active
    if payload.can_view_disclosed_identity is not None:
        user.can_view_disclosed_identity = payload.can_view_disclosed_identity
    if payload.department_ids is not None:
        depts = db.query(Department).filter(Department.id.in_(payload.department_ids)).all()
        if not depts:
            raise HTTPException(status_code=400, detail="At least one valid department is required.")
        db.query(StaffDepartment).filter(StaffDepartment.user_id == user.id).delete()
        user.department_id = depts[0].id
        for idx, d in enumerate(depts):
            db.add(StaffDepartment(user_id=user.id, department_id=d.id, is_primary=(idx == 0)))
    log_audit_event(db, action="STAFF_UPDATED", actor=admin, entity_type="user", entity_id=user.id)
    db.commit()
    return {"message": "Staff account updated."}


# --- Incidents (duplicate linking without deleting/merging complaints) ---
@router.get("/incidents")
def list_incidents(admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    rows = db.query(Incident).options(joinedload(Incident.links)).order_by(Incident.created_at.desc()).all()
    return [
        {
            "id": str(inc.id),
            "incident_code": inc.incident_code,
            "title": inc.title,
            "main_category": inc.main_category,
            "location": inc.location,
            "status": inc.status,
            "linked_complaint_count": len(inc.links),
            "created_at": inc.created_at.isoformat(),
        }
        for inc in rows
    ]


@router.post("/incidents", status_code=status.HTTP_201_CREATED)
def create_incident(
    payload: IncidentCreateRequest,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    count = db.query(Incident).count() + 1
    code = f"INC-{datetime.now(timezone.utc).year}-{count:04d}"
    inc = Incident(
        incident_code=code,
        title=payload.title.strip(),
        main_category=payload.main_category,
        location=payload.location,
        notes=payload.notes,
        created_by_user_id=admin.id,
    )
    db.add(inc)
    db.flush()
    for cid in payload.complaint_ids:
        db.add(IncidentComplaint(incident_id=inc.id, complaint_id=cid, linked_by_user_id=admin.id))
    db.commit()
    return {"id": str(inc.id), "incident_code": inc.incident_code}


# --- AI Daily Intelligence Report ---
@router.get("/ai-insights/daily-report")
def get_daily_ai_report(admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    return generate_daily_intelligence_report(db, admin)


# --- Audit Logs ---
@router.get("/audit-logs", response_model=PaginatedResponse[AuditLogResponse])
def list_audit_logs(
    action: Optional[str] = Query(default=None),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=25, ge=1, le=100),
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    q = db.query(AuditLog)
    if action:
        q = q.filter(AuditLog.action.ilike(f"%{action.strip()}%"))
    total = q.count()
    rows = q.order_by(AuditLog.created_at.desc()).offset((page - 1) * page_size).limit(page_size).all()
    return PaginatedResponse(
        items=[
            AuditLogResponse(
                id=r.id,
                actor_user_id=r.actor_user_id,
                actor_role=r.actor_role,
                action=r.action,
                entity_type=r.entity_type,
                entity_id=r.entity_id,
                ip_address=r.ip_address,
                details=r.details,
                created_at=r.created_at,
            )
            for r in rows
        ],
        total=total,
        page=page,
        page_size=page_size,
        total_pages=max(1, math.ceil(total / page_size)),
    )


# --- Settings & Authorized Student Roster ---
@router.get("/settings")
def get_settings_list(admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    rows = db.query(SystemSetting).order_by(SystemSetting.key.asc()).all()
    return [{"key": r.key, "value": r.value, "description": r.description} for r in rows]


@router.patch("/settings/{key}")
def update_setting(
    key: str,
    payload: SettingUpdateRequest,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    row = db.query(SystemSetting).filter(SystemSetting.key == key).first()
    if not row:
        raise HTTPException(status_code=404, detail="Setting not found.")
    row.value = payload.value.strip()
    log_audit_event(db, action="SETTING_UPDATED", actor=admin, entity_type="setting", entity_id=key, details={"value": row.value})
    db.commit()
    return {"key": row.key, "value": row.value}


@router.get("/roster")
def list_student_roster(admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    rows = db.query(StudentRoster).order_by(StudentRoster.prn.asc()).limit(200).all()
    return [
        {
            "id": str(r.id),
            "prn": r.prn,
            "college_email": r.college_email,
            "full_name": r.full_name,
            "is_claimed": r.is_claimed,
        }
        for r in rows
    ]


@router.post("/roster", status_code=status.HTTP_201_CREATED)
def add_student_roster_entry(
    payload: RosterEntryCreateRequest,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    prn = payload.prn.strip().upper()
    email = str(payload.college_email).strip().lower()
    if db.query(StudentRoster).filter((StudentRoster.prn == prn) | (StudentRoster.college_email == email)).first():
        raise HTTPException(status_code=409, detail="Roster entry with this PRN or email already exists.")
    entry = StudentRoster(
        prn=prn,
        college_email=email,
        full_name=payload.full_name.strip(),
        department_id=payload.department_id,
    )
    db.add(entry)
    db.commit()
    return {"id": str(entry.id), "prn": entry.prn, "college_email": entry.college_email}
