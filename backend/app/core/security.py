"""Password hashing and token helpers; no credentials are logged."""
from datetime import datetime, timedelta, timezone

from jose import jwt
from jose.exceptions import JWTError
from passlib.context import CryptContext

from app.core.config import settings

_password_context = CryptContext(schemes=["bcrypt"], deprecated="auto")
_ALGORITHM = "HS256"


def hash_password(password: str) -> str:
    """Return a one-way bcrypt hash for a plaintext password."""
    return _password_context.hash(password)


def verify_password(password: str, password_hash: str) -> bool:
    """Check a password against its stored hash."""
    return _password_context.verify(password, password_hash)


def create_access_token(subject: str) -> str:
    """Create a signed access token for a normalized login ID."""
    expires = datetime.now(timezone.utc) + timedelta(minutes=settings.access_token_minutes)
    return jwt.encode({"sub": subject.upper(), "exp": expires}, settings.secret_key, algorithm=_ALGORITHM)


def decode_access_token(token: str) -> str:
    """Validate a bearer token and return its normalized login ID subject."""
    payload = jwt.decode(token, settings.secret_key, algorithms=[_ALGORITHM])
    subject = payload.get("sub")
    if not isinstance(subject, str) or not subject.strip():
        raise JWTError("Token subject is missing.")
    return subject.strip().upper()
