"""Complainant edit/withdraw operations and access rules on fresh databases."""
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
    ComplaintRevision,
    Department,
    Message,
    Notification,
    ProctorAssignment,
    StaffProfile,
    StatusHistory,
    StudentProfile,
    User,
)
from app.models.enums import ComplaintCategory, ComplaintStatus, Priority, UserRole
from app.services.access import can_message_complaint
from app.services.priority_service import assess_priority


@pytest.fixture
def lifecycle_client(db_session: Session, tmp_path, monkeypatch):
    app = FastAPI()
    app.include_router(complaints_router)
    app.dependency_overrides[get_db] = lambda: db_session
    upload_dir = tmp_path / "private-uploads"
    monkeypatch.setattr(settings, "upload_dir", upload_dir)
    with TestClient(app, raise_server_exceptions=False) as client:
        yield client, upload_dir
    app.dependency_overrides.clear()


def department(session: Session, code: str = "CSE") -> Department:
    value = Department(code=code, name=f"Department {code}")
    session.add(value)
    session.flush()
    return value


def user(session: Session, department_id: int | None, login: str, role: UserRole) -> User:
    value = User(
        login_id=login,
        name=f"Name {login}",
        password_hash="test-hash",
        role=role,
        department_id=department_id,
        must_change_password=False,
    )
    session.add(value)
    session.flush()
    if role != UserRole.STUDENT:
        session.add(StaffProfile(user_id=value.id, pno=login))
        session.flush()
    return value


def student(session: Session, department_id: int, usn: str = "1CS00100") -> User:
    value = user(session, department_id, usn, UserRole.STUDENT)
    session.add(StudentProfile(user_id=value.id, usn=usn))
    session.flush()
    return value


def bearer(actor: User) -> dict[str, str]:
    return {"Authorization": f"Bearer {create_access_token(actor.login_id)}"}


def image_png(color=(40, 80, 150)) -> bytes:
    stream = BytesIO()
    Image.new("RGB", (8, 8), color=color).save(stream, format="PNG")
    return stream.getvalue()


def create(client, actor: User, category: str = "DEPARTMENT", images=None):
    data = {
        "title": "Classroom equipment concern",
        "description": "The classroom projector has stopped working for our lectures.",
        "category": category,
    }
    files = [("images", (name, payload, "image/png")) for name, payload in (images or [])]
    return client.post("/api/complaints", headers=bearer(actor), data=data, files=files)


def patch(client, actor: User, complaint_id: int, version: int, **fields):
    data = {"expected_version": str(version)}
    data.update({key: value for key, value in fields.items() if key not in {"add_images", "remove_attachment_ids"}})
    files = [("add_images", (name, payload, "image/png")) for name, payload in fields.get("add_images", [])]
    files.extend(("remove_attachment_ids", (None, str(item))) for item in fields.get("remove_attachment_ids", []))
    return client.patch(
        f"/api/complaints/{complaint_id}", headers=bearer(actor), data=data, files=files or None
    )


def setup_department_complaint(session: Session):
    dept = department(session)
    student_user = student(session, dept.id)
    hod = user(session, dept.id, "H100", UserRole.HOD)
    principal = user(session, None, "P001", UserRole.PRINCIPAL)
    outsider = student(session, dept.id, "1CS00999")
    session.commit()
    return dept, student_user, hod, principal, outsider


def test_edit_success_saves_revision_bumps_version_and_keeps_status_and_messages(
    lifecycle_client, db_session
):
    client, uploads = lifecycle_client
    dept = department(db_session)
    complainant = student(db_session, dept.id)
    hod = user(db_session, dept.id, "H100", UserRole.HOD)
    db_session.commit()
    response = create(client, complainant, images=[("first.png", image_png())])
    complaint_id = response.json()["id"]
    old_version = response.json()["version"]
    complaint = db_session.get(Complaint, complaint_id)
    message = Message(
        complaint_id=complaint.id,
        sender_id=complainant.id,
        receiver_id=hod.id,
        content="Please let me know when it is inspected.",
    )
    db_session.add(message)
    db_session.commit()

    edited = patch(
        client,
        complainant,
        complaint_id,
        old_version,
        title="Projector is still broken",
        add_images=[("second.png", image_png((150, 20, 40)))],
    )
    assert edited.status_code == 200, edited.text
    assert edited.json()["title"] == "Projector is still broken"
    assert edited.json()["version"] == old_version + 1
    assert edited.json()["status"] == "PENDING"
    assert len(edited.json()["attachments"]) == 2
    revision = db_session.scalar(select(ComplaintRevision).where(ComplaintRevision.complaint_id == complaint_id))
    assert revision is not None and revision.old_title == "Classroom equipment concern"
    assert db_session.get(Message, message.id) is not None
    assert db_session.scalar(
        select(func.count(Notification.id)).where(
            Notification.complaint_id == complaint_id,
            Notification.notification_type == "COMPLAINT_EDITED",
            Notification.user_id == hod.id,
        )
    ) == 1
    assert len(list(uploads.iterdir())) == 2


