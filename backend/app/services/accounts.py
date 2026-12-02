"""Account import, role changes, Proctor assignments, and password operations."""
from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Iterable

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.security import verify_password
from app.models import AuditLog, Complaint, Department, Notification, ProctorAssignment, StaffProfile, StudentProfile, User
from app.models.enums import ComplaintStatus, UserRole
from app.services.credentials import Credential, new_credential
from app.services.importers.people import ImportFileError, read_people_file


class AccountSetupError(ValueError):
    """Actionable error in the requested account or role operation."""


def _credential_user(session: Session, login_id: str, name: str, role: UserRole, department_id: int | None, must_change: bool | None = None) -> tuple[User, Credential | None]:
    login_id = login_id.strip().upper()
    user = session.scalar(select(User).where(User.login_id == login_id))
    credential = None
    if user is None:
        department = session.get(Department, department_id) if department_id else None
        printable, password_hash = new_credential(login_id, name, role.value, department.code if department else "")
        credential = printable
        user = User(login_id=login_id, name=name, password_hash=password_hash, role=role, department_id=department_id, must_change_password=settings.force_password_change if must_change is None else must_change)
        session.add(user)
        session.flush()
    else:
        user.name = name
        base_roles = {UserRole.STAFF, UserRole.STUDENT}
        if role not in base_roles and user.role != role:
            raise AccountSetupError(f"{login_id} already has role {user.role.value}; use the role-change command.")
        if user.role in base_roles:
            user.role = role
        if user.role != UserRole.PRINCIPAL:
            user.department_id = department_id
    return user, credential


def import_people(session: Session, path: str | Path, kind: str, department_code: str | None = None, *, id_width: int | None = None, skip_bad_rows: bool = False, must_change: bool = True) -> tuple[int, list[Credential], list[str]]:
    """Import and upsert student or staff identities while preserving existing passwords."""
    rows = read_people_file(path, kind, id_width=id_width)
    department = session.scalar(select(Department).where(Department.code == (department_code or "").upper())) if department_code else None
    if department is None:
        raise AccountSetupError("A valid --department CODE is required for student and staff imports.")
    created: list[Credential] = []
    for row in rows:
        role = UserRole.STUDENT if kind == "student" else UserRole.STAFF
        existing = session.scalar(select(User).where(User.login_id == row["id"]))
        if existing is not None and kind == "student" and session.get(StaffProfile, existing.id) is not None:
            raise AccountSetupError(f"ID {row['id']} is already registered as a staff PNO.")
        if existing is not None and kind == "staff" and session.get(StudentProfile, existing.id) is not None:
            raise AccountSetupError(f"ID {row['id']} is already registered as a student USN.")
        user, credential = _credential_user(session, row["id"], row["name"], role, department.id, must_change)
        if credential:
            created.append(credential)
        if kind == "student":
            profile = session.get(StudentProfile, user.id)
            if profile is None:
                session.add(StudentProfile(user_id=user.id, usn=row["id"]))
            else:
                profile.usn = row["id"]
        else:
            profile = session.get(StaffProfile, user.id)
            if profile is None:
                session.add(StaffProfile(user_id=user.id, pno=row["id"]))
            else:
                profile.pno = row["id"]
    return len(rows), created, []


def create_department(session: Session, code: str, name: str) -> Department:
    """Create a data-driven department after checking code uniqueness."""
    normalized = code.strip().upper()
    if not normalized or not name.strip():
        raise AccountSetupError("Department code and name are required.")
    if session.scalar(select(Department).where(Department.code == normalized)):
        raise AccountSetupError(f"Department {normalized} already exists.")
    department = Department(code=normalized, name=name.strip())
    session.add(department)
    session.flush()
    return department


def _by_pno(session: Session, pno: str) -> User:
    user = session.scalar(select(User).where(User.login_id == pno.strip().upper()))
    if user is None or session.get(StaffProfile, user.id) is None:
        raise AccountSetupError(f"Staff PNO {pno.upper()} was not found; import teachers first.")
    return user


