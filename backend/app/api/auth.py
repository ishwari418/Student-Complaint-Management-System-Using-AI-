from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.database import get_db
from app.core.dependencies import get_client_ip, get_current_user
from app.core.security import hash_password, verify_password
from app.middleware.rate_limit import client_rate_limit
from app.models import Hostel, User
from app.schemas.auth import (
    ChangePasswordRequest,
    ForgotPasswordRequest,
    LoginRequest,
    ProfileUpdateRequest,
    RegisterResponse,
    ResetPasswordRequest,
    StudentRegisterRequest,
    TokenResponse,
    UserProfileResponse,
    VerifyEmailRequest,
)
from app.schemas.common import MessageResponse
from app.services.audit_service import log_audit_event
from app.services.auth_service import (
    authenticate_user,
    build_user_profile,
    create_password_reset_token,
    register_student,
    reset_password_with_token,
    revoke_refresh_token,
    rotate_refresh_token,
    verify_email_token,
)

settings = get_settings()
router = APIRouter(prefix="/auth", tags=["Authentication"])


def _set_auth_cookies(response: Response, access_token: str, refresh_token: str) -> None:
    response.set_cookie(
        key="cc_access_token",
        value=access_token,
        httponly=True,
        secure=settings.COOKIE_SECURE,
        samesite=settings.COOKIE_SAMESITE,
        max_age=settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60,
        path="/",
    )
    response.set_cookie(
        key="cc_refresh_token",
        value=refresh_token,
        httponly=True,
        secure=settings.COOKIE_SECURE,
        samesite=settings.COOKIE_SAMESITE,
        max_age=settings.REFRESH_TOKEN_EXPIRE_DAYS * 86400,
        path="/api/auth",
    )


def _clear_auth_cookies(response: Response) -> None:
    response.delete_cookie("cc_access_token", path="/")
    response.delete_cookie("cc_refresh_token", path="/api/auth")


@router.post("/register", response_model=RegisterResponse, status_code=status.HTTP_201_CREATED)
def student_register(
    payload: StudentRegisterRequest,
    request: Request,
    db: Session = Depends(get_db),
):
    client_rate_limit(request, "register", settings.RATE_LIMIT_REGISTER_PER_MINUTE)
    user, dev_token = register_student(db, payload, ip_address=get_client_ip(request))
    return RegisterResponse(
        message="Account created successfully."
        + (" Please verify your college email before logging in." if settings.REQUIRE_EMAIL_VERIFICATION else " You can now log in."),
        email=user.email,
        requires_email_verification=settings.REQUIRE_EMAIL_VERIFICATION,
        is_roster_verified=user.is_roster_verified,
        verification_token_dev=dev_token,
    )


@router.post("/login", response_model=TokenResponse)
def login(
    payload: LoginRequest,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
):
    client_rate_limit(request, "login", settings.RATE_LIMIT_LOGIN_PER_MINUTE)
    user, access_token, refresh_token = authenticate_user(
        db, payload.email, payload.password, ip_address=get_client_ip(request)
    )
    _set_auth_cookies(response, access_token, refresh_token)
    return TokenResponse(
        access_token=access_token,
        expires_in=settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60,
        user=build_user_profile(user),
    )


@router.post("/refresh", response_model=TokenResponse)
def refresh_session(
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
):
    raw_refresh = request.cookies.get("cc_refresh_token")
    if not raw_refresh:
        raise HTTPException(status_code=401, detail="No refresh session found.")
    user, new_access, new_refresh = rotate_refresh_token(db, raw_refresh)
    _set_auth_cookies(response, new_access, new_refresh)
    return TokenResponse(
        access_token=new_access,
        expires_in=settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60,
        user=build_user_profile(user),
    )


@router.post("/logout", response_model=MessageResponse)
def logout(request: Request, response: Response, db: Session = Depends(get_db)):
    raw_refresh = request.cookies.get("cc_refresh_token")
    revoke_refresh_token(db, raw_refresh)
    _clear_auth_cookies(response)
    return MessageResponse(message="Logged out successfully.")


@router.get("/me", response_model=UserProfileResponse)
def get_me(current_user: User = Depends(get_current_user)):
    return build_user_profile(current_user)


@router.patch("/me", response_model=UserProfileResponse)
def update_my_profile(
    payload: ProfileUpdateRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if payload.full_name is not None:
        current_user.full_name = payload.full_name.strip()
    if payload.phone_number is not None:
        current_user.phone_number = payload.phone_number.strip() or None
    if current_user.role.name == "student":
        if payload.academic_year is not None:
            current_user.academic_year = payload.academic_year.strip()
        if payload.semester is not None:
            current_user.semester = payload.semester.strip()
        if payload.division is not None:
            current_user.division = payload.division.strip().upper()
        if payload.is_hostel_resident is not None:
            current_user.is_hostel_resident = payload.is_hostel_resident
            if not payload.is_hostel_resident:
                current_user.hostel_id = None
        if payload.hostel_id is not None and current_user.is_hostel_resident:
            hostel = db.query(Hostel).filter(Hostel.id == payload.hostel_id).first()
            if not hostel:
                raise HTTPException(status_code=400, detail="Hostel not found.")
            current_user.hostel_id = hostel.id
        if payload.room_number is not None:
            current_user.room_number = payload.room_number.strip() or None

    db.commit()
    db.refresh(current_user)
    return build_user_profile(current_user)


@router.post("/change-password", response_model=MessageResponse)
def change_password(
    payload: ChangePasswordRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if not verify_password(payload.current_password, current_user.password_hash):
        raise HTTPException(status_code=400, detail="Current password is incorrect.")
    if len(payload.new_password) < 8:
        raise HTTPException(status_code=400, detail="New password must be at least 8 characters.")
    current_user.password_hash = hash_password(payload.new_password)
    log_audit_event(db, action="PASSWORD_CHANGED", actor=current_user, entity_type="user", entity_id=current_user.id)
    db.commit()
    return MessageResponse(message="Password updated successfully.")


@router.post("/verify-email", response_model=MessageResponse)
def verify_email(payload: VerifyEmailRequest, db: Session = Depends(get_db)):
    verify_email_token(db, payload.token)
    return MessageResponse(message="Email verified successfully. You can now sign in.")


@router.post("/forgot-password")
def forgot_password(
    payload: ForgotPasswordRequest,
    request: Request,
    db: Session = Depends(get_db),
):
    client_rate_limit(request, "forgot_password", 5)
    dev_token = create_password_reset_token(db, payload.email)
    resp = {
        "message": "If an active account matches that email, a password reset link has been sent."
    }
    if dev_token and not settings.is_production:
        resp["reset_token_dev"] = dev_token
    return resp


@router.post("/reset-password", response_model=MessageResponse)
def reset_password(payload: ResetPasswordRequest, db: Session = Depends(get_db)):
    reset_password_with_token(db, payload.token, payload.new_password)
    return MessageResponse(message="Password reset successfully. Please log in with your new password.")
