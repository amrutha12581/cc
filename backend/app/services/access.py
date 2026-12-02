"""Centralized complaint visibility, inbox filtering, and communication policy."""
from __future__ import annotations

from datetime import datetime
from enum import IntEnum

from sqlalchemy import and_, case, exists, or_, select
from sqlalchemy.orm import Query, Session, aliased, object_session

from app.models import Complaint, ComplaintRevision, Escalation, ProctorAssignment, StatusHistory, User
from app.models.enums import ComplaintCategory, ComplaintStatus, Priority, UserRole


class ComplaintAccess(IntEnum):
    """Access level returned by the centralized complaint policy."""

    NONE = 0
    READ = 1
    HANDLE = 2


def can_view_complaint(user: User, complaint: Complaint) -> ComplaintAccess:
    """Return the user's effective complaint access, respecting authority positions."""
    if user.id == complaint.complainant_id:
        return ComplaintAccess.READ
    session = object_session(complaint)
    if session is None:
        return ComplaintAccess.NONE

    if user.role == UserRole.PROCTOR:
        if complaint.assigned_authority_id == user.id:
            if complaint.selected_category == ComplaintCategory.ACADEMIC and not _has_active_assignment(
                session, user.id, complaint.complainant_id
            ):
                return ComplaintAccess.READ
            return ComplaintAccess.HANDLE
        if _escalated_away(session, user.id, complaint.id):
            return ComplaintAccess.READ
        if complaint.selected_category == ComplaintCategory.ACADEMIC:
            if _has_active_assignment(session, user.id, complaint.complainant_id):
                return ComplaintAccess.HANDLE
            if _has_historical_assignment(session, user.id, complaint.complainant_id):
                return ComplaintAccess.READ
        return ComplaintAccess.NONE

    if user.role == UserRole.HOD:
        if complaint.assigned_authority_id == user.id:
            return ComplaintAccess.HANDLE
        if _escalated_away(session, user.id, complaint.id):
            return ComplaintAccess.READ
        if _hod_owns_complaint(session, user, complaint):
            return ComplaintAccess.READ
        return ComplaintAccess.NONE

    if user.role == UserRole.PRINCIPAL:
        if complaint.assigned_authority_id == user.id:
            return ComplaintAccess.HANDLE
        if _was_forwarded_to(session, user.id, complaint.id) or _escalated_away(
            session, user.id, complaint.id
        ):
            return ComplaintAccess.READ
    return ComplaintAccess.NONE


def visible_complaints_query(
    session: Session,
    user: User,
    *,
    status: ComplaintStatus | None = None,
    priority: Priority | None = None,
    category: ComplaintCategory | None = None,
    withdrawn: bool | None = None,
    search: str | None = None,
    date_from: datetime | None = None,
    date_to: datetime | None = None,
) -> Query[Complaint]:
    """Return the sole visibility-scoped complaint query, with list filters applied."""
    scopes = [Complaint.complainant_id == user.id]
    if user.role == UserRole.PROCTOR:
        scopes.extend(
            [
                Complaint.assigned_authority_id == user.id,
                _escalated_away_expr(user.id),
                and_(
                    Complaint.selected_category == ComplaintCategory.ACADEMIC,
                    _assignment_exists(user.id, Complaint.complainant_id, active=True),
                ),
                and_(
                    Complaint.selected_category == ComplaintCategory.ACADEMIC,
                    _assignment_exists(user.id, Complaint.complainant_id, active=False),
                ),
            ]
        )
    elif user.role == UserRole.HOD:
        scopes.extend([Complaint.assigned_authority_id == user.id, _escalated_away_expr(user.id)])
        if user.department_id is not None:
            scopes.append(_hod_position_scope(user.department_id, user.id))
    elif user.role == UserRole.PRINCIPAL:
        scopes.extend(
            [
                Complaint.assigned_authority_id == user.id,
                _forwarded_to_expr(user.id),
                _escalated_away_expr(user.id),
            ]
        )

    query = session.query(Complaint).filter(or_(*scopes))
    if status is not None:
        query = query.filter(Complaint.status == status)
    if priority is not None:
        query = query.filter(Complaint.current_priority == priority)
    if category is not None:
        query = query.filter(Complaint.selected_category == category)
    if withdrawn is True:
        query = query.filter(Complaint.withdrawn_at.is_not(None))
    else:
        # Active inboxes hide withdrawals. `withdrawn=False` explicitly means active too.
        query = query.filter(Complaint.withdrawn_at.is_(None))
    if search:
        needle = f"%{search.strip()}%"
        query = query.filter(
            or_(
                Complaint.complaint_code.ilike(needle),
                Complaint.title.ilike(needle),
                Complaint.description.ilike(needle),
            )
        )
    if date_from is not None:
        query = query.filter(Complaint.created_at >= date_from)
    if date_to is not None:
        query = query.filter(Complaint.created_at <= date_to)

    priority_order = case(
        (Complaint.current_priority == Priority.CRITICAL, 0),
        (Complaint.current_priority == Priority.HIGH, 1),
        (Complaint.current_priority == Priority.MEDIUM, 2),
        (Complaint.current_priority == Priority.LOW, 3),
        else_=4,
    )
    if user.role in {UserRole.PROCTOR, UserRole.HOD, UserRole.PRINCIPAL}:
        own_complaint = Complaint.complainant_id == user.id
        owner_bucket = case((own_complaint, 0), else_=1)
        owner_recency = case((own_complaint, Complaint.created_at), else_=None)
        return query.order_by(
            owner_bucket.asc(),
            owner_recency.desc(),
            priority_order.asc(),
            Complaint.created_at.asc(),
        )
    return query.order_by(Complaint.created_at.desc())


