"""
Controlled MCP Tool Implementations for CampusCare.

All 10 tools strictly enforce:
- Authenticated user & role authorization
- Complaint-level confidentiality & department isolation
- Identity protection (never returns protected student PII)
- Parameterized SQLAlchemy ORM queries
- Audit logging of sensitive operations
- Explicit confirmation gate for write operations
"""

import uuid
from collections import Counter
from datetime import datetime, timedelta, timezone
from typing import Any, Optional

from sqlalchemy.orm import Session, joinedload

from app.core.constants import (
    ACTIVE_COMPLAINT_STATUSES,
    ComplaintPriority,
    ComplaintStatus,
    RoleName,
)
from app.models import Complaint, Department, User
from app.services.audit_service import log_audit_event
from app.services.complaint_service import (
    add_comment,
    admin_assign_complaint,
    change_complaint_status,
    find_similar_complaints,
    load_complaint_full,
)
from app.services.privacy_service import (
    can_user_access_complaint,
    redact_complaint_for_ai,
)
from app.services.seed_service import get_setting_value


class MCPToolError(Exception):
    def __init__(self, message: str, status_code: int = 400):
        super().__init__(message)
        self.message = message
        self.status_code = status_code


TOOL_REGISTRY_METADATA: list[dict[str, Any]] = [
    {
        "name": "get_today_complaints",
        "access": "read",
        "roles": ["admin"],
        "requires_confirmation": False,
        "description": "Retrieve all authorized complaints registered today (identities protected).",
        "parameters": {},
    },
    {
        "name": "get_complaint_details",
        "access": "read",
        "roles": ["admin", "staff", "student"],
        "requires_confirmation": False,
        "description": "Retrieve redacted details for a single authorized complaint by ID or CC-code.",
        "parameters": {"complaint_identifier": "UUID or CC-YYYY-NNNNNN string"},
    },
    {
        "name": "get_urgent_complaints",
        "access": "read",
        "roles": ["admin"],
        "requires_confirmation": False,
        "description": "Retrieve active Critical and High priority complaints.",
        "parameters": {"limit": "optional integer (1-50, default 20)"},
    },
    {
        "name": "get_overdue_complaints",
        "access": "read",
        "roles": ["admin"],
        "requires_confirmation": False,
        "description": "Retrieve active complaints exceeding the configured SLA days.",
        "parameters": {"days": "optional integer overriding SLA days"},
    },
    {
        "name": "get_department_statistics",
        "access": "read",
        "roles": ["admin"],
        "requires_confirmation": False,
        "description": "Retrieve complaint counts, pending workload, and resolution rate per department.",
        "parameters": {},
    },
    {
        "name": "search_similar_complaints",
        "access": "read",
        "roles": ["admin"],
        "requires_confirmation": False,
        "description": "Find potentially similar complaints for duplicate linking without merging.",
        "parameters": {"complaint_identifier": "UUID or CC-YYYY-NNNNNN string", "top_k": "optional int (1-10)"},
    },
    {
        "name": "get_monthly_complaint_summary",
        "access": "read",
        "roles": ["admin"],
        "requires_confirmation": False,
        "description": "Retrieve monthly complaint volume, categories, priorities, and resolution metrics.",
        "parameters": {"months": "optional int (1-12, default 6)"},
    },
    {
        "name": "assign_complaint",
        "access": "write",
        "roles": ["admin"],
        "requires_confirmation": True,
        "description": "Assign a complaint to a department and/or staff member. Requires explicit confirmation.",
        "parameters": {
            "complaint_identifier": "UUID or CC-code",
            "department_id": "optional UUID",
            "staff_user_id": "optional UUID",
            "remarks": "optional string",
        },
    },
    {
        "name": "update_complaint_status",
        "access": "write",
        "roles": ["admin"],
        "requires_confirmation": True,
        "description": "Update complaint workflow status. Requires explicit confirmation.",
        "parameters": {
            "complaint_identifier": "UUID or CC-code",
            "new_status": "valid ComplaintStatus string",
            "remarks": "optional string",
        },
    },
    {
        "name": "add_admin_remarks",
        "access": "write",
        "roles": ["admin"],
        "requires_confirmation": True,
        "description": "Add an internal or public admin remark on a complaint. Requires explicit confirmation.",
        "parameters": {
            "complaint_identifier": "UUID or CC-code",
            "body": "remark text",
            "visibility": "public | internal_admin | staff_and_admin",
        },
    },
]

TOOL_META_MAP = {t["name"]: t for t in TOOL_REGISTRY_METADATA}


def _resolve_complaint(db: Session, identifier: str) -> Complaint:
    if not identifier or not isinstance(identifier, str):
        raise MCPToolError("Valid complaint_identifier is required.", 400)
    ident = identifier.strip()
    complaint = None
    try:
        parsed_uuid = uuid.UUID(ident)
        complaint = load_complaint_full(db, parsed_uuid)
    except ValueError:
        row = (
            db.query(Complaint)
            .filter(Complaint.complaint_code == ident.upper())
            .first()
        )
        if row:
            complaint = load_complaint_full(db, row.id)
    if not complaint:
        raise MCPToolError("Complaint not found.", 404)
    return complaint


