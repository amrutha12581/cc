"""Category-driven complaint authority routing and assignment notifications."""
from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Complaint, Department, Notification, ProctorAssignment, StudentProfile, User
from app.models.enums import ComplaintCategory, UserRole


class RoutingError(Exception):
    """A complaint cannot be routed under the configured authority rules."""


class InvalidRoutingCategory(RoutingError):
    """The selected category is not permitted for the complainant's role."""


class MissingAuthority(RoutingError):
    """The required Proctor, HOD or Principal is not configured."""


def route_complaint(
    session: Session,
    complaint: Complaint,
    target_usn: str | None = None,
) -> User:
    """Assign the complaint's authority from its selected category, never AI output.

    The caller owns the transaction and must add the returned notification only
    after the complaint has been flushed and has an ID.
    """
    complainant = session.get(User, complaint.complainant_id)
    if complainant is None:
        raise RoutingError("Complaint submitter was not found.")
    student_categories = {
        ComplaintCategory.ACADEMIC,
        ComplaintCategory.DEPARTMENT,
        ComplaintCategory.INFRASTRUCTURE,
        ComplaintCategory.OTHER,
    }
    staff_categories = {
        ComplaintCategory.STUDENT_RELATED,
        ComplaintCategory.DEPARTMENT,
        ComplaintCategory.INFRASTRUCTURE,
        ComplaintCategory.OTHER,
    }
    allowed = student_categories if complainant.role == UserRole.STUDENT else staff_categories
    if complaint.selected_category not in allowed:
        raise InvalidRoutingCategory("Selected category is not available for this role.")

    category = complaint.selected_category
    if category != ComplaintCategory.STUDENT_RELATED:
        complaint.target_student_id = None
    if category == ComplaintCategory.ACADEMIC:
        profile = session.get(StudentProfile, complainant.id)
        authority = _active_student_proctor(session, complainant.id, profile.current_proctor_id if profile else None)
        if authority is None:
            raise MissingAuthority("Academic complaints require an active Proctor assignment; contact administration.")
    elif category == ComplaintCategory.STUDENT_RELATED:
        if target_usn and target_usn.strip():
            profile = session.scalar(
                select(StudentProfile).where(StudentProfile.usn == target_usn.strip().upper())
            )
        elif complaint.target_student_id is not None:
            profile = session.get(StudentProfile, complaint.target_student_id)
        else:
            raise InvalidRoutingCategory("target_usn is required for STUDENT_RELATED complaints.")
        target_student = session.get(User, profile.user_id) if profile else None
        if target_student is None:
            raise RoutingError("The target student USN was not found.")
        complaint.target_student_id = target_student.id
        authority = _active_student_proctor(session, target_student.id, profile.current_proctor_id)
        if authority is None:
            authority = _active_hod(session, target_student.department_id)
            if authority is None:
                raise _missing_hod(session, target_student.department_id)
    elif category in {ComplaintCategory.DEPARTMENT, ComplaintCategory.INFRASTRUCTURE}:
        authority = _active_hod(session, complainant.department_id)
        if authority is None:
            raise _missing_hod(session, complainant.department_id)
    else:
        authority = session.scalar(
            select(User).where(User.role == UserRole.PRINCIPAL, User.is_active.is_(True))
        )
        if authority is None:
            raise MissingAuthority("No Principal is configured; contact administration.")

    complaint.assigned_authority_id = authority.id
    return authority


def create_assignment_notification(
    session: Session,
    complaint: Complaint,
    authority_id: int,
) -> Notification:
    """Create an in-app assignment alert inside the complaint transaction."""
    notification = Notification(
        user_id=authority_id,
        complaint_id=complaint.id,
        notification_type="COMPLAINT_ASSIGNED",
        message=f"Complaint {complaint.complaint_code} has been assigned to you.",
    )
    session.add(notification)
    return notification


def _active_student_proctor(
    session: Session,
    student_id: int,
    proctor_id: int | None,
) -> User | None:
    if proctor_id is None:
        return None
    active_assignment = session.scalar(
        select(ProctorAssignment.id).where(
            ProctorAssignment.student_id == student_id,
            ProctorAssignment.proctor_id == proctor_id,
            ProctorAssignment.is_active.is_(True),
        )
    )
    if active_assignment is None:
        return None
    proctor = session.get(User, proctor_id)
    return proctor if proctor is not None and proctor.role == UserRole.PROCTOR else None


def _active_hod(session: Session, department_id: int | None) -> User | None:
    if department_id is None:
        return None
    return session.scalar(
        select(User).where(
            User.role == UserRole.HOD,
            User.department_id == department_id,
            User.is_active.is_(True),
        )
    )


def _missing_hod(session: Session, department_id: int | None) -> MissingAuthority:
    department = session.get(Department, department_id) if department_id is not None else None
    code = department.code if department is not None else "unknown"
    return MissingAuthority(
        f"No HOD is configured for department {code}; contact administration."
    )

