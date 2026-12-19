import uuid
from typing import Iterable, Optional

from sqlalchemy.orm import Session

from app.core.constants import RoleName
from app.models import Notification, Role, User


def create_notification(
    db: Session,
    user_id: uuid.UUID,
    title: str,
    message: str,
    notification_type: str = "general",
    complaint_id: Optional[uuid.UUID] = None,
) -> Notification:
    notif = Notification(
        user_id=user_id,
        complaint_id=complaint_id,
        notification_type=notification_type,
        title=title[:200],
        message=message,
    )
    db.add(notif)
    return notif


def notify_admins(
    db: Session,
    title: str,
    message: str,
    notification_type: str = "general",
    complaint_id: Optional[uuid.UUID] = None,
    only_confidential_authorized: bool = False,
) -> None:
    admin_role = db.query(Role).filter(Role.name == RoleName.ADMIN.value).first()
    if not admin_role:
        return
    q = db.query(User).filter(User.role_id == admin_role.id, User.is_active.is_(True))
    if only_confidential_authorized:
        q = q.filter((User.is_super_admin.is_(True)) | (User.can_view_confidential.is_(True)))
    admins: Iterable[User] = q.all()
    for admin in admins:
        create_notification(
            db,
            user_id=admin.id,
            title=title,
            message=message,
            notification_type=notification_type,
            complaint_id=complaint_id,
        )
