"""Provider contract, safety overrides, persistence and retry coverage."""
from __future__ import annotations

import json

import pytest
from sqlalchemy import select

from app.ai.providers import AIResult, LLMProvider, LocalProvider, safety_keyword
from app.models import Complaint, Department, User
from app.models.enums import AIStatus, ComplaintCategory, ComplaintStatus, Priority, UserRole
from app.services.ai_service import analyze_complaint, process_failed_ai


class FixedProvider:
    """Test provider with deterministic output or an injected failure."""

    def __init__(self, result=None, error: Exception | None = None) -> None:
        self.result = result or AIResult(
            category=ComplaintCategory.ACADEMIC,
            category_confidence=0.91,
            seriousness=2,
            seriousness_reason="Routine course access issue.",
        )
        self.error = error
        self.calls = 0

    def analyze(self, title, description, context):
        self.calls += 1
        if self.error:
            raise self.error
        return self.result


class PredictionModel:
    def __init__(self, output) -> None:
        self.output = output

    def predict_proba(self, _texts):
        return [self.output]

    def predict(self, _texts):
        return self.output


def make_complaint(session, selected=ComplaintCategory.DEPARTMENT):
    department = Department(code="CSE", name="Computer Science")
    session.add(department)
    session.flush()
    user = User(
        login_id="S100",
        name="Staff User",
        password_hash="hash",
        role=UserRole.STAFF,
        department_id=department.id,
        must_change_password=False,
    )
    authority = User(
        login_id="P001",
        name="Principal",
        password_hash="hash",
        role=UserRole.PRINCIPAL,
        department_id=None,
        must_change_password=False,
    )
    session.add_all([user, authority])
    session.flush()
    complaint = Complaint(
        complaint_code="CMP-2026-009901",
        complainant_id=user.id,
        complainant_role=UserRole.STAFF,
        title="Course room concern",
        description="The course room equipment has not been available this week.",
        selected_category=selected,
        department_id=department.id,
        assigned_authority_id=authority.id,
        status=ComplaintStatus.PENDING,
        ai_status=AIStatus.PENDING,
        ai_priority=Priority.MEDIUM,
        initial_priority=Priority.MEDIUM,
        current_priority=Priority.MEDIUM,
        priority_score=0.0,
    )
    session.add(complaint)
    session.commit()
    return complaint


def test_provider_contract_and_all_safety_keywords_force_level_five():
    result = AIResult(
        category="OTHER",
        category_confidence=0.8,
        seriousness=1,
        seriousness_reason="A safety keyword should replace this value.",
    )
    assert result.category == ComplaintCategory.OTHER
    local = LocalProvider.__new__(LocalProvider)
    local.category_model = (PredictionModel([0.1, 0.2, 0.6, 0.1]), ["ACADEMIC", "DEPARTMENT", "INFRASTRUCTURE", "OTHER"])
    local.seriousness_model = (PredictionModel(["2"]), ["2"])
    signals = (
        "ragging", "harassment", "assault", "threat", "fire", "electric shock",
        "injury", "suicide", "discrimination",
    )
    for signal in signals:
        override = local.analyze("Reported incident", f"Someone reported {signal} near campus.", {})
        assert override.seriousness == 5
        assert signal in override.seriousness_reason
    assert safety_keyword("No ordinary issue here") is None


def test_success_persists_seriousness_mismatch_and_does_not_change_routing(db_session):
    complaint = make_complaint(db_session)
    authority_id = complaint.assigned_authority_id
    provider = FixedProvider()
    assert analyze_complaint(db_session, complaint.id, provider=provider)
    db_session.refresh(complaint)
    assert complaint.ai_status == AIStatus.OK
    assert complaint.ai_category == ComplaintCategory.ACADEMIC
    assert complaint.seriousness == 2
    assert complaint.seriousness_reason == "Routine course access issue."
    assert complaint.mismatch_flag is True
    assert complaint.assigned_authority_id == authority_id


def test_student_related_category_ignores_ai_mismatch(db_session):
    complaint = make_complaint(db_session, ComplaintCategory.STUDENT_RELATED)
    assert analyze_complaint(db_session, complaint.id, provider=FixedProvider())
    db_session.refresh(complaint)
    assert complaint.ai_category == ComplaintCategory.ACADEMIC
    assert complaint.mismatch_flag is False


def test_safety_keyword_overrides_even_a_remote_provider_result(db_session):
    complaint = make_complaint(db_session)
    complaint.description = "A student reported an electric shock near the lab equipment."
    db_session.commit()
    low_severity = FixedProvider(
        result=AIResult(
            category=ComplaintCategory.INFRASTRUCTURE,
            category_confidence=0.99,
            seriousness=1,
            seriousness_reason="Routine equipment issue.",
        )
    )
    assert analyze_complaint(db_session, complaint.id, provider=low_severity)
    db_session.refresh(complaint)
    assert complaint.seriousness == 5
    assert "electric shock" in complaint.seriousness_reason


@pytest.mark.parametrize("provider", [FixedProvider(error=RuntimeError("provider unavailable"))])
def test_provider_failure_marks_failed_but_keeps_complaint_usable(db_session, provider):
    complaint = make_complaint(db_session)
    original_authority = complaint.assigned_authority_id
    assert not analyze_complaint(db_session, complaint.id, provider=provider)
    db_session.refresh(complaint)
    assert complaint.ai_status == AIStatus.FAILED
    assert complaint.status == ComplaintStatus.PENDING
    assert complaint.current_priority == Priority.MEDIUM
    assert complaint.assigned_authority_id == original_authority


def test_invalid_provider_result_is_marked_failed(db_session):
    complaint = make_complaint(db_session)
    invalid = FixedProvider(
        result={
            "category": "STUDENT_RELATED",
            "category_confidence": 0.7,
            "seriousness": 3,
            "seriousness_reason": "Invalid category for AI classification.",
        }
    )
    assert not analyze_complaint(db_session, complaint.id, provider=invalid)
    db_session.refresh(complaint)
    assert complaint.ai_status == AIStatus.FAILED
    assert complaint.status == ComplaintStatus.PENDING


def test_timeout_and_scheduler_retry_succeeds(db_session):
    complaint = make_complaint(db_session)

    class SlowProvider:
        def analyze(self, title, description, context):
            import time

            time.sleep(0.1)
            return FixedProvider().result

    assert not analyze_complaint(db_session, complaint.id, provider=SlowProvider(), timeout_seconds=0.01)
    db_session.refresh(complaint)
    assert complaint.ai_status == AIStatus.FAILED
    successful = FixedProvider()
    assert process_failed_ai(db_session, provider=successful) == 1
    assert successful.calls == 1
    db_session.refresh(complaint)
    assert complaint.ai_status == AIStatus.OK


def test_llm_provider_retries_once_after_invalid_json_schema(monkeypatch):
    class Response:
        def __init__(self, payload):
            self.payload = payload

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def read(self):
            return json.dumps(self.payload).encode()

    responses = [
        {"choices": [{"message": {"content": "{not-json"}}]},
        {"choices": [{"message": {"content": json.dumps({
            "category": "OTHER",
            "category_confidence": 0.75,
            "seriousness": 3,
            "seriousness_reason": "Repeated service outage.",
        })}}]},
    ]
    calls = []

    def fake_urlopen(request, timeout):
        calls.append((request, timeout))
        return Response(responses.pop(0))

    monkeypatch.setattr("urllib.request.urlopen", fake_urlopen)
    result = LLMProvider(api_key="test-key").analyze("Wifi outage", "Wifi is down all day.", {})
    assert result.category == ComplaintCategory.OTHER
    assert len(calls) == 2
