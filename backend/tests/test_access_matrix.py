"""Role/category/situation matrix for every complaint visibility surface."""
from __future__ import annotations

from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.routes.complaints import router as complaints_router
from app.core.config import settings
from app.core.deps import get_current_user, get_db
from app.core.security import create_access_token
from app.models import (
    Attachment,
    Complaint,
    ComplaintRevision,
    Department,
    Escalation,
    ProctorAssignment,
    StaffProfile,
    StudentProfile,
    User,
)
from app.models.enums import ComplaintCategory, ComplaintStatus, Priority, UserRole
from app.services.access import ComplaintAccess, can_message_complaint, can_view_complaint, visible_complaints_query


ROLES = [UserRole.STUDENT, UserRole.STAFF, UserRole.PROCTOR, UserRole.HOD, UserRole.PRINCIPAL]
CATEGORIES = list(ComplaintCategory)
SITUATIONS = ["assigned", "forwarded", "former", "unrelated", "other_department", "old_hod", "withdrawn"]


def _user(db, department_id, login, role):
    result = User(
        login_id=login,
        name=f"Person {login}",
        password_hash="test-hash",
        role=role,
        department_id=department_id,
        must_change_password=False,
    )
    db.add(result)
    db.flush()
    if role != UserRole.STUDENT:
        db.add(StaffProfile(user_id=result.id, pno=login))
        db.flush()
    return result


def _student(db, department_id, login):
    result = _user(db, department_id, login, UserRole.STUDENT)
    db.add(StudentProfile(user_id=result.id, usn=login))
    db.flush()
    return result