def _base_admin_query(db: Session, user: User):
    q = db.query(Complaint).options(joinedload(Complaint.assigned_department))
    if not (user.is_super_admin or user.can_view_confidential):
        q = q.filter(Complaint.is_confidential.is_(False))
    return q


def execute_mcp_tool(
    db: Session,
    user: User,
    tool_name: str,
    arguments: dict[str, Any],
    confirmed: bool = False,
    ip_address: Optional[str] = None,
) -> dict[str, Any]:
    meta = TOOL_META_MAP.get(tool_name)
    if not meta:
        raise MCPToolError(f"Unknown MCP tool '{tool_name}'.", 404)

    role = user.role.name
    if role not in meta["roles"]:
        log_audit_event(
            db,
            action="MCP_TOOL_DENIED",
            actor=user,
            entity_type="mcp_tool",
            entity_id=tool_name,
            ip_address=ip_address,
            details={"reason": "role_forbidden"},
        )
        db.commit()
        raise MCPToolError(f"Role '{role}' is not authorized to invoke tool '{tool_name}'.", 403)

    if meta["requires_confirmation"] and not confirmed:
        raise MCPToolError(
            f"Tool '{tool_name}' is a write operation and requires explicit confirmation (confirmed=true).",
            409,
        )

    args = arguments or {}
    now = datetime.now(timezone.utc)
    sla_days = int(get_setting_value(db, "sla_days_overdue", "7"))

    if tool_name == "get_today_complaints":
        today_start = now.replace(hour=0, minute=0, second=0, microsecond=0)
        rows = (
            _base_admin_query(db, user)
            .filter(Complaint.created_at >= today_start)
            .order_by(Complaint.created_at.desc())
            .all()
        )
        result = {"count": len(rows), "date": today_start.strftime("%Y-%m-%d"), "complaints": [redact_complaint_for_ai(c) for c in rows]}

    elif tool_name == "get_complaint_details":
        complaint = _resolve_complaint(db, str(args.get("complaint_identifier", "")))
        if not can_user_access_complaint(user, complaint):
            raise MCPToolError("Not authorized to access this complaint.", 403)
        result = redact_complaint_for_ai(complaint)
        result["status_history_count"] = len(complaint.status_history)

    elif tool_name == "get_urgent_complaints":
        limit = max(1, min(int(args.get("limit", 20)), 50))
        rows = (
            _base_admin_query(db, user)
            .filter(
                Complaint.final_priority.in_([ComplaintPriority.CRITICAL.value, ComplaintPriority.HIGH.value]),
                Complaint.status.in_(ACTIVE_COMPLAINT_STATUSES),
            )
            .order_by(Complaint.created_at.desc())
            .limit(limit)
            .all()
        )
        result = {"count": len(rows), "complaints": [redact_complaint_for_ai(c) for c in rows]}

    elif tool_name == "get_overdue_complaints":
        days = max(1, min(int(args.get("days", sla_days)), 365))
        cutoff = now - timedelta(days=days)
        rows = (
            _base_admin_query(db, user)
            .filter(
                Complaint.status.in_(ACTIVE_COMPLAINT_STATUSES),
                Complaint.created_at < cutoff,
            )
            .order_by(Complaint.created_at.asc())
            .limit(50)
            .all()
        )
        result = {"threshold_days": days, "count": len(rows), "complaints": [redact_complaint_for_ai(c) for c in rows]}

    elif tool_name == "get_department_statistics":
        rows = _base_admin_query(db, user).all()
        stats: dict[str, dict[str, int]] = {}
        for c in rows:
            dname = c.assigned_department.name if c.assigned_department else "Unassigned"
            bucket = stats.setdefault(
                dname,
                {"total": 0, "pending": 0, "in_progress": 0, "resolved": 0, "overdue": 0, "critical_or_high": 0},
            )
            bucket["total"] += 1
            if c.status in (ComplaintStatus.REGISTERED.value, ComplaintStatus.REOPENED.value, ComplaintStatus.UNDER_REVIEW.value):
                bucket["pending"] += 1
            if c.status in (ComplaintStatus.ASSIGNED.value, ComplaintStatus.IN_PROGRESS.value, ComplaintStatus.WAITING_FOR_STUDENT.value):
                bucket["in_progress"] += 1
            if c.status in (ComplaintStatus.RESOLVED.value, ComplaintStatus.CLOSED.value):
                bucket["resolved"] += 1
            if c.status in ACTIVE_COMPLAINT_STATUSES and c.created_at < (now - timedelta(days=sla_days)):
                bucket["overdue"] += 1
            if c.final_priority in (ComplaintPriority.CRITICAL.value, ComplaintPriority.HIGH.value) and c.status in ACTIVE_COMPLAINT_STATUSES:
                bucket["critical_or_high"] += 1
        result = {"departments": [{"department": k, **v} for k, v in sorted(stats.items(), key=lambda x: x[1]["pending"], reverse=True)]}

    elif tool_name == "search_similar_complaints":
        complaint = _resolve_complaint(db, str(args.get("complaint_identifier", "")))
        if not can_user_access_complaint(user, complaint):
            raise MCPToolError("Not authorized to access this complaint.", 403)
        top_k = max(1, min(int(args.get("top_k", 5)), 10))
        similar = find_similar_complaints(db, complaint, top_k=top_k)
        result = {"complaint_code": complaint.complaint_code, "similar_complaints": similar}

    elif tool_name == "get_monthly_complaint_summary":
        months = max(1, min(int(args.get("months", 6)), 12))
        cutoff = now - timedelta(days=31 * months)
        rows = _base_admin_query(db, user).filter(Complaint.created_at >= cutoff).all()
        by_month: dict[str, dict[str, int]] = {}
        by_cat = Counter()
        by_hostel = Counter()
        for c in rows:
            mk = c.created_at.strftime("%Y-%m")
            b = by_month.setdefault(mk, {"submitted": 0, "resolved": 0})
            b["submitted"] += 1
            if c.status in (ComplaintStatus.RESOLVED.value, ComplaintStatus.CLOSED.value):
                b["resolved"] += 1
            by_cat[c.main_category] += 1
            if c.main_category == "Hostel" and c.hostel_name:
                by_hostel[c.hostel_name] += 1
        result = {
            "months": months,
            "total": len(rows),
            "monthly": [{"month": k, **v} for k, v in sorted(by_month.items())],
            "by_category": dict(by_cat),
            "by_hostel": dict(by_hostel),
        }

    elif tool_name == "assign_complaint":
        complaint = _resolve_complaint(db, str(args.get("complaint_identifier", "")))
        dept_id = uuid.UUID(str(args["department_id"])) if args.get("department_id") else None
        staff_id = uuid.UUID(str(args["staff_user_id"])) if args.get("staff_user_id") else None
        updated = admin_assign_complaint(
            db,
            complaint=complaint,
            admin=user,
            department_id=dept_id,
            staff_user_id=staff_id,
            allow_staff_identity=False,
            remarks=str(args.get("remarks")) if args.get("remarks") else None,
            ip_address=ip_address,
        )
        result = {"status": "assigned", "complaint": redact_complaint_for_ai(updated)}

    elif tool_name == "update_complaint_status":
        complaint = _resolve_complaint(db, str(args.get("complaint_identifier", "")))
        new_status = str(args.get("new_status", "")).strip()
        if not new_status:
            raise MCPToolError("new_status is required.", 400)
        updated = change_complaint_status(
            db,
            complaint=complaint,
            actor=user,
            new_status=new_status,
            remarks=str(args.get("remarks")) if args.get("remarks") else None,
            ip_address=ip_address,
        )
        result = {"status": "updated", "complaint": redact_complaint_for_ai(updated)}

    elif tool_name == "add_admin_remarks":
        complaint = _resolve_complaint(db, str(args.get("complaint_identifier", "")))
        if not can_user_access_complaint(user, complaint):
            raise MCPToolError("Not authorized to modify this complaint.", 403)
        body = str(args.get("body", "")).strip()
        if not body:
            raise MCPToolError("Remark body is required.", 400)
        visibility = str(args.get("visibility", "internal_admin"))
        comment = add_comment(db, complaint, user, body=body, visibility=visibility)
        result = {"status": "added", "comment_id": str(comment.id), "visibility": comment.visibility}
    else:
        raise MCPToolError(f"Tool '{tool_name}' not implemented.", 501)

    log_audit_event(
        db,
        action="MCP_TOOL_EXECUTED",
        actor=user,
        entity_type="mcp_tool",
        entity_id=tool_name,
        ip_address=ip_address,
        details={"access": meta["access"], "confirmed": confirmed},
    )
    db.commit()
    return result


def get_student_own_complaints_summary(db: Session, student: User) -> list[dict[str, Any]]:
    """Strictly scoped helper for Student AI Assistant: returns ONLY this student's complaints."""
    rows = (
        db.query(Complaint)
        .options(joinedload(Complaint.assigned_department))
        .filter(Complaint.created_by_user_id == student.id)
        .order_by(Complaint.created_at.desc())
        .limit(25)
        .all()
    )
    return [
        {
            "complaint_code": c.complaint_code,
            "title": c.title,
            "main_category": c.main_category,
            "subcategory": c.subcategory,
            "location": c.location,
            "status": c.status,
            "priority": c.final_priority,
            "assigned_department": c.assigned_department.name if c.assigned_department else "Pending assignment",
            "identity_shared_with_admin": c.share_identity,
            "resolution_summary": c.resolution_summary,
            "created_at": c.created_at.strftime("%Y-%m-%d"),
            "updated_at": c.updated_at.strftime("%Y-%m-%d"),
        }
        for c in rows
    ]