def set_hod(session: Session, pno: str, department_code: str, *, change: bool = False) -> list[Credential]:
    """Assign a department HOD; on change move open complaints and record history."""
    dept = session.scalar(select(Department).where(Department.code == department_code.upper()))
    if dept is None:
        raise AccountSetupError(f"Department {department_code.upper()} was not found.")
    new = _by_pno(session, pno)
    if new.department_id != dept.id:
        raise AccountSetupError("The HOD must belong to the selected department.")
    old = session.scalar(select(User).where(User.role == UserRole.HOD, User.department_id == dept.id, User.is_active.is_(True)))
    if old and old.id != new.id and not change:
        raise AccountSetupError("An active HOD already exists; use change-hod.")
    if old and old.id != new.id:
        old.role = UserRole.STAFF
        complaints = session.scalars(select(Complaint).where(Complaint.assigned_authority_id == old.id, Complaint.status != ComplaintStatus.RESOLVED)).all()
        for complaint in complaints:
            complaint.assigned_authority_id = new.id
            session.add(AuditLog(action="change_hod_reassignment", entity_type="complaint", entity_id=str(complaint.id), details_json={"previous_authority_id": old.id, "new_authority_id": new.id, "department_code": dept.code}))
            for user_id in {complaint.complainant_id, new.id}:
                session.add(Notification(user_id=user_id, complaint_id=complaint.id, notification_type="authority_changed", message=f"Complaint {complaint.complaint_code} was reassigned to the new department HOD."))
    new.role = UserRole.HOD
    new.department_id = dept.id
    session.flush()
    return []


def create_principal(session: Session, pno: str, name: str | None = None) -> list[Credential]:
    """Create the single Principal login from an already imported staff account."""
    user = _by_pno(session, pno)
    if session.scalar(select(User).where(User.role == UserRole.PRINCIPAL)):
        raise AccountSetupError("A Principal already exists; use replace-principal.")
    if name:
        user.name = name.strip()
    user.role = UserRole.PRINCIPAL
    user.department_id = None
    session.flush()
    return []


def replace_principal(session: Session, pno: str, former_department_code: str | None = None) -> None:
    """Transfer Principal role and open complaints to a staff account."""
    old = session.scalar(select(User).where(User.role == UserRole.PRINCIPAL))
    new = _by_pno(session, pno)
    if old is None:
        raise AccountSetupError("No current Principal exists; use create-principal.")
    if old.id == new.id:
        raise AccountSetupError("The selected PNO is already the Principal.")
    former_dept = session.scalar(select(Department).where(Department.code == (former_department_code or "").upper())) if former_department_code else None
    if former_dept is None:
        raise AccountSetupError("Supply --former-principal-department CODE to assign a department when demoting the former Principal to STAFF.")
    old.role, old.department_id = UserRole.STAFF, former_dept.id
    new.role, new.department_id = UserRole.PRINCIPAL, None
    complaints = session.scalars(select(Complaint).where(Complaint.assigned_authority_id == old.id, Complaint.status != ComplaintStatus.RESOLVED, Complaint.withdrawn_at.is_(None))).all()
    for complaint in complaints:
        complaint.assigned_authority_id = new.id
        session.add(AuditLog(action="replace_principal_reassignment", entity_type="complaint", entity_id=str(complaint.id), details_json={"previous_authority_id": old.id, "new_authority_id": new.id}))
    session.flush()


def set_proctor(session: Session, proctor_pno: str, student_usn: str, *, unset: bool = False) -> None:
    """Set or clear one student's current Proctor while closing dated assignments."""
    proctor, student = _by_pno(session, proctor_pno), session.scalar(select(User).where(User.login_id == student_usn.upper()))
    profile = session.get(StudentProfile, student.id) if student else None
    if profile is None:
        raise AccountSetupError(f"Student USN {student_usn.upper()} was not found; import students first.")
    active = session.scalar(select(ProctorAssignment).where(ProctorAssignment.student_id == student.id, ProctorAssignment.is_active.is_(True)))
    now = datetime.now(timezone.utc)
    if active:
        active.is_active, active.end_date = False, now
    profile.current_proctor_id = None
    if not unset:
        if proctor.role not in {UserRole.STAFF, UserRole.PROCTOR}:
            raise AccountSetupError("The selected PNO must be a staff member or Proctor.")
        proctor.role = UserRole.PROCTOR
        session.add(ProctorAssignment(proctor_id=proctor.id, student_id=student.id, start_date=now, is_active=True))
        profile.current_proctor_id = proctor.id
    session.flush()


