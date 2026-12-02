"""Priority scoring, manual overrides, and unresolved-complaint reassessment."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Mapping

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models import Complaint, PriorityHistory, User
from app.models.base import utc_now
from app.models.enums import AIStatus, ComplaintStatus, Priority

_PRIORITY_RANK = {
    Priority.LOW: 0,
    Priority.MEDIUM: 1,
    Priority.HIGH: 2,
    Priority.CRITICAL: 3,
}


def _higher_priority(first: Priority, second: Priority) -> Priority:
    return first if _PRIORITY_RANK[first] >= _PRIORITY_RANK[second] else second


@dataclass(frozen=True)
class PriorityConfig:
    """Documented scoring weights, elapsed-time bonus, and label cutoffs."""

    seriousness_weights: Mapping[int, float]
    bonus_per_day: float
    bonus_cap: float
    medium_threshold: float
    high_threshold: float
    critical_threshold: float

    def __post_init__(self) -> None:
        if set(self.seriousness_weights) != {1, 2, 3, 4, 5}:
            raise ValueError("Priority seriousness weights must include levels 1 through 5.")
        if self.bonus_per_day < 0 or self.bonus_cap < 0:
            raise ValueError("Priority time bonuses cannot be negative.")
        if not 0 <= self.medium_threshold <= self.high_threshold <= self.critical_threshold:
            raise ValueError("Priority thresholds must increase from Medium through Critical.")


def configured_priority() -> PriorityConfig:
    """Read the active scoring constants from application settings."""
    weights: dict[int, float] = {}
    try:
        for item in settings.priority_seriousness_weights.split(","):
            level, weight = item.strip().split(":", maxsplit=1)
            weights[int(level)] = float(weight)
        return PriorityConfig(
            seriousness_weights=weights,
            bonus_per_day=settings.priority_bonus_per_day,
            bonus_cap=settings.priority_bonus_cap,
            medium_threshold=settings.priority_medium_threshold,
            high_threshold=settings.priority_high_threshold,
            critical_threshold=settings.priority_critical_threshold,
        )
    except (ValueError, TypeError) as exc:
        raise ValueError("Invalid priority scoring configuration.") from exc


def calculate_priority(
    seriousness: int,
    created_at: datetime,
    now: datetime | None = None,
    config: PriorityConfig | None = None,
) -> tuple[float, Priority]:
    """Calculate seriousness weight plus a capped bonus for elapsed unresolved days."""
    active_config = config or configured_priority()
    current = now or utc_now()
    if created_at.tzinfo is None:
        created_at = created_at.replace(tzinfo=timezone.utc)
    if current.tzinfo is None:
        current = current.replace(tzinfo=timezone.utc)
    days_open = max(0, (current - created_at).days)
    score = active_config.seriousness_weights[seriousness] + min(
        days_open * active_config.bonus_per_day,
        active_config.bonus_cap,
    )
    if score >= active_config.critical_threshold:
        label = Priority.CRITICAL
    elif score >= active_config.high_threshold:
        label = Priority.HIGH
    elif score >= active_config.medium_threshold:
        label = Priority.MEDIUM
    else:
        label = Priority.LOW
    if seriousness == 5 and label in {Priority.LOW, Priority.MEDIUM}:
        label = Priority.HIGH
    return score, label


def assess_priority(
    complaint: Complaint,
    *,
    initial: bool = False,
    reset_current: bool = False,
    now: datetime | None = None,
    config: PriorityConfig | None = None,
) -> bool:
    """Update AI/current labels and score after creation, AI retry, or an edit."""
    if complaint.status == ComplaintStatus.RESOLVED or complaint.withdrawn_at is not None:
        return False
    previous = complaint.current_priority
    if complaint.ai_status == AIStatus.FAILED or complaint.seriousness is None:
        complaint.ai_priority = Priority.MEDIUM
        complaint.priority_score = 0.0
        calculated = Priority.MEDIUM
    else:
        complaint.priority_score, calculated = calculate_priority(
            complaint.seriousness,
            complaint.created_at,
            now=now,
            config=config,
        )
        complaint.ai_priority = calculated
    if initial:
        complaint.initial_priority = complaint.ai_priority
        complaint.current_priority = complaint.ai_priority
    elif complaint.priority_overridden_by is not None:
        complaint.current_priority = _higher_priority(complaint.current_priority, calculated)
    elif reset_current:
        complaint.current_priority = calculated
    else:
        complaint.current_priority = _higher_priority(complaint.current_priority, calculated)
    complaint.last_assessed_at = now or utc_now()
    return complaint.current_priority != previous


def reassess_all(
    session: Session,
    *,
    now: datetime | None = None,
    config: PriorityConfig | None = None,
) -> int:
    """Raise priorities for open complaints and record each actual label change."""
    current_time = now or utc_now()
    complaints = session.scalars(
        select(Complaint)
        .where(
            Complaint.status != ComplaintStatus.RESOLVED,
            Complaint.withdrawn_at.is_(None),
        )
        .order_by(Complaint.created_at, Complaint.id)
    ).all()
    changed = 0
    for complaint in complaints:
        previous = complaint.current_priority
        assess_priority(complaint, now=current_time, config=config)
        if complaint.current_priority != previous:
            session.add(
                PriorityHistory(
                    complaint_id=complaint.id,
                    previous_priority=previous,
                    new_priority=complaint.current_priority,
                    priority_score=complaint.priority_score,
                    assessed_by=None,
                    reason="Automatic unresolved-complaint reassessment.",
                    created_at=current_time,
                )
            )
            changed += 1
    session.commit()
    return changed


class PriorityAuthorizationError(Exception):
    """The acting user is not the complaint's currently assigned authority."""


class PriorityStateError(Exception):
    """Closed complaints cannot receive manual priority changes."""


def override_priority(
    session: Session,
    user: User,
    complaint_id: int,
    new_priority: Priority,
    reason: str,
) -> Complaint:
    """Set a manual priority without altering AI or initial priority fields."""
    complaint = session.get(Complaint, complaint_id)
    if complaint is None or complaint.assigned_authority_id != user.id:
        raise PriorityAuthorizationError
    if complaint.status == ComplaintStatus.RESOLVED or complaint.withdrawn_at is not None:
        raise PriorityStateError("Resolved or withdrawn complaints cannot have priority changed.")
    cleaned_reason = reason.strip()
    if not cleaned_reason:
        raise ValueError("A reason is required for a manual priority change.")
    previous = complaint.current_priority
    complaint.current_priority = new_priority
    complaint.priority_overridden_by = user.id
    complaint.priority_override_reason = cleaned_reason
    complaint.updated_at = utc_now()
    session.add(
        PriorityHistory(
            complaint_id=complaint.id,
            previous_priority=previous,
            new_priority=new_priority,
            priority_score=complaint.priority_score,
            assessed_by=user.id,
            reason=cleaned_reason,
        )
    )
    session.commit()
    session.refresh(complaint)
    return complaint

