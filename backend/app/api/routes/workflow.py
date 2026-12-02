"""Status, messaging, escalation, history, and in-app notification endpoints."""
from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.core.deps import get_current_user, get_db
from app.models import Message, Notification, User
from app.schemas.workflow import (
    EscalationRequest,
    HistoryEventResponse,
    MessageCreateRequest,
    MessageListResponse,
    MessageResponse,
    NotificationListResponse,
    NotificationResponse,
    StatusChangeRequest,
)
from app.services.workflow_service import (
    EscalationChainError,
    EscalationUnavailable,
    WorkflowConflict,
    WorkflowNotFound,
    WorkflowReadOnly,
    complaint_history,
    escalate_complaint,
    list_complaint_messages,
    list_user_notifications,
    mark_all_notifications_read,
    mark_complaint_messages_read,
    mark_notification_read,
    send_complaint_message,
    unread_message_count,
    update_complaint_status,
)

router = APIRouter(tags=["complaint workflow"])


def _raise_workflow_error(error: Exception) -> None:
    if isinstance(error, WorkflowNotFound):
        raise HTTPException(status_code=404, detail="Complaint not found.") from None
    if isinstance(error, WorkflowReadOnly):
        raise HTTPException(status_code=403, detail="This complaint is read-only for your account.") from None
    if isinstance(error, WorkflowConflict):
        raise HTTPException(status_code=409, detail=str(error)) from None
    if isinstance(error, EscalationUnavailable):
        raise HTTPException(status_code=422, detail=str(error)) from None
    if isinstance(error, EscalationChainError):
        raise HTTPException(status_code=422, detail=str(error)) from None
    raise error


def _message_response(db: Session, item: Message) -> MessageResponse:
    sender = db.get(User, item.sender_id)
    return MessageResponse(
        id=item.id,
        complaint_id=item.complaint_id,
        sender_id=item.sender_id,
        sender_name=sender.name if sender else "Former user",
        receiver_id=item.receiver_id,
        content=item.content,
        created_at=item.created_at,
        read_at=item.read_at,
    )


def _notification_response(item: Notification) -> NotificationResponse:
    return NotificationResponse.model_validate(item, from_attributes=True)


@router.patch("/api/complaints/{complaint_id}/status")
def change_complaint_status(
    complaint_id: int,
    request: StatusChangeRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Change status only for the current complaint handler."""
    try:
        complaint = update_complaint_status(db, user, complaint_id, request.status, request.note)
    except (WorkflowNotFound, WorkflowReadOnly, WorkflowConflict) as exc:
        _raise_workflow_error(exc)
    return {"id": complaint.id, "status": complaint.status, "resolved_at": complaint.resolved_at}


@router.get("/api/complaints/{complaint_id}/messages", response_model=MessageListResponse)
def get_complaint_messages(
    complaint_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> MessageListResponse:
    """Read messages for a visible complaint, including former-authority history."""
    try:
        messages, unread = list_complaint_messages(db, user, complaint_id)
    except WorkflowNotFound as exc:
        _raise_workflow_error(exc)
    return MessageListResponse(items=[_message_response(db, item) for item in messages], unread_count=unread)


@router.post(
    "/api/complaints/{complaint_id}/messages",
    response_model=MessageResponse,
    status_code=status.HTTP_201_CREATED,
)
def post_complaint_message(
    complaint_id: int,
    request: MessageCreateRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> MessageResponse:
    """Send a message only between the complainant and the current authority."""
    try:
        message = send_complaint_message(db, user, complaint_id, request.content)
    except (WorkflowNotFound, WorkflowReadOnly, WorkflowConflict) as exc:
        _raise_workflow_error(exc)
    return _message_response(db, message)


@router.patch("/api/complaints/{complaint_id}/messages/read")
def mark_messages_read(
    complaint_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, int]:
    """Mark the current user's incoming messages as read."""
    try:
        count = mark_complaint_messages_read(db, user, complaint_id)
    except WorkflowNotFound as exc:
        _raise_workflow_error(exc)
    return {"marked_read": count}


@router.get("/api/messages/unread-count")
def get_unread_message_count(
    user: User = Depends(get_current_user), db: Session = Depends(get_db)
) -> dict[str, int]:
    """Return unread message count in the user's active complaint scope."""
    return {"unread_count": unread_message_count(db, user)}


@router.post("/api/complaints/{complaint_id}/escalate")
def post_escalation(
    complaint_id: int,
    request: EscalationRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Escalate Proctor to target-student HOD or HOD to Principal."""
    try:
        complaint = escalate_complaint(db, user, complaint_id, request.reason)
    except (WorkflowNotFound, WorkflowReadOnly, WorkflowConflict, EscalationUnavailable, EscalationChainError, ValueError) as exc:
        _raise_workflow_error(exc)
    return {"id": complaint.id, "assigned_authority_id": complaint.assigned_authority_id}


@router.get("/api/complaints/{complaint_id}/history", response_model=list[HistoryEventResponse])
def get_complaint_history(
    complaint_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[HistoryEventResponse]:
    """Return a chronological merge of persisted complaint activity."""
    try:
        events = complaint_history(db, user, complaint_id)
    except WorkflowNotFound as exc:
        _raise_workflow_error(exc)
    return [HistoryEventResponse.model_validate(event) for event in events]


@router.get("/api/notifications", response_model=NotificationListResponse)
def get_notifications(
    unread_only: bool = Query(default=False),
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> NotificationListResponse:
    """List only the authenticated user's in-app notifications."""
    rows, unread = list_user_notifications(db, user, unread_only=unread_only, limit=limit, offset=offset)
    return NotificationListResponse(items=[_notification_response(row) for row in rows], unread_count=unread)


@router.get("/api/notifications/unread-count")
def get_unread_notification_count(
    user: User = Depends(get_current_user), db: Session = Depends(get_db)
) -> dict[str, int]:
    """Return the authenticated user's unread notification count."""
    _rows, unread = list_user_notifications(db, user, limit=1)
    return {"unread_count": unread}


@router.patch("/api/notifications/read-all")
def read_all_notifications(
    user: User = Depends(get_current_user), db: Session = Depends(get_db)
) -> dict[str, int]:
    """Mark all notifications owned by the current user as read."""
    return {"marked_read": mark_all_notifications_read(db, user)}


@router.patch("/api/notifications/{notification_id}/read", response_model=NotificationResponse)
def read_notification(
    notification_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> NotificationResponse:
    """Mark one owned notification read; other users receive a 404."""
    try:
        item = mark_notification_read(db, user, notification_id)
    except WorkflowNotFound as exc:
        _raise_workflow_error(exc)
    return _notification_response(item)
