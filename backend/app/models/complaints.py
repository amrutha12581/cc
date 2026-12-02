"""Complaint records, communication, and related history models."""
from datetime import datetime
from typing import Any

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Float,
    ForeignKey,
    Index,
    Integer,
    JSON,
    String,
    Text,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy.types import Enum as SAEnum

from app.models.base import Base, UTCDateTime, utc_now
from app.models.enums import AIStatus, ComplaintCategory, ComplaintStatus, Priority, UserRole, enum_values


class Complaint(Base):
    """Complaint state and routing snapshot."""

    __tablename__ = "complaints"
    __table_args__ = (
        CheckConstraint("version >= 1", name="version_positive"),
        Index("ix_complaints_authority_status", "assigned_authority_id", "status"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    complaint_code: Mapped[str] = mapped_column(String(32), nullable=False, unique=True)
    complainant_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"), index=True)
    complainant_role: Mapped[UserRole] = mapped_column(
        SAEnum(UserRole, name="user_role", values_callable=enum_values, validate_strings=True, create_constraint=True), nullable=False
    )
    title: Mapped[str] = mapped_column(String(300), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    selected_category: Mapped[ComplaintCategory] = mapped_column(
        SAEnum(ComplaintCategory, name="complaint_category", values_callable=enum_values, validate_strings=True, create_constraint=True),
        nullable=False,
    )
    ai_category: Mapped[ComplaintCategory | None] = mapped_column(
        SAEnum(ComplaintCategory, name="complaint_category", values_callable=enum_values, validate_strings=True, create_constraint=True),
        nullable=True,
    )
    mismatch_flag: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default=text("false"))
    target_student_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True
    )
    department_id: Mapped[int] = mapped_column(ForeignKey("departments.id", ondelete="RESTRICT"), index=True)
    assigned_authority_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"), index=True)
    status: Mapped[ComplaintStatus] = mapped_column(
        SAEnum(ComplaintStatus, name="complaint_status", values_callable=enum_values, validate_strings=True, create_constraint=True),
        nullable=False,
        default=ComplaintStatus.PENDING,
        server_default=ComplaintStatus.PENDING.value,
    )
    seriousness: Mapped[int | None] = mapped_column(Integer, nullable=True)
    seriousness_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    ai_status: Mapped[AIStatus] = mapped_column(
        SAEnum(AIStatus, name="ai_status", values_callable=enum_values, validate_strings=True, create_constraint=True),
        nullable=False,
        default=AIStatus.PENDING,
        server_default=AIStatus.PENDING.value,
    )
    ai_priority: Mapped[Priority] = mapped_column(
        SAEnum(Priority, name="priority", values_callable=enum_values, validate_strings=True, create_constraint=True),
        nullable=False,
        default=Priority.MEDIUM,
        server_default=Priority.MEDIUM.value,
    )
    initial_priority: Mapped[Priority] = mapped_column(
        SAEnum(Priority, name="priority", values_callable=enum_values, validate_strings=True, create_constraint=True),
        nullable=False,
        default=Priority.MEDIUM,
        server_default=Priority.MEDIUM.value,
    )
    current_priority: Mapped[Priority] = mapped_column(
        SAEnum(Priority, name="priority", values_callable=enum_values, validate_strings=True, create_constraint=True),
        nullable=False,
        default=Priority.MEDIUM,
        server_default=Priority.MEDIUM.value,
    )
    priority_score: Mapped[float] = mapped_column(Float, nullable=False, default=0.0, server_default="0")
    priority_overridden_by: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True
    )
    priority_override_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    last_assessed_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    withdrawn_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    withdrawn_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1, server_default="1")
    __mapper_args__ = {"version_id_col": version}
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False, default=utc_now, server_default=text("CURRENT_TIMESTAMP"))
    updated_at: Mapped[datetime] = mapped_column(
        UTCDateTime(), nullable=False, default=utc_now, onupdate=utc_now, server_default=text("CURRENT_TIMESTAMP")
    )
    resolved_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)


