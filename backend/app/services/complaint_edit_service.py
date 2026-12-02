"""Atomic complainant edit and withdrawal operations."""
from __future__ import annotations

import uuid
from pathlib import Path
from typing import Sequence

from sqlalchemy import select
from sqlalchemy.orm import Session
from sqlalchemy.orm.exc import StaleDataError

from app.ai.providers import AIProvider
from app.models import Attachment, Complaint, ComplaintRevision, Notification, PriorityHistory, StatusHistory, User
from app.models.base import utc_now
from app.models.enums import ComplaintCategory, ComplaintStatus
from app.services.ai_service import add_ai_analysis_audit, analyze_complaint_record, apply_analysis_result
from app.services.complaint_service import (
    ImageValidationError,
    UploadedImage,
    _validated_image,
    sanitize_text,
)
from app.services.priority_service import assess_priority
from app.services.routing_service import (
    InvalidRoutingCategory,
    RoutingError,
    create_assignment_notification,
    route_complaint,
)


class ComplaintLifecycleError(Exception):
    """Base error for complainant edit and withdrawal operations."""


class ComplaintNotFound(ComplaintLifecycleError):
    """Complaint is missing or is not owned by the acting complainant."""


class VersionConflict(ComplaintLifecycleError):
    """The caller's expected complaint version is stale."""


class EditStateConflict(ComplaintLifecycleError):
    """Current complaint state does not allow the requested edit or withdrawal."""


class AttachmentNotFound(ComplaintLifecycleError):
    """One or more requested attachments do not belong to this complaint."""


def edit_complaint(
    session: Session,
    user: User,
    complaint_id: int,
    expected_version: int,
    title: str | None = None,
    description: str | None = None,
    category: ComplaintCategory | None = None,
    add_images: Sequence[UploadedImage] = (),
    remove_attachment_ids: Sequence[int] = (),
    upload_dir: Path = Path("uploads"),
    provider: AIProvider | None = None,
) -> Complaint:
    """Apply all supplied changes, routing, revision and notifications atomically."""
    complaint = session.get(Complaint, complaint_id)
    if complaint is None or complaint.complainant_id != user.id:
        raise ComplaintNotFound
    if complaint.status == ComplaintStatus.RESOLVED or complaint.withdrawn_at is not None:
        raise EditStateConflict("Resolved or withdrawn complaints cannot be edited.")
    if complaint.version != expected_version:
        raise VersionConflict("Complaint changed since it was loaded; refresh and try again.")

    selected_category = category or complaint.selected_category
    category_changed = selected_category != complaint.selected_category
    if category_changed and complaint.status != ComplaintStatus.PENDING:
        raise EditStateConflict("Category can only be changed while the complaint is Pending.")
    clean_title = sanitize_text(title) if title is not None else complaint.title
    clean_description = sanitize_text(description) if description is not None else complaint.description
    if not 5 <= len(clean_title) <= 150:
        raise ComplaintEditValidationError("Title must be between 5 and 150 characters after sanitization.")
    if not 20 <= len(clean_description) <= 4000:
        raise ComplaintEditValidationError("Description must be between 20 and 4000 characters after sanitization.")
    if title is None and description is None and not category_changed and not add_images and not remove_attachment_ids:
        raise ComplaintEditValidationError("Provide at least one complaint change.")

    current_attachments = session.scalars(
        select(Attachment).where(Attachment.complaint_id == complaint.id)
    ).all()
    removing_ids = set(remove_attachment_ids)
    attachment_by_id = {item.id: item for item in current_attachments}
    if not removing_ids.issubset(attachment_by_id):
        raise AttachmentNotFound("One or more attachments do not belong to this complaint.")
    if len(current_attachments) - len(removing_ids) + len(add_images) > 3:
        raise ComplaintEditValidationError("No more than 3 images may be attached to a complaint.")
    validated_images = [(_validated_image(item), Path(item.filename or "image").name) for item in add_images]
    old_title = complaint.title
    old_description = complaint.description
    old_category = complaint.selected_category
    old_authority_id = complaint.assigned_authority_id
    old_status = complaint.status
    old_attachments = [attachment_by_id[item_id] for item_id in removing_ids]
    old_storage_refs = [item.storage_ref for item in old_attachments]
    change_record: dict[str, object] = {}
    if clean_title != old_title:
        change_record["title"] = {"old": old_title, "new": clean_title}
    if clean_description != old_description:
        change_record["description"] = {"old": old_description, "new": clean_description}
    if category_changed:
        change_record["category"] = {"old": old_category.value, "new": selected_category.value}
    if add_images:
        change_record["added_images"] = [Path(item.filename or "image").name for item in add_images]
    if removing_ids:
        change_record["removed_attachment_ids"] = sorted(removing_ids)

    created_paths: list[Path] = []
    committed = False
    try:
        complaint.title = clean_title
        complaint.description = clean_description
        if category_changed:
            complaint.selected_category = selected_category
            try:
                new_authority = route_complaint(session, complaint)
            except InvalidRoutingCategory as exc:
                raise ComplaintEditValidationError(str(exc)) from exc
            except RoutingError as exc:
                raise ComplaintEditValidationError(str(exc)) from exc
            session.add(
                StatusHistory(
                    complaint_id=complaint.id,
                    changed_by=user.id,
                    previous_status=old_status,
                    new_status=old_status,
                    note=(
                        "Complaint category changed and authority moved from "
                        f"user {old_authority_id} to user {new_authority.id}."
                    ),
                )
            )
            session.add(
                Notification(
                    user_id=old_authority_id,
                    complaint_id=complaint.id,
                    notification_type="COMPLAINT_MOVED",
                    message=f"Complaint {complaint.complaint_code} was moved to another authority.",
                )
            )
            create_assignment_notification(session, complaint, new_authority.id)

        session.add(
            ComplaintRevision(
                complaint_id=complaint.id,
                edited_by=user.id,
                old_title=old_title,
                old_description=old_description,
                old_category=old_category,
                changes_json=change_record,
            )
        )
        for attachment in old_attachments:
            session.delete(attachment)
        upload_dir.mkdir(parents=True, exist_ok=True)
        for (content, content_type, extension), original_name in validated_images:
            storage_ref = f"{uuid.uuid4().hex}{extension}"
            destination = upload_dir / storage_ref
            destination.write_bytes(content)
            created_paths.append(destination)
            session.add(
                Attachment(
                    complaint_id=complaint.id,
                    file_name=original_name,
                    file_type=content_type,
                    storage_ref=storage_ref,
                )
            )
        complaint.updated_at = utc_now()
        session.add(
            Notification(
                user_id=complaint.assigned_authority_id,
                complaint_id=complaint.id,
                notification_type="COMPLAINT_EDITED",
                message=f"Complaint {complaint.complaint_code} was edited by its complainant.",
            )
        )
        previous_priority = complaint.current_priority
        result = analyze_complaint_record(complaint, provider=provider)
        apply_analysis_result(complaint, result)
        assess_priority(complaint, reset_current=True)
        add_ai_analysis_audit(session, complaint)
        if complaint.current_priority != previous_priority:
            session.add(
                PriorityHistory(
                    complaint_id=complaint.id,
                    previous_priority=previous_priority,
                    new_priority=complaint.current_priority,
                    priority_score=complaint.priority_score,
                    assessed_by=None,
                    reason="Complaint content edit updated priority.",
                )
            )
        session.flush()
        session.commit()
        committed = True
        session.refresh(complaint)
    except StaleDataError as exc:
        session.rollback()
        if not committed:
            _remove_new_files(created_paths)
        raise VersionConflict("Complaint changed while it was being edited; refresh and try again.") from exc
    except Exception:
        session.rollback()
        if not committed:
            _remove_new_files(created_paths)
        raise

    for storage_ref in old_storage_refs:
        try:
            (upload_dir / storage_ref).unlink(missing_ok=True)
        except OSError:
            # Database metadata is authoritative; an orphan can be cleaned later.
            pass
    return complaint


