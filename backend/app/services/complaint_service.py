"""Complaint submission, category routing, assessment hooks, and image persistence."""
from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from html.parser import HTMLParser
from pathlib import Path
from typing import Sequence

from PIL import Image, UnidentifiedImageError
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import (
    Attachment,
    Complaint,
    StatusHistory,
    User,
)
from app.models.base import utc_now
from app.models.enums import AIStatus, ComplaintCategory, ComplaintStatus, Priority
from app.services.routing_service import (
    InvalidRoutingCategory,
    MissingAuthority,
    RoutingError,
    create_assignment_notification,
    route_complaint,
)

MAX_IMAGE_BYTES = 5 * 1024 * 1024
MAX_IMAGES = 3
ALLOWED_FORMATS = {"JPEG": ("image/jpeg", ".jpg"), "PNG": ("image/png", ".png"), "WEBP": ("image/webp", ".webp")}


class ComplaintSubmissionError(Exception):
    """Expected user-facing complaint validation or routing failure."""


class ComplaintValidationError(ComplaintSubmissionError):
    """Submitted complaint fields or category are invalid for the user's role."""


class ComplaintRoutingError(ComplaintSubmissionError):
    """A required target student or authority cannot be resolved."""


class ImageValidationError(ComplaintSubmissionError):
    """One uploaded image failed validation, with its original file name."""

    def __init__(self, filename: str, reason: str) -> None:
        self.filename = filename
        self.reason = reason
        super().__init__(f"{filename}: {reason}")


@dataclass(frozen=True)
class UploadedImage:
    """An image's original name and raw uploaded bytes."""

    filename: str
    content: bytes


class _PlainTextParser(HTMLParser):
    """Remove markup and active content while retaining ordinary text."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self.suppressed = 0

    def handle_starttag(self, tag: str, attrs) -> None:  # type: ignore[no-untyped-def]
        if tag.lower() in {"script", "style"}:
            self.suppressed += 1

    def handle_endtag(self, tag: str) -> None:
        if tag.lower() in {"script", "style"} and self.suppressed:
            self.suppressed -= 1

    def handle_data(self, data: str) -> None:
        if not self.suppressed:
            self.parts.append(data)


def sanitize_text(value: str) -> str:
    """Strip HTML markup, script/style content and non-printable controls."""
    parser = _PlainTextParser()
    parser.feed(value)
    text = "".join(parser.parts)
    return "".join(char for char in text if char in "\n\r\t" or char.isprintable()).strip()


def _validated_image(upload: UploadedImage) -> tuple[bytes, str, str]:
    filename = Path(upload.filename or "upload").name
    suffix = Path(filename).suffix.lower()
    if len(upload.content) > MAX_IMAGE_BYTES:
        raise ImageValidationError(filename, "file exceeds the 5 MB limit")
    if not upload.content:
        raise ImageValidationError(filename, "file is empty or not a supported image")
    try:
        from io import BytesIO

        with Image.open(BytesIO(upload.content)) as image:
            image_format = image.format
            image.verify()
        if image_format not in ALLOWED_FORMATS:
            raise ImageValidationError(filename, "only JPG, PNG, and WEBP images are allowed")
        content_type, extension = ALLOWED_FORMATS[image_format]
        if suffix not in {extension, ".jpeg" if image_format == "JPEG" else extension}:
            raise ImageValidationError(filename, "file extension does not match its image content")
        with Image.open(BytesIO(upload.content)) as image:
            image.load()
            clean = Image.new(image.mode, image.size)
            clean.putdata(list(image.get_flattened_data()))
            output = BytesIO()
            clean.save(output, format=image_format)
        return output.getvalue(), content_type, extension
    except ImageValidationError:
        raise
    except (UnidentifiedImageError, OSError, ValueError) as exc:
        raise ImageValidationError(filename, "file is not a valid supported image") from exc


def submit_complaint(
    session: Session,
    complainant: User,
    title: str,
    description: str,
    category: ComplaintCategory,
    target_usn: str | None,
    images: Sequence[UploadedImage],
    upload_dir: Path,
    now: datetime | None = None,
) -> Complaint:
    """Validate, route and save one complaint and its images atomically."""
    clean_title = sanitize_text(title)
    clean_description = sanitize_text(description)
    if not 5 <= len(clean_title) <= 150:
        raise ComplaintValidationError("Title must be between 5 and 150 characters after sanitization.")
    if not 20 <= len(clean_description) <= 4000:
        raise ComplaintValidationError("Description must be between 20 and 4000 characters after sanitization.")
    if len(images) > MAX_IMAGES:
        raise ImageValidationError(images[MAX_IMAGES].filename, "no more than 3 images may be attached")
    validated = [(_validated_image(item), Path(item.filename or "image").name) for item in images]
    created_paths: list[Path] = []
    committed = False
    try:
        timestamp = now or utc_now()
        year = timestamp.astimezone(timezone.utc).year
        sequence = session.scalar(
            select(func.count(Complaint.id)).where(Complaint.complaint_code.like(f"CMP-{year}-%"))
        ) or 0
        complaint = Complaint(
            complaint_code=f"CMP-{year}-{sequence + 1:06d}",
            complainant_id=complainant.id,
            complainant_role=complainant.role,
            title=clean_title,
            description=clean_description,
            selected_category=category,
            target_student_id=None,
            department_id=complainant.department_id,
            assigned_authority_id=None,
            status=ComplaintStatus.PENDING,
            ai_status=AIStatus.PENDING,
            ai_priority=Priority.MEDIUM,
            initial_priority=Priority.MEDIUM,
            current_priority=Priority.MEDIUM,
            priority_score=0.0,
        )
        try:
            authority = route_complaint(session, complaint, target_usn=target_usn)
        except InvalidRoutingCategory as exc:
            raise ComplaintValidationError(str(exc)) from exc
        except (MissingAuthority, RoutingError) as exc:
            raise ComplaintRoutingError(str(exc)) from exc
        session.add(complaint)
        session.flush()
        session.add(
            StatusHistory(
                complaint_id=complaint.id,
                changed_by=complainant.id,
                previous_status=None,
                new_status=ComplaintStatus.PENDING,
                note="Complaint submitted.",
            )
        )
        create_assignment_notification(session, complaint, authority.id)
        upload_dir.mkdir(parents=True, exist_ok=True)
        for (content, content_type, extension), original_name in validated:
            storage_name = f"{uuid.uuid4().hex}{extension}"
            destination = upload_dir / storage_name
            destination.write_bytes(content)
            created_paths.append(destination)
            session.add(
                Attachment(
                    complaint_id=complaint.id,
                    file_name=original_name,
                    file_type=content_type,
                    storage_ref=storage_name,
                )
            )
        session.commit()
        committed = True
        session.refresh(complaint)
        # The durable complaint transaction has completed; AI failure is isolated.
        from app.services.ai_service import analyze_complaint

        analyze_complaint(session, complaint.id, initial=True)
        session.refresh(complaint)
        return complaint
    except Exception:
        session.rollback()
        if not committed:
            for path in created_paths:
                path.unlink(missing_ok=True)
        raise
