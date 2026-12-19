"""
CampusCare Dual AI Assistants (Student & Admin).

- Student AI Assistant: strictly scoped to the authenticated student's own complaints + FAQs.
- Admin AI Assistant: strictly backed by authorized MCP read tools (never raw SQL, never protected identities).
- Full conversation persistence in PostgreSQL (`chat_sessions`, `chat_messages`).
"""

import json
from typing import Any, Optional

from sqlalchemy.orm import Session

from app.agents.openai_client import AIConfigurationError, call_openai_chat
from app.core.config import get_settings
from app.mcp.tools import execute_mcp_tool, get_student_own_complaints_summary
from app.models import ChatMessage, ChatSession, User

settings = get_settings()

CAMPUSCARE_FAQ = """
CampusCare Guide:
- Categories: Campus (classroom, lab, library, Wi-Fi, electricity, water, washroom, parking, sports, security, cleanliness), Department (faculty concerns, timetable, practical/lab, exams, attendance, infrastructure), Hostel (room maintenance, water, electricity, mess/food, washroom, cleaning, Wi-Fi, security, furniture).
- Privacy: By default the identity-sharing checkbox is UNCHECKED. Your complaint is shown to admins as 'Anonymous / Identity Protected'. An internal creator link is retained strictly for tracking and abuse prevention.
- Statuses: Registered -> Under Review -> Assigned -> In Progress -> Waiting for Student -> Resolved -> Closed (or Rejected / Reopened).
- Reopening & Feedback: Resolved complaints can be reopened within the college reopen window if the issue persists, or rated with feedback.
"""


def _select_admin_tools_for_query(message: str) -> list[tuple[str, dict[str, Any]]]:
    """Deterministic safe tool selector (prevents LLM from constructing SQL)."""
    m = message.lower()
    calls: list[tuple[str, dict[str, Any]]] = []
    if any(w in m for w in ["today", "registered today", "submitted today", "new today"]):
        calls.append(("get_today_complaints", {}))
    if any(w in m for w in ["urgent", "critical", "high priority", "high-priority", "emergency", "safety"]):
        calls.append(("get_urgent_complaints", {"limit": 20}))
    if any(w in m for w in ["overdue", "pending for more", "7 days", "seven days", "sla", "delayed"]):
        calls.append(("get_overdue_complaints", {}))
    if any(w in m for w in ["department", "workload", "most pending", "staff"]):
        calls.append(("get_department_statistics", {}))
    if any(w in m for w in ["month", "week", "trend", "hostel", "resolved", "summary", "wi-fi", "wifi", "recurring", "analytics"]):
        calls.append(("get_monthly_complaint_summary", {"months": 6}))
    if not calls:
        calls.append(("get_department_statistics", {}))
        calls.append(("get_urgent_complaints", {"limit": 10}))
    return calls


def run_student_assistant_turn(
    db: Session,
    student: User,
    session: ChatSession,
    user_text: str,
) -> tuple[ChatMessage, ChatMessage, bool]:
    user_msg = ChatMessage(session_id=session.id, role="user", content=user_text.strip())
    db.add(user_msg)
    db.flush()

    if session.title == "New Conversation":
        session.title = user_text.strip()[:70]

    # Strictly fetch ONLY this student's own complaints
    own_complaints = get_student_own_complaints_summary(db, student)
    tool_audit = [{"tool": "get_own_complaints", "count": len(own_complaints)}]

    history_rows = (
        db.query(ChatMessage)
        .filter(ChatMessage.session_id == session.id)
        .order_by(ChatMessage.created_at.desc())
        .limit(10)
        .all()
    )
    history_rows.reverse()

    ai_configured = settings.openai_configured
    if ai_configured:
        try:
            system_prompt = (
                "You are the CampusCare Student AI Assistant.\n"
                "Help the student register complaints, improve complaint descriptions, understand categories, "
                "privacy settings, status updates, and track ONLY their own complaints listed below.\n"
                "NEVER reveal or speculate about other students' complaints.\n"
                "Be concise, supportive, and factual.\n\n"
                f"{CAMPUSCARE_FAQ}\n\n"
                f"This student's own complaints (JSON):\n{json.dumps(own_complaints, indent=2)}"
            )
            msgs = [{"role": "system", "content": system_prompt}]
            for row in history_rows:
                msgs.append({"role": row.role, "content": row.content})
            reply = call_openai_chat(msgs, max_tokens=550, temperature=0.3)
        except (AIConfigurationError, Exception) as exc:
            reply = (
                f"OpenAI AI response is currently unavailable ({type(exc).__name__}). "
                f"You currently have {len(own_complaints)} complaint(s) on file. "
                "Open 'My Complaints' for full details and status history."
            )
    else:
        ai_configured = False
        if own_complaints:
            lines = [
                f"- **{c['complaint_code']}**: {c['title']} ({c['status']}, Priority: {c['priority']})"
                for c in own_complaints[:8]
            ]
            reply = (
                "OpenAI API key is not configured yet, so I am answering with your live PostgreSQL status summary:\n\n"
                + "\n".join(lines)
                + "\n\nTip: Use the Campus / Department / Hostel complaint forms to submit a new report. "
                "Leave the identity-sharing box unchecked to keep your identity protected."
            )
        else:
            reply = (
                "OpenAI API key is not configured yet. You have no submitted complaints on file. "
                "Use Campus Complaints, Department Complaints, or Hostel Complaints from the sidebar to submit one. "
                "Your identity remains protected unless you explicitly check the identity-sharing checkbox."
            )

    assistant_msg = ChatMessage(
        session_id=session.id,
        role="assistant",
        content=reply,
        tool_calls_audit=tool_audit,
    )
    db.add(assistant_msg)
    db.commit()
    db.refresh(user_msg)
    db.refresh(assistant_msg)
    return user_msg, assistant_msg, ai_configured


