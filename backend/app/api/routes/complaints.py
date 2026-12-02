"""Complaint submission and private image retrieval endpoints."""
from datetime import datetime
from pathlib import Path

from fastapi import APIRouter, Body, Depends, File, Form, HTTPException, Query, UploadFile, status
from fastapi.responses import FileResponse
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.deps import get_current_user, get_db, require_roles
from app.models import Attachment, Complaint, ComplaintRevision, StudentProfile, User
from app.models.enums import ComplaintCategory, ComplaintStatus, Priority, UserRole
from app.schemas.complaints import (
    AttachmentResponse,
    ComplaintListResponse,
    ComplaintResponse,
    ComplaintRevisionResponse,
    PriorityOverrideRequest,
    StudentLookupResponse,
    WithdrawComplaintRequest,
)
from app.services.access import (
    ComplaintAccess,
    can_view_complaint,
    visible_complaints_query,
)
from app.services.complaint_service import (
    ComplaintSubmissionError,
    ImageValidationError,
    MAX_IMAGE_BYTES,
    UploadedImage,
    submit_complaint,
)
from app.services.complaint_edit_service import (
    AttachmentNotFound,
    ComplaintEditValidationError,
    ComplaintNotFound,
    EditStateConflict,
    VersionConflict,
    edit_complaint,
    withdraw_complaint,
)
from app.services.priority_service import (
    PriorityAuthorizationError,
    PriorityStateError,
    override_priority,
)

router = APIRouter(tags=["complaints"])