def can_message_complaint(user: User, complaint: Complaint) -> bool:
    """Allow only complainants and current handlers to message open complaints."""
    if complaint.withdrawn_at is not None:
        return False
    if user.id == complaint.complainant_id:
        return True
    return can_view_complaint(user, complaint) == ComplaintAccess.HANDLE


def _assignment_exists(proctor_id: int, student_id, active: bool):
    return exists(
        select(ProctorAssignment.id).where(
            ProctorAssignment.proctor_id == proctor_id,
            ProctorAssignment.student_id == student_id,
            ProctorAssignment.is_active.is_(active),
        )
    )


def _has_active_assignment(session: Session, proctor_id: int, student_id: int) -> bool:
    return session.scalar(
        select(ProctorAssignment.id).where(
            ProctorAssignment.proctor_id == proctor_id,
            ProctorAssignment.student_id == student_id,
            ProctorAssignment.is_active.is_(True),
        )
    ) is not None


def _has_historical_assignment(session: Session, proctor_id: int, student_id: int) -> bool:
    return session.scalar(
        select(ProctorAssignment.id).where(
            ProctorAssignment.proctor_id == proctor_id,
            ProctorAssignment.student_id == student_id,
            ProctorAssignment.is_active.is_(False),
        )
    ) is not None


def _escalated_away_expr(user_id: int):
    return exists(
        select(Escalation.id).where(
            Escalation.complaint_id == Complaint.id,
            Escalation.previous_authority_id == user_id,
        )
    )


def _forwarded_to_expr(user_id: int):
    return exists(
        select(Escalation.id).where(
            Escalation.complaint_id == Complaint.id,
            Escalation.new_authority_id == user_id,
        )
    )


def _escalated_away(session: Session, user_id: int, complaint_id: int) -> bool:
    return session.scalar(
        select(Escalation.id).where(
            Escalation.complaint_id == complaint_id,
            Escalation.previous_authority_id == user_id,
        )
    ) is not None


def _was_forwarded_to(session: Session, user_id: int, complaint_id: int) -> bool:
    return session.scalar(
        select(Escalation.id).where(
            Escalation.complaint_id == complaint_id,
            Escalation.new_authority_id == user_id,
        )
    ) is not None


def _hod_position_scope(department_id: int, hod_user_id: int):
    """Match complaints routed to this department's HOD position, now or historically."""
    target_student = aliased(User)
    current_category = or_(
        and_(
            Complaint.selected_category.in_(
                [ComplaintCategory.DEPARTMENT, ComplaintCategory.INFRASTRUCTURE]
            ),
            Complaint.department_id == department_id,
        ),
        and_(
            Complaint.selected_category == ComplaintCategory.STUDENT_RELATED,
            Complaint.department_id.is_not(None),
            exists(
                select(target_student.id).where(
                    target_student.id == Complaint.target_student_id,
                    target_student.department_id == department_id,
                )
            ),
            _student_related_hod_route_expr(department_id, hod_user_id),
        ),
    )
    revised_department_category = exists(
        select(ComplaintRevision.id).where(
            ComplaintRevision.complaint_id == Complaint.id,
            ComplaintRevision.old_category.in_([ComplaintCategory.DEPARTMENT, ComplaintCategory.INFRASTRUCTURE]),
            Complaint.department_id == department_id,
        )
    )
    revised_student_related = and_(
        exists(
            select(target_student.id).where(
                target_student.id == Complaint.target_student_id,
                target_student.department_id == department_id,
            )
        ),
        exists(
            select(ComplaintRevision.id).where(
                ComplaintRevision.complaint_id == Complaint.id,
                ComplaintRevision.old_category == ComplaintCategory.STUDENT_RELATED,
            )
        ),
        _student_related_hod_route_expr(department_id, hod_user_id),
    )
    return or_(current_category, revised_department_category, revised_student_related)


