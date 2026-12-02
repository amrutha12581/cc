"""Proctor roster API and concurrency coverage using fresh databases."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from threading import Barrier

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.routes.proctor import router as proctor_router
from app.core.deps import get_db
from app.core.security import create_access_token
from app.models import (
    Complaint,
    Department,
    ProctorAssignment,
    StaffProfile,
    StatusHistory,
    StudentProfile,
    User,
)
from app.models.enums import AIStatus, ComplaintCategory, ComplaintStatus, Priority, UserRole
from app.services.proctor_service import (
    StudentAlreadyAssigned,
    add_student as assign_student,
)


@pytest.fixture
def proctor_client(db_session: Session):
    test_app = FastAPI()
    test_app.include_router(proctor_router)

    def override_db():
        yield db_session

    test_app.dependency_overrides[get_db] = override_db
    with TestClient(test_app) as client:
        yield client
    test_app.dependency_overrides.clear()


def add_department(session: Session, code: str) -> Department:
    department = Department(code=code, name=f"Department {code}")
    session.add(department)
    session.flush()
    return department


def add_proctor(session: Session, department_id: int, pno: str, role: UserRole = UserRole.PROCTOR) -> User:
    proctor = User(
        login_id=pno,
        name=f"Proctor {pno}",
        password_hash="test-hash",
        role=role,
        department_id=department_id,
        must_change_password=False,
    )
    session.add(proctor)
    session.flush()
    session.add(StaffProfile(user_id=proctor.id, pno=pno))
    session.flush()
    return proctor


def add_student(session: Session, department_id: int, usn: str) -> tuple[User, StudentProfile]:
    student = User(
        login_id=usn,
        name=f"Student {usn}",
        password_hash="test-hash",
        role=UserRole.STUDENT,
        department_id=department_id,
        must_change_password=False,
    )
    session.add(student)
    session.flush()
    profile = StudentProfile(user_id=student.id, usn=usn, current_proctor_id=None)
    session.add(profile)
    session.flush()
    return student, profile


def headers(user: User) -> dict[str, str]:
    return {"Authorization": f"Bearer {create_access_token(user.login_id)}"}


def test_add_student_syncs_profile_and_lists_searchable_roster(proctor_client, db_session):
    department = add_department(db_session, "CSE")
    proctor = add_proctor(db_session, department.id, "P100")
    student, profile = add_student(db_session, department.id, "1CS00100")
    db_session.commit()

    added = proctor_client.post(
        "/api/proctor/students", headers=headers(proctor), json={"usn": " 1cs00100 "}
    )
    assert added.status_code == 201
    assert added.json() == {"usn": "1CS00100", "name": student.name}
    db_session.refresh(profile)
    assert profile.current_proctor_id == proctor.id
    assignment = db_session.scalar(
        select(ProctorAssignment).where(ProctorAssignment.student_id == student.id)
    )
    assert assignment is not None and assignment.is_active

    listed = proctor_client.get("/api/proctor/students?q=1cs00", headers=headers(proctor))
    assert listed.status_code == 200
    assert listed.json() == [{"usn": "1CS00100", "name": student.name}]
    searched = proctor_client.get("/api/proctor/students/search?q=Student", headers=headers(proctor))
    assert searched.status_code == 200
    assert searched.json() == [
        {"usn": "1CS00100", "name": student.name, "already_assigned": True}
    ]


def test_duplicate_and_other_proctor_assignments_return_conflict(proctor_client, db_session):
    department = add_department(db_session, "CSE")
    first = add_proctor(db_session, department.id, "P100")
    second = add_proctor(db_session, department.id, "P200")
    add_student(db_session, department.id, "1CS00200")
    db_session.commit()

    assert proctor_client.post(
        "/api/proctor/students", headers=headers(first), json={"usn": "1CS00200"}
    ).status_code == 201
    duplicate = proctor_client.post(
        "/api/proctor/students", headers=headers(first), json={"usn": "1CS00200"}
    )
    already_elsewhere = proctor_client.post(
        "/api/proctor/students", headers=headers(second), json={"usn": "1CS00200"}
    )
    assert duplicate.status_code == already_elsewhere.status_code == 409
    assert "already has an active Proctor assignment" in duplicate.json()["detail"]
    search = proctor_client.get(
        "/api/proctor/students/search?q=1CS00200", headers=headers(second)
    )
    assert search.json() == [
        {"usn": "1CS00200", "name": "Student 1CS00200", "already_assigned": True}
    ]
    assert "proctor" not in str(search.json()).casefold()


def test_student_from_another_department_cannot_be_added_or_searched(proctor_client, db_session):
    cse = add_department(db_session, "CSE")
    ece = add_department(db_session, "ECE")
    proctor = add_proctor(db_session, cse.id, "P100")
    add_student(db_session, ece.id, "1EC00100")
    db_session.commit()

    added = proctor_client.post(
        "/api/proctor/students", headers=headers(proctor), json={"usn": "1EC00100"}
    )
    searched = proctor_client.get(
        "/api/proctor/students/search?q=1EC00100", headers=headers(proctor)
    )
    assert added.status_code == 403
    assert searched.json() == []


def test_removal_ends_only_owned_assignment_and_preserves_complaint_history(proctor_client, db_session):
    department = add_department(db_session, "CSE")
    proctor = add_proctor(db_session, department.id, "P100")
    student, profile = add_student(db_session, department.id, "1CS00300")
    profile.current_proctor_id = proctor.id
    assignment = ProctorAssignment(
        proctor_id=proctor.id,
        student_id=student.id,
        start_date=datetime(2026, 1, 1, tzinfo=timezone.utc),
        is_active=True,
    )
    db_session.add(assignment)
    db_session.flush()
    complaint = Complaint(
        complaint_code="CMP-2026-000031",
        complainant_id=student.id,
        complainant_role=UserRole.STUDENT,
        title="Lab access",
        description="Cannot access the lab.",
        selected_category=ComplaintCategory.ACADEMIC,
        department_id=department.id,
        assigned_authority_id=proctor.id,
        status=ComplaintStatus.PENDING,
        ai_status=AIStatus.PENDING,
        ai_priority=Priority.MEDIUM,
        initial_priority=Priority.MEDIUM,
        current_priority=Priority.MEDIUM,
        priority_score=0.0,
    )
    db_session.add(complaint)
    db_session.flush()
    history = StatusHistory(
        complaint_id=complaint.id,
        changed_by=proctor.id,
        new_status=ComplaintStatus.PENDING,
        note="Initial status",
    )
    db_session.add(history)
    db_session.commit()

    removed = proctor_client.delete(
        "/api/proctor/students/1CS00300", headers=headers(proctor)
    )
    assert removed.status_code == 204
    db_session.refresh(profile)
    db_session.refresh(assignment)
    db_session.refresh(complaint)
    assert profile.current_proctor_id is None
    assert assignment.is_active is False and assignment.end_date is not None
    assert complaint.assigned_authority_id == proctor.id
    assert complaint.description == "Cannot access the lab."
    assert db_session.get(StatusHistory, history.id) is not None


def test_non_proctor_is_forbidden_and_cannot_remove_another_proctors_student(
    proctor_client, db_session
):
    department = add_department(db_session, "CSE")
    owner = add_proctor(db_session, department.id, "P100")
    other = add_proctor(db_session, department.id, "P200")
    staff = add_proctor(db_session, department.id, "S100", role=UserRole.STAFF)
    student, profile = add_student(db_session, department.id, "1CS00400")
    profile.current_proctor_id = owner.id
    assignment = ProctorAssignment(proctor_id=owner.id, student_id=student.id, is_active=True)
    db_session.add(assignment)
    db_session.commit()

    forbidden = proctor_client.get("/api/proctor/students", headers=headers(staff))
    removal = proctor_client.delete(
        "/api/proctor/students/1CS00400", headers=headers(other)
    )
    assert forbidden.status_code == 403
    assert removal.status_code == 404
    db_session.refresh(assignment)
    db_session.refresh(profile)
    assert assignment.is_active is True
    assert profile.current_proctor_id == owner.id


def test_concurrent_adds_leave_exactly_one_active_assignment(fresh_db):
    with Session(fresh_db) as seed:
        department = add_department(seed, "CSE")
        first = add_proctor(seed, department.id, "P100")
        second = add_proctor(seed, department.id, "P200")
        student, _profile = add_student(seed, department.id, "1CS00500")
        first_id, second_id, student_id = first.id, second.id, student.id
        seed.commit()

    barrier = Barrier(2)

    def attempt(proctor_id: int) -> str:
        with Session(fresh_db) as session:
            barrier.wait(timeout=5)
            try:
                assign_student(session, proctor_id, "1CS00500")
                return "added"
            except StudentAlreadyAssigned:
                return "conflict"

    with ThreadPoolExecutor(max_workers=2) as executor:
        results = list(executor.map(attempt, (first_id, second_id)))

    with Session(fresh_db) as verify:
        active = verify.scalars(
            select(ProctorAssignment).where(
                ProctorAssignment.student_id == student_id,
                ProctorAssignment.is_active.is_(True),
            )
        ).all()
        profile = verify.get(StudentProfile, student_id)
        assert len(active) == 1
        assert profile is not None and profile.current_proctor_id == active[0].proctor_id
    assert sorted(results) == ["added", "conflict"]
