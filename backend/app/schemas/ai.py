import uuid
from datetime import datetime
from typing import Any, List, Optional

from pydantic import BaseModel, Field


class AIClassificationOutput(BaseModel):
    summary: str
    suggested_category: str
    suggested_subcategory: str
    suggested_priority: str
    suggested_department: str
    keywords: List[str] = []
    reasoning: str
    similar_complaint_ids: List[str] = []
    recommended_actions: List[str] = []
    confidence: float = Field(default=0.75, ge=0.0, le=1.0)


class ChatMessageRequest(BaseModel):
    session_id: Optional[uuid.UUID] = None
    message: str = Field(..., min_length=1, max_length=3000)


class ChatMessageResponse(BaseModel):
    id: uuid.UUID
    role: str
    content: str
    tool_calls_audit: Optional[List[dict[str, Any]]] = None
    created_at: datetime


class ChatSessionResponse(BaseModel):
    id: uuid.UUID
    assistant_type: str
    title: str
    created_at: datetime
    updated_at: datetime
    message_count: int = 0


class ChatTurnResponse(BaseModel):
    session_id: uuid.UUID
    user_message: ChatMessageResponse
    assistant_message: ChatMessageResponse
    ai_configured: bool = True


class NotificationResponse(BaseModel):
    id: uuid.UUID
    complaint_id: Optional[uuid.UUID] = None
    notification_type: str
    title: str
    message: str
    is_read: bool
    read_at: Optional[datetime] = None
    created_at: datetime


class MCPToolExecuteRequest(BaseModel):
    tool_name: str
    arguments: dict[str, Any] = {}
    confirmed: bool = False  # Required True for write operations!