def _student_related_hod_route_expr(department_id: int, hod_user_id: int | None):
    """Match Student Related complaints actually routed through the HOD position."""
    assigned_authority = aliased(User)
    former_authority = aliased(User)
    forwarded_authority = aliased(User)
    authority_roles = [UserRole.HOD, UserRole.STAFF]
    assigned_hod = exists(
        select(assigned_authority.id).where(
            assigned_authority.id == Complaint.assigned_authority_id,
            assigned_authority.department_id == department_id,
            assigned_authority.role.in_(authority_roles),
        )
    )
    historical_escalation = exists(
        select(Escalation.id)
        .join(former_authority, former_authority.id == Escalation.previous_authority_id)
        .where(
            Escalation.complaint_id == Complaint.id,
            former_authority.department_id == department_id,
            former_authority.role.in_(authority_roles),
        )
    ) | exists(
        select(Escalation.id)
        .join(forwarded_authority, forwarded_authority.id == Escalation.new_authority_id)
        .where(
            Escalation.complaint_id == Complaint.id,
            forwarded_authority.department_id == department_id,
            forwarded_authority.role.in_(authority_roles),
        )
    )
    moved_from_hod = False
    if hod_user_id is not None:
        moved_from_hod = exists(
            select(StatusHistory.id).where(
                StatusHistory.complaint_id == Complaint.id,
                StatusHistory.note.like(f"%authority moved from user {hod_user_id} to user %"),
            )
        )
    return or_(assigned_hod, historical_escalation, moved_from_hod)


def _hod_owns_complaint(session: Session, user: User, complaint: Complaint) -> bool:
    if user.department_id is None:
        return False
    if complaint.selected_category in {ComplaintCategory.DEPARTMENT, ComplaintCategory.INFRASTRUCTURE}:
        return complaint.department_id == user.department_id
    if complaint.selected_category == ComplaintCategory.STUDENT_RELATED and complaint.target_student_id:
        target = session.get(User, complaint.target_student_id)
        if target is not None and target.department_id == user.department_id:
            return _student_related_hod_route(session, user, complaint)
    revised_categories = session.scalars(
        select(ComplaintRevision.old_category).where(ComplaintRevision.complaint_id == complaint.id)
    ).all()
    if complaint.department_id == user.department_id and any(
        item in {ComplaintCategory.DEPARTMENT, ComplaintCategory.INFRASTRUCTURE}
        for item in revised_categories
    ):
        return True
    return (
        ComplaintCategory.STUDENT_RELATED in revised_categories
        and complaint.target_student_id is not None
        and (target := session.get(User, complaint.target_student_id)) is not None
        and target.department_id == user.department_id
        and _student_related_hod_route(session, user, complaint)
    )


def _student_related_hod_route(session: Session, user: User, complaint: Complaint) -> bool:
    """Check assignment/escalation history for an actual HOD position route."""
    assigned_authority = session.get(User, complaint.assigned_authority_id)
    if (
        assigned_authority is not None
        and assigned_authority.department_id == user.department_id
        and assigned_authority.role in {UserRole.HOD, UserRole.STAFF}
    ):
        return True
    historical_authority = aliased(User)
    routed_to_position = session.scalar(
        select(Escalation.id)
        .join(
            historical_authority,
            (historical_authority.id == Escalation.previous_authority_id)
            | (historical_authority.id == Escalation.new_authority_id),
        )
        .where(
            Escalation.complaint_id == complaint.id,
            historical_authority.department_id == user.department_id,
            historical_authority.role.in_([UserRole.HOD, UserRole.STAFF]),
        )
    )
    if routed_to_position is not None:
        return True
    return session.scalar(
        select(StatusHistory.id).where(
            StatusHistory.complaint_id == complaint.id,
            StatusHistory.note.like(f"%authority moved from user {user.id} to user %"),
        )
    ) is not None
