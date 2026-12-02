"""Complaint API response schemas."""
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field

from app.models.enums import AIStatus, ComplaintCategory, ComplaintStatus, Priority, UserRole


class AttachmentResponse(BaseModel):
    """Private attachment metadata and authorized retrieval URL."""

    id: int
    file_name: str
    file_type: str
    url: str


class ComplaintResponse(BaseModel):
    """Safe complaint submission confirmation."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    complaint_code: str
    title: str
    description: str
    selected_category: ComplaintCategory
    complainant_role: UserRole
    ai_category: ComplaintCategory | None = None
    mismatch_flag: bool | None = None
    status: ComplaintStatus
    ai_status: AIStatus
    ai_priority: Priority
    initial_priority: Priority
    current_priority: Priority
    priority_score: float
    priority_overridden_by: int | None = None
    priority_override_reason: str | None = None
    seriousness: int | None = None
    last_assessed_at: datetime | None = None
    created_at: datetime
    version: int
    withdrawn_at: datetime | None = None
    is_withdrawn: bool = False
    is_edited: bool = False
    assigned_authority_name: str | None = None
    access_level: str | None = None
    attachments: list[AttachmentResponse]


class ComplaintListResponse(BaseModel):
    """A paginated, visibility-filtered complaint result set."""

    items: list[ComplaintResponse]
    total: int
    page: int
    page_size: int


class StudentLookupResponse(BaseModel):
    """Minimal student identity for staff target confirmation."""

    usn: str
    name: str


class ComplaintRevisionResponse(BaseModel):
    """Previous complaint content visible to authorized complaint viewers."""

    id: int
    edited_by: int
    old_title: str
    old_description: str
    old_category: ComplaintCategory
    changes_json: dict = Field(default_factory=dict)
    edited_at: datetime


class WithdrawComplaintRequest(BaseModel):
    """Optional complainant-provided reason for withdrawing a complaint."""

    reason: str | None = Field(default=None, max_length=4000)


class PriorityOverrideRequest(BaseModel):
    """Requested manual priority label and mandatory audit reason."""

    priority: Priority
    reason: str = Field(min_length=1, max_length=2000)

