"""Complaint submission and private image tests using isolated databases."""
from __future__ import annotations

from io import BytesIO

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from PIL import Image
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.routes.complaints import router as complaints_router
from app.core.config import settings
from app.core.deps import get_db
from app.core.security import create_access_token
from app.models import (
    Attachment,
    Complaint,
    Department,
    Notification,
    ProctorAssignment,
    StaffProfile,
    StatusHistory,
    StudentProfile,
    User,
)
from app.models.enums import ComplaintCategory, ComplaintStatus, UserRole


@pytest.fixture
def complaint_client(db_session: Session, tmp_path, monkeypatch):
    app = FastAPI()
    app.include_router(complaints_router)
    app.dependency_overrides[get_db] = lambda: db_session
    upload_dir = tmp_path / "private-uploads"
    monkeypatch.setattr(settings, "upload_dir", upload_dir)
    with TestClient(app, raise_server_exceptions=False) as client:
        yield client, upload_dir
    app.dependency_overrides.clear()


def seed_department(session: Session, code: str = "CSE") -> Department:
    department = Department(code=code, name=f"Department {code}")
    session.add(department)
    session.flush()
    return department


def seed_user(
    session: Session, department_id: int | None, login: str, role: UserRole, name: str | None = None
) -> User:
    user = User(
        login_id=login,
        name=name or login,
        password_hash="test-hash",
        role=role,
        department_id=department_id,
        must_change_password=False,
    )
    session.add(user)
    session.flush()
    if role in {UserRole.STAFF, UserRole.PROCTOR, UserRole.HOD, UserRole.PRINCIPAL}:
        session.add(StaffProfile(user_id=user.id, pno=login))
        session.flush()
    return user


def seed_student(session: Session, department_id: int, usn: str = "1CS00100") -> User:
    student = seed_user(session, department_id, usn, UserRole.STUDENT, "Asha Student")
    session.add(StudentProfile(user_id=student.id, usn=usn))
    session.flush()
    return student


def auth(user: User) -> dict[str, str]:
    return {"Authorization": f"Bearer {create_access_token(user.login_id)}"}


def png_bytes() -> bytes:
    image = Image.new("RGB", (8, 8), color=(20, 100, 200))
    output = BytesIO()
    image.save(output, format="PNG")
    return output.getvalue()


def multipart(category: str, **fields):
    data = {
        "title": "Broken lab equipment",
        "description": "The equipment in our lab has stopped working today.",
        "category": category,
        **fields,
    }
    return data


def submit(client: TestClient, user: User, category: str, target_usn: str | None = None):
    data = multipart(category)
    if target_usn is not None:
        data["target_usn"] = target_usn
    return client.post("/api/complaints", headers=auth(user), data=data)


def test_valid_student_and_staff_submission_and_lookup(complaint_client, db_session):
    client, _uploads = complaint_client
    department = seed_department(db_session)
    student = seed_student(db_session, department.id)
    proctor = seed_user(db_session, department.id, "P100", UserRole.PROCTOR)
    profile = db_session.get(StudentProfile, student.id)
    profile.current_proctor_id = proctor.id
    db_session.add(ProctorAssignment(proctor_id=proctor.id, student_id=student.id, is_active=True))
    staff = seed_user(db_session, department.id, "S100", UserRole.STAFF)
    principal = seed_user(db_session, None, "P001", UserRole.PRINCIPAL)
    db_session.commit()

    student_result = client.post(
        "/api/complaints",
        headers=auth(student),
        data=multipart("ACADEMIC"),
        files=[("images", ("lab.png", png_bytes(), "image/png"))],
    )
    staff_result = client.post(
        "/api/complaints",
        headers=auth(staff),
        data=multipart("OTHER"),
    )
    assert student_result.status_code == staff_result.status_code == 201, (
        student_result.text,
        staff_result.text,
    )
    assert student_result.json()["complaint_code"].startswith("CMP-")
    assert student_result.json()["status"] == "PENDING"
    assert len(student_result.json()["attachments"]) == 1
    assert staff_result.json()["complainant_role"] == "STAFF"
    academic = db_session.scalar(select(Complaint).where(Complaint.complainant_id == student.id))
    general = db_session.scalar(select(Complaint).where(Complaint.complainant_id == staff.id))
    assert academic.assigned_authority_id == proctor.id
    assert general.assigned_authority_id == principal.id
    assert db_session.scalar(select(func.count(StatusHistory.id)).where(StatusHistory.complaint_id == academic.id)) == 1

    lookup = client.get("/api/users/students/lookup?usn=1cs00100", headers=auth(staff))
    assert lookup.status_code == 200
    assert lookup.json() == {"usn": "1CS00100", "name": "Asha Student"}
    assert client.get("/api/users/students/lookup?usn=1CS00100", headers=auth(student)).status_code == 403


