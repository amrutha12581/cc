"""Request and response schemas for account authentication."""
from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.models.enums import UserRole


class LoginRequest(BaseModel):
    """Login credentials using a USN or PNO as the login ID."""

    login_id: str = Field(min_length=1, max_length=128)
    password: str = Field(min_length=1, max_length=256)


class ChangePasswordRequest(BaseModel):
    """Current and replacement password for a signed-in user."""

    current_password: str = Field(min_length=1, max_length=256)
    new_password: str = Field(min_length=8, max_length=128)

    @field_validator("new_password")
    @classmethod
    def check_basic_strength(cls, value: str) -> str:
        """Require at least one letter and one digit in addition to length."""
        if not any(char.isalpha() for char in value) or not any(char.isdigit() for char in value):
            raise ValueError("New password must contain at least one letter and one number.")
        if len(value.encode("utf-8")) > 72:
            raise ValueError("New password must be no more than 72 UTF-8 bytes.")
        return value


class AuthUser(BaseModel):
    """Safe public account fields; never includes password hashes."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    role: UserRole
    department: str | None
    must_change_password: bool


class LoginResponse(BaseModel):
    """Bearer token and current account details returned after login."""

    access_token: str
    token_type: str = "bearer"
    user: AuthUser


class MessageResponse(BaseModel):
    """Simple result for a successful password change."""

    message: str