def test_version_conflict_and_only_owner_can_edit(lifecycle_client, db_session):
    client, _uploads = lifecycle_client
    _dept, owner, _hod, _principal, other = setup_department_complaint(db_session)
    response = create(client, owner)
    complaint_id = response.json()["id"]
    version = response.json()["version"]
    stale = patch(client, owner, complaint_id, version - 1, title="Updated concern title")
    denied = patch(client, other, complaint_id, version, title="Other person's change")
    assert stale.status_code == 409
    assert "refresh" in stale.json()["detail"]
    assert denied.status_code == 404


@pytest.mark.parametrize("state", ["resolved", "withdrawn"])
def test_resolved_or_withdrawn_complaint_cannot_be_edited(lifecycle_client, db_session, state):
    client, _uploads = lifecycle_client
    _dept, owner, _hod, _principal, _other = setup_department_complaint(db_session)
    created = create(client, owner)
    complaint_id = created.json()["id"]
    version = created.json()["version"]
    complaint = db_session.get(Complaint, complaint_id)
    if state == "resolved":
        complaint.status = ComplaintStatus.RESOLVED
        db_session.commit()
    else:
        withdrawn = client.post(
            f"/api/complaints/{complaint_id}/withdraw", headers=bearer(owner), json={"reason": "No longer needed."}
        )
        assert withdrawn.status_code == 200
        version = withdrawn.json()["version"]
    result = patch(client, owner, complaint_id, version, title="Late change request")
    assert result.status_code == 409
    assert "cannot be edited" in result.json()["detail"]


def test_pending_category_change_routes_hod_to_principal_and_access_follows_route(
    lifecycle_client, db_session
):
    client, _uploads = lifecycle_client
    _dept, owner, hod, principal, _other = setup_department_complaint(db_session)
    created = create(client, owner, "DEPARTMENT")
    complaint_id = created.json()["id"]
    version = created.json()["version"]
    assert client.get(f"/api/complaints/{complaint_id}", headers=bearer(principal)).status_code == 404
    assert client.get(f"/api/complaints/{complaint_id}/revisions", headers=bearer(hod)).status_code == 200

    changed = patch(client, owner, complaint_id, version, category="OTHER")
    assert changed.status_code == 200, changed.text
    assert changed.json()["selected_category"] == "OTHER"
    complaint = db_session.get(Complaint, complaint_id)
    assert complaint.assigned_authority_id == principal.id
    assert complaint.status == ComplaintStatus.PENDING
    historical_hod_access = client.get(f"/api/complaints/{complaint_id}", headers=bearer(hod))
    assert historical_hod_access.status_code == 200
    assert historical_hod_access.json()["access_level"] == "READ"
    assert client.get(f"/api/complaints/{complaint_id}", headers=bearer(principal)).status_code == 200
    history = client.get(f"/api/complaints/{complaint_id}/revisions", headers=bearer(principal))
    assert history.status_code == 200 and history.json()[0]["old_category"] == "DEPARTMENT"
    assert db_session.scalar(
        select(func.count(Notification.id)).where(
            Notification.complaint_id == complaint_id,
            Notification.user_id == hod.id,
            Notification.notification_type == "COMPLAINT_MOVED",
        )
    ) == 1
    assert db_session.scalar(
        select(func.count(StatusHistory.id)).where(
            StatusHistory.complaint_id == complaint_id,
            StatusHistory.previous_status == ComplaintStatus.PENDING,
            StatusHistory.new_status == ComplaintStatus.PENDING,
        )
    ) == 1


def test_principal_does_not_gain_visibility_from_nonprincipal_edit(lifecycle_client, db_session):
    client, _uploads = lifecycle_client
    _dept, owner, hod, principal, _other = setup_department_complaint(db_session)
    created = create(client, owner, "DEPARTMENT")
    updated = patch(
        client,
        owner,
        created.json()["id"],
        created.json()["version"],
        title="Updated department equipment concern",
    )
    assert updated.status_code == 200
    assert updated.json()["selected_category"] == "DEPARTMENT"
    assert updated.json()["version"] > created.json()["version"]
    assert client.get(f"/api/complaints/{created.json()['id']}", headers=bearer(principal)).status_code == 404
    assert client.get(f"/api/complaints/{created.json()['id']}", headers=bearer(hod)).status_code == 200


def test_in_progress_category_change_rejected_but_status_is_preserved(lifecycle_client, db_session):
    client, _uploads = lifecycle_client
    _dept, owner, _hod, _principal, _other = setup_department_complaint(db_session)
    created = create(client, owner, "DEPARTMENT")
    complaint = db_session.get(Complaint, created.json()["id"])
    complaint.status = ComplaintStatus.IN_PROGRESS
    db_session.commit()
    db_session.refresh(complaint)
    rejected = patch(
        client,
        owner,
        complaint.id,
        complaint.version,
        category="OTHER",
    )
    assert rejected.status_code == 409
    assert "only be changed while the complaint is Pending" in rejected.json()["detail"]
    db_session.refresh(complaint)
    assert complaint.status == ComplaintStatus.IN_PROGRESS
    assert complaint.selected_category == ComplaintCategory.DEPARTMENT


