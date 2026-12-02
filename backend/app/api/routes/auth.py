"""Login, password changes, and current-user endpoints."""
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.core.deps import get_current_user, get_db
from app.core.security import create_access_token
from app.models import User
from app.schemas.auth import (
    AuthUser,
    ChangePasswordRequest,
    LoginRequest,
    LoginResponse,
    MessageResponse,
)
from app.services.auth import (
    AuthenticationFailed,
    PasswordChangeFailed,
    authenticate_user,
    change_user_password,
    public_user_data,
)

router = APIRouter(prefix="/api/auth", tags=["authentication"])


@router.post("/login", response_model=LoginResponse)
def login(request: LoginRequest, db: Session = Depends(get_db)) -> LoginResponse:
    """Authenticate using a USN/PNO and return a short-lived bearer token."""
    try:
        user = authenticate_user(db, request.login_id, request.password)
    except AuthenticationFailed:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid login ID or password.",
            headers={"WWW-Authenticate": "Bearer"},
        ) from None
    return LoginResponse(
        access_token=create_access_token(user.login_id),
        user=public_user_data(db, user),
    )


@router.post("/change-password", response_model=MessageResponse)
def change_password(
    request: ChangePasswordRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> MessageResponse:
    """Change the signed-in user's password and clear the forced-change flag."""
    try:
        change_user_password(db, user, request.current_password, request.new_password)
    except PasswordChangeFailed as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from None
    return MessageResponse(message="Password changed successfully.")


@router.get("/me", response_model=AuthUser)
def me(user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> AuthUser:
    """Return the latest role and department from the database."""
    return AuthUser(**public_user_data(db, user))
