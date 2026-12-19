from fastapi import APIRouter

from app.api import admin, ai, auth, complaints, mcp_api, meta, notifications, staff, student

api_router = APIRouter()
api_router.include_router(meta.router)
api_router.include_router(auth.router)
api_router.include_router(student.router)
api_router.include_router(complaints.router)
api_router.include_router(admin.router)
api_router.include_router(staff.router)
api_router.include_router(ai.router)
api_router.include_router(mcp_api.router)
api_router.include_router(notifications.router)
