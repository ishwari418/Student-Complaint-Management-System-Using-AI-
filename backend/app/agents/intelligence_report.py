"""Daily AI Intelligence Report built strictly from real authorized PostgreSQL records."""

import json
from collections import Counter
from datetime import datetime, timedelta, timezone

from sqlalchemy.orm import Session, joinedload

from app.agents.openai_client import AIConfigurationError, call_openai_chat
from app.core.config import get_settings
from app.core.constants import ACTIVE_COMPLAINT_STATUSES, ComplaintPriority, ComplaintStatus
from app.models import Complaint, User
from app.services.seed_service import get_setting_value

settings = get_settings()


def generate_daily_intelligence_report(db: Session, admin: User) -> dict:
    now = datetime.now(timezone.utc)
    today_start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    sla_days = int(get_setting_value(db, "sla_days_overdue", "7"))

    q = db.query(Complaint).options(joinedload(Complaint.assigned_department))
    if not (admin.is_super_admin or admin.can_view_confidential):
        q = q.filter(Complaint.is_confidential.is_(False))
    complaints = q.all()

    received_today = [c for c in complaints if c.created_at >= today_start]
    resolved_today = [c for c in complaints if c.resolved_at and c.resolved_at >= today_start]
    pending = [c for c in complaints if c.status in ACTIVE_COMPLAINT_STATUSES]
    critical_or_high = [
        c for c in pending if c.final_priority in (ComplaintPriority.CRITICAL.value, ComplaintPriority.HIGH.value)
    ]
    overdue = [c for c in pending if c.created_at < (now - timedelta(days=sla_days))]

    dept_workload = Counter(
        c.assigned_department.name if c.assigned_department else "Unassigned" for c in pending
    )
    recurring_locations = Counter(c.location for c in complaints if c.created_at >= (now - timedelta(days=30)))
    recurring_categories = Counter(
        f"{c.main_category} / {c.subcategory}" for c in complaints if c.created_at >= (now - timedelta(days=30))
    )

    metrics = {
        "generated_at": now.isoformat(),
        "date": today_start.strftime("%Y-%m-%d"),
        "received_today": len(received_today),
        "resolved_today": len(resolved_today),
        "total_pending": len(pending),
        "critical_and_high_active": len(critical_or_high),
        "overdue_count": len(overdue),
        "sla_days": sla_days,
        "department_workload": [{"department": k, "pending": v} for k, v in dept_workload.most_common(10)],
        "recurring_locations_30d": [{"location": k, "count": v} for k, v in recurring_locations.most_common(8)],
        "top_categories_30d": [{"category": k, "count": v} for k, v in recurring_categories.most_common(8)],
        "urgent_complaint_codes": [
            {"complaint_code": c.complaint_code, "priority": c.final_priority, "category": c.main_category, "location": c.location}
            for c in critical_or_high[:10]
        ],
    }

    ai_narrative = None
    suggested_actions: list[str] = []
    ai_status = "unconfigured"

    if settings.openai_configured:
        try:
            prompt = (
                "Generate a concise, factual Daily Intelligence Report for a college administrator "
                "using ONLY the provided JSON metrics (do NOT invent any numbers, names, or complaints). "
                "Return JSON with keys: executive_summary (string) and suggested_actions (array of 3-5 concrete strings).\n\n"
                f"Metrics:\n{json.dumps(metrics, indent=2)}"
            )
            raw = call_openai_chat(
                messages=[
                    {"role": "system", "content": "You are CampusCare's factual Daily Intelligence Analyst."},
                    {"role": "user", "content": prompt},
                ],
                json_mode=True,
                max_tokens=500,
                temperature=0.2,
            )
            parsed = json.loads(raw)
            ai_narrative = parsed.get("executive_summary")
            suggested_actions = parsed.get("suggested_actions", [])
            ai_status = "completed"
        except (AIConfigurationError, Exception) as exc:
            ai_narrative = f"AI summary unavailable ({type(exc).__name__}). Showing verified database metrics below."
            ai_status = "failed"
    else:
        ai_narrative = (
            "OPENAI_API_KEY is not configured. Below are exact real-time metrics computed directly "
            "from PostgreSQL without inventing data."
        )
        if overdue:
            suggested_actions.append(f"Follow up on {len(overdue)} overdue complaint(s) exceeding {sla_days} days.")
        if critical_or_high:
            suggested_actions.append(f"Prioritize {len(critical_or_high)} active Critical/High priority complaint(s).")
        if dept_workload.get("Unassigned", 0) > 0:
            suggested_actions.append(f"Assign {dept_workload['Unassigned']} unassigned active complaint(s) to departments.")

    return {
        "ai_status": ai_status,
        "executive_summary": ai_narrative,
        "suggested_actions": suggested_actions,
        "metrics": metrics,
    }
