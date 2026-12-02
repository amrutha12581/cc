"""Status, messaging, escalation, notifications, timeline, and handover tests."""
from __future__ import annotations

from datetime import datetime, timezone

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.ai.providers import AIResult
from app.api.routes.complaints import router as complaints_router
from app.api.routes.workflow import router as workflow_router
from app.core.config import settings
from app.core.deps import get_db
from app.core.security import create_access_token
from app.models import (
    AuditLog,
    Complaint,
    Department,
    Escalation,
    Message,
    Notification,
    ProctorAssignment,
    StaffProfile,
    StatusHistory,
    StudentProfile,
    User,
)
from app.models.enums import ComplaintCategory, ComplaintStatus, Priority, UserRole
from app.services.access import ComplaintAccess, can_view_complaint
from app.services.accounts import set_hod


class FixedAIProvider:
    """Deterministic provider used to verify workflow history without model training."""

    def analyze(self, title, description, context):
        return AIResult(
            category=ComplaintCategory.ACADEMIC,
            category_confidence=0.93,
            seriousness=2,
            seriousness_reason="Routine academic concern.",
        )


def _user(db, login, role, department_id):
    user = User(
        login_id=login,
        name=f"{role.value.title()} {login}",
        password_hash="test-hash",
        role=role,
        department_id=department_id,
        is_active=True,
        must_change_password=False,
    )
    db.add(user)
    db.flush()
    if role != UserRole.STUDENT:
        db.add(StaffProfile(user_id=user.id, pno=login))
        db.flush()
    return user


def _student(db, login, department_id):
    user = _user(db, login, UserRole.STUDENT, department_id)
    db.add(StudentProfile(user_id=user.id, usn=login))
    db.flush()
    return user


def _client(db, tmp_path, monkeypatch, *, ai=False):
    app = FastAPI()
    app.include_router(complaints_router)
    app.include_router(workflow_router)
    app.dependency_overrides[get_db] = lambda: db
    upload_dir = tmp_path / "private-uploads"
    monkeypatch.setattr(settings, "upload_dir", upload_dir)
    if ai:
        import app.services.ai_service as ai_service

        monkeypatch.setattr(ai_service, "get_provider", lambda _name: FixedAIProvider())
    return TestClient(app)


def _auth(user):
    return {"Authorization": f"Bearer {create_access_token(user.login_id)}"}


def _seed_college(db):
    department = Department(code="CSE", name="Computer Science")
    db.add(department)
    db.flush()
    student = _student(db, "1CS01001", department.id)
    proctor = _user(db, "P100", UserRole.PROCTOR, department.id)
    hod = _user(db, "H100", UserRole.HOD, department.id)
    principal = _user(db, "PR001", UserRole.PRINCIPAL, None)
    db.add(ProctorAssignment(proctor_id=proctor.id, student_id=student.id, is_active=True))
    db.get(StudentProfile, student.id).current_proctor_id = proctor.id
    db.commit()
    return department, student, proctor, hod, principal


