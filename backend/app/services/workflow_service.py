"""Status, messaging, escalation, notifications, and complaint-history workflows."""
from __future__ import annotations

from datetime import datetime

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.models import (
    Attachment,
    AuditLog,
    Complaint,
    ComplaintRevision,
    Department,
    Escalation,
    Message,
    Notification,
    PriorityHistory,
    StatusHistory,
    User,
)
from app.models.base import utc_now
from app.models.enums import ComplaintCategory, ComplaintStatus, Priority, UserRole
from app.services.access import (
    ComplaintAccess,
    can_message_complaint,
    can_view_complaint,
    visible_complaints_query,
)


class WorkflowNotFound(Exception):
    """The complaint is absent or outside the actor's visible scope."""


class WorkflowReadOnly(Exception):
    """The actor can read the complaint but cannot perform this action."""


class WorkflowConflict(Exception):
    """The requested action conflicts with the complaint's current state."""


class EscalationUnavailable(Exception):
    """The required next authority is not configured."""


class EscalationChainError(Exception):
    """The actor or destination does not match the allowed escalation chain."""


def _visible_complaint(session: Session, user: User, complaint_id: int) -> Complaint:
    complaint = session.get(Complaint, complaint_id)
    if complaint is None or can_view_complaint(user, complaint) == ComplaintAccess.NONE:
        raise WorkflowNotFound
    return complaint


def update_complaint_status(
    session: Session,
    user: User,
    complaint_id: int,
    new_status: ComplaintStatus,
    note: str | None = None,
) -> Complaint:
    """Change status for the current handler and record history/complainant notice."""
    complaint = _visible_complaint(session, user, complaint_id)
    if can_view_complaint(user, complaint) != ComplaintAccess.HANDLE:
        raise WorkflowReadOnly
    if complaint.withdrawn_at is not None:
        raise WorkflowConflict("Withdrawn complaints cannot change status.")
    cleaned_note = note.strip() if note else None
    if complaint.status == new_status:
        raise WorkflowConflict("Complaint already has that status.")
    if complaint.status == ComplaintStatus.RESOLVED and cleaned_note is None:
        raise WorkflowConflict("A note is required to reopen a resolved complaint.")

    previous_status = complaint.status
    now = utc_now()
    complaint.status = new_status
    complaint.resolved_at = now if new_status == ComplaintStatus.RESOLVED else None
    complaint.updated_at = now
    session.add(
        StatusHistory(
            complaint_id=complaint.id,
            changed_by=user.id,
            previous_status=previous_status,
            new_status=new_status,
            note=cleaned_note,
            created_at=now,
        )
    )
    session.add(
        Notification(
            user_id=complaint.complainant_id,
            complaint_id=complaint.id,
            notification_type="STATUS_CHANGED",
            message=f"Complaint {complaint.complaint_code} status changed to {new_status.value}.",
            created_at=now,
        )
    )
    session.commit()
    session.refresh(complaint)
    return complaint


def list_complaint_messages(session: Session, user: User, complaint_id: int) -> tuple[list[Message], int]:
    """Return a visible complaint conversation and this user's unread message count."""
    complaint = _visible_complaint(session, user, complaint_id)
    messages = session.scalars(
        select(Message).where(Message.complaint_id == complaint.id).order_by(Message.created_at, Message.id)
    ).all()
    unread = sum(1 for message in messages if message.receiver_id == user.id and message.read_at is None)
    return messages, unread


def send_complaint_message(
    session: Session, user: User, complaint_id: int, content: str
) -> Message:
    """Send a message between the complainant and current assigned handler."""
    complaint = _visible_complaint(session, user, complaint_id)
    if complaint.withdrawn_at is not None:
        raise WorkflowConflict("Messaging is disabled for withdrawn complaints.")
    if not can_message_complaint(user, complaint):
        raise WorkflowReadOnly
    cleaned = content.strip()
    if not cleaned:
        raise ValueError("Message content cannot be blank.")
    receiver_id = (
        complaint.assigned_authority_id if user.id == complaint.complainant_id else complaint.complainant_id
    )
    if receiver_id == user.id:
        raise WorkflowConflict("A user cannot message themselves on a complaint.")
    now = utc_now()
    message = Message(
        complaint_id=complaint.id,
        sender_id=user.id,
        receiver_id=receiver_id,
        content=cleaned,
        created_at=now,
    )
    session.add(message)
    session.add(
        Notification(
            user_id=receiver_id,
            complaint_id=complaint.id,
            notification_type="NEW_MESSAGE",
            message=f"New message on complaint {complaint.complaint_code}.",
            created_at=now,
        )
    )
    session.commit()
    session.refresh(message)
    return message


def mark_complaint_messages_read(session: Session, user: User, complaint_id: int) -> int:
    """Mark all visible messages addressed to the user as read."""
    complaint = _visible_complaint(session, user, complaint_id)
    now = utc_now()
    result = session.execute(
        update(Message)
        .where(
            Message.complaint_id == complaint.id,
            Message.receiver_id == user.id,
            Message.read_at.is_(None),
        )
        .values(read_at=now)
    )
    session.commit()
    return result.rowcount or 0