class ComplaintEditValidationError(ComplaintLifecycleError):
    """Edited fields or attachment changes violate complaint rules."""


def withdraw_complaint(
    session: Session,
    user: User,
    complaint_id: int,
    reason: str | None = None,
) -> Complaint:
    """Withdraw a non-resolved owned complaint without deleting related records."""
    complaint = session.get(Complaint, complaint_id)
    if complaint is None or complaint.complainant_id != user.id:
        raise ComplaintNotFound
    if complaint.status == ComplaintStatus.RESOLVED:
        raise EditStateConflict("Resolved complaints cannot be withdrawn.")
    if complaint.withdrawn_at is not None:
        raise EditStateConflict("Complaint has already been withdrawn.")
    cleaned_reason = sanitize_text(reason) if reason is not None else None
    complaint.withdrawn_at = utc_now()
    complaint.withdrawn_reason = cleaned_reason or None
    complaint.updated_at = utc_now()
    session.add(
        Notification(
            user_id=complaint.assigned_authority_id,
            complaint_id=complaint.id,
            notification_type="COMPLAINT_WITHDRAWN",
            message=f"Complaint {complaint.complaint_code} was withdrawn by its complainant.",
        )
    )
    try:
        session.commit()
        session.refresh(complaint)
    except StaleDataError as exc:
        session.rollback()
        raise VersionConflict("Complaint changed while it was being withdrawn; refresh and try again.") from exc
    return complaint


def _remove_new_files(paths: Sequence[Path]) -> None:
    for path in paths:
        path.unlink(missing_ok=True)