@pytest.mark.parametrize(
    ("role", "category", "title", "description", "target", "expected"),
    [
        (UserRole.STUDENT, "STUDENT_RELATED", "Valid title", "This description is sufficiently long.", None, "Selected category"),
        (UserRole.STAFF, "ACADEMIC", "Valid title", "This description is sufficiently long.", None, "Selected category"),
        (UserRole.STUDENT, "DEPARTMENT", "tiny", "This description is sufficiently long.", None, "Title must"),
        (UserRole.STUDENT, "DEPARTMENT", "Valid title", "too short", None, "Description must"),
        (UserRole.STAFF, "STUDENT_RELATED", "Valid title", "This description is sufficiently long.", None, "target_usn is required"),
    ],
)
def test_role_and_text_validation_errors(complaint_client, db_session, role, category, title, description, target, expected):
    client, _uploads = complaint_client
    department = seed_department(db_session)
    user = seed_user(db_session, department.id, "1CS00100" if role == UserRole.STUDENT else "S100", role)
    if role == UserRole.STUDENT:
        db_session.add(StudentProfile(user_id=user.id, usn=user.login_id))
    db_session.commit()
    data = {"title": title, "description": description, "category": category}
    if target is not None:
        data["target_usn"] = target
    response = client.post("/api/complaints", headers=auth(user), data=data)
    assert response.status_code == 422
    assert expected in str(response.json()["detail"])
    assert db_session.scalar(select(func.count(Complaint.id))) == 0


def test_academic_without_proctor_and_unknown_staff_target_are_not_saved(complaint_client, db_session):
    client, _uploads = complaint_client
    department = seed_department(db_session)
    student = seed_student(db_session, department.id)
    staff = seed_user(db_session, department.id, "S100", UserRole.STAFF)
    db_session.commit()
    no_proctor = client.post("/api/complaints", headers=auth(student), data=multipart("ACADEMIC"))
    unknown = client.post(
        "/api/complaints",
        headers=auth(staff),
        data=multipart("STUDENT_RELATED", target_usn="9XX99999"),
    )
    assert no_proctor.status_code == unknown.status_code == 422
    assert "active Proctor assignment" in no_proctor.json()["detail"]
    assert "target student USN was not found" in unknown.json()["detail"]
    assert db_session.scalar(select(func.count(Complaint.id))) == 0


@pytest.mark.parametrize(
    ("filename", "content_kind", "expected"),
    [
        ("large.png", "oversize", "5 MB"),
        ("note.png", "invalid", "valid supported image"),
        ("fake.jpg", "fake_extension", "extension does not match"),
    ],
)
def test_rejected_image_names_file_and_reason_and_saves_nothing(
    complaint_client, db_session, filename, content_kind, expected
):
    client, uploads = complaint_client
    department = seed_department(db_session)
    principal = seed_user(db_session, None, "P001", UserRole.PRINCIPAL)
    staff = seed_user(db_session, department.id, "S100", UserRole.STAFF)
    db_session.commit()
    content = {
        "oversize": b"x" * (5 * 1024 * 1024 + 1),
        "invalid": b"not an image",
        "fake_extension": png_bytes(),
    }[content_kind]
    response = client.post(
        "/api/complaints",
        headers=auth(staff),
        data=multipart("OTHER"),
        files=[("images", (filename, content, "image/png"))],
    )
    assert response.status_code == 422
    assert response.json()["detail"]["file"] == filename
    assert expected in response.json()["detail"]["reason"]
    assert db_session.scalar(select(func.count(Complaint.id))) == 0
    assert db_session.scalar(select(func.count(Attachment.id))) == 0
    assert not uploads.exists() or list(uploads.iterdir()) == []


