"""Evaluate both local models on a deterministic held-out data split."""
from __future__ import annotations

from pathlib import Path

from sklearn.metrics import accuracy_score, confusion_matrix
from sklearn.model_selection import train_test_split

from app.ai.train import _classifier, _read_rows, training_csv


def evaluate(csv_path: Path | None = None, output_path: Path | None = None) -> str:
    """Train on 80% of synthetic examples and write held-out metrics to Markdown."""
    texts, categories, seriousness = _read_rows(csv_path or training_csv())
    indices = list(range(len(texts)))
    train_indices, test_indices = train_test_split(
        indices,
        test_size=0.2,
        random_state=42,
        stratify=categories,
    )
    train_texts = [texts[index] for index in train_indices]
    test_texts = [texts[index] for index in test_indices]
    train_categories = [categories[index] for index in train_indices]
    test_categories = [categories[index] for index in test_indices]
    train_seriousness = [str(seriousness[index]) for index in train_indices]
    test_seriousness = [str(seriousness[index]) for index in test_indices]

    category_model = _classifier().fit(train_texts, train_categories)
    seriousness_model = _classifier().fit(train_texts, train_seriousness)
    category_labels = ["ACADEMIC", "DEPARTMENT", "INFRASTRUCTURE", "OTHER"]
    seriousness_labels = ["1", "2", "3", "4", "5"]
    category_predictions = category_model.predict(test_texts)
    seriousness_predictions = seriousness_model.predict(test_texts)
    category_accuracy = accuracy_score(test_categories, category_predictions)
    seriousness_accuracy = accuracy_score(test_seriousness, seriousness_predictions)
    category_matrix = confusion_matrix(test_categories, category_predictions, labels=category_labels)
    seriousness_matrix = confusion_matrix(test_seriousness, seriousness_predictions, labels=seriousness_labels)

    report = [
        "# Local AI Evaluation",
        "",
        "Evaluation uses the tracked synthetic corpus in `data/ai_training.csv`, with a deterministic stratified 80/20 train/test split (random seed 42). Metrics are a development baseline and do not represent validation on real college complaints.",
        "",
        f"- Total examples: {len(texts)}",
        f"- Training examples: {len(train_indices)}",
        f"- Held-out examples: {len(test_indices)}",
        f"- Category accuracy: {category_accuracy:.3f}",
        f"- Seriousness accuracy: {seriousness_accuracy:.3f}",
        "",
        "## Category confusion matrix",
        "",
        "Rows are actual values; columns are predicted values.",
        "",
        "| Actual \\ Predicted | " + " | ".join(category_labels) + " |",
        "|---|" + "---|" * len(category_labels),
    ]
    report.extend(
        "| " + label + " | " + " | ".join(str(int(value)) for value in row) + " |"
        for label, row in zip(category_labels, category_matrix)
    )
    report.extend(
        [
            "",
            "## Seriousness confusion matrix",
            "",
            "Rows are actual levels; columns are predicted levels.",
            "",
            "| Actual \\ Predicted | " + " | ".join(seriousness_labels) + " |",
            "|---|" + "---|" * len(seriousness_labels),
        ]
    )
    report.extend(
        "| " + label + " | " + " | ".join(str(int(value)) for value in row) + " |"
        for label, row in zip(seriousness_labels, seriousness_matrix)
    )
    contents = "\n".join(report) + "\n"
    target = output_path or Path(__file__).resolve().parents[3] / "docs" / "ai-evaluation.md"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(contents, encoding="utf-8")
    return contents


def main() -> None:
    """CLI entry point for the held-out evaluation report."""
    print(evaluate())


if __name__ == "__main__":
    main()