@pytest.mark.parametrize("viewer_role", ROLES)
@pytest.mark.parametrize("category", CATEGORIES)
@pytest.mark.parametrize("situation", SITUATIONS)
def test_role_category_situation_access_matrix(
    viewer_role, category, situation, db_session, tmp_path: Path, monkeypatch
):
    """Exercise list, detail, attachment, messaging, revision history and search scope."""
    department_a = Department(code="AAA", name="Department A")
    department_b = Department(code="BBB", name="Department B")
    db_session.add_all([department_a, department_b])
    db_session.flush()

    actor_department = None if viewer_role == UserRole.PRINCIPAL else department_a.id
    actor = _user(db_session, actor_department, f"ACTOR-{viewer_role.value}", viewer_role)
    student_a = _student(db_session, department_a.id, "1AA00001")
    student_b = _student(db_session, department_b.id, "1BB00001")
    staff_a = _user(db_session, department_a.id, "STAFF-A", UserRole.STAFF)
    proctor_a = actor if viewer_role == UserRole.PROCTOR else _user(db_session, department_a.id, "PROCTOR-A", UserRole.PROCTOR)
    proctor_b = _user(db_session, department_b.id, "PROCTOR-B", UserRole.PROCTOR)
    hod_a = actor if viewer_role == UserRole.HOD else _user(db_session, department_a.id, "HOD-A", UserRole.HOD)
    hod_b = _user(db_session, department_b.id, "HOD-B", UserRole.HOD)
    principal = actor if viewer_role == UserRole.PRINCIPAL else _user(db_session, None, "PRINCIPAL", UserRole.PRINCIPAL)
    db_session.add_all(
        [
            ProctorAssignment(proctor_id=proctor_a.id, student_id=student_a.id, is_active=True),
            ProctorAssignment(proctor_id=proctor_b.id, student_id=student_b.id, is_active=True),
        ]
    )
    db_session.flush()

    if situation == "old_hod" and viewer_role == UserRole.HOD:
        actor.role = UserRole.STAFF
        db_session.flush()

    complainant = actor if situation in {"assigned", "withdrawn"} and viewer_role in {
        UserRole.STUDENT,
        UserRole.STAFF,
    } else student_b if situation in {"other_department", "unrelated", "old_hod"} else student_a
    complainant_role = UserRole.STAFF if complainant.role in {UserRole.STAFF, UserRole.PROCTOR} else UserRole.STUDENT
    department_id = department_b.id if situation in {"other_department", "unrelated", "old_hod"} else department_a.id

    if situation == "assigned" and viewer_role in {UserRole.STUDENT, UserRole.STAFF}:
        assigned_to = hod_a
    elif situation in {"assigned", "forwarded", "withdrawn"} and viewer_role in {
        UserRole.PROCTOR,
        UserRole.HOD,
        UserRole.PRINCIPAL,
    }:
        assigned_to = actor
    elif situation in {"unrelated", "former", "old_hod", "other_department"}:
        assigned_to = hod_b
    else:
        assigned_to = hod_b if category != ComplaintCategory.OTHER else principal
    if situation == "other_department":
        assigned_to = proctor_b if category == ComplaintCategory.ACADEMIC else hod_b

    if category == ComplaintCategory.STUDENT_RELATED:
        target_student_id = student_b.id if situation in {"other_department", "unrelated", "old_hod"} else student_a.id
    else:
        target_student_id = None
    complaint = Complaint(
        complaint_code="CMP-2026-000001",
        complainant_id=complainant.id,
        complainant_role=complainant_role,
        title=f"Matrix item {viewer_role.value} {category.value} {situation}",
        description="A matrix complaint description used to verify access behavior.",
        selected_category=category,
        target_student_id=target_student_id,
        department_id=department_id,
        assigned_authority_id=assigned_to.id,
        status=ComplaintStatus.PENDING,
        ai_priority=Priority.MEDIUM,
        initial_priority=Priority.MEDIUM,
        current_priority=Priority.MEDIUM,
        priority_score=20,
        withdrawn_at=None if situation != "withdrawn" else __import__("datetime").datetime.now(__import__("datetime").timezone.utc),
    )
    db_session.add(complaint)
    db_session.flush()

    if situation == "forwarded" and viewer_role in {UserRole.PROCTOR, UserRole.HOD, UserRole.PRINCIPAL}:
        db_session.add(Escalation(complaint_id=complaint.id, previous_authority_id=hod_b.id, new_authority_id=actor.id, reason="Forwarded to this authority"))
    elif situation == "former" and viewer_role in {UserRole.PROCTOR, UserRole.HOD, UserRole.PRINCIPAL}:
        db_session.add(Escalation(complaint_id=complaint.id, previous_authority_id=actor.id, new_authority_id=assigned_to.id, reason="Forwarded onward"))
    db_session.add(
        ComplaintRevision(
            complaint_id=complaint.id,
            edited_by=complainant.id,
            old_title="Previous matrix title",
            old_description="Previous matrix description that was long enough.",
            old_category=category,
            changes_json={},
        )
    )
    attachment = Attachment(
        complaint_id=complaint.id,
        file_name="matrix.png",
        file_type="image/png",
        storage_ref=f"{complaint.id}.png",
    )
    db_session.add(attachment)
    db_session.commit()

    expected = ComplaintAccess.NONE
    if situation == "assigned" and viewer_role in {UserRole.STUDENT, UserRole.STAFF}:
        expected = ComplaintAccess.READ
    elif situation in {"assigned", "forwarded", "withdrawn"} and viewer_role in {
        UserRole.PROCTOR,
        UserRole.HOD,
        UserRole.PRINCIPAL,
    }:
        expected = ComplaintAccess.HANDLE
    elif situation == "former" and viewer_role in {UserRole.PROCTOR, UserRole.HOD, UserRole.PRINCIPAL}:
        expected = ComplaintAccess.READ
    elif situation == "withdrawn" and viewer_role in {UserRole.STUDENT, UserRole.STAFF}:
        expected = ComplaintAccess.READ
    assert can_view_complaint(actor, complaint) == expected

    scope = visible_complaints_query(db_session, actor)
    assert (complaint.id in {row.id for row in scope.all()}) == (expected != ComplaintAccess.NONE and situation != "withdrawn")
    withdrawn_scope = visible_complaints_query(db_session, actor, withdrawn=True)
    assert (complaint.id in {row.id for row in withdrawn_scope.all()}) == (expected != ComplaintAccess.NONE and situation == "withdrawn")
    should_message = expected == ComplaintAccess.HANDLE or actor.id == complaint.complainant_id
    assert can_message_complaint(actor, complaint) is (should_message and situation != "withdrawn")

    upload_dir = tmp_path / "uploads"
    upload_dir.mkdir()
    (upload_dir / attachment.storage_ref).write_bytes(b"private test attachment")
    monkeypatch.setattr(settings, "upload_dir", upload_dir)
    app = FastAPI()
    app.include_router(complaints_router)
    app.dependency_overrides[get_db] = lambda: db_session
    app.dependency_overrides[get_current_user] = lambda: actor
    token_client = TestClient(app)

    headers = {"Authorization": f"Bearer {create_access_token(actor.login_id)}"}
    listing = token_client.get("/api/complaints", headers=headers)
    assert listing.status_code == 200
    item_ids = {item["id"] for item in listing.json()["items"]}
    assert (complaint.id in item_ids) == (expected != ComplaintAccess.NONE and situation != "withdrawn")
    dashboard = token_client.get("/api/dashboard/summary", headers=headers)
    assert dashboard.status_code == 200
    assert dashboard.json()["total"] == int(expected != ComplaintAccess.NONE and situation != "withdrawn")

    detail = token_client.get(f"/api/complaints/{complaint.id}", headers=headers)
    assert detail.status_code == (404 if expected == ComplaintAccess.NONE else 200)
    attachment_response = token_client.get(f"/api/attachments/{attachment.id}", headers=headers)
    assert attachment_response.status_code == (404 if expected == ComplaintAccess.NONE else 200)
    history = token_client.get(f"/api/complaints/{complaint.id}/revisions", headers=headers)
    assert history.status_code == (404 if expected == ComplaintAccess.NONE else 200)
    search = token_client.get(
        f"/api/complaints?search={complaint.complaint_code}", headers=headers
    )
    assert search.status_code == 200
    search_ids = {item["id"] for item in search.json()["items"]}
    assert (complaint.id in search_ids) == (expected != ComplaintAccess.NONE and situation != "withdrawn")
    if expected != ComplaintAccess.NONE:
        body = detail.json()
        is_authority = actor.id != complaint.complainant_id and actor.role in {
            UserRole.PROCTOR,
            UserRole.HOD,
            UserRole.PRINCIPAL,
        }
        assert (body["ai_category"] is not None) is (is_authority and complaint.ai_category is not None)
    app.dependency_overrides.clear()


