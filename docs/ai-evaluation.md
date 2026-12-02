# Local AI Evaluation

Evaluation uses the tracked synthetic corpus in `data/ai_training.csv`, with a deterministic stratified 80/20 train/test split (random seed 42). Metrics are a development baseline and do not represent validation on real college complaints.

- Total examples: 240
- Training examples: 192
- Held-out examples: 48
- Category accuracy: 1.000
- Seriousness accuracy: 0.979

## Category confusion matrix

Rows are actual values; columns are predicted values.

| Actual \ Predicted | ACADEMIC | DEPARTMENT | INFRASTRUCTURE | OTHER |
|---|---|---|---|---|
| ACADEMIC | 12 | 0 | 0 | 0 |
| DEPARTMENT | 0 | 12 | 0 | 0 |
| INFRASTRUCTURE | 0 | 0 | 12 | 0 |
| OTHER | 0 | 0 | 0 | 12 |

## Seriousness confusion matrix

Rows are actual levels; columns are predicted levels.

| Actual \ Predicted | 1 | 2 | 3 | 4 | 5 |
|---|---|---|---|---|---|
| 1 | 2 | 0 | 0 | 0 | 0 |
| 2 | 1 | 26 | 0 | 0 | 0 |
| 3 | 0 | 0 | 17 | 0 | 0 |
| 4 | 0 | 0 | 0 | 0 | 0 |
| 5 | 0 | 0 | 0 | 0 | 2 |
