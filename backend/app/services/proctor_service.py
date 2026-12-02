"""Proctor roster queries and atomic student-assignment changes."""
from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy import exists, select
from sqlalchemy.exc import IntegrityError, OperationalError
from sqlalchemy.orm import Session

from app.models import ProctorAssignment, StudentProfile, User
from app.models.base import utc_now
from app.models.enums import UserRole


class ProctorServiceError(Exception):
    """Base class for safe Proctor roster operation errors."""


class ProctorAccessDenied(ProctorServiceError):
    """The acting account does not currently have the Proctor role."""


class StudentNotFound(ProctorServiceError):
    """The student does not exist or is outside the permitted lookup scope."""


class StudentDepartmentMismatch(ProctorServiceError):
    """The student is not in the acting Proctor's department."""


class StudentAlreadyAssigned(ProctorServiceError):
    """The student already has an active Proctor assignment."""


class AssignmentNotOwned(ProctorServiceError):
    """The student does not have an active assignment owned by this Proctor."""


@dataclass(frozen=True)
class StudentRosterItem:
    """Student information returned to a Proctor."""

    usn: str
    name: str


@dataclass(frozen=True)
class StudentSearchItem:
    """Department-scoped search result that reveals no other Proctor identity."""

    usn: str
    name: str
    already_assigned: bool


def _proctor(session: Session, proctor_id: int) -> User:
    user = session.get(User, proctor_id)
    if user is None or user.role != UserRole.PROCTOR or user.department_id is None:
        raise ProctorAccessDenied
    return user


def list_current_students(
    session: Session, proctor_id: int, query: str | None = None
) -> list[StudentRosterItem]:
    """List students currently assigned to a Proctor, optionally filtered by USN/name."""
    _proctor(session, proctor_id)
    statement = (
        select(StudentProfile.usn, User.name)
        .join(User, User.id == StudentProfile.user_id)
        .join(ProctorAssignment, ProctorAssignment.student_id == User.id)
        .where(
            ProctorAssignment.proctor_id == proctor_id,
            ProctorAssignment.is_active.is_(True),
        )
        .order_by(StudentProfile.usn)
    )
    term = (query or "").strip()
    if term:
        pattern = f"%{term}%"
        statement = statement.where(
            StudentProfile.usn.ilike(pattern) | User.name.ilike(pattern)
        )
    return [StudentRosterItem(usn=row.usn, name=row.name) for row in session.execute(statement)]


def search_department_students(
    session: Session, proctor_id: int, query: str
) -> list[StudentSearchItem]:
    """Search the acting Proctor's department without exposing assignment owners."""
    proctor = _proctor(session, proctor_id)
    term = query.strip()
    if not term:
        return []
    active_for_student = exists(
        select(ProctorAssignment.id).where(
            ProctorAssignment.student_id == User.id,
            ProctorAssignment.is_active.is_(True),
        )
    )
    pattern = f"%{term}%"
    rows = session.execute(
        select(StudentProfile.usn, User.name, active_for_student.label("already_assigned"))
        .join(User, User.id == StudentProfile.user_id)
        .where(
            User.role == UserRole.STUDENT,
            User.department_id == proctor.department_id,
            StudentProfile.usn.ilike(pattern) | User.name.ilike(pattern),
        )
        .order_by(StudentProfile.usn)
    )
    return [
        StudentSearchItem(usn=row.usn, name=row.name, already_assigned=bool(row.already_assigned))
        for row in rows
    ]


def add_student(session: Session, proctor_id: int, usn: str) -> StudentRosterItem:
    """Atomically add an unassigned same-department student to the Proctor."""
    proctor = _proctor(session, proctor_id)
    normalized_usn = usn.strip().upper()
    profile = session.scalar(
        select(StudentProfile)
        .join(User, User.id == StudentProfile.user_id)
        .where(StudentProfile.usn == normalized_usn, User.role == UserRole.STUDENT)
        .with_for_update()
    )
    if profile is None:
        raise StudentNotFound
    student = session.get(User, profile.user_id)
    if student is None:
        raise StudentNotFound
    if student.department_id != proctor.department_id:
        raise StudentDepartmentMismatch
    active = session.scalar(
        select(ProctorAssignment).where(
            ProctorAssignment.student_id == student.id,
            ProctorAssignment.is_active.is_(True),
        )
    )
    if active is not None or profile.current_proctor_id is not None:
        raise StudentAlreadyAssigned

    now = utc_now()
    session.add(
        ProctorAssignment(
            proctor_id=proctor.id,
            student_id=student.id,
            start_date=now,
            is_active=True,
        )
    )
    profile.current_proctor_id = proctor.id
    try:
        session.flush()
        session.commit()
    except (IntegrityError, OperationalError):
        session.rollback()
        # The partial unique index is the final arbiter under concurrent requests.
        winner = session.scalar(
            select(ProctorAssignment.id).where(
                ProctorAssignment.student_id == student.id,
                ProctorAssignment.is_active.is_(True),
            )
        )
        if winner is not None:
            raise StudentAlreadyAssigned from None
        raise
    return StudentRosterItem(usn=profile.usn, name=student.name)


def remove_student(session: Session, proctor_id: int, usn: str) -> None:
    """End this Proctor's active assignment without changing complaint records."""
    proctor = _proctor(session, proctor_id)
    normalized_usn = usn.strip().upper()
    profile = session.scalar(
        select(StudentProfile)
        .join(User, User.id == StudentProfile.user_id)
        .where(
            StudentProfile.usn == normalized_usn,
            User.role == UserRole.STUDENT,
            User.department_id == proctor.department_id,
        )
        .with_for_update()
    )
    if profile is None:
        raise StudentNotFound
    assignment = session.scalar(
        select(ProctorAssignment).where(
            ProctorAssignment.student_id == profile.user_id,
            ProctorAssignment.proctor_id == proctor.id,
            ProctorAssignment.is_active.is_(True),
        )
    )
    if assignment is None or profile.current_proctor_id != proctor.id:
        raise AssignmentNotOwned
    assignment.is_active = False
    assignment.end_date = utc_now()
    profile.current_proctor_id = None
    session.commit()