@pytest.mark.parametrize(
    "category",
    [ComplaintCategory.ACADEMIC, ComplaintCategory.DEPARTMENT, ComplaintCategory.INFRASTRUCTURE],
)
def test_principal_never_sees_unforwarded_hod_or_proctor_complaints_by_any_surface(
    category, db_session, tmp_path: Path, monkeypatch
):
    """DEPARTMENT and INFRASTRUCTURE never leak from HOD/Proctor scope to Principal."""
    department = Department(code="CSE", name="Computer Science")
    db_session.add(department)
    db_session.flush()
    principal = _user(db_session, None, "P-ONLY", UserRole.PRINCIPAL)
    student = _student(db_session, department.id, "1CS01000")
    hod = _user(db_session, department.id, "H-ONLY", UserRole.HOD)
    proctor = _user(db_session, department.id, "PROCTOR-ONLY", UserRole.PROCTOR)
    if category == ComplaintCategory.ACADEMIC:
        db_session.add(ProctorAssignment(proctor_id=proctor.id, student_id=student.id, is_active=True))
    complaint = Complaint(
        complaint_code=f"CMP-2026-PRINCIPAL-{category.value}",
        complainant_id=student.id,
        complainant_role=UserRole.STUDENT,
        title=f"Private {category.value} complaint",
        description="A private complaint routed to the department HOD.",
        selected_category=category,
        department_id=department.id,
        assigned_authority_id=proctor.id if category == ComplaintCategory.ACADEMIC else hod.id,
        status=ComplaintStatus.PENDING,
        ai_priority=Priority.MEDIUM,
        initial_priority=Priority.MEDIUM,
        current_priority=Priority.MEDIUM,
        priority_score=20,
    )
    db_session.add(complaint)
    db_session.flush()
    attachment = Attachment(
        complaint_id=complaint.id,
        file_name="private.png",
        file_type="image/png",
        storage_ref="private.png",
    )
    db_session.add(attachment)
    db_session.commit()

    upload_dir = tmp_path / "uploads"
    upload_dir.mkdir()
    (upload_dir / "private.png").write_bytes(b"private")
    monkeypatch.setattr(settings, "upload_dir", upload_dir)
    app = FastAPI()
    app.include_router(complaints_router)
    app.dependency_overrides[get_db] = lambda: db_session
    app.dependency_overrides[get_current_user] = lambda: principal
    client = TestClient(app)
    headers = {"Authorization": f"Bearer {create_access_token(principal.login_id)}"}

    assert can_view_complaint(principal, complaint) == ComplaintAccess.NONE
    assert not can_message_complaint(principal, complaint)
    assert complaint.id not in {row.id for row in visible_complaints_query(db_session, principal).all()}
    assert client.get("/api/complaints", headers=headers).json()["total"] == 0
    assert client.get("/api/complaints", headers=headers, params={"search": complaint.complaint_code}).json()["total"] == 0
    assert client.get(f"/api/complaints/{complaint.id}", headers=headers).status_code == 404
    assert client.get(f"/api/attachments/{attachment.id}", headers=headers).status_code == 404
    assert client.get(f"/api/complaints/{complaint.id}/revisions", headers=headers).status_code == 404
    app.dependency_overrides.clear()