def test_end_to_end_student_proctor_hod_principal_and_full_history(
    db_session, tmp_path, monkeypatch
):
    """Run submit → message → edit → two escalations → resolution and access checks."""
    _department, student, proctor, hod, principal = _seed_college(db_session)
    client = _client(db_session, tmp_path, monkeypatch, ai=True)

    created = client.post(
        "/api/complaints",
        headers=_auth(student),
        data={
            "title": "Internal marks clarification",
            "description": "The internal assessment marks do not match the submitted assignment.",
            "category": "ACADEMIC",
        },
    )
    assert created.status_code == 201, created.text
    complaint_id = created.json()["id"]
    complaint = db_session.get(Complaint, complaint_id)
    assert complaint.assigned_authority_id == proctor.id
    assert can_view_complaint(proctor, complaint) == ComplaintAccess.HANDLE
    student_detail = client.get(f"/api/complaints/{complaint_id}", headers=_auth(student)).json()
    assert student_detail["ai_category"] is None
    assert student_detail["seriousness"] is None
    assert student_detail["mismatch_flag"] is None
    authority_detail = client.get(f"/api/complaints/{complaint_id}", headers=_auth(proctor)).json()
    assert authority_detail["ai_category"] == "ACADEMIC"
    assert authority_detail["seriousness"] == 2
    assert client.get(f"/api/complaints/{complaint_id}", headers=_auth(hod)).status_code == 404
    assert client.get(f"/api/complaints/{complaint_id}", headers=_auth(principal)).status_code == 404

    sent = client.post(
        f"/api/complaints/{complaint_id}/messages",
        headers=_auth(proctor),
        json={"content": "I will review the assessment record."},
    )
    assert sent.status_code == 201, sent.text
    student_messages = client.get(f"/api/complaints/{complaint_id}/messages", headers=_auth(student))
    assert student_messages.status_code == 200
    assert student_messages.json()["unread_count"] == 1
    assert student_messages.json()["items"][0]["content"] == "I will review the assessment record."
    assert client.get("/api/messages/unread-count", headers=_auth(student)).json()["unread_count"] == 1
    assert client.patch(f"/api/complaints/{complaint_id}/messages/read", headers=_auth(student)).json() == {"marked_read": 1}

    version = created.json()["version"]
    edited = client.patch(
        f"/api/complaints/{complaint_id}",
        headers=_auth(student),
        data={"expected_version": str(version), "title": "Internal marks clarification requested"},
    )
    assert edited.status_code == 200, edited.text
    assert edited.json()["is_edited"] is True

    escalated_to_hod = client.post(
        f"/api/complaints/{complaint_id}/escalate",
        headers=_auth(proctor),
        json={"reason": "The assessment record requires department review."},
    )
    assert escalated_to_hod.status_code == 200, escalated_to_hod.text
    db_session.refresh(complaint)
    assert complaint.assigned_authority_id == hod.id
    assert can_view_complaint(proctor, complaint) == ComplaintAccess.READ
    assert client.get(f"/api/complaints/{complaint_id}", headers=_auth(principal)).status_code == 404
    assert client.post(
        f"/api/complaints/{complaint_id}/messages",
        headers=_auth(proctor),
        json={"content": "Former authority cannot write."},
    ).status_code == 403
    assert client.get(f"/api/complaints/{complaint_id}/messages", headers=_auth(proctor)).status_code == 200

    escalated_to_principal = client.post(
        f"/api/complaints/{complaint_id}/escalate",
        headers=_auth(hod),
        json={"reason": "Department review recommends college-level action."},
    )
    assert escalated_to_principal.status_code == 200, escalated_to_principal.text
    db_session.refresh(complaint)
    assert complaint.assigned_authority_id == principal.id
    assert can_view_complaint(hod, complaint) == ComplaintAccess.READ
    assert client.patch(
        f"/api/complaints/{complaint_id}/status",
        headers=_auth(hod),
        json={"status": "RESOLVED"},
    ).status_code == 403
    assert client.get(f"/api/complaints/{complaint_id}", headers=_auth(principal)).status_code == 200

    resolved = client.patch(
        f"/api/complaints/{complaint_id}/status",
        headers=_auth(principal),
        json={"status": "RESOLVED", "note": "The marks were reviewed with the department."},
    )
    assert resolved.status_code == 200, resolved.text
    assert resolved.json()["status"] == "RESOLVED"
    db_session.refresh(complaint)
    assert complaint.resolved_at is not None
    assert client.get(f"/api/complaints/{complaint_id}", headers=_auth(student)).status_code == 200

    timeline = client.get(f"/api/complaints/{complaint_id}/history", headers=_auth(student))
    assert timeline.status_code == 200, timeline.text
    events = timeline.json()
    event_types = [event["type"] for event in events]
    for required in {"created", "ai_result", "message", "edited", "escalated", "status_changed"}:
        assert required in event_types
    assert event_types.count("escalated") == 2
    timestamps = [event["occurred_at"] for event in events]
    assert timestamps == sorted(timestamps)
    ai_events = [event for event in events if event["type"] == "ai_result"]
    assert ai_events and all("ai_category" not in event["details"] for event in ai_events)
    assert client.get(f"/api/complaints/{complaint_id}/history", headers=_auth(User(id=999, login_id="UNKNOWN"))).status_code != 200

    recipient_notifications = db_session.scalars(
        select(Notification).where(Notification.complaint_id == complaint_id)
    ).all()
    assert any(item.user_id == student.id and item.notification_type == "STATUS_CHANGED" for item in recipient_notifications)
    assert db_session.scalar(select(Escalation.id).where(Escalation.complaint_id == complaint_id)) is not None