def unset_proctor(session: Session, student_usn: str) -> None:
    """End the active Proctor assignment for a student, if one exists."""
    student = session.scalar(select(User).where(User.login_id == student_usn.strip().upper()))
    profile = session.get(StudentProfile, student.id) if student else None
    if profile is None:
        raise AccountSetupError(f"Student USN {student_usn.upper()} was not found; import students first.")
    active = session.scalar(select(ProctorAssignment).where(ProctorAssignment.student_id == student.id, ProctorAssignment.is_active.is_(True)))
    if active:
        active.is_active = False
        active.end_date = datetime.now(timezone.utc)
    profile.current_proctor_id = None
    session.flush()


def unset_proctor_account(session: Session, proctor_pno: str, reassign_to: str | None = None) -> int:
    """Remove Proctor role, refusing to strand active students."""
    proctor = _by_pno(session, proctor_pno)
    if proctor.role != UserRole.PROCTOR:
        raise AccountSetupError(f"{proctor.login_id} does not have the Proctor role.")
    students = session.scalars(select(StudentProfile).join(User, User.id == StudentProfile.user_id).where(StudentProfile.current_proctor_id == proctor.id)).all()
    if students and not reassign_to:
        raise AccountSetupError(f"{proctor.login_id} still has {len(students)} active students; provide --reassign-to PNO.")
    if reassign_to:
        replacement = _by_pno(session, reassign_to)
        if replacement.id == proctor.id or replacement.department_id != proctor.department_id:
            raise AccountSetupError("Replacement Proctor must be a different staff member in the same department.")
        for profile in students:
            set_proctor(session, replacement.login_id, profile.usn)
    proctor.role = UserRole.STAFF
    session.flush()
    return len(students)


def auto_assign_proctors(session: Session, *, department_code: str | None = None) -> int:
    """Assign students round-robin across imported Proctors in each department."""
    departments = session.scalars(select(Department).where(Department.code == department_code.upper()) if department_code else select(Department).order_by(Department.code)).all()
    count = 0
    for department in departments:
        proctors = session.scalars(select(User).where(User.department_id == department.id, User.role == UserRole.PROCTOR, User.is_active.is_(True)).order_by(User.login_id)).all()
        students = session.scalars(select(User).join(StudentProfile, StudentProfile.user_id == User.id).where(User.department_id == department.id, User.role == UserRole.STUDENT).order_by(User.login_id)).all()
        for index, student in enumerate(students):
            if session.scalar(select(ProctorAssignment).where(ProctorAssignment.student_id == student.id, ProctorAssignment.is_active.is_(True))):
                continue
            if not proctors:
                raise AccountSetupError(f"No Proctors are configured for department {department.code}.")
            set_proctor(session, proctors[index % len(proctors)].login_id, student.login_id)
            count += 1
    return count


def reset_password(session: Session, login_id: str, *, must_change: bool | None = None) -> Credential:
    """Reset one user's password and return it solely for a one-time export."""
    user = session.scalar(select(User).where(User.login_id == login_id.upper()))
    if user is None:
        raise AccountSetupError(f"Account {login_id.upper()} was not found.")
    department = session.get(Department, user.department_id) if user.department_id else None
    credential, user.password_hash = new_credential(user.login_id, user.name, user.role.value, department.code if department else "")
    user.must_change_password = settings.force_password_change if must_change is None else must_change
    user.failed_attempts, user.locked_until = 0, None
    session.flush()
    return credential


def verify_import_password(credential: Credential, password_hash: str) -> bool:
    """Helper for tests to ensure exports correspond to stored hashes."""
    return verify_password(credential.password, password_hash)
