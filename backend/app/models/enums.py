"""Database enum values used by the complaint system."""
from enum import Enum


class StringEnum(str, Enum):
    """A string-valued enum suitable for SQLAlchemy and JSON APIs."""


class UserRole(StringEnum):
    STUDENT = "STUDENT"
    STAFF = "STAFF"
    PROCTOR = "PROCTOR"
    HOD = "HOD"
    PRINCIPAL = "PRINCIPAL"


class ComplaintCategory(StringEnum):
    ACADEMIC = "ACADEMIC"
    DEPARTMENT = "DEPARTMENT"
    INFRASTRUCTURE = "INFRASTRUCTURE"
    OTHER = "OTHER"
    STUDENT_RELATED = "STUDENT_RELATED"


class ComplaintStatus(StringEnum):
    PENDING = "PENDING"
    IN_PROGRESS = "IN_PROGRESS"
    RESOLVED = "RESOLVED"


class AIStatus(StringEnum):
    OK = "OK"
    FAILED = "FAILED"
    PENDING = "PENDING"


class Priority(StringEnum):
    LOW = "LOW"
    MEDIUM = "MEDIUM"
    HIGH = "HIGH"
    CRITICAL = "CRITICAL"


def enum_values(enum_cls: type[StringEnum]) -> list[str]:
    """Return enum values so database storage uses the specified strings."""
    return [member.value for member in enum_cls]