def run_admin_assistant_turn(
    db: Session,
    admin: User,
    session: ChatSession,
    user_text: str,
    ip_address: Optional[str] = None,
) -> tuple[ChatMessage, ChatMessage, bool]:
    user_msg = ChatMessage(session_id=session.id, role="user", content=user_text.strip())
    db.add(user_msg)
    db.flush()

    if session.title == "New Conversation":
        session.title = user_text.strip()[:70]

    # Execute authorized read-only MCP tools (never raw SQL, never protected identities)
    planned_calls = _select_admin_tools_for_query(user_text)
    tool_outputs: dict[str, Any] = {}
    tool_audit: list[dict[str, Any]] = []
    for tname, targs in planned_calls:
        out = execute_mcp_tool(db, admin, tname, targs, confirmed=False, ip_address=ip_address)
        tool_outputs[tname] = out
        tool_audit.append({"tool": tname, "arguments": targs, "access": "read"})

    history_rows = (
        db.query(ChatMessage)
        .filter(ChatMessage.session_id == session.id)
        .order_by(ChatMessage.created_at.desc())
        .limit(10)
        .all()
    )
    history_rows.reverse()

    ai_configured = settings.openai_configured
    if ai_configured:
        try:
            system_prompt = (
                "You are the CampusCare Admin AI Analytics Assistant.\n"
                "Answer ONLY using the verified, identity-redacted MCP tool results provided below.\n"
                "NEVER invent complaint counts, PRNs, or student names. "
                "Protected student identities are intentionally redacted.\n"
                "Note that write actions (assign, status change, close) must be executed via the confirmed MCP action controls or complaint detail page.\n\n"
                f"Authorized MCP Tool Results:\n{json.dumps(tool_outputs, indent=2)}"
            )
            msgs = [{"role": "system", "content": system_prompt}]
            for row in history_rows:
                msgs.append({"role": row.role, "content": row.content})
            reply = call_openai_chat(msgs, max_tokens=650, temperature=0.2)
        except (AIConfigurationError, Exception) as exc:
            reply = (
                f"OpenAI synthesis is currently unavailable ({type(exc).__name__}). "
                "Here are the verified MCP tool results:\n```json\n"
                + json.dumps(tool_outputs, indent=2)[:2000]
                + "\n```"
            )
    else:
        ai_configured = False
        reply = (
            "OpenAI API key is not configured yet, so here is the exact live data fetched via authorized CampusCare MCP tools:\n\n"
            + "```json\n"
            + json.dumps(tool_outputs, indent=2)[:2500]
            + "\n```"
        )

    assistant_msg = ChatMessage(
        session_id=session.id,
        role="assistant",
        content=reply,
        tool_calls_audit=tool_audit,
    )
    db.add(assistant_msg)
    db.commit()
    db.refresh(user_msg)
    db.refresh(assistant_msg)
    return user_msg, assistant_msg, ai_configured
