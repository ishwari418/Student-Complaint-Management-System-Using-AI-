"""
CampusCare Embedded MCP Server (Model Context Protocol SDK).

Exposes the 10 controlled CampusCare tools over MCP without requiring
a separate always-on server process on AWS. Every invocation requires
an authenticated actor user ID (never exposes unauthenticated DB access).
"""

import uuid
from typing import Any, Optional

from sqlalchemy.orm import Session, joinedload

from app.core.database import SessionLocal
from app.mcp.tools import MCPToolError, execute_mcp_tool
from app.models import StaffDepartment, User

try:
    from mcp.server.fastmcp import FastMCP

    mcp_server = FastMCP("CampusCare MCP Server")
except Exception:
    mcp_server = None


def _run_for_user(
    actor_user_id: str,
    tool_name: str,
    arguments: dict[str, Any],
    confirmed: bool = False,
) -> dict[str, Any]:
    db: Session = SessionLocal()
    try:
        uid = uuid.UUID(actor_user_id)
        user = (
            db.query(User)
            .options(joinedload(User.role), joinedload(User.staff_departments))
            .filter(User.id == uid, User.is_active.is_(True))
            .first()
        )
        if not user:
            return {"error": "Authenticated user not found or inactive."}
        return execute_mcp_tool(db, user, tool_name, arguments, confirmed=confirmed)
    except MCPToolError as exc:
        return {"error": exc.message, "status_code": exc.status_code}
    except Exception:
        return {"error": "Tool execution failed safely."}
    finally:
        db.close()


if mcp_server is not None:

    @mcp_server.tool()
    def get_today_complaints(actor_user_id: str) -> dict[str, Any]:
        """Get authorized complaints submitted today (protected identities redacted)."""
        return _run_for_user(actor_user_id, "get_today_complaints", {})

    @mcp_server.tool()
    def get_complaint_details(actor_user_id: str, complaint_identifier: str) -> dict[str, Any]:
        """Get redacted details for an authorized complaint by UUID or CC-YYYY-NNNNNN."""
        return _run_for_user(
            actor_user_id, "get_complaint_details", {"complaint_identifier": complaint_identifier}
        )

    @mcp_server.tool()
    def get_urgent_complaints(actor_user_id: str, limit: int = 20) -> dict[str, Any]:
        """Get active Critical and High priority complaints."""
        return _run_for_user(actor_user_id, "get_urgent_complaints", {"limit": limit})

    @mcp_server.tool()
    def get_overdue_complaints(actor_user_id: str, days: int = 7) -> dict[str, Any]:
        """Get active complaints pending longer than the specified number of days."""
        return _run_for_user(actor_user_id, "get_overdue_complaints", {"days": days})

    @mcp_server.tool()
    def get_department_statistics(actor_user_id: str) -> dict[str, Any]:
        """Get department-wise complaint counts, pending workload, and resolution statistics."""
        return _run_for_user(actor_user_id, "get_department_statistics", {})

    @mcp_server.tool()
    def search_similar_complaints(actor_user_id: str, complaint_identifier: str, top_k: int = 5) -> dict[str, Any]:
        """Find potentially similar complaints for incident linking without merging records."""
        return _run_for_user(
            actor_user_id,
            "search_similar_complaints",
            {"complaint_identifier": complaint_identifier, "top_k": top_k},
        )

    @mcp_server.tool()
    def get_monthly_complaint_summary(actor_user_id: str, months: int = 6) -> dict[str, Any]:
        """Get monthly complaint volume and resolution trends."""
        return _run_for_user(actor_user_id, "get_monthly_complaint_summary", {"months": months})

    @mcp_server.tool()
    def assign_complaint(
        actor_user_id: str,
        complaint_identifier: str,
        department_id: Optional[str] = None,
        staff_user_id: Optional[str] = None,
        remarks: Optional[str] = None,
        confirmed: bool = False,
    ) -> dict[str, Any]:
        """Assign a complaint to a department or staff member. Requires confirmed=True."""
        return _run_for_user(
            actor_user_id,
            "assign_complaint",
            {
                "complaint_identifier": complaint_identifier,
                "department_id": department_id,
                "staff_user_id": staff_user_id,
                "remarks": remarks,
            },
            confirmed=confirmed,
        )

    @mcp_server.tool()
    def update_complaint_status(
        actor_user_id: str,
        complaint_identifier: str,
        new_status: str,
        remarks: Optional[str] = None,
        confirmed: bool = False,
    ) -> dict[str, Any]:
        """Update a complaint's workflow status. Requires confirmed=True."""
        return _run_for_user(
            actor_user_id,
            "update_complaint_status",
            {"complaint_identifier": complaint_identifier, "new_status": new_status, "remarks": remarks},
            confirmed=confirmed,
        )

    @mcp_server.tool()
    def add_admin_remarks(
        actor_user_id: str,
        complaint_identifier: str,
        body: str,
        visibility: str = "internal_admin",
        confirmed: bool = False,
    ) -> dict[str, Any]:
        """Add an admin remark to a complaint. Requires confirmed=True."""
        return _run_for_user(
            actor_user_id,
            "add_admin_remarks",
            {"complaint_identifier": complaint_identifier, "body": body, "visibility": visibility},
            confirmed=confirmed,
        )


if __name__ == "__main__":
    if mcp_server is None:
        raise SystemExit("Install the 'mcp' package to run the CampusCare MCP stdio server.")
    mcp_server.run()
