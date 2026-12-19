import uuid

from sqlalchemy import Column, Float, ForeignKey, String, Text, UniqueConstraint
from sqlalchemy.orm import relationship

from app.models.base import Base, GUID, UTCDateTime, utcnow


class Incident(Base):
    """Groups similar complaints under a common campus incident without merging/deleting records."""

    __tablename__ = "incidents"

    id = Column(GUID(), primary_key=True, default=uuid.uuid4)
    incident_code = Column(String(32), unique=True, nullable=False, index=True)
    title = Column(String(200), nullable=False)
    main_category = Column(String(64), nullable=False)
    location = Column(String(200), nullable=True)
    status = Column(String(32), default="Open", nullable=False)
    created_by_user_id = Column(GUID(), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    notes = Column(Text, nullable=True)
    created_at = Column(UTCDateTime(), default=utcnow, nullable=False)
    updated_at = Column(UTCDateTime(), default=utcnow, onupdate=utcnow, nullable=False)

    links = relationship("IncidentComplaint", back_populates="incident", cascade="all, delete-orphan")


class IncidentComplaint(Base):
    __tablename__ = "incident_complaints"
    __table_args__ = (
        UniqueConstraint("incident_id", "complaint_id", name="uq_incident_complaint"),
    )

    id = Column(GUID(), primary_key=True, default=uuid.uuid4)
    incident_id = Column(GUID(), ForeignKey("incidents.id", ondelete="CASCADE"), nullable=False, index=True)
    complaint_id = Column(GUID(), ForeignKey("complaints.id", ondelete="CASCADE"), nullable=False, index=True)
    similarity_score = Column(Float, nullable=True)
    linked_by_user_id = Column(GUID(), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at = Column(UTCDateTime(), default=utcnow, nullable=False)

    incident = relationship("Incident", back_populates="links")