def unread_message_count(session: Session, user: User) -> int:
    """Count unread messages on complaints in the user's centralized visible scope."""
    visible = visible_complaints_query(session, user).with_entities(Complaint.id).subquery()
    return session.scalar(
        select(func.count(Message.id))
        .join(visible, visible.c.id == Message.complaint_id)
        .where(Message.receiver_id == user.id, Message.read_at.is_(None))
    ) or 0


def escalate_complaint(session: Session, user: User, complaint_id: int, reason: str) -> Complaint:
    """Immediately transfer a handled Proctor complaint to HOD or HOD to Principal."""
    complaint = _visible_complaint(session, user, complaint_id)
    if can_view_complaint(user, complaint) != ComplaintAccess.HANDLE:
        raise WorkflowReadOnly
    if complaint.withdrawn_at is not None or complaint.status == ComplaintStatus.RESOLVED:
        raise WorkflowConflict("Resolved or withdrawn complaints cannot be escalated.")
    cleaned_reason = reason.strip()
    if not cleaned_reason:
        raise ValueError("Escalation reason is required.")

    if user.role == UserRole.PROCTOR:
        target_student_id = (
            complaint.complainant_id
            if complaint.complainant_role == UserRole.STUDENT
            else complaint.target_student_id
        )
        student = session.get(User, target_student_id) if target_student_id is not None else None
        if student is None or student.department_id is None:
            raise EscalationChainError("A Proctor escalation requires a student's department.")
        department = session.get(Department, student.department_id)
        target = session.scalar(
            select(User).where(
                User.role == UserRole.HOD,
                User.department_id == student.department_id,
                User.is_active.is_(True),
            )
        )
        if target is None:
            code = department.code if department else "the student's department"
            raise EscalationUnavailable(f"No HOD is configured for department {code}.")
        if target.role != UserRole.HOD:
            raise EscalationChainError("A Proctor may escalate only to an HOD.")
    elif user.role == UserRole.HOD:
        target = session.scalar(
            select(User).where(User.role == UserRole.PRINCIPAL, User.is_active.is_(True))
        )
        if target is None:
            raise EscalationUnavailable("No Principal is configured.")
        if target.role != UserRole.PRINCIPAL:
            raise EscalationChainError("An HOD may escalate only to the Principal.")
    else:
        raise EscalationChainError("Only a Proctor or HOD may escalate a complaint.")
    if target.id == user.id:
        raise EscalationChainError("The complaint is already assigned to this authority.")
    if target.role == UserRole.STUDENT or target.id == complaint.assigned_authority_id:
        raise EscalationChainError("The automatic escalation target is invalid.")

    previous_authority_id = complaint.assigned_authority_id
    now = utc_now()
    complaint.assigned_authority_id = target.id
    complaint.updated_at = now
    session.add(
        Escalation(
            complaint_id=complaint.id,
            previous_authority_id=previous_authority_id,
            new_authority_id=target.id,
            reason=cleaned_reason,
            created_at=now,
        )
    )
    for user_id, kind, message in (
        (target.id, "COMPLAINT_ESCALATED", f"Complaint {complaint.complaint_code} was escalated to you."),
        (complaint.complainant_id, "COMPLAINT_ESCALATED", f"Complaint {complaint.complaint_code} was escalated."),
    ):
        session.add(
            Notification(
                user_id=user_id,
                complaint_id=complaint.id,
                notification_type=kind,
                message=message,
                created_at=now,
            )
        )
    session.commit()
    session.refresh(complaint)
    return complaint


def list_user_notifications(
    session: Session, user: User, *, unread_only: bool = False, limit: int = 100, offset: int = 0
) -> tuple[list[Notification], int]:
    """List only the current user's notifications and return their unread count."""
    base = select(Notification).where(Notification.user_id == user.id)
    if unread_only:
        base = base.where(Notification.read_at.is_(None))
    rows = session.scalars(base.order_by(Notification.created_at.desc(), Notification.id.desc()).offset(offset).limit(limit)).all()
    unread = session.scalar(
        select(func.count(Notification.id)).where(
            Notification.user_id == user.id, Notification.read_at.is_(None)
        )
    ) or 0
    return rows, unread


def mark_notification_read(session: Session, user: User, notification_id: int) -> Notification:
    """Mark one owned notification read, concealing other users' notifications."""
    notification = session.scalar(
        select(Notification).where(Notification.id == notification_id, Notification.user_id == user.id)
    )
    if notification is None:
        raise WorkflowNotFound
    if notification.read_at is None:
        notification.read_at = utc_now()
        session.commit()
        session.refresh(notification)
    return notification


def mark_all_notifications_read(session: Session, user: User) -> int:
    """Mark every unread notification owned by the user as read."""
    result = session.execute(
        update(Notification)
        .where(Notification.user_id == user.id, Notification.read_at.is_(None))
        .values(read_at=utc_now())
    )
    session.commit()
    return result.rowcount or 0


