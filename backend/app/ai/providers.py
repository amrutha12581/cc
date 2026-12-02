"""Offline and LLM providers for complaint category and seriousness analysis."""
from __future__ import annotations

import json
import os
import re
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, Protocol

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.models.enums import ComplaintCategory

AI_CATEGORIES = {
    ComplaintCategory.ACADEMIC,
    ComplaintCategory.DEPARTMENT,
    ComplaintCategory.INFRASTRUCTURE,
    ComplaintCategory.OTHER,
}
SAFETY_KEYWORDS = (
    "ragging",
    "harassment",
    "assault",
    "threat",
    "fire",
    "electric shock",
    "injury",
    "suicide",
    "discrimination",
)


class AIResult(BaseModel):
    """Validated category and seriousness result returned by any provider."""

    model_config = ConfigDict(frozen=True)

    category: ComplaintCategory
    category_confidence: float = Field(ge=0.0, le=1.0)
    seriousness: int = Field(ge=1, le=5)
    seriousness_reason: str = Field(min_length=1, max_length=1000)

    @field_validator("category")
    @classmethod
    def category_excludes_staff_only_category(cls, value: ComplaintCategory) -> ComplaintCategory:
        if value not in AI_CATEGORIES:
            raise ValueError("AI category must be ACADEMIC, DEPARTMENT, INFRASTRUCTURE, or OTHER.")
        return value


class AIProvider(Protocol):
    """Provider interface shared by offline and remote complaint classifiers."""

    def analyze(self, title: str, description: str, context: dict[str, Any]) -> AIResult:
        """Classify a complaint and assess its seriousness."""
        ...


def model_directory() -> Path:
    """Return the repository-local trained model directory."""
    return Path(__file__).resolve().parents[2] / "models"


def _combined_text(title: str, description: str, context: dict[str, Any]) -> str:
    details = " ".join(f"{key}: {value}" for key, value in sorted(context.items()))
    return f"{title}\n{description}\n{details}".strip()


def safety_keyword(text: str) -> str | None:
    """Return the matching high-risk keyword, if any, case-insensitively."""
    lowered = text.casefold()
    for keyword in SAFETY_KEYWORDS:
        if re.search(rf"(?<!\w){re.escape(keyword)}(?!\w)", lowered):
            return keyword
    return None


class LocalProvider:
    """Offline TF-IDF category and seriousness classifiers with safety override."""

    def __init__(self) -> None:
        import joblib

        from app.ai.train import train_models

        paths = model_directory()
        if not (paths / "category.joblib").is_file() or not (paths / "seriousness.joblib").is_file():
            train_models()
        self.category_model = joblib.load(paths / "category.joblib")
        self.seriousness_model = joblib.load(paths / "seriousness.joblib")

    def analyze(self, title: str, description: str, context: dict[str, Any]) -> AIResult:
        """Run local classifiers and always override configured safety signals."""
        text = _combined_text(title, description, context)
        category_model, category_label = self.category_model
        seriousness_model, _seriousness_labels = self.seriousness_model
        category_probability = category_model.predict_proba([text])[0]
        category_index = max(range(len(category_probability)), key=lambda index: category_probability[index])
        category = ComplaintCategory(str(category_label[category_index]))
        seriousness = int(seriousness_model.predict([text])[0])
        keyword = safety_keyword(text)
        if keyword:
            seriousness = 5
            reason = f"Safety keyword detected: {keyword}."
        else:
            reason = f"The local seriousness model assessed this complaint as level {seriousness}."
        return AIResult(
            category=category,
            category_confidence=float(category_probability[category_index]),
            seriousness=seriousness,
            seriousness_reason=reason,
        )


class LLMProvider:
    """OpenAI-compatible JSON-schema client with one retry and strict validation."""

    def __init__(self, api_key: str | None = None, api_url: str | None = None, model: str | None = None) -> None:
        self.api_key = api_key if api_key is not None else os.getenv("LLM_API_KEY", "")
        self.api_url = api_url or os.getenv(
            "LLM_API_URL", "https://api.openai.com/v1/chat/completions"
        )
        self.model = model or os.getenv("LLM_MODEL", "gpt-4o-mini")

    def analyze(self, title: str, description: str, context: dict[str, Any]) -> AIResult:
        """Call the configured API twice at most, validating the JSON response."""
        if not self.api_key:
            raise RuntimeError("LLM_API_KEY is not configured.")
        schema = AIResult.model_json_schema()
        schema["additionalProperties"] = False
        schema["properties"]["category"] = {
            "type": "string",
            "enum": [category.value for category in sorted(AI_CATEGORIES, key=lambda item: item.value)],
        }
        request_body = {
            "model": self.model,
            "messages": [
                {
                    "role": "system",
                    "content": (
                        "Classify a college complaint as ACADEMIC, DEPARTMENT, INFRASTRUCTURE, "
                        "or OTHER. Assess seriousness from 1 (low) to 5 (critical). Return JSON only."
                    ),
                },
                {
                    "role": "user",
                    "content": json.dumps(
                        {"title": title, "description": description, "context": context}
                    ),
                },
            ],
            "response_format": {
                "type": "json_schema",
                "json_schema": {"name": "complaint_analysis", "strict": True, "schema": schema},
            },
        }
        encoded = json.dumps(request_body).encode("utf-8")
        last_error: Exception | None = None
        for _attempt in range(2):
            request = urllib.request.Request(
                self.api_url,
                data=encoded,
                headers={
                    "Authorization": f"Bearer {self.api_key}",
                    "Content-Type": "application/json",
                },
                method="POST",
            )
            try:
                with urllib.request.urlopen(request, timeout=10) as response:
                    payload = json.loads(response.read().decode("utf-8"))
                content = payload["choices"][0]["message"]["content"]
                return AIResult.model_validate_json(content)
            except (urllib.error.URLError, TimeoutError, KeyError, IndexError, ValueError) as exc:
                last_error = exc
        raise RuntimeError("LLM analysis failed validation or request after one retry.") from last_error


def get_provider(provider_name: str | None = None) -> AIProvider:
    """Create provider selected by AI_PROVIDER, defaulting to offline inference."""
    name = (provider_name or os.getenv("AI_PROVIDER", "local")).strip().casefold()
    if name == "local":
        return LocalProvider()
    if name == "llm":
        from app.core.config import settings

        return LLMProvider(
            api_key=settings.llm_api_key,
            api_url=settings.llm_api_url,
            model=settings.llm_model,
        )
    raise ValueError(f"Unsupported AI_PROVIDER: {name}")
