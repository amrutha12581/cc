"""Department, user identity, and Proctor assignment models."""
from datetime import datetime

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, validates
from sqlalchemy.types import Enum as SAEnum

from app.models.base import Base, UTCDateTime, utc_now
from app.models.enums import UserRole, enum_values


class Department(Base):
    """A college department identified by a unique code."""

    __tablename__ = "departments"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    code: Mapped[str] = mapped_column(String(32), nullable=False, unique=True)


class User(Base):
    """A login account; student and staff source data stays minimal."""

    __tablename__ = "users"
    __table_args__ = (
        CheckConstraint(
            "((role = 'PRINCIPAL' AND department_id IS NULL) OR "
            "(role <> 'PRINCIPAL' AND department_id IS NOT NULL))",
            name="principal_department_rule",
        ),
        CheckConstraint("login_id = upper(login_id)", name="login_id_uppercase"),
        Index(
            "uq_users_active_hod_per_department",
            "department_id",
            unique=True,
            sqlite_where=text("role = 'HOD' AND is_active = 1"),
            postgresql_where=text("role = 'HOD' AND is_active IS TRUE"),
        ),
        Index(
            "uq_users_single_principal",
            "role",
            unique=True,
            sqlite_where=text("role = 'PRINCIPAL'"),
            postgresql_where=text("role = 'PRINCIPAL'"),
        ),
        Index("uq_users_login_id_case_insensitive", text("upper(login_id)"), unique=True),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    login_id: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    password_hash: Mapped[str] = mapped_column(Text, nullable=False)
    role: Mapped[UserRole] = mapped_column(
        SAEnum(UserRole, name="user_role", values_callable=enum_values, validate_strings=True, create_constraint=True),
        nullable=False,
    )
    department_id: Mapped[int | None] = mapped_column(
        ForeignKey("departments.id", ondelete="RESTRICT"), index=True, nullable=True
    )
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default=text("true"))
    must_change_password: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default=text("true")
    )
    failed_attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    locked_until: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False, default=utc_now, server_default=text("CURRENT_TIMESTAMP"))

    @validates("login_id")
    def normalize_login_id(self, _key: str, value: str) -> str:
        """Normalize identifiers without converting them from text or losing zeros."""
        return value.upper()


class StudentProfile(Base):
    """Student-specific source identity and current Proctor reference."""

    __tablename__ = "student_profiles"
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    usn: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    current_proctor_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True
    )


class StaffProfile(Base):
    """Staff-specific PNO identity."""

    __tablename__ = "staff_profiles"

    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    pno: Mapped[str] = mapped_column(Text, nullable=False, unique=True)


class ProctorAssignment(Base):
    """Dated assignment of a student to a Proctor."""

    __tablename__ = "proctor_assignments"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    proctor_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"), index=True)
    student_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"), index=True)
    start_date: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False, default=utc_now)
    end_date: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default=text("true"))

    __table_args__ = (
        Index(
            "uq_proctor_assignments_one_active_per_student",
            "student_id",
            unique=True,
            sqlite_where=text("is_active = 1"),
            postgresql_where=text("is_active IS TRUE"),
        ),
    )