def test_hod_position_does_not_include_student_related_complaints_routed_to_proctors(db_session):
    """A HOD sees STUDENT_RELATED items only when its routing reached the HOD position."""
    department = Department(code="ECE", name="Electronics")
    db_session.add(department)
    db_session.flush()
    student = _student(db_session, department.id, "1EC00001")
    staff = _user(db_session, department.id, "STAFF-OWNER", UserRole.STAFF)
    proctor = _user(db_session, department.id, "PROCTOR-OWNER", UserRole.PROCTOR)
    hod = _user(db_session, department.id, "HOD-OWNER", UserRole.HOD)
    complaint = Complaint(
        complaint_code="CMP-2026-000991",
        complainant_id=staff.id,
        complainant_role=UserRole.STAFF,
        title="Student related report routed to Proctor",
        description="A staff report about a student with a current assigned Proctor.",
        selected_category=ComplaintCategory.STUDENT_RELATED,
        target_student_id=student.id,
        department_id=department.id,
        assigned_authority_id=proctor.id,
        status=ComplaintStatus.PENDING,
        ai_priority=Priority.MEDIUM,
        initial_priority=Priority.MEDIUM,
        current_priority=Priority.MEDIUM,
        priority_score=20,
    )
    db_session.add(complaint)
    db_session.commit()

    assert can_view_complaint(hod, complaint) == ComplaintAccess.NONE
    assert complaint.id not in {row.id for row in visible_complaints_query(db_session, hod).all()}
    complaint.assigned_authority_id = hod.id
    db_session.commit()
    assert can_view_complaint(hod, complaint) == ComplaintAccess.HANDLE
    assert complaint.id in {row.id for row in visible_complaints_query(db_session, hod).all()}