def test_status_requires_handle_blocks_withdrawn_and_requires_note_to_reopen(db_session, tmp_path, monkeypatch):
    _department, student, proctor, _hod, _principal = _seed_college(db_session)
    client = _client(db_session, tmp_path, monkeypatch)
    complaint = Complaint(
        complaint_code="CMP-2026-002001",
        complainant_id=student.id,
        complainant_role=UserRole.STUDENT,
        title="Academic status test",
        description="A seeded complaint for checking status transitions.",
        selected_category=ComplaintCategory.ACADEMIC,
        department_id=student.department_id,
        assigned_authority_id=proctor.id,
        status=ComplaintStatus.PENDING,
        ai_priority=Priority.MEDIUM,
        initial_priority=Priority.MEDIUM,
        current_priority=Priority.MEDIUM,
        priority_score=20,
    )
    db_session.add(complaint)
    db_session.commit()
    url = f"/api/complaints/{complaint.id}/status"

    assert client.patch(url, headers=_auth(student), json={"status": "IN_PROGRESS"}).status_code == 403
    assert client.patch(url, headers=_auth(proctor), json={"status": "IN_PROGRESS"}).status_code == 200
    assert client.patch(url, headers=_auth(proctor), json={"status": "RESOLVED"}).status_code == 200
    assert client.patch(url, headers=_auth(proctor), json={"status": "PENDING"}).status_code == 409
    reopened = client.patch(url, headers=_auth(proctor), json={"status": "PENDING", "note": "Reopened for more review."})
    assert reopened.status_code == 200
    assert db_session.scalar(select(StatusHistory.id).where(StatusHistory.complaint_id == complaint.id, StatusHistory.new_status == ComplaintStatus.PENDING, StatusHistory.note == "Reopened for more review.")) is not None

    complaint.withdrawn_at = datetime.now(timezone.utc)
    db_session.commit()
    assert client.patch(url, headers=_auth(proctor), json={"status": "RESOLVED"}).status_code == 409


