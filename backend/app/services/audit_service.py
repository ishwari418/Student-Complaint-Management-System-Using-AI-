import uuid
from typing import Any, Optional

from sqlalchemy.orm import Session

from app.models import AuditLog, User

# Keys strictly stripped from audit logs to prevent accidental identity/secret leakage
_FORBIDDEN_AUDIT_KEYS = {
    "password", "password_hash", "token", "secret", "api_key", "authorization",
    "student_email", "student_prn", "student_name", "phone_number", "room_number",
}


def _sanitize_details(details: Optional[dict[str, Any]]) -> Optional[dict[str, Any]]:
    if not details:
        return None
    sanitized: dict[str, Any] = {}
    for k, v in details.items():
        if k.lower() in _FORBIDDEN_AUDIT_KEYS:
            continue
        sanitized[k] = v
    return sanitized


def log_audit_event(
    db: Session,
    action: str,
    actor: Optional[User] = None,
    entity_type: Optional[str] = None,
    entity_id: Optional[str | uuid.UUID] = None,
    ip_address: Optional[str] = None,
    details: Optional[dict[str, Any]] = None,
) -> AuditLog:
    entry = AuditLog(
        actor_user_id=actor.id if actor else None,
        actor_role=actor.role.name if actor and actor.role else None,
        action=action,
        entity_type=entity_type,
        entity_id=str(entity_id) if entity_id is not None else None,
        ip_address=ip_address,
        details=_sanitize_details(details),
    )
    db.add(entry)
    return entry
