import uuid

from sqlalchemy import JSON, Boolean, Column, Float, ForeignKey, Index, String, Text

from app.models.base import Base, GUID, UTCDateTime, utcnow


class AIAnalysis(Base):
    __tablename__ = "ai_analysis"

    id = Column(GUID(), primary_key=True, default=uuid.uuid4)
    complaint_id = Column(GUID(), ForeignKey("complaints.id", ondelete="CASCADE"), nullable=False, index=True)
    model_used = Column(String(80), nullable=False)
    summary = Column(Text, nullable=True)
    suggested_category = Column(String(64), nullable=True)
    suggested_subcategory = Column(String(120), nullable=True)
    suggested_priority = Column(String(24), nullable=True)
    suggested_department = Column(String(120), nullable=True)
    keywords = Column(JSON, default=list, nullable=False)
    reasoning = Column(Text, nullable=True)
    similar_complaint_ids = Column(JSON, default=list, nullable=False)
    recommended_actions = Column(JSON, default=list, nullable=False)
    confidence = Column(Float, nullable=True)
    raw_structured_json = Column(JSON, nullable=True)
    status = Column(String(32), default="completed", nullable=False)  # completed, failed, unconfigured
    error_message = Column(Text, nullable=True)
    created_at = Column(UTCDateTime(), default=utcnow, nullable=False)

    complaint = __import__("sqlalchemy.orm", fromlist=["relationship"]).relationship(
        "Complaint", back_populates="ai_analyses"
    )


class Notification(Base):
    __tablename__ = "notifications"
    __table_args__ = (
        Index("ix_notifications_user_read", "user_id", "is_read", "created_at"),
    )

    id = Column(GUID(), primary_key=True, default=uuid.uuid4)
    user_id = Column(GUID(), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    complaint_id = Column(GUID(), ForeignKey("complaints.id", ondelete="CASCADE"), nullable=True)
    notification_type = Column(String(48), default="general", nullable=False)
    title = Column(String(200), nullable=False)
    message = Column(Text, nullable=False)
    is_read = Column(Boolean, default=False, nullable=False, index=True)
    read_at = Column(UTCDateTime(), nullable=True)
    created_at = Column(UTCDateTime(), default=utcnow, nullable=False)


class ChatSession(Base):
    __tablename__ = "chat_sessions"

    id = Column(GUID(), primary_key=True, default=uuid.uuid4)
    user_id = Column(GUID(), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    assistant_type = Column(String(32), nullable=False, index=True)  # student, admin
    title = Column(String(200), default="New Conversation", nullable=False)
    created_at = Column(UTCDateTime(), default=utcnow, nullable=False)
    updated_at = Column(UTCDateTime(), default=utcnow, onupdate=utcnow, nullable=False)

    messages = __import__("sqlalchemy.orm", fromlist=["relationship"]).relationship(
        "ChatMessage",
        back_populates="session",
        cascade="all, delete-orphan",
        order_by="ChatMessage.created_at.asc()",
    )


class ChatMessage(Base):
    __tablename__ = "chat_messages"

    id = Column(GUID(), primary_key=True, default=uuid.uuid4)
    session_id = Column(GUID(), ForeignKey("chat_sessions.id", ondelete="CASCADE"), nullable=False, index=True)
    role = Column(String(24), nullable=False)  # user, assistant, system, tool
    content = Column(Text, nullable=False)
    tool_calls_audit = Column(JSON, nullable=True)
    created_at = Column(UTCDateTime(), default=utcnow, nullable=False)

    session = __import__("sqlalchemy.orm", fromlist=["relationship"]).relationship(
        "ChatSession", back_populates="messages"
    )


class AuditLog(Base):
    __tablename__ = "audit_logs"
    __table_args__ = (
        Index("ix_audit_logs_action_created", "action", "created_at"),
        Index("ix_audit_logs_entity", "entity_type", "entity_id"),
    )

    id = Column(GUID(), primary_key=True, default=uuid.uuid4)
    actor_user_id = Column(GUID(), ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True)
    actor_role = Column(String(32), nullable=True)
    action = Column(String(80), nullable=False, index=True)
    entity_type = Column(String(64), nullable=True)
    entity_id = Column(String(64), nullable=True)
    ip_address = Column(String(64), nullable=True)
    details = Column(JSON, nullable=True)  # NEVER store passwords, tokens, or protected identity details!
    created_at = Column(UTCDateTime(), default=utcnow, nullable=False, index=True)


class SystemSetting(Base):
    __tablename__ = "system_settings"

    key = Column(String(80), primary_key=True)
    value = Column(Text, nullable=False)
    description = Column(String(255), nullable=True)
    updated_at = Column(UTCDateTime(), default=utcnow, onupdate=utcnow, nullable=False)
