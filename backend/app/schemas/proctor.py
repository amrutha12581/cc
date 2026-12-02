"""Request and response schemas for Proctor student management."""
from pydantic import BaseModel, Field, field_validator


class AddStudentRequest(BaseModel):
    """Student USN to add to the current Proctor's roster."""

    usn: str = Field(min_length=1, max_length=128)

    @field_validator("usn")
    @classmethod
    def normalize_usn(cls, value: str) -> str:
        normalized = value.strip().upper()
        if not normalized:
            raise ValueError("USN is required.")
        return normalized


class StudentRosterResponse(BaseModel):
    """Student fields visible in a Proctor roster."""

    usn: str
    name: str


class StudentSearchResponse(StudentRosterResponse):
    """Search result exposing only whether a student has any active assignment."""

    already_assigned: bool
