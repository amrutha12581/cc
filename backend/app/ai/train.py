"""Train local category and seriousness models from the project CSV corpus."""
from __future__ import annotations

import csv
from pathlib import Path

from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import Pipeline

from app.ai.providers import model_directory


def training_csv() -> Path:
    """Return the tracked synthetic training corpus at the repository root."""
    return Path(__file__).resolve().parents[3] / "data" / "ai_training.csv"


def _read_rows(path: Path) -> tuple[list[str], list[str], list[int]]:
    texts: list[str] = []
    categories: list[str] = []
    seriousness: list[int] = []
    with path.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream)
        if reader.fieldnames is None or not {"text", "category", "seriousness"}.issubset(reader.fieldnames):
            raise ValueError("AI training CSV must have text,category,seriousness columns.")
        for line, row in enumerate(reader, start=2):
            text = (row.get("text") or "").strip()
            category = (row.get("category") or "").strip().upper()
            try:
                score = int(row.get("seriousness") or "")
            except ValueError as exc:
                raise ValueError(f"Invalid seriousness at CSV line {line}.") from exc
            if not text or category not in {"ACADEMIC", "DEPARTMENT", "INFRASTRUCTURE", "OTHER"}:
                raise ValueError(f"Invalid text/category at CSV line {line}.")
            if not 1 <= score <= 5:
                raise ValueError(f"Seriousness must be from 1 to 5 at CSV line {line}.")
            texts.append(text)
            categories.append(category)
            seriousness.append(score)
    if len(texts) < 200:
        raise ValueError(f"AI training corpus needs at least 200 rows; found {len(texts)}.")
    return texts, categories, seriousness


def _classifier() -> Pipeline:
    return Pipeline(
        [
            ("tfidf", TfidfVectorizer(ngram_range=(1, 2), min_df=1, strip_accents="unicode")),
            ("classifier", LogisticRegression(max_iter=1000, class_weight="balanced", random_state=17)),
        ]
    )


def train_models(csv_path: Path | None = None, destination: Path | None = None) -> tuple[Path, Path]:
    """Fit and save category and seriousness classifiers from the synthetic corpus."""
    import joblib

    texts, categories, seriousness = _read_rows(csv_path or training_csv())
    category_model = _classifier().fit(texts, categories)
    seriousness_model = _classifier().fit(texts, [str(value) for value in seriousness])
    labels_category = list(category_model.named_steps["classifier"].classes_)
    labels_seriousness = list(seriousness_model.named_steps["classifier"].classes_)
    target = destination or model_directory()
    target.mkdir(parents=True, exist_ok=True)
    category_path = target / "category.joblib"
    seriousness_path = target / "seriousness.joblib"
    joblib.dump((category_model, labels_category), category_path)
    joblib.dump((seriousness_model, labels_seriousness), seriousness_path)
    return category_path, seriousness_path


def main() -> None:
    """CLI entry point for ``python -m app.ai.train``."""
    category_path, seriousness_path = train_models()
    print(f"Trained local AI models: {category_path.name}, {seriousness_path.name}")


if __name__ == "__main__":
    main()