class ComplaintRevision(Base):
    """Immutable prior complaint content retained on every edit."""

    __tablename__ = "complaint_revisions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    complaint_id: Mapped[int] = mapped_column(ForeignKey("complaints.id", ondelete="RESTRICT"), index=True)
    edited_by: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"), index=True)
    old_title: Mapped[str] = mapped_column(String(300), nullable=False)
    old_description: Mapped[str] = mapped_column(Text, nullable=False)
    old_category: Mapped[ComplaintCategory] = mapped_column(
        SAEnum(ComplaintCategory, name="complaint_category", values_callable=enum_values, validate_strings=True, create_constraint=True),
        nullable=False,
    )
    changes_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    edited_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False, default=utc_now, server_default=text("CURRENT_TIMESTAMP"))


class Attachment(Base):
    """Private image attachment reference; bytes are stored outside the database."""

    __tablename__ = "attachments"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    complaint_id: Mapped[int] = mapped_column(ForeignKey("complaints.id", ondelete="RESTRICT"), index=True)
    file_name: Mapped[str] = mapped_column(String(255), nullable=False)
    file_type: Mapped[str] = mapped_column(String(100), nullable=False)
    storage_ref: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    uploaded_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False, default=utc_now, server_default=text("CURRENT_TIMESTAMP"))


class Message(Base):
    """In-app message between a complainant and assigned authority."""

    __tablename__ = "messages"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    complaint_id: Mapped[int] = mapped_column(ForeignKey("complaints.id", ondelete="RESTRICT"), index=True)
    sender_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"), index=True)
    receiver_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"), index=True)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False, default=utc_now, server_default=text("CURRENT_TIMESTAMP"))
    read_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)


class StatusHistory(Base):
    """Audit trail for complaint status transitions."""

    __tablename__ = "status_history"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    complaint_id: Mapped[int] = mapped_column(ForeignKey("complaints.id", ondelete="RESTRICT"), index=True)
    changed_by: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"), index=True)
    previous_status: Mapped[ComplaintStatus | None] = mapped_column(
        SAEnum(ComplaintStatus, name="complaint_status", values_callable=enum_values, validate_strings=True, create_constraint=True),
        nullable=True,
    )
    new_status: Mapped[ComplaintStatus] = mapped_column(
        SAEnum(ComplaintStatus, name="complaint_status", values_callable=enum_values, validate_strings=True, create_constraint=True),
        nullable=False,
    )
    note: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False, default=utc_now, server_default=text("CURRENT_TIMESTAMP"))


class Escalation(Base):
    """Immediate complaint reassignment history for an escalation."""

    __tablename__ = "escalations"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    complaint_id: Mapped[int] = mapped_column(ForeignKey("complaints.id", ondelete="RESTRICT"), index=True)
    previous_authority_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"), index=True)
    new_authority_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"), index=True)
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False, default=utc_now, server_default=text("CURRENT_TIMESTAMP"))


class Notification(Base):
    """In-app notification addressed to a user."""

    __tablename__ = "notifications"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    complaint_id: Mapped[int | None] = mapped_column(ForeignKey("complaints.id", ondelete="SET NULL"), nullable=True, index=True)
    notification_type: Mapped[str] = mapped_column(String(64), nullable=False)
    message: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False, default=utc_now, server_default=text("CURRENT_TIMESTAMP"))
    read_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)


class PriorityHistory(Base):
    """Historical AI and current-priority assessments."""

    __tablename__ = "priority_history"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    complaint_id: Mapped[int] = mapped_column(ForeignKey("complaints.id", ondelete="RESTRICT"), index=True)
    previous_priority: Mapped[Priority | None] = mapped_column(
        SAEnum(Priority, name="priority", values_callable=enum_values, validate_strings=True, create_constraint=True), nullable=True
    )
    new_priority: Mapped[Priority] = mapped_column(
        SAEnum(Priority, name="priority", values_callable=enum_values, validate_strings=True, create_constraint=True), nullable=False
    )
    priority_score: Mapped[float] = mapped_column(Float, nullable=False)
    reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    assessed_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False, default=utc_now, server_default=text("CURRENT_TIMESTAMP"))


class AuditLog(Base):
    """Generic security and administrative audit event."""

    __tablename__ = "audit_log"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    actor_user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True)
    action: Mapped[str] = mapped_column(String(100), nullable=False)
    entity_type: Mapped[str] = mapped_column(String(100), nullable=False)
    entity_id: Mapped[str | None] = mapped_column(String(100), nullable=True)
    details_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False, default=utc_now, server_default=text("CURRENT_TIMESTAMP"))
