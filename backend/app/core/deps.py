"""Shared API dependencies."""
from collections.abc import Generator
from typing import Callable

from sqlalchemy import create_engine
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker
from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from jose.exceptions import JWTError

from app.core.config import normalize_database_url, settings
from app.core.security import decode_access_token
from app.models import User
from app.models.enums import UserRole

database_url = normalize_database_url(settings.database_url)
_connect_args = {"check_same_thread": False} if database_url.startswith("sqlite") else {}
engine = create_engine(database_url, connect_args=_connect_args, pool_pre_ping=True)
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)
_bearer = HTTPBearer(auto_error=False)


def get_db() -> Generator[Session, None, None]:
    """Yield a request-scoped database session."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def get_current_user(
    request: Request,
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer),
    db: Session = Depends(get_db),
) -> User:
    """Resolve a bearer token to the current active database user and role."""
    unauthorized = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Authentication required.",
        headers={"WWW-Authenticate": "Bearer"},
    )
    if credentials is None:
        raise unauthorized
    try:
        login_id = decode_access_token(credentials.credentials)
    except JWTError:
        raise unauthorized from None
    user = db.scalar(select(User).where(User.login_id == login_id))
    if user is None or not user.is_active:
        raise unauthorized
    if user.must_change_password and request.url.path not in {
        "/api/auth/me",
        "/api/auth/change-password",
    }:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Password change required before using this resource.",
        )
    return user


def require_roles(*roles: UserRole | str) -> Callable[..., User]:
    """Build a dependency requiring a current role, with Proctor inheriting Staff."""
    allowed = {role.value if isinstance(role, UserRole) else str(role).upper() for role in roles}

    def role_guard(user: User = Depends(get_current_user)) -> User:
        if user.must_change_password:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Password change required before using this resource.",
            )
        role = user.role.value
        role_matches = role in allowed or (role == UserRole.PROCTOR.value and UserRole.STAFF.value in allowed)
        if not role_matches:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Insufficient role.")
        return user

    return role_guard