def test_attachment_is_private_and_strips_exif(complaint_client, db_session):
    client, uploads = complaint_client
    department = seed_department(db_session)
    principal = seed_user(db_session, None, "P001", UserRole.PRINCIPAL)
    owner = seed_user(db_session, department.id, "S100", UserRole.STAFF)
    outsider = seed_user(db_session, department.id, "S200", UserRole.STAFF)
    db_session.commit()
    result = client.post(
        "/api/complaints",
        headers=auth(owner),
        data=multipart("OTHER"),
        files=[("images", ("photo.png", png_bytes(), "image/png"))],
    )
    attachment_id = result.json()["attachments"][0]["id"]
    fetched = client.get(f"/api/attachments/{attachment_id}", headers=auth(owner))
    denied = client.get(f"/api/attachments/{attachment_id}", headers=auth(outsider))
    assert fetched.status_code == 200 and fetched.content.startswith(b"\x89PNG")
    assert denied.status_code == 404
    assert len(list(uploads.iterdir())) == 1
    assert db_session.scalar(select(func.count(Attachment.id))) == 1


def test_database_failure_rolls_back_complaint_and_removes_written_images(
    complaint_client, db_session, monkeypatch
):
    client, uploads = complaint_client
    department = seed_department(db_session)
    seed_user(db_session, None, "P001", UserRole.PRINCIPAL)
    staff = seed_user(db_session, department.id, "S100", UserRole.STAFF)
    db_session.commit()

    def fail_commit():
        raise RuntimeError("simulated commit failure")

    monkeypatch.setattr(db_session, "commit", fail_commit)
    response = client.post(
        "/api/complaints",
        headers=auth(staff),
        data=multipart("OTHER"),
        files=[("images", ("lab.png", png_bytes(), "image/png"))],
    )
    assert response.status_code == 500
    assert db_session.scalar(select(func.count(Complaint.id))) == 0
    assert db_session.scalar(select(func.count(Attachment.id))) == 0
    assert not uploads.exists() or list(uploads.iterdir()) == []


def test_every_category_routes_by_selected_category_and_notifies_authority(
    complaint_client, db_session
):
    client, _uploads = complaint_client
    department = seed_department(db_session, "CSE")
    student = seed_student(db_session, department.id)
    fallback_student = seed_student(db_session, department.id, "1CS00200")
    proctor = seed_user(db_session, department.id, "P100", UserRole.PROCTOR)
    profile = db_session.get(StudentProfile, student.id)
    profile.current_proctor_id = proctor.id
    db_session.add(ProctorAssignment(proctor_id=proctor.id, student_id=student.id, is_active=True))
    hod = seed_user(db_session, department.id, "H100", UserRole.HOD)
    principal = seed_user(db_session, None, "P001", UserRole.PRINCIPAL)
    staff = seed_user(db_session, department.id, "S100", UserRole.STAFF)
    db_session.commit()

    cases = [
        (student, "ACADEMIC", None, proctor),
        (student, "DEPARTMENT", None, hod),
        (student, "INFRASTRUCTURE", None, hod),
        (student, "OTHER", None, principal),
        (staff, "STUDENT_RELATED", student.login_id, proctor),
        (staff, "STUDENT_RELATED", fallback_student.login_id, hod),
        (staff, "DEPARTMENT", None, hod),
        (staff, "INFRASTRUCTURE", None, hod),
        (staff, "OTHER", None, principal),
    ]
    for submitter, category, target, expected_authority in cases:
        response = submit(client, submitter, category, target)
        assert response.status_code == 201, response.text
        saved = db_session.get(Complaint, response.json()["id"])
        assert saved.assigned_authority_id == expected_authority.id
        notices = db_session.scalars(
            select(Notification).where(Notification.complaint_id == saved.id)
        ).all()
        assert len(notices) == 1
        assert notices[0].user_id == expected_authority.id
        assert notices[0].notification_type == "COMPLAINT_ASSIGNED"


