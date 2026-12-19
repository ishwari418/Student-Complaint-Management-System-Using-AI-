import uuid

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.orm import Session, joinedload

from app.agents.assistant_agent import run_admin_assistant_turn, run_student_assistant_turn
from app.core.config import get_settings
from app.core.database import get_db
from app.core.dependencies import get_client_ip, require_admin, require_student
from app.middleware.rate_limit import client_rate_limit
from app.models import ChatMessage, ChatSession, User
from app.schemas.ai import (
    ChatMessageRequest,
    ChatMessageResponse,
    ChatSessionResponse,
    ChatTurnResponse,
)

settings = get_settings()
router = APIRouter(prefix="/ai", tags=["AI Assistants"])


def _get_or_create_session(
    db: Session,
    user: User,
    assistant_type: str,
    session_id: uuid.UUID | None,
) -> ChatSession:
    if session_id:
        session = (
            db.query(ChatSession)
            .filter(
                ChatSession.id == session_id,
                ChatSession.user_id == user.id,
                ChatSession.assistant_type == assistant_type,
            )
            .first()
        )
        if not session:
            raise HTTPException(status_code=404, detail="Chat session not found.")
        return session
    session = ChatSession(
        user_id=user.id,
        assistant_type=assistant_type,
        title="New Conversation",
    )
    db.add(session)
    db.flush()
    return session


@router.get("/status")
def ai_status():
    return {
        "openai_configured": settings.openai_configured,
        "model": settings.OPENAI_MODEL if settings.openai_configured else None,
        "mcp_enabled": settings.MCP_ENABLED,
    }


# --- Student AI Assistant (strictly isolated to own sessions & own complaints) ---
@router.get("/student/sessions", response_model=list[ChatSessionResponse])
def list_student_sessions(student: User = Depends(require_student), db: Session = Depends(get_db)):
    rows = (
        db.query(ChatSession)
        .options(joinedload(ChatSession.messages))
        .filter(ChatSession.user_id == student.id, ChatSession.assistant_type == "student")
        .order_by(ChatSession.updated_at.desc())
        .all()
    )
    return [
        ChatSessionResponse(
            id=r.id,
            assistant_type=r.assistant_type,
            title=r.title,
            created_at=r.created_at,
            updated_at=r.updated_at,
            message_count=len(r.messages),
        )
        for r in rows
    ]


@router.get("/student/sessions/{session_id}/messages", response_model=list[ChatMessageResponse])
def get_student_session_messages(
    session_id: uuid.UUID,
    student: User = Depends(require_student),
    db: Session = Depends(get_db),
):
    session = (
        db.query(ChatSession)
        .filter(
            ChatSession.id == session_id,
            ChatSession.user_id == student.id,
            ChatSession.assistant_type == "student",
        )
        .first()
    )
    if not session:
        raise HTTPException(status_code=404, detail="Chat session not found.")
    msgs = (
        db.query(ChatMessage)
        .filter(ChatMessage.session_id == session.id)
        .order_by(ChatMessage.created_at.asc())
        .all()
    )
    return [
        ChatMessageResponse(
            id=m.id,
            role=m.role,
            content=m.content,
            tool_calls_audit=m.tool_calls_audit,
            created_at=m.created_at,
        )
        for m in msgs
    ]


@router.post("/student/chat", response_model=ChatTurnResponse)
def student_chat(
    payload: ChatMessageRequest,
    request: Request,
    student: User = Depends(require_student),
    db: Session = Depends(get_db),
):
    client_rate_limit(request, f"ai_student:{student.id}", settings.RATE_LIMIT_AI_PER_MINUTE)
    session = _get_or_create_session(db, student, "student", payload.session_id)
    user_msg, assistant_msg, configured = run_student_assistant_turn(db, student, session, payload.message)
    return ChatTurnResponse(
        session_id=session.id,
        user_message=ChatMessageResponse(
            id=user_msg.id,
            role=user_msg.role,
            content=user_msg.content,
            tool_calls_audit=user_msg.tool_calls_audit,
            created_at=user_msg.created_at,
        ),
        assistant_message=ChatMessageResponse(
            id=assistant_msg.id,
            role=assistant_msg.role,
            content=assistant_msg.content,
            tool_calls_audit=assistant_msg.tool_calls_audit,
            created_at=assistant_msg.created_at,
        ),
        ai_configured=configured,
    )


# --- Admin AI Assistant (cannot access student chats; uses authorized MCP read tools only) ---
@router.get("/admin/sessions", response_model=list[ChatSessionResponse])
def list_admin_sessions(admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    rows = (
        db.query(ChatSession)
        .options(joinedload(ChatSession.messages))
        .filter(ChatSession.user_id == admin.id, ChatSession.assistant_type == "admin")
        .order_by(ChatSession.updated_at.desc())
        .all()
    )
    return [
        ChatSessionResponse(
            id=r.id,
            assistant_type=r.assistant_type,
            title=r.title,
            created_at=r.created_at,
            updated_at=r.updated_at,
            message_count=len(r.messages),
        )
        for r in rows
    ]


@router.get("/admin/sessions/{session_id}/messages", response_model=list[ChatMessageResponse])
def get_admin_session_messages(
    session_id: uuid.UUID,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    session = (
        db.query(ChatSession)
        .filter(
            ChatSession.id == session_id,
            ChatSession.user_id == admin.id,
            ChatSession.assistant_type == "admin",
        )
        .first()
    )
    if not session:
        raise HTTPException(status_code=404, detail="Chat session not found.")
    msgs = (
        db.query(ChatMessage)
        .filter(ChatMessage.session_id == session.id)
        .order_by(ChatMessage.created_at.asc())
        .all()
    )
    return [
        ChatMessageResponse(
            id=m.id,
            role=m.role,
            content=m.content,
            tool_calls_audit=m.tool_calls_audit,
            created_at=m.created_at,
        )
        for m in msgs
    ]


@router.post("/admin/chat", response_model=ChatTurnResponse)
def admin_chat(
    payload: ChatMessageRequest,
    request: Request,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    client_rate_limit(request, f"ai_admin:{admin.id}", settings.RATE_LIMIT_AI_PER_MINUTE)
    session = _get_or_create_session(db, admin, "admin", payload.session_id)
    user_msg, assistant_msg, configured = run_admin_assistant_turn(
        db, admin, session, payload.message, ip_address=get_client_ip(request)
    )
    return ChatTurnResponse(
        session_id=session.id,
        user_message=ChatMessageResponse(
            id=user_msg.id,
            role=user_msg.role,
            content=user_msg.content,
            tool_calls_audit=user_msg.tool_calls_audit,
            created_at=user_msg.created_at,
        ),
        assistant_message=ChatMessageResponse(
            id=assistant_msg.id,
            role=assistant_msg.role,
            content=assistant_msg.content,
            tool_calls_audit=assistant_msg.tool_calls_audit,
            created_at=assistant_msg.created_at,
        ),
        ai_configured=configured,
    )
