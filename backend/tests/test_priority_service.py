"""Priority scoring, reassessment, override, and authority ordering tests."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.routes.complaints import router as complaint_router
from app.cli import app as cli_app
from app.core.deps import get_db
from app.core.security import create_access_token
from app.models import Complaint, Department, PriorityHistory, StaffProfile, User
from app.models.enums import AIStatus, ComplaintCategory, ComplaintStatus, Priority, UserRole
from app.services.access import visible_complaints_query
from app.services.priority_service import (
    assess_priority,
    calculate_priority,
    configured_priority,
    reassess_all,
)

NOW = datetime(2026, 11, 29, 12, 0, tzinfo=timezone.utc)


@pytest.fixture
def priority_client(db_session: Session):
    app = FastAPI()
    app.include_router(complaint_router)
    app.dependency_overrides[get_db] = lambda: db_session
    with TestClient(app, raise_server_exceptions=False) as client:
        yield client
    app.dependency_overrides.clear()


def seed_department(session: Session) -> Department:
    department = Department(code="CSE", name="Computer Science")
    session.add(department)
    session.flush()
    return department


def seed_user(session: Session, department_id: int | None, login: str, role: UserRole) -> User:
    user = User(
        login_id=login,
        name=f"User {login}",
        password_hash="test-hash",
        role=role,
        department_id=department_id,
        must_change_password=False,
    )
    session.add(user)
    session.flush()
    if role != UserRole.STUDENT:
        session.add(StaffProfile(user_id=user.id, pno=login))
        session.flush()
    return user


def make_complaint(
    session: Session,
    complainant: User,
    authority: User,
    *,
    code: str,
    seriousness: int | None,
    created_at: datetime,
    current: Priority = Priority.LOW,
    status: ComplaintStatus = ComplaintStatus.PENDING,
    ai_status: AIStatus = AIStatus.OK,
    withdrawn: bool = False,
    override_by: int | None = None,
) -> Complaint:
    complaint = Complaint(
        complaint_code=code,
        complainant_id=complainant.id,
        complainant_role=complainant.role,
        title=f"Complaint {code}",
        description="A sufficiently detailed complaint description for priority testing.",
        selected_category=ComplaintCategory.DEPARTMENT,
        department_id=complainant.department_id,
        assigned_authority_id=authority.id,
        status=status,
        seriousness=seriousness,
        seriousness_reason="Test assessment" if seriousness else None,
        ai_status=ai_status,
        ai_priority=Priority.MEDIUM,
        initial_priority=Priority.MEDIUM,
        current_priority=current,
        priority_score=0.0,
        priority_overridden_by=override_by,
        priority_override_reason="manual test override" if override_by else None,
        created_at=created_at,
        withdrawn_at=created_at if withdrawn else None,
    )
    session.add(complaint)
    session.flush()
    return complaint


def test_new_serious_complaint_outranks_older_minor_complaint(db_session):
    department = seed_department(db_session)
    complainant = seed_user(db_session, department.id, "S100", UserRole.STAFF)
    hod = seed_user(db_session, department.id, "H100", UserRole.HOD)
    old_minor = make_complaint(
        db_session,
        complainant,
        hod,
        code="CMP-2026-000101",
        seriousness=1,
        created_at=NOW - timedelta(days=30),
    )
    new_serious = make_complaint(
        db_session,
        complainant,
        hod,
        code="CMP-2026-000102",
        seriousness=5,
        created_at=NOW,
    )
    config = configured_priority()
    minor_score, minor_label = calculate_priority(1, old_minor.created_at, NOW, config)
    serious_score, serious_label = calculate_priority(5, new_serious.created_at, NOW, config)
    assert minor_score == 20 and minor_label == Priority.MEDIUM
    assert serious_score == 65 and serious_label == Priority.HIGH
    assess_priority(old_minor, initial=True, now=NOW, config=config)
    assess_priority(new_serious, initial=True, now=NOW, config=config)
    assert new_serious.current_priority == Priority.HIGH
    assert old_minor.current_priority == Priority.MEDIUM


def test_old_low_complaint_rises_with_time_and_reassessment_is_idempotent(db_session):
    department = seed_department(db_session)
    complainant = seed_user(db_session, department.id, "S100", UserRole.STAFF)
    hod = seed_user(db_session, department.id, "H100", UserRole.HOD)
    complaint = make_complaint(
        db_session,
        complainant,
        hod,
        code="CMP-2026-000201",
        seriousness=1,
        created_at=NOW,
    )
    assess_priority(complaint, initial=True, now=NOW)
    db_session.commit()
    assert complaint.current_priority == Priority.LOW

    future = NOW + timedelta(days=10)
    assert reassess_all(db_session, now=future) == 1
    db_session.refresh(complaint)
    assert complaint.current_priority == Priority.MEDIUM
    assert complaint.priority_score == 20
    assert complaint.last_assessed_at == future
    assert db_session.scalar(
        select(func.count(PriorityHistory.id)).where(PriorityHistory.complaint_id == complaint.id)
    ) == 1

    assert reassess_all(db_session, now=future) == 0
    assert db_session.scalar(
        select(func.count(PriorityHistory.id)).where(PriorityHistory.complaint_id == complaint.id)
    ) == 1


def test_resolved_and_withdrawn_complaints_never_reassess(db_session):
    department = seed_department(db_session)
    complainant = seed_user(db_session, department.id, "S100", UserRole.STAFF)
    hod = seed_user(db_session, department.id, "H100", UserRole.HOD)
    resolved = make_complaint(
        db_session,
        complainant,
        hod,
        code="CMP-2026-000301",
        seriousness=5,
        created_at=NOW - timedelta(days=30),
        status=ComplaintStatus.RESOLVED,
    )
    withdrawn = make_complaint(
        db_session,
        complainant,
        hod,
        code="CMP-2026-000302",
        seriousness=5,
        created_at=NOW - timedelta(days=30),
        withdrawn=True,
    )
    db_session.commit()
    assert reassess_all(db_session, now=NOW) == 0
    db_session.refresh(resolved)
    db_session.refresh(withdrawn)
    assert resolved.current_priority == withdrawn.current_priority == Priority.LOW
    assert resolved.last_assessed_at is withdrawn.last_assessed_at is None
    assert db_session.scalar(select(func.count(PriorityHistory.id))) == 0


def test_manual_override_is_preserved_and_ai_priority_remains_separate(db_session):
    department = seed_department(db_session)
    complainant = seed_user(db_session, department.id, "S100", UserRole.STAFF)
    hod = seed_user(db_session, department.id, "H100", UserRole.HOD)
    complaint = make_complaint(
        db_session,
        complainant,
        hod,
        code="CMP-2026-000401",
        seriousness=1,
        created_at=NOW,
        current=Priority.CRITICAL,
        override_by=hod.id,
    )
    complaint.ai_priority = Priority.LOW
    db_session.commit()
    assert reassess_all(db_session, now=NOW + timedelta(days=1)) == 0
    db_session.refresh(complaint)
    assert complaint.ai_priority == Priority.LOW
    assert complaint.current_priority == Priority.CRITICAL
    assert complaint.priority_overridden_by == hod.id
    assert complaint.priority_override_reason == "manual test override"


def test_failed_ai_initial_priority_defaults_to_medium(db_session):
    department = seed_department(db_session)
    complainant = seed_user(db_session, department.id, "S100", UserRole.STAFF)
    hod = seed_user(db_session, department.id, "H100", UserRole.HOD)
    complaint = make_complaint(
        db_session,
        complainant,
        hod,
        code="CMP-2026-000501",
        seriousness=None,
        created_at=NOW - timedelta(days=30),
        ai_status=AIStatus.FAILED,
    )
    assess_priority(complaint, initial=True, now=NOW)
    assert complaint.ai_priority == Priority.MEDIUM
    assert complaint.initial_priority == Priority.MEDIUM
    assert complaint.current_priority == Priority.MEDIUM
    assert complaint.priority_score == 0
    assert complaint.last_assessed_at == NOW


def test_authority_priority_override_requires_assignment_and_preserves_ai_fields(
    priority_client, db_session
):
    department = seed_department(db_session)
    complainant = seed_user(db_session, department.id, "S100", UserRole.STAFF)
    hod = seed_user(db_session, department.id, "H100", UserRole.HOD)
    other = seed_user(db_session, department.id, "S200", UserRole.STAFF)
    complaint = make_complaint(
        db_session,
        complainant,
        hod,
        code="CMP-2026-000601",
        seriousness=2,
        created_at=NOW,
        current=Priority.MEDIUM,
    )
    complaint.ai_priority = Priority.LOW
    complaint.initial_priority = Priority.LOW
    db_session.commit()
    client = priority_client

    denied = client.patch(
        f"/api/complaints/{complaint.id}/priority",
        headers={"Authorization": f"Bearer {create_access_token(other.login_id)}"},
        json={"priority": "CRITICAL", "reason": "Executive review requested"},
    )
    success = client.patch(
        f"/api/complaints/{complaint.id}/priority",
        headers={"Authorization": f"Bearer {create_access_token(hod.login_id)}"},
        json={"priority": "HIGH", "reason": "Significant lab disruption"},
    )
    assert denied.status_code == 404
    assert success.status_code == 200, success.text
    db_session.refresh(complaint)
    assert complaint.ai_priority == Priority.LOW
    assert complaint.initial_priority == Priority.LOW
    assert complaint.current_priority == Priority.HIGH
    assert complaint.priority_overridden_by == hod.id
    assert complaint.priority_override_reason == "Significant lab disruption"
    history = db_session.scalar(
        select(PriorityHistory).where(
            PriorityHistory.complaint_id == complaint.id,
            PriorityHistory.assessed_by == hod.id,
        )
    )
    assert history is not None and history.reason == "Significant lab disruption"


def test_authority_complaint_query_orders_priority_then_age(db_session):
    department = seed_department(db_session)
    complainant = seed_user(db_session, department.id, "S100", UserRole.STAFF)
    hod = seed_user(db_session, department.id, "H100", UserRole.HOD)
    low = make_complaint(db_session, complainant, hod, code="CMP-2026-000701", seriousness=1, created_at=NOW - timedelta(days=3), current=Priority.LOW)
    medium_older = make_complaint(db_session, complainant, hod, code="CMP-2026-000702", seriousness=2, created_at=NOW - timedelta(days=2), current=Priority.MEDIUM)
    medium_newer = make_complaint(db_session, complainant, hod, code="CMP-2026-000703", seriousness=2, created_at=NOW - timedelta(days=1), current=Priority.MEDIUM)
    critical = make_complaint(db_session, complainant, hod, code="CMP-2026-000704", seriousness=5, created_at=NOW, current=Priority.CRITICAL)
    db_session.commit()
    ordered = visible_complaints_query(db_session, hod).all()
    assert [row.id for row in ordered] == [critical.id, medium_older.id, medium_newer.id, low.id]


def test_cli_exposes_run_reassessment_without_running_it():
    from typer.testing import CliRunner

    result = CliRunner().invoke(cli_app, ["run-reassessment", "--help"])
    assert result.exit_code == 0
    assert "Retry failed AI classification" in result.output


def test_app_lifespan_starts_and_stops_reassessment_scheduler():
    from fastapi.testclient import TestClient

    from app.main import app

    with TestClient(app):
        scheduler = app.state.scheduler
        assert scheduler.running
        jobs = scheduler.get_jobs()
        assert len(jobs) == 1
        assert jobs[0].id == "priority-and-ai-reassessment"
    assert not scheduler.running