def test_missing_hod_or_principal_returns_clear_422_without_saving(complaint_client, db_session):
    client, _uploads = complaint_client
    department = seed_department(db_session, "ECE")
    student = seed_student(db_session, department.id)
    db_session.commit()
    missing_hod = submit(client, student, "INFRASTRUCTURE")
    assert missing_hod.status_code == 422
    assert "No HOD is configured for department ECE" in missing_hod.json()["detail"]
    no_principal = submit(client, student, "OTHER")
    assert no_principal.status_code == 422
    assert "No Principal is configured" in no_principal.json()["detail"]
    assert db_session.scalar(select(func.count(Notification.id))) == 0

    seed_user(db_session, None, "P001", UserRole.PRINCIPAL)
    db_session.commit()
    routed = submit(client, student, "OTHER")
    assert routed.status_code == 201
    assert db_session.scalar(select(func.count(Notification.id))) == 1


def test_department_isolation_infrastructure_routes_to_hod_not_principal(
    complaint_client, db_session
):
    client, _uploads = complaint_client
    cse = seed_department(db_session, "CSE")
    ece = seed_department(db_session, "ECE")
    cse_student = seed_student(db_session, cse.id, "1CS00100")
    ece_student = seed_student(db_session, ece.id, "1EC00100")
    cse_hod = seed_user(db_session, cse.id, "H100", UserRole.HOD)
    ece_hod = seed_user(db_session, ece.id, "H200", UserRole.HOD)
    principal = seed_user(db_session, None, "P001", UserRole.PRINCIPAL)
    db_session.commit()

    cse_response = submit(client, cse_student, "INFRASTRUCTURE")
    ece_response = submit(client, ece_student, "DEPARTMENT")
    cse_complaint = db_session.get(Complaint, cse_response.json()["id"])
    ece_complaint = db_session.get(Complaint, ece_response.json()["id"])
    assert cse_complaint.assigned_authority_id == cse_hod.id
    assert ece_complaint.assigned_authority_id == ece_hod.id
    assert cse_complaint.assigned_authority_id != ece_hod.id
    assert ece_complaint.assigned_authority_id != cse_hod.id
    assert cse_complaint.assigned_authority_id != principal.id


def test_proctor_reassignment_changes_only_new_academic_complaints(
    complaint_client, db_session
):
    client, _uploads = complaint_client
    department = seed_department(db_session, "CSE")
    student = seed_student(db_session, department.id)
    old_proctor = seed_user(db_session, department.id, "P100", UserRole.PROCTOR)
    new_proctor = seed_user(db_session, department.id, "P200", UserRole.PROCTOR)
    profile = db_session.get(StudentProfile, student.id)
    profile.current_proctor_id = old_proctor.id
    previous_assignment = ProctorAssignment(
        proctor_id=old_proctor.id, student_id=student.id, is_active=True
    )
    db_session.add(previous_assignment)
    db_session.commit()

    old_response = submit(client, student, "ACADEMIC")
    previous_assignment.is_active = False
    profile.current_proctor_id = new_proctor.id
    db_session.add(ProctorAssignment(proctor_id=new_proctor.id, student_id=student.id, is_active=True))
    db_session.commit()
    new_response = submit(client, student, "ACADEMIC")
    old_complaint = db_session.get(Complaint, old_response.json()["id"])
    new_complaint = db_session.get(Complaint, new_response.json()["id"])
    assert old_complaint.assigned_authority_id == old_proctor.id
    assert new_complaint.assigned_authority_id == new_proctor.id

