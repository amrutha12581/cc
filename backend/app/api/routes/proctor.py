"""Proctor-only endpoints for managing same-department student assignments."""
from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy.orm import Session

from app.core.deps import get_current_user, get_db, require_roles
from app.models import User
from app.models.enums import UserRole
from app.schemas.proctor import AddStudentRequest, StudentRosterResponse, StudentSearchResponse
from app.services.proctor_service import (
    AssignmentNotOwned,
    ProctorAccessDenied,
    StudentAlreadyAssigned,
    StudentDepartmentMismatch,
    StudentNotFound,
    add_student,
    list_current_students,
    remove_student,
    search_department_students,
)

router = APIRouter(
    prefix="/api/proctor/students",
    tags=["Proctor student management"],
    dependencies=[Depends(require_roles(UserRole.PROCTOR))],
)


@router.get("", response_model=list[StudentRosterResponse])
def current_students(
    q: str | None = Query(default=None, max_length=100),
    proctor: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[StudentRosterResponse]:
    """List this Proctor's current students, optionally searching USN or name."""
    try:
        return [
            StudentRosterResponse(usn=item.usn, name=item.name)
            for item in list_current_students(db, proctor.id, q)
        ]
    except ProctorAccessDenied:
        raise HTTPException(status_code=403, detail="Proctor access required.") from None


@router.get("/search", response_model=list[StudentSearchResponse])
def search_students(
    q: str = Query(..., min_length=1, max_length=100),
    proctor: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[StudentSearchResponse]:
    """Search same-department students without revealing another Proctor's identity."""
    try:
        return [
            StudentSearchResponse(
                usn=item.usn,
                name=item.name,
                already_assigned=item.already_assigned,
            )
            for item in search_department_students(db, proctor.id, q)
        ]
    except ProctorAccessDenied:
        raise HTTPException(status_code=403, detail="Proctor access required.") from None


@router.post("", response_model=StudentRosterResponse, status_code=status.HTTP_201_CREATED)
def add_student_to_roster(
    request: AddStudentRequest,
    proctor: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> StudentRosterResponse:
    """Create one dated Proctor assignment and synchronize the student profile."""
    try:
        item = add_student(db, proctor.id, request.usn)
    except StudentAlreadyAssigned:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="This student already has an active Proctor assignment.",
        ) from None
    except StudentDepartmentMismatch:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Students can only be assigned within your department.",
        ) from None
    except StudentNotFound:
        raise HTTPException(status_code=404, detail="Student was not found.") from None
    except ProctorAccessDenied:
        raise HTTPException(status_code=403, detail="Proctor access required.") from None
    return StudentRosterResponse(usn=item.usn, name=item.name)


@router.delete("/{usn}", status_code=status.HTTP_204_NO_CONTENT)
def remove_student_from_roster(
    usn: str,
    proctor: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Response:
    """End only this Proctor's assignment; complaint and status history stay intact."""
    try:
        remove_student(db, proctor.id, usn)
    except AssignmentNotOwned:
        raise HTTPException(status_code=404, detail="No active assignment for this student.") from None
    except StudentNotFound:
        raise HTTPException(status_code=404, detail="Student was not found.") from None
    except ProctorAccessDenied:
        raise HTTPException(status_code=403, detail="Proctor access required.") from None
    return Response(status_code=status.HTTP_204_NO_CONTENT)
