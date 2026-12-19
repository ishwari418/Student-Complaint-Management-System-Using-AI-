from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone

from sqlalchemy.orm import Session, joinedload

from app.core.constants import (
    ACTIVE_COMPLAINT_STATUSES,
    PENDING_STATUSES,
    ComplaintPriority,
    ComplaintStatus,
)
from app.models import Complaint, User
from app.services.privacy_service import _is_overdue, serialize_complaint_list_item
from app.services.seed_service import get_setting_value


def build_admin_dashboard_data(db: Session, admin: User) -> dict:
    sla_days = int(get_setting_value(db, "sla_days_overdue", "7"))
    now = datetime.now(timezone.utc)
    today_start = now.replace(hour=0, minute=0, second=0, microsecond=0)

    q = db.query(Complaint).options(
        joinedload(Complaint.assigned_department),
        joinedload(Complaint.assigned_staff),
        joinedload(Complaint.creator),
    )
    if not (admin.is_super_admin or admin.can_view_confidential):
        q = q.filter(Complaint.is_confidential.is_(False))

    complaints = q.order_by(Complaint.created_at.desc()).all()

    total = len(complaints)
    registered_today = sum(1 for c in complaints if c.created_at >= today_start)
    pending = sum(1 for c in complaints if c.status in PENDING_STATUSES)
    under_review = sum(1 for c in complaints if c.status == ComplaintStatus.UNDER_REVIEW.value)
    in_progress = sum(1 for c in complaints if c.status == ComplaintStatus.IN_PROGRESS.value)
    high_priority = sum(
        1
        for c in complaints
        if c.final_priority in (ComplaintPriority.CRITICAL.value, ComplaintPriority.HIGH.value)
        and c.status in ACTIVE_COMPLAINT_STATUSES
    )
    resolved = sum(
        1 for c in complaints if c.status in (ComplaintStatus.RESOLVED.value, ComplaintStatus.CLOSED.value)
    )
    overdue = sum(1 for c in complaints if _is_overdue(c, sla_days))

    # Daily trends (last 14 days)
    daily_counts: dict[str, dict[str, int]] = {}
    for i in range(13, -1, -1):
        day = (today_start - timedelta(days=i)).strftime("%Y-%m-%d")
        daily_counts[day] = {"submitted": 0, "resolved": 0}
    for c in complaints:
        day = c.created_at.strftime("%Y-%m-%d")
        if day in daily_counts:
            daily_counts[day]["submitted"] += 1
        if c.resolved_at:
            rday = c.resolved_at.strftime("%Y-%m-%d")
            if rday in daily_counts:
                daily_counts[rday]["resolved"] += 1
    daily_trends = [
        {"date": d[5:], "full_date": d, "submitted": vals["submitted"], "resolved": vals["resolved"]}
        for d, vals in daily_counts.items()
    ]

    # Category-wise
    cat_counter = Counter(c.main_category for c in complaints)
    category_distribution = [{"name": k, "count": v} for k, v in sorted(cat_counter.items())]

    # Department-wise
    dept_counter = Counter(
        c.assigned_department.name if c.assigned_department else "Unassigned" for c in complaints
    )
    department_distribution = [
        {"name": k, "count": v} for k, v in dept_counter.most_common(10)
    ]

    # Status distribution
    status_counter = Counter(c.status for c in complaints)
    status_distribution = [{"name": k, "count": v} for k, v in status_counter.items()]

    # Priority distribution
    prio_order = ["Critical", "High", "Medium", "Low"]
    prio_counter = Counter(c.final_priority for c in complaints)
    priority_distribution = [{"name": p, "count": prio_counter.get(p, 0)} for p in prio_order]

    # Monthly resolution trends (last 6 months)
    month_buckets: dict[str, dict[str, int]] = defaultdict(lambda: {"submitted": 0, "resolved": 0})
    for i in range(5, -1, -1):
        year = now.year
        month = now.month - i
        while month <= 0:
            month += 12
            year -= 1
        key = f"{year}-{month:02d}"
        month_buckets[key] = {"submitted": 0, "resolved": 0}
    for c in complaints:
        mk = c.created_at.strftime("%Y-%m")
        if mk in month_buckets:
            month_buckets[mk]["submitted"] += 1
        if c.resolved_at:
            rmk = c.resolved_at.strftime("%Y-%m")
            if rmk in month_buckets:
                month_buckets[rmk]["resolved"] += 1
    monthly_resolution_trends = [
        {"month": k, "submitted": v["submitted"], "resolved": v["resolved"]}
        for k, v in sorted(month_buckets.items())
    ]

    recent = [serialize_complaint_list_item(admin, c, sla_days).model_dump() for c in complaints[:8]]
    urgent_list = [
        serialize_complaint_list_item(admin, c, sla_days).model_dump()
        for c in complaints
        if c.final_priority in (ComplaintPriority.CRITICAL.value, ComplaintPriority.HIGH.value)
        and c.status in ACTIVE_COMPLAINT_STATUSES
    ][:6]

    return {
        "total_complaints": total,
        "registered_today": registered_today,
        "pending": pending,
        "under_review": under_review,
        "in_progress": in_progress,
        "high_priority": high_priority,
        "resolved": resolved,
        "overdue": overdue,
        "daily_trends": daily_trends,
        "category_distribution": category_distribution,
        "department_distribution": department_distribution,
        "status_distribution": status_distribution,
        "monthly_resolution_trends": monthly_resolution_trends,
        "priority_distribution": priority_distribution,
        "recent_complaints": recent,
        "urgent_complaints": urgent_list,
    }
