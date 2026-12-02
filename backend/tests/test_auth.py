"""API and service tests for login, password changes, JWTs, and live role guards."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest
from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient
from jose import jwt
from sqlalchemy.orm import Session

from app.api.routes.auth import router as auth_router
from app.core.config import settings
from app.core.deps import get_db, require_roles
from app.core.security import hash_password
from app.models import Department, User
from app.models.enums import UserRole
from app.services.credentials import new_credential


@pytest.fixture
def auth_client(db_session: Session):
    """Build an isolated API that shares only the fresh test session."""
    test_app = FastAPI()
    test_app.include_router(auth_router)

    @test_app.get("/test/staff")
    def staff_only(user: User = Depends(require_roles(UserRole.STAFF))):
        return {"id": user.id, "role": user.role.value}

    @test_app.get("/test/hod")
    def hod_only(user: User = Depends(require_roles(UserRole.HOD))):
        return {"id": user.id, "role": user.role.value}

    def override_db():
        yield db_session

    test_app.dependency_overrides[get_db] = override_db
    with TestClient(test_app) as client:
        yield client
    test_app.dependency_overrides.clear()


def make_user(
    session: Session,
    login_id: str = "1CS0001",
    role: UserRole = UserRole.STUDENT,
    *,
    password: str = "OldPass123",
    active: bool = True,
    must_change: bool = False,
) -> User:
    """Insert a user and department into the isolated test database."""
    department = session.query(Department).filter_by(code="CSE").one_or_none()
    if department is None:
        department = Department(code="CSE", name="Computer Science")
        session.add(department)
        session.flush()
    user = User(
        login_id=login_id,
        name=f"Name {login_id}",
        password_hash=hash_password(password),
        role=role,
        department_id=None if role == UserRole.PRINCIPAL else department.id,
        is_active=active,
        must_change_password=must_change,
    )
    session.add(user)
    session.commit()
    return user


def test_login_success_normalizes_login_id_and_me_uses_database(auth_client, db_session):
    user = make_user(db_session)
    response = auth_client.post("/api/auth/login", json={"login_id": "  1cs0001 ", "password": "OldPass123"})
    assert response.status_code == 200
    body = response.json()
    assert body["token_type"] == "bearer"
    assert body["user"] == {
        "id": user.id,
        "name": user.name,
        "role": "STUDENT",
        "department": "CSE",
        "must_change_password": False,
    }
    me = auth_client.get("/api/auth/me", headers={"Authorization": f"Bearer {body['access_token']}"})
    assert me.status_code == 200
    assert me.json()["role"] == "STUDENT"


def test_login_failures_are_generic_and_inactive_users_are_denied(auth_client, db_session):
    make_user(db_session, login_id="ACTIVE1")
    make_user(db_session, login_id="OFFLINE1", active=False)
    wrong = auth_client.post("/api/auth/login", json={"login_id": "ACTIVE1", "password": "bad"})
    missing = auth_client.post("/api/auth/login", json={"login_id": "unknown", "password": "bad"})
    inactive = auth_client.post("/api/auth/login", json={"login_id": "OFFLINE1", "password": "OldPass123"})
    assert wrong.status_code == missing.status_code == inactive.status_code == 401
    assert wrong.json() == missing.json() == inactive.json()


def test_fifth_failed_attempt_locks_for_fifteen_minutes(auth_client, db_session):
    user = make_user(db_session, login_id="LOCK001")
    for _ in range(5):
        response = auth_client.post("/api/auth/login", json={"login_id": "LOCK001", "password": "bad"})
        assert response.status_code == 401
        assert response.json()["detail"] == "Invalid login ID or password."
    db_session.refresh(user)
    assert user.failed_attempts == 5
    assert user.locked_until is not None
    assert user.locked_until >= datetime.now(timezone.utc) + timedelta(minutes=14)
    still_locked = auth_client.post("/api/auth/login", json={"login_id": "LOCK001", "password": "OldPass123"})
    assert still_locked.status_code == 401
    assert still_locked.json()["detail"] == "Invalid login ID or password."


def test_invalid_and_expired_bearer_tokens_return_401(auth_client, db_session):
    make_user(db_session)
    invalid = auth_client.get("/api/auth/me", headers={"Authorization": "Bearer not-a-jwt"})
    expired_token = jwt.encode(
        {"sub": "1CS0001", "exp": datetime.now(timezone.utc) - timedelta(minutes=1)},
        settings.secret_key,
        algorithm="HS256",
    )
    expired = auth_client.get("/api/auth/me", headers={"Authorization": f"Bearer {expired_token}"})
    assert invalid.status_code == expired.status_code == 401


def test_proctor_passes_staff_guard_and_student_does_not(auth_client, db_session):
    proctor = make_user(db_session, login_id="PROCTOR1", role=UserRole.PROCTOR)
    student = make_user(db_session, login_id="STUDENT1", role=UserRole.STUDENT)
    proctor_token = auth_client.post("/api/auth/login", json={"login_id": proctor.login_id, "password": "OldPass123"}).json()["access_token"]
    student_token = auth_client.post("/api/auth/login", json={"login_id": student.login_id, "password": "OldPass123"}).json()["access_token"]
    assert auth_client.get("/test/staff", headers={"Authorization": f"Bearer {proctor_token}"}).status_code == 200
    denied = auth_client.get("/test/staff", headers={"Authorization": f"Bearer {student_token}"})
    assert denied.status_code == 403


def test_demoted_hod_loses_guard_access_with_existing_token(auth_client, db_session):
    hod = make_user(db_session, login_id="HOD0001", role=UserRole.HOD)
    token = auth_client.post("/api/auth/login", json={"login_id": hod.login_id, "password": "OldPass123"}).json()["access_token"]
    hod.role = UserRole.STAFF
    db_session.commit()
    denied = auth_client.get("/test/hod", headers={"Authorization": f"Bearer {token}"})
    assert denied.status_code == 403
    me = auth_client.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert me.status_code == 200
    assert me.json()["role"] == "STAFF"


def test_generated_first_password_forces_change_then_allows_staff_access(auth_client, db_session):
    credential, password_hash = new_credential("TEACH001", "Sample Teacher", "STAFF", "CSE")
    department = Department(code="CSE", name="Computer Science")
    db_session.add(department)
    db_session.flush()
    user = User(
        login_id=credential.login_id,
        name=credential.name,
        password_hash=password_hash,
        role=UserRole.STAFF,
        department_id=department.id,
        must_change_password=True,
    )
    db_session.add(user)
    db_session.commit()

    login = auth_client.post("/api/auth/login", json={"login_id": "teach001", "password": credential.password})
    assert login.status_code == 200
    token = login.json()["access_token"]
    assert login.json()["user"]["must_change_password"] is True
    headers = {"Authorization": f"Bearer {token}"}
    assert auth_client.get("/api/auth/me", headers=headers).status_code == 200
    assert auth_client.get("/test/staff", headers=headers).status_code == 403

    same = auth_client.post("/api/auth/change-password", headers=headers, json={"current_password": credential.password, "new_password": credential.password})
    assert same.status_code == 400
    weak = auth_client.post("/api/auth/change-password", headers=headers, json={"current_password": credential.password, "new_password": "allletters"})
    assert weak.status_code == 422
    changed = auth_client.post("/api/auth/change-password", headers=headers, json={"current_password": credential.password, "new_password": "ChangedPass456"})
    assert changed.status_code == 200
    assert auth_client.get("/test/staff", headers=headers).status_code == 200
    assert auth_client.post("/api/auth/login", json={"login_id": "TEACH001", "password": "ChangedPass456"}).status_code == 200
    assert auth_client.post("/api/auth/login", json={"login_id": "TEACH001", "password": credential.password}).status_code == 401