def test_escalation_validation_and_notifications(db_session, tmp_path, monkeypatch):
    department, student, proctor, hod, principal = _seed_college(db_session)
    client = _client(db_session, tmp_path, monkeypatch)
    complaint = Complaint(
        complaint_code="CMP-2026-002002",
        complainant_id=student.id,
        complainant_role=UserRole.STUDENT,
        title="Escalation validation",
        description="A seeded academic complaint for escalation validation.",
        selected_category=ComplaintCategory.ACADEMIC,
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
    url = f"/api/complaints/{complaint.id}/escalate"

    assert client.post(url, headers=_auth(student), json={"reason": "Not an authority"}).status_code == 403
    assert client.post(url, headers=_auth(proctor), json={"reason": "   "}).status_code == 422
    assert client.post(url, headers=_auth(proctor), json={"reason": "Invalid", "target_user_id": student.id}).status_code == 422
    assert client.post(url, headers=_auth(proctor), json={"reason": "Invalid", "target_role": "PRINCIPAL"}).status_code == 422
    assert client.post(url, headers=_auth(proctor), json={"reason": "Invalid", "target_user_id": proctor.id}).status_code == 422
    response = client.post(url, headers=_auth(proctor), json={"reason": "Need department review."})
    assert response.status_code == 200
    assert response.json()["assigned_authority_id"] == hod.id
    assert db_session.scalar(select(Notification.id).where(Notification.user_id == hod.id, Notification.complaint_id == complaint.id)) is not None
    assert db_session.scalar(select(Notification.id).where(Notification.user_id == student.id, Notification.complaint_id == complaint.id, Notification.notification_type == "COMPLAINT_ESCALATED")) is not None

    complaint.status = ComplaintStatus.RESOLVED
    db_session.commit()
    assert client.post(url, headers=_auth(hod), json={"reason": "Already closed."}).status_code == 409
    assert principal.id != hod.id


@pytest.mark.parametrize("missing_role", [UserRole.HOD, UserRole.PRINCIPAL])
def test_escalation_requires_configured_next_authority(db_session, tmp_path, monkeypatch, missing_role):
    department, student, proctor, hod, principal = _seed_college(db_session)
    complaint = Complaint(
        complaint_code=f"CMP-2026-00210{0 if missing_role == UserRole.HOD else 1}",
        complainant_id=student.id,
        complainant_role=UserRole.STUDENT,
        title="Missing escalation target",
        description="A seeded complaint for a missing escalation authority.",
        selected_category=ComplaintCategory.ACADEMIC,
        department_id=department.id,
        assigned_authority_id=proctor.id,
        status=ComplaintStatus.PENDING,
        ai_priority=Priority.MEDIUM,
        initial_priority=Priority.MEDIUM,
        current_priority=Priority.MEDIUM,
        priority_score=20,
    )
    db_session.add(complaint)
    if missing_role == UserRole.HOD:
        hod.role = UserRole.STAFF
    else:
        principal.role = UserRole.STAFF
        principal.department_id = department.id
        complaint.assigned_authority_id = hod.id
    db_session.commit()
    client = _client(db_session, tmp_path, monkeypatch)
    actor = proctor if missing_role == UserRole.HOD else hod
    response = client.post(
        f"/api/complaints/{complaint.id}/escalate",
        headers=_auth(actor),
        json={"reason": "Escalation target should be missing."},
    )
    assert response.status_code == 422
    db_session.refresh(complaint)
    assert complaint.assigned_authority_id == actor.id


def test_notifications_are_private_and_mark_read(db_session, tmp_path, monkeypatch):
    _department, student, _proctor, _hod, _principal = _seed_college(db_session)
    other = _user(db_session, "S-OTHER", UserRole.STAFF, student.department_id)
    notification = Notification(user_id=student.id, notification_type="TEST", message="Private notice")
    db_session.add(notification)
    db_session.commit()
    client = _client(db_session, tmp_path, monkeypatch)

    assert client.get("/api/notifications", headers=_auth(other)).json()["items"] == []
    assert client.patch(f"/api/notifications/{notification.id}/read", headers=_auth(other)).status_code == 404
    read = client.patch(f"/api/notifications/{notification.id}/read", headers=_auth(student))
    assert read.status_code == 200 and read.json()["read_at"] is not None
    unread = Notification(user_id=student.id, notification_type="TEST", message="Second private notice")
    db_session.add(unread)
    db_session.commit()
    result = client.patch("/api/notifications/read-all", headers=_auth(student))
    assert result.status_code == 200 and result.json()["marked_read"] == 1
    assert client.get("/api/notifications/unread-count", headers=_auth(student)).json()["unread_count"] == 0


def test_hod_change_reassigns_open_complaints_and_old_hod_loses_access(db_session, tmp_path, monkeypatch):
    department, student, _proctor, old_hod, _principal = _seed_college(db_session)
    new_hod = _user(db_session, "H200", UserRole.STAFF, department.id)
    complaint = Complaint(
        complaint_code="CMP-2026-002003",
        complainant_id=student.id,
        complainant_role=UserRole.STUDENT,
        title="HOD handover complaint",
        description="An open department complaint used for the HOD handover test.",
        selected_category=ComplaintCategory.DEPARTMENT,
        department_id=department.id,
        assigned_authority_id=old_hod.id,
        status=ComplaintStatus.IN_PROGRESS,
        ai_priority=Priority.MEDIUM,
        initial_priority=Priority.MEDIUM,
        current_priority=Priority.MEDIUM,
        priority_score=20,
    )
    db_session.add(complaint)
    db_session.commit()
    set_hod(db_session, "H200", "CSE", change=True)
    db_session.commit()
    db_session.refresh(complaint)
    assert complaint.assigned_authority_id == new_hod.id
    assert old_hod.role == UserRole.STAFF
    assert can_view_complaint(old_hod, complaint) == ComplaintAccess.NONE
    assert can_view_complaint(new_hod, complaint) == ComplaintAccess.HANDLE

    client = _client(db_session, tmp_path, monkeypatch)
    assert client.get(f"/api/complaints/{complaint.id}", headers=_auth(old_hod)).status_code == 404
    history = client.get(f"/api/complaints/{complaint.id}/history", headers=_auth(new_hod))
    assert history.status_code == 200
    assert any(event["type"] == "authority_reassigned" for event in history.json())


def test_withdrawn_messages_are_readable_but_cannot_be_sent(db_session, tmp_path, monkeypatch):
    _department, student, proctor, _hod, _principal = _seed_college(db_session)
    complaint = Complaint(
        complaint_code="CMP-2026-002004",
        complainant_id=student.id,
        complainant_role=UserRole.STUDENT,
        title="Withdrawn messaging test",
        description="A seeded withdrawn complaint with a prior message.",
        selected_category=ComplaintCategory.ACADEMIC,
        department_id=student.department_id,
        assigned_authority_id=proctor.id,
        status=ComplaintStatus.PENDING,
        ai_priority=Priority.MEDIUM,
        initial_priority=Priority.MEDIUM,
        current_priority=Priority.MEDIUM,
        priority_score=20,
        withdrawn_at=datetime.now(timezone.utc),
    )
    db_session.add(complaint)
    db_session.flush()
    db_session.add(Message(complaint_id=complaint.id, sender_id=student.id, receiver_id=proctor.id, content="Earlier message"))
    db_session.commit()
    client = _client(db_session, tmp_path, monkeypatch)
    url = f"/api/complaints/{complaint.id}/messages"
    assert client.get(url, headers=_auth(student)).status_code == 200
    assert client.post(url, headers=_auth(student), json={"content": "New message"}).status_code == 409
