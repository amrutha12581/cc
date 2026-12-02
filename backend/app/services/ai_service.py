"""Bounded AI analysis, persistence, and retries for complaint records."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, TimeoutError as FutureTimeout
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ai.providers import AIProvider, AIResult, get_provider, safety_keyword
from app.core.config import settings
from app.models import AuditLog, Complaint, PriorityHistory
from app.models.enums import AIStatus, ComplaintCategory
from app.services.priority_service import assess_priority


def _context(complaint: Complaint) -> dict[str, Any]:
    """Return non-sensitive routing context that does not include identity data."""
    return {
        "complainant_role": complaint.complainant_role.value,
    }


def _analyze_with_timeout(
    provider: AIProvider | None,
    title: str,
    description: str,
    context: dict[str, Any],
    timeout_seconds: float,
) -> AIResult:
    executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="complaint-ai")

    def run_provider() -> AIResult:
        selected_provider = provider or get_provider(settings.ai_provider)
        return selected_provider.analyze(title, description, context)

    future = executor.submit(run_provider)
    try:
        result = future.result(timeout=timeout_seconds)
        return AIResult.model_validate(result)
    except FutureTimeout:
        future.cancel()
        raise TimeoutError("Complaint AI analysis exceeded its time limit.") from None
    finally:
        executor.shutdown(wait=False, cancel_futures=True)


def analyze_complaint(
    session: Session,
    complaint_id: int,
    provider: AIProvider | None = None,
    timeout_seconds: float | None = None,
    initial: bool = False,
) -> bool:
    """Analyze and persist one complaint, recording failure without rejecting it."""
    complaint = session.get(Complaint, complaint_id)
    if complaint is None:
        return False
    previous_priority = complaint.current_priority
    result = analyze_complaint_record(
        complaint,
        provider=provider,
        timeout_seconds=timeout_seconds,
    )
    apply_analysis_result(complaint, result)
    assess_priority(complaint, initial=initial)
    add_ai_analysis_audit(session, complaint)
    if not initial and complaint.current_priority != previous_priority:
        session.add(
            PriorityHistory(
                complaint_id=complaint.id,
                previous_priority=previous_priority,
                new_priority=complaint.current_priority,
                priority_score=complaint.priority_score,
                assessed_by=None,
                reason="AI analysis or retry updated priority.",
            )
        )
    try:
        session.commit()
    except Exception:
        session.rollback()
        failed_complaint = session.get(Complaint, complaint_id)
        if failed_complaint is not None:
            apply_analysis_result(failed_complaint, None)
            try:
                session.commit()
            except Exception:
                session.rollback()
    return result is not None


def add_ai_analysis_audit(session: Session, complaint: Complaint) -> None:
    """Record a non-sensitive AI result snapshot for the complaint timeline."""
    session.add(
        AuditLog(
            action="ai_analysis",
            entity_type="complaint",
            entity_id=str(complaint.id),
            details_json={
                "ai_status": complaint.ai_status.value,
                "ai_category": complaint.ai_category.value if complaint.ai_category else None,
                "seriousness": complaint.seriousness,
                "mismatch": complaint.mismatch_flag,
            },
            created_at=complaint.last_assessed_at,
        )
    )


def analyze_complaint_record(
    complaint: Complaint,
    provider: AIProvider | None = None,
    timeout_seconds: float | None = None,
) -> AIResult | None:
    """Run bounded analysis for an already-loaded complaint without committing."""
    try:
        result = _analyze_with_timeout(
            provider,
            complaint.title,
            complaint.description,
            _context(complaint),
            timeout_seconds if timeout_seconds is not None else settings.ai_timeout_seconds,
        )
        keyword = safety_keyword(f"{complaint.title}\n{complaint.description}")
        if keyword:
            result = result.model_copy(
                update={
                    "seriousness": 5,
                    "seriousness_reason": f"Safety keyword detected: {keyword}.",
                }
            )
        return result
    except Exception:
        return None


def apply_analysis_result(complaint: Complaint, result: AIResult | None) -> None:
    """Apply provider output or a non-blocking failed status to a complaint."""
    if result is None:
        complaint.ai_status = AIStatus.FAILED
        complaint.ai_category = None
        complaint.seriousness = None
        complaint.seriousness_reason = None
        complaint.mismatch_flag = False
        return
    complaint.ai_category = result.category
    complaint.seriousness = result.seriousness
    complaint.seriousness_reason = result.seriousness_reason
    complaint.ai_status = AIStatus.OK
    complaint.mismatch_flag = (
        complaint.selected_category != ComplaintCategory.STUDENT_RELATED
        and complaint.selected_category != result.category
    )


def process_failed_ai(
    session: Session,
    provider: AIProvider | None = None,
    limit: int = 50,
) -> int:
    """Retry failed complaint analyses and return the number that succeeded."""
    if limit < 1:
        return 0
    complaint_ids = session.scalars(
        select(Complaint.id)
        .where(Complaint.ai_status == AIStatus.FAILED)
        .order_by(Complaint.created_at, Complaint.id)
        .limit(limit)
    ).all()
    return sum(analyze_complaint(session, complaint_id, provider=provider) for complaint_id in complaint_ids)

