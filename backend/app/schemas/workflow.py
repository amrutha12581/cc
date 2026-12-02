"""Validation and response schemas for complaint workflow endpoints."""
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.models.enums import ComplaintStatus


class StatusChangeRequest(BaseModel):
    """Requested status transition and optional explanatory note."""

    status: ComplaintStatus
    note: str | None = Field(default=None, max_length=2000)


class MessageCreateRequest(BaseModel):
    """New plain-text complaint message."""

    content: str = Field(min_length=1, max_length=4000)

    @field_validator("content")
    @classmethod
    def clean_content(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Message content cannot be blank.")
        return cleaned


class EscalationRequest(BaseModel):
    """Mandatory reason for automatic next-authority escalation."""

    model_config = ConfigDict(extra="forbid")

    reason: str = Field(min_length=1, max_length=2000)

    @field_validator("reason")
    @classmethod
    def clean_reason(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Escalation reason is required.")
        return cleaned


class MessageResponse(BaseModel):
    """Message with sender identity and delivery/read timestamps."""

    id: int
    complaint_id: int
    sender_id: int
    sender_name: str
    receiver_id: int
    content: str
    created_at: datetime
    read_at: datetime | None


class MessageListResponse(BaseModel):
    """Complaint messages and the requesting user's unread count."""

    items: list[MessageResponse]
    unread_count: int


class HistoryEventResponse(BaseModel):
    """One real, timestamped complaint timeline event."""

    type: str
    summary: str
    occurred_at: datetime
    actor_id: int | None = None
    actor_name: str | None = None
    details: dict = Field(default_factory=dict)


class NotificationResponse(BaseModel):
    """In-app notification owned by the authenticated user."""

    id: int
    complaint_id: int | None
    notification_type: str
    message: str
    created_at: datetime
    read_at: datetime | None


class NotificationListResponse(BaseModel):
    """Notifications and unread total for the current user."""

    items: list[NotificationResponse]
    unread_count: int
