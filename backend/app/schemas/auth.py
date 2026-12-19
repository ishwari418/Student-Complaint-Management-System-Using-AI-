import uuid
from datetime import datetime
from typing import List, Optional

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator


class StudentRegisterRequest(BaseModel):
    full_name: str = Field(..., min_length=2, max_length=150)
    prn: str = Field(..., min_length=3, max_length=64)
    email: EmailStr
    password: str = Field(..., min_length=8, max_length=128)
    department_id: uuid.UUID
    course_id: uuid.UUID
    academic_year: str = Field(..., min_length=1, max_length=32)
    semester: str = Field(..., min_length=1, max_length=32)
    division: str = Field(..., min_length=1, max_length=50)
    is_hostel_resident: bool = False
    hostel_id: Optional[uuid.UUID] = None
    room_number: Optional[str] = Field(default=None, max_length=32)
    phone_number: Optional[str] = Field(default=None, max_length=32)

    @field_validator("prn")
    @classmethod
    def normalize_prn(cls, v: str) -> str:
        return v.strip().upper()

    @field_validator("email")
    @classmethod
    def normalize_email(cls, v: EmailStr) -> str:
        return str(v).strip().lower()

    @field_validator("password")
    @classmethod
    def validate_password_strength(cls, v: str) -> str:
        if not any(c.isupper() for c in v):
            raise ValueError("Password must include at least one uppercase letter.")
        if not any(c.islower() for c in v):
            raise ValueError("Password must include at least one lowercase letter.")
        if not any(c.isdigit() for c in v):
            raise ValueError("Password must include at least one digit.")
        return v


class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(..., min_length=1, max_length=128)

    @field_validator("email")
    @classmethod
    def normalize_email(cls, v: EmailStr) -> str:
        return str(v).strip().lower()


class VerifyEmailRequest(BaseModel):
    token: str = Field(..., min_length=10, max_length=256)


class ForgotPasswordRequest(BaseModel):
    email: EmailStr

    @field_validator("email")
    @classmethod
    def normalize_email(cls, v: EmailStr) -> str:
        return str(v).strip().lower()


class ResetPasswordRequest(BaseModel):
    token: str = Field(..., min_length=10, max_length=256)
    new_password: str = Field(..., min_length=8, max_length=128)

    @field_validator("new_password")
    @classmethod
    def validate_password_strength(cls, v: str) -> str:
        if not any(c.isupper() for c in v) or not any(c.islower() for c in v) or not any(c.isdigit() for c in v):
            raise ValueError("Password must include uppercase, lowercase, and a digit.")
        return v


class ChangePasswordRequest(BaseModel):
    current_password: str
    new_password: str = Field(..., min_length=8, max_length=128)


class ProfileUpdateRequest(BaseModel):
    full_name: Optional[str] = Field(default=None, min_length=2, max_length=150)
    phone_number: Optional[str] = Field(default=None, max_length=32)
    academic_year: Optional[str] = Field(default=None, max_length=32)
    semester: Optional[str] = Field(default=None, max_length=32)
    division: Optional[str] = Field(default=None, max_length=50)
    is_hostel_resident: Optional[bool] = None
    hostel_id: Optional[uuid.UUID] = None
    room_number: Optional[str] = Field(default=None, max_length=32)


class DepartmentBrief(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    name: str
    code: str


class CourseBrief(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    name: str
    code: str


class HostelBrief(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    name: str
    code: str


class UserProfileResponse(BaseModel):
    id: uuid.UUID
    role: str
    full_name: str
    email: str
    phone_number: Optional[str] = None
    prn: Optional[str] = None
    department: Optional[DepartmentBrief] = None
    course: Optional[CourseBrief] = None
    academic_year: Optional[str] = None
    semester: Optional[str] = None
    division: Optional[str] = None
    is_hostel_resident: bool = False
    hostel: Optional[HostelBrief] = None
    room_number: Optional[str] = None
    is_email_verified: bool = False
    is_roster_verified: bool = False
    is_super_admin: bool = False
    can_view_confidential: bool = False
    can_view_disclosed_identity: bool = False
    staff_departments: List[DepartmentBrief] = []
    last_login_at: Optional[datetime] = None
    created_at: datetime


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in: int
    user: UserProfileResponse


class RegisterResponse(BaseModel):
    message: str
    email: str
    requires_email_verification: bool
    is_roster_verified: bool
    verification_token_dev: Optional[str] = None  # Only returned in development when SMTP is unset
