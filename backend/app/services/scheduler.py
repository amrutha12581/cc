"""Periodic AI retries and priority maintenance job."""
from app.core.deps import SessionLocal
from app.services.ai_service import process_failed_ai
from app.services.priority_service import reassess_all


def run_priority_maintenance() -> tuple[int, int]:
    """Retry failed AI jobs, then reassess all unresolved complaints."""
    with SessionLocal() as session:
        ai_retries = process_failed_ai(session)
        priority_changes = reassess_all(session)
    return ai_retries, priority_changes