def test_edit_enforces_three_image_limit_after_removals(lifecycle_client, db_session):
    client, uploads = lifecycle_client
    _dept, owner, _hod, _principal, _other = setup_department_complaint(db_session)
    created = create(
        client,
        owner,
        images=[("one.png", image_png()), ("two.png", image_png((10, 20, 30)))],
    )
    complaint_id = created.json()["id"]
    too_many = patch(
        client,
        owner,
        complaint_id,
        created.json()["version"],
        add_images=[("three.png", image_png((20, 30, 40))), ("four.png", image_png((30, 40, 50)))],
    )
    assert too_many.status_code == 422
    assert "no more than 3 images" in too_many.json()["detail"].casefold()
    assert db_session.scalar(select(func.count(Attachment.id)).where(Attachment.complaint_id == complaint_id)) == 2
    assert db_session.scalar(select(func.count(ComplaintRevision.id)).where(ComplaintRevision.complaint_id == complaint_id)) == 0
    removed_id = created.json()["attachments"][0]["id"]
    valid = patch(
        client,
        owner,
        complaint_id,
        created.json()["version"],
        add_images=[("three.png", image_png((20, 30, 40))), ("four.png", image_png((30, 40, 50)))],
        remove_attachment_ids=[removed_id],
    )
    assert valid.status_code == 200, valid.text
    assert len(valid.json()["attachments"]) == 3
    assert len(list(uploads.iterdir())) == 3


def test_withdraw_keeps_status_history_messages_and_attachments_but_disables_actions(
    lifecycle_client, db_session
):
    client, _uploads = lifecycle_client
    dept = department(db_session)
    owner = student(db_session, dept.id)
    proctor = user(db_session, dept.id, "P100", UserRole.PROCTOR)
    profile = db_session.get(StudentProfile, owner.id)
    profile.current_proctor_id = proctor.id
    db_session.add(ProctorAssignment(proctor_id=proctor.id, student_id=owner.id, is_active=True))
    db_session.commit()
    created = create(client, owner, "ACADEMIC", [("evidence.png", image_png())])
    complaint_id = created.json()["id"]
    complaint = db_session.get(Complaint, complaint_id)
    db_session.add(
        Message(
            complaint_id=complaint_id,
            sender_id=owner.id,
            receiver_id=proctor.id,
            content="I have attached a photo.",
        )
    )
    db_session.commit()
    before_history = db_session.scalar(
        select(func.count(StatusHistory.id)).where(StatusHistory.complaint_id == complaint_id)
    )
    before_message = db_session.scalar(select(func.count(Message.id)).where(Message.complaint_id == complaint_id))
    before_attachment = db_session.scalar(select(func.count(Attachment.id)).where(Attachment.complaint_id == complaint_id))

    result = client.post(
        f"/api/complaints/{complaint_id}/withdraw",
        headers=bearer(owner),
        json={"reason": "Issue was fixed outside the system."},
    )
    assert result.status_code == 200
    db_session.refresh(complaint)
    assert complaint.withdrawn_at is not None
    assert complaint.withdrawn_reason == "Issue was fixed outside the system."
    assert complaint.status == ComplaintStatus.PENDING
    assert db_session.scalar(select(func.count(StatusHistory.id)).where(StatusHistory.complaint_id == complaint_id)) == before_history
    assert db_session.scalar(select(func.count(Message.id)).where(Message.complaint_id == complaint_id)) == before_message
    assert db_session.scalar(select(func.count(Attachment.id)).where(Attachment.complaint_id == complaint_id)) == before_attachment
    assert not can_message_complaint(owner, complaint)
    assert not can_message_complaint(proctor, complaint)
    priority_before = (complaint.current_priority, complaint.priority_score, complaint.last_assessed_at)
    complaint.current_priority = Priority.CRITICAL
    complaint.priority_score = 99.0
    db_session.commit()
    priority_after = (complaint.current_priority, complaint.priority_score, complaint.last_assessed_at)
    assess_priority(complaint)
    assert (complaint.current_priority, complaint.priority_score, complaint.last_assessed_at) == priority_after
    assert priority_before[0] == Priority.LOW

    authority_read = client.get(f"/api/complaints/{complaint_id}", headers=bearer(proctor))
    assert authority_read.status_code == 200
    assert authority_read.json()["withdrawn_at"] is not None
    assert patch(client, owner, complaint_id, complaint.version, title="Try to reopen complaint").status_code == 409
    again = client.post(f"/api/complaints/{complaint_id}/withdraw", headers=bearer(owner))
    assert again.status_code == 409
