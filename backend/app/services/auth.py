"""Authentication, lockout, and password-change business rules."""
from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.security import hash_password, verify_password
from app.models import Department, User
from app.models.base import utc_now

MAX_FAILED_ATTEMPTS = 5
LOCKOUT_DURATION = timedelta(minutes=15)


class AuthenticationFailed(Exception):
    """Generic failure for bad, inactive, or locked accounts."""


class PasswordChangeFailed(Exception):
    """A safe password-change validation failure."""


def _matches_password(password: str, password_hash: str) -> bool:
    """Verify input safely; oversized or malformed inputs act like a mismatch."""
    if len(password.encode("utf-8")) > 72:
        return False
    try:
        return verify_password(password, password_hash)
    except (ValueError, UnicodeError):
        return False


def authenticate_user(session: Session, login_id: str, password: str) -> User:
    """Authenticate one active user, applying the five-attempt lockout policy."""
    normalized_id = login_id.strip().upper()
    user = session.scalar(select(User).where(User.login_id == normalized_id))
    if user is None or not user.is_active:
        raise AuthenticationFailed

    now = utc_now()
    if user.locked_until is not None and user.locked_until > now:
        raise AuthenticationFailed
    if user.locked_until is not None and user.locked_until <= now:
        user.failed_attempts = 0
        user.locked_until = None

    if not _matches_password(password, user.password_hash):
        user.failed_attempts += 1
        if user.failed_attempts >= MAX_FAILED_ATTEMPTS:
            user.locked_until = now + LOCKOUT_DURATION
        session.commit()
        raise AuthenticationFailed

    user.failed_attempts = 0
    user.locked_until = None
    session.commit()
    return user


def public_user_data(session: Session, user: User) -> dict[str, object]:
    """Return the current database role and safe profile fields for a response."""
    department = session.get(Department, user.department_id) if user.department_id is not None else None
    return {
        "id": user.id,
        "name": user.name,
        "role": user.role,
        "department": department.code if department is not None else None,
        "must_change_password": user.must_change_password,
    }


def change_user_password(
    session: Session,
    user: User,
    current_password: str,
    new_password: str,
) -> None:
    """Verify the old password and replace it with a distinct strong password."""
    if not _matches_password(current_password, user.password_hash):
        raise PasswordChangeFailed("Current password is incorrect.")
    if _matches_password(new_password, user.password_hash):
        raise PasswordChangeFailed("New password must differ from the current password.")
    user.password_hash = hash_password(new_password)
    user.must_change_password = False
    user.failed_attempts = 0
    user.locked_until = None
    session.commit()