@router.post("/api/complaints", response_model=ComplaintResponse, status_code=status.HTTP_201_CREATED)
async def create_complaint(
    title: str = Form(...),
    description: str = Form(...),
    category: ComplaintCategory = Form(...),
    target_usn: str | None = Form(default=None),
    images: list[UploadFile] = File(default=[]),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ComplaintResponse:
    """Submit a complaint and optional verified private images."""
    if user.role not in {UserRole.STUDENT, UserRole.STAFF, UserRole.PROCTOR}:
        raise HTTPException(status_code=403, detail="Only students and staff may submit complaints.")
    uploaded: list[UploadedImage] = []
    for image in images:
        payload = await image.read(MAX_IMAGE_BYTES + 1)
        uploaded.append(UploadedImage(filename=image.filename or "upload", content=payload))
    try:
        complaint = submit_complaint(
            db,
            user,
            title,
            description,
            category,
            target_usn,
            uploaded,
            settings.upload_dir,
        )
    except ImageValidationError as exc:
        raise HTTPException(status_code=422, detail={"file": exc.filename, "reason": exc.reason}) from None
    except ComplaintSubmissionError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from None
    attachment_rows = db.scalars(
        select(Attachment).where(Attachment.complaint_id == complaint.id).order_by(Attachment.id)
    ).all()
    return ComplaintResponse(
        id=complaint.id,
        complaint_code=complaint.complaint_code,
        title=complaint.title,
        description=complaint.description,
        selected_category=complaint.selected_category,
        complainant_role=complaint.complainant_role,
        status=complaint.status,
        ai_status=complaint.ai_status,
        ai_priority=complaint.ai_priority,
        initial_priority=complaint.initial_priority,
        current_priority=complaint.current_priority,
        priority_score=complaint.priority_score,
        priority_overridden_by=complaint.priority_overridden_by,
        priority_override_reason=complaint.priority_override_reason,
        seriousness=None,
        last_assessed_at=complaint.last_assessed_at,
        created_at=complaint.created_at,
        version=complaint.version,
        withdrawn_at=complaint.withdrawn_at,
        attachments=[
            AttachmentResponse(
                id=item.id,
                file_name=item.file_name,
                file_type=item.file_type,
                url=f"/api/attachments/{item.id}",
            )
            for item in attachment_rows
        ],
    )


def _response_for_complaint(
    db: Session, complaint: Complaint, user: User | None = None
) -> ComplaintResponse:
    attachment_rows = db.scalars(
        select(Attachment).where(Attachment.complaint_id == complaint.id).order_by(Attachment.id)
    ).all()
    access = can_view_complaint(user, complaint) if user is not None else ComplaintAccess.NONE
    authority_view = (
        user is not None
        and user.id != complaint.complainant_id
        and user.role in {UserRole.PROCTOR, UserRole.HOD, UserRole.PRINCIPAL}
        and access != ComplaintAccess.NONE
    )
    assigned_authority = db.get(User, complaint.assigned_authority_id)
    edited = db.scalar(
        select(ComplaintRevision.id).where(ComplaintRevision.complaint_id == complaint.id).limit(1)
    ) is not None
    return ComplaintResponse(
        id=complaint.id,
        complaint_code=complaint.complaint_code,
        title=complaint.title,
        description=complaint.description,
        selected_category=complaint.selected_category,
        complainant_role=complaint.complainant_role,
        ai_category=complaint.ai_category if authority_view else None,
        mismatch_flag=complaint.mismatch_flag if authority_view else None,
        status=complaint.status,
        ai_status=complaint.ai_status,
        ai_priority=complaint.ai_priority,
        initial_priority=complaint.initial_priority,
        current_priority=complaint.current_priority,
        priority_score=complaint.priority_score,
        priority_overridden_by=complaint.priority_overridden_by,
        priority_override_reason=complaint.priority_override_reason,
        seriousness=complaint.seriousness if authority_view else None,
        last_assessed_at=complaint.last_assessed_at,
        created_at=complaint.created_at,
        version=complaint.version,
        withdrawn_at=complaint.withdrawn_at,
        is_withdrawn=complaint.withdrawn_at is not None,
        is_edited=edited,
        assigned_authority_name=assigned_authority.name if assigned_authority else None,
        access_level=access.name if user is not None else None,
        attachments=[
            AttachmentResponse(
                id=item.id,
                file_name=item.file_name,
                file_type=item.file_type,
                url=f"/api/attachments/{item.id}",
            )
            for item in attachment_rows
        ],
    )


@router.get("/api/complaints", response_model=ComplaintListResponse)
def list_complaints(
    status_filter: ComplaintStatus | None = Query(default=None, alias="status"),
    priority: Priority | None = Query(default=None),
    category: ComplaintCategory | None = Query(default=None),
    withdrawn: bool | None = Query(default=None),
    search: str | None = Query(default=None, max_length=200),
    date_from: datetime | None = Query(default=None),
    date_to: datetime | None = Query(default=None),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ComplaintListResponse:
    """List only complaints visible through the centralized access policy."""
    if date_from and date_to and date_from > date_to:
        raise HTTPException(status_code=422, detail="date_from must be earlier than date_to.")
    query = visible_complaints_query(
        db,
        user,
        status=status_filter,
        priority=priority,
        category=category,
        withdrawn=withdrawn,
        search=search,
        date_from=date_from,
        date_to=date_to,
    )
    total = query.order_by(None).count()
    rows = query.offset((page - 1) * page_size).limit(page_size).all()
    return ComplaintListResponse(
        items=[_response_for_complaint(db, row, user) for row in rows],
        total=total,
        page=page,
        page_size=page_size,
    )


@router.get("/api/dashboard/summary")
def dashboard_summary(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    """Count visible active complaints by status and current priority."""
    scoped = visible_complaints_query(db, user).subquery()
    status_counts = {item.value: 0 for item in ComplaintStatus}
    priority_counts = {item.value: 0 for item in Priority}
    for value, count in db.execute(
        select(scoped.c.status, func.count()).group_by(scoped.c.status)
    ):
        status_counts[value.value if hasattr(value, "value") else value] = count
    for value, count in db.execute(
        select(scoped.c.current_priority, func.count()).group_by(scoped.c.current_priority)
    ):
        priority_counts[value.value if hasattr(value, "value") else value] = count
    total = sum(status_counts.values())
    return {"total": total, "by_status": status_counts, "by_priority": priority_counts}


@router.get("/api/complaints/{complaint_id}", response_model=ComplaintResponse)
def get_complaint(
    complaint_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ComplaintResponse:
    """Return a complaint only through the central visibility policy."""
    complaint = db.get(Complaint, complaint_id)
    if complaint is None or can_view_complaint(user, complaint) == ComplaintAccess.NONE:
        raise HTTPException(status_code=404, detail="Complaint not found.")
    return _response_for_complaint(db, complaint, user)


@router.patch("/api/complaints/{complaint_id}", response_model=ComplaintResponse)
async def patch_complaint(
    complaint_id: int,
    expected_version: int = Form(..., ge=1),
    title: str | None = Form(default=None),
    description: str | None = Form(default=None),
    category: ComplaintCategory | None = Form(default=None),
    add_images: list[UploadFile] = File(default=[]),
    remove_attachment_ids: list[int] = Form(default=[]),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ComplaintResponse:
    """Edit a complainant's Pending or In Progress complaint atomically."""
    uploads = [
        UploadedImage(filename=image.filename or "upload", content=await image.read(MAX_IMAGE_BYTES + 1))
        for image in add_images
    ]
    try:
        complaint = edit_complaint(
            db,
            user,
            complaint_id,
            expected_version,
            title=title,
            description=description,
            category=category,
            add_images=uploads,
            remove_attachment_ids=remove_attachment_ids,
            upload_dir=settings.upload_dir,
        )
    except ComplaintNotFound:
        raise HTTPException(status_code=404, detail="Complaint not found.") from None
    except (VersionConflict, EditStateConflict) as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from None
    except AttachmentNotFound as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from None
    except ImageValidationError as exc:
        raise HTTPException(status_code=422, detail={"file": exc.filename, "reason": exc.reason}) from None
    except ComplaintEditValidationError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from None
    return _response_for_complaint(db, complaint, user)


@router.post("/api/complaints/{complaint_id}/withdraw", response_model=ComplaintResponse)
def withdraw(
    complaint_id: int,
    request: WithdrawComplaintRequest | None = Body(default=None),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ComplaintResponse:
    """Withdraw an owned complaint without changing its status or history."""
    try:
        complaint = withdraw_complaint(
            db,
            user,
            complaint_id,
            reason=request.reason if request else None,
        )
    except ComplaintNotFound:
        raise HTTPException(status_code=404, detail="Complaint not found.") from None
    except (VersionConflict, EditStateConflict) as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from None
    return _response_for_complaint(db, complaint, user)


@router.patch("/api/complaints/{complaint_id}/priority", response_model=ComplaintResponse)
def change_priority(
    complaint_id: int,
    request: PriorityOverrideRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ComplaintResponse:
    """Allow the currently assigned authority to set a reasoned manual priority."""
    try:
        complaint = override_priority(
            db,
            user,
            complaint_id,
            request.priority,
            request.reason,
        )
    except PriorityAuthorizationError:
        raise HTTPException(status_code=404, detail="Complaint not found.") from None
    except PriorityStateError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from None
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from None
    return _response_for_complaint(db, complaint, user)


@router.get(
    "/api/complaints/{complaint_id}/revisions",
    response_model=list[ComplaintRevisionResponse],
)
def complaint_revisions(
    complaint_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[ComplaintRevisionResponse]:
    """List revisions only for users authorized to view the complaint."""
    complaint = db.get(Complaint, complaint_id)
    if complaint is None or can_view_complaint(user, complaint) == ComplaintAccess.NONE:
        raise HTTPException(status_code=404, detail="Complaint not found.")
    rows = db.scalars(
        select(ComplaintRevision)
        .where(ComplaintRevision.complaint_id == complaint_id)
        .order_by(ComplaintRevision.edited_at, ComplaintRevision.id)
    ).all()
    return [ComplaintRevisionResponse.model_validate(row, from_attributes=True) for row in rows]


@router.get(
    "/api/users/students/lookup",
    response_model=StudentLookupResponse,
    dependencies=[Depends(require_roles(UserRole.STAFF))],
)
def lookup_student(
    usn: str = Query(..., min_length=1, max_length=128),
    db: Session = Depends(get_db),
) -> StudentLookupResponse:
    """Return only a student's name and USN to staff for target confirmation."""
    row = db.execute(
        select(StudentProfile.usn, User.name)
        .join(User, User.id == StudentProfile.user_id)
        .where(StudentProfile.usn == usn.strip().upper(), User.role == UserRole.STUDENT)
    ).first()
    if row is None:
        raise HTTPException(status_code=404, detail="Student not found.")
    return StudentLookupResponse(usn=row.usn, name=row.name)


@router.get("/api/attachments/{attachment_id}")
def get_attachment(
    attachment_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Stream an image only after the centralized complaint access check passes."""
    attachment = db.get(Attachment, attachment_id)
    if attachment is None:
        raise HTTPException(status_code=404, detail="Attachment not found.")
    complaint = db.get(Complaint, attachment.complaint_id)
    if complaint is None or can_view_complaint(user, complaint) == ComplaintAccess.NONE:
        raise HTTPException(status_code=404, detail="Attachment not found.")
    root = settings.upload_dir.resolve()
    path = (root / attachment.storage_ref).resolve()
    if path.parent != root or not path.is_file():
        raise HTTPException(status_code=404, detail="Attachment not found.")
    return FileResponse(path, media_type=attachment.file_type, filename=attachment.file_name)