def complaint_history(session: Session, user: User, complaint_id: int) -> list[dict]:
    """Merge persisted complaint events into one chronological, access-filtered timeline."""
    complaint = _visible_complaint(session, user, complaint_id)
    events: list[dict] = []

    def add(kind: str, summary: str, occurred_at: datetime | None, actor_id: int | None = None, **details) -> None:
        if occurred_at is None:
            return
        actor = session.get(User, actor_id) if actor_id is not None else None
        events.append(
            {
                "type": kind,
                "summary": summary,
                "occurred_at": occurred_at,
                "actor_id": actor_id,
                "actor_name": actor.name if actor is not None else None,
                "details": details,
                "_order": len(events),
            }
        )

    add(
        "created",
        "Complaint submitted",
        complaint.created_at,
        complaint.complainant_id,
        complaint_code=complaint.complaint_code,
        category=complaint.selected_category.value,
    )
    ai_events = session.scalars(
        select(AuditLog)
        .where(AuditLog.entity_type == "complaint", AuditLog.entity_id == str(complaint.id), AuditLog.action == "ai_analysis")
        .order_by(AuditLog.created_at, AuditLog.id)
    ).all()
    authority_view = (
        user.id != complaint.complainant_id
        and user.role in {UserRole.PROCTOR, UserRole.HOD, UserRole.PRINCIPAL}
        and can_view_complaint(user, complaint) != ComplaintAccess.NONE
    )
    for event in ai_events:
        details = event.details_json if authority_view else {"ai_status": event.details_json.get("ai_status")}
        add("ai_result", "AI analysis completed" if event.details_json.get("ai_status") == "OK" else "AI analysis failed", event.created_at, **details)
    if not ai_events and complaint.last_assessed_at is not None:
        ai_details = {
            "ai_status": complaint.ai_status.value,
            "ai_category": complaint.ai_category.value if complaint.ai_category else None,
            "seriousness": complaint.seriousness,
            "mismatch": complaint.mismatch_flag,
        }
        if not authority_view:
            ai_details = {"ai_status": complaint.ai_status.value}
        add(
            "ai_result",
            "AI analysis completed" if complaint.ai_status.value == "OK" else "AI analysis failed",
            complaint.last_assessed_at,
            **ai_details,
        )
    for revision in session.scalars(
        select(ComplaintRevision).where(ComplaintRevision.complaint_id == complaint.id).order_by(ComplaintRevision.edited_at, ComplaintRevision.id)
    ):
        add(
            "edited",
            "Complaint edited",
            revision.edited_at,
            revision.edited_by,
            old_title=revision.old_title,
            old_description=revision.old_description,
            old_category=revision.old_category.value,
            changes=revision.changes_json,
        )
    if complaint.withdrawn_at is not None:
        add("withdrawn", "Complaint withdrawn", complaint.withdrawn_at, complaint.complainant_id, reason=complaint.withdrawn_reason)
    for row in session.scalars(
        select(StatusHistory).where(StatusHistory.complaint_id == complaint.id).order_by(StatusHistory.created_at, StatusHistory.id)
    ):
        add(
            "status_changed",
            f"Status changed to {row.new_status.value}",
            row.created_at,
            row.changed_by,
            previous_status=row.previous_status.value if row.previous_status else None,
            status=row.new_status.value,
            note=row.note,
        )
    for row in session.scalars(
        select(PriorityHistory).where(PriorityHistory.complaint_id == complaint.id).order_by(PriorityHistory.created_at, PriorityHistory.id)
    ):
        add(
            "priority_changed",
            f"Priority changed to {row.new_priority.value}",
            row.created_at,
            row.assessed_by,
            previous_priority=row.previous_priority.value if row.previous_priority else None,
            priority=row.new_priority.value,
            score=row.priority_score,
            reason=row.reason,
        )
    for row in session.scalars(
        select(AuditLog).where(
            AuditLog.entity_type == "complaint",
            AuditLog.entity_id == str(complaint.id),
            AuditLog.action.in_(["change_hod_reassignment", "replace_principal_reassignment"]),
        ).order_by(AuditLog.created_at, AuditLog.id)
    ):
        add("authority_reassigned", "Complaint reassigned during authority handover", row.created_at, row.actor_user_id, **row.details_json)
    for row in session.scalars(
        select(Escalation).where(Escalation.complaint_id == complaint.id).order_by(Escalation.created_at, Escalation.id)
    ):
        add(
            "escalated",
            "Complaint escalated",
            row.created_at,
            row.previous_authority_id,
            previous_authority_id=row.previous_authority_id,
            new_authority_id=row.new_authority_id,
            reason=row.reason,
        )
    for row in session.scalars(
        select(Message).where(Message.complaint_id == complaint.id).order_by(Message.created_at, Message.id)
    ):
        add("message", "Complaint message sent", row.created_at, row.sender_id, message_id=row.id, content=row.content)
    for row in session.scalars(
        select(Attachment).where(Attachment.complaint_id == complaint.id).order_by(Attachment.uploaded_at, Attachment.id)
    ):
        add("attachment_added", "Attachment added", row.uploaded_at, complaint.complainant_id, attachment_id=row.id, file_name=row.file_name)

    events.sort(key=lambda item: (item["occurred_at"], item["_order"]))
    for event in events:
        event.pop("_order", None)
    return events
