"""Database-level invariants for identity and Proctor assignment models."""
import pytest
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm.exc import StaleDataError
from sqlalchemy.orm import Session

from app.models import (
    Complaint,
    ComplaintCategory,
    Department,
    ProctorAssignment,
    User,
    UserRole,
)


def add_department(session: Session, code: str = "CSE") -> Department:
    """Insert and return one department."""
    department = Department(name=f"Department {code}", code=code)
    session.add(department)
    session.flush()
    return department


def add_user(
    session: Session,
    login_id: str,
    role: UserRole,
    department_id: int | None,
    **kwargs: object,
) -> User:
    """Insert and return a minimal user row."""
    user = User(
        login_id=login_id,
        name=login_id,
        password_hash="test-hash",
        role=role,
        department_id=department_id,
        **kwargs,
    )
    session.add(user)
    session.flush()
    return user


def test_second_active_proctor_assignment_for_student_fails(db_session: Session) -> None:
    department = add_department(db_session)
    first_proctor = add_user(db_session, "P100", UserRole.PROCTOR, department.id)
    second_proctor = add_user(db_session, "P200", UserRole.PROCTOR, department.id)
    student = add_user(db_session, "1CS0001", UserRole.STUDENT, department.id)
    db_session.add(ProctorAssignment(proctor_id=first_proctor.id, student_id=student.id))
    db_session.flush()

    db_session.add(ProctorAssignment(proctor_id=second_proctor.id, student_id=student.id))
    with pytest.raises(IntegrityError):
        db_session.flush()


def test_second_active_hod_in_department_fails(db_session: Session) -> None:
    department = add_department(db_session)
    add_user(db_session, "H100", UserRole.HOD, department.id)

    db_session.add(
        User(login_id="H200", name="H200", password_hash="hash", role=UserRole.HOD, department_id=department.id)
    )
    with pytest.raises(IntegrityError):
        db_session.flush()


def test_second_principal_fails(db_session: Session) -> None:
    add_user(db_session, "P001", UserRole.PRINCIPAL, None)

    db_session.add(User(login_id="P002", name="P002", password_hash="hash", role=UserRole.PRINCIPAL))
    with pytest.raises(IntegrityError):
        db_session.flush()


def test_hods_in_different_departments_are_allowed(db_session: Session) -> None:
    first_department = add_department(db_session, "CSE")
    second_department = add_department(db_session, "ECE")

    first_hod = add_user(db_session, "H100", UserRole.HOD, first_department.id)
    second_hod = add_user(db_session, "H200", UserRole.HOD, second_department.id)

    assert first_hod.id != second_hod.id


def test_inactive_hod_does_not_block_replacement(db_session: Session) -> None:
    department = add_department(db_session)
    former_hod = add_user(db_session, "H100", UserRole.HOD, department.id)
    former_hod.is_active = False
    db_session.flush()

    current_hod = add_user(db_session, "H200", UserRole.HOD, department.id)
    assert current_hod.id != former_hod.id


@pytest.mark.parametrize("role", [UserRole.STUDENT, UserRole.STAFF])
def test_student_and_staff_require_department(db_session: Session, role: UserRole) -> None:
    user = User(login_id=f"NO-DEPT-{role.value}", name="No department", password_hash="hash", role=role)
    db_session.add(user)
    with pytest.raises(IntegrityError):
        db_session.flush()


def test_duplicate_login_id_is_rejected_without_case_sensitivity(db_session: Session) -> None:
    department = add_department(db_session)
    first_user = add_user(db_session, "1cs0007", UserRole.STUDENT, department.id)
    assert first_user.login_id == "1CS0007"

    db_session.add(
        User(login_id="1Cs0007", name="Duplicate", password_hash="hash", role=UserRole.STAFF, department_id=department.id)
    )
    with pytest.raises(IntegrityError):
        db_session.flush()


def test_account_timestamps_are_utc_aware(db_session: Session) -> None:
    department = add_department(db_session)
    user = add_user(db_session, "UTC-USER", UserRole.STUDENT, department.id)
    db_session.commit()
    db_session.refresh(user)

    assert user.created_at.tzinfo is not None
    assert user.created_at.utcoffset().total_seconds() == 0


def test_postgresql_url_uses_psycopg_driver() -> None:
    from app.core.config import normalize_database_url

    assert normalize_database_url("postgresql://user:pass@db/campus") == (
        "postgresql+psycopg://user:pass@db/campus"
    )
    assert normalize_database_url("sqlite:///campus.db") == "sqlite:///campus.db"


def test_complaint_version_provides_optimistic_locking(db_session: Session) -> None:
    department = add_department(db_session)
    complainant = add_user(db_session, "STUDENT1", UserRole.STUDENT, department.id)
    authority = add_user(db_session, "STAFF1", UserRole.STAFF, department.id)
    complaint = Complaint(
        complaint_code="CMP-2026-000123",
        complainant_id=complainant.id,
        complainant_role=UserRole.STUDENT,
        title="Original",
        description="Original description",
        selected_category=ComplaintCategory.OTHER,
        department_id=department.id,
        assigned_authority_id=authority.id,
    )
    db_session.add(complaint)
    db_session.commit()
    assert complaint.version == 1

    stale_session = Session(db_session.get_bind())
    stale_complaint = stale_session.get(Complaint, complaint.id)
    assert stale_complaint is not None

    complaint.title = "Current update"
    db_session.commit()
    assert complaint.version == 2

    stale_complaint.title = "Stale update"
    with pytest.raises(StaleDataError):
        stale_session.commit()
    stale_session.rollback()
    stale_session.close()
