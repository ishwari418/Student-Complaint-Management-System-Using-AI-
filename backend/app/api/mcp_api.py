from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.dependencies import get_client_ip, get_current_user
from app.mcp.tools import MCPToolError, TOOL_REGISTRY_METADATA, execute_mcp_tool
from app.models import User
from app.schemas.ai import MCPToolExecuteRequest

router = APIRouter(prefix="/mcp", tags=["MCP Tools (Authenticated)"])


@router.get("/tools")
def list_authorized_mcp_tools(current_user: User = Depends(get_current_user)):
    role = current_user.role.name
    return {
        "tools": [t for t in TOOL_REGISTRY_METADATA if role in t["roles"]],
    }


@router.post("/execute")
def execute_mcp_tool_endpoint(
    payload: MCPToolExecuteRequest,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    try:
        result = execute_mcp_tool(
            db=db,
            user=current_user,
            tool_name=payload.tool_name,
            arguments=payload.arguments,
            confirmed=payload.confirmed,
            ip_address=get_client_ip(request),
        )
        return {"tool_name": payload.tool_name, "result": result}
    except MCPToolError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message)
