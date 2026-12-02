# Priority scoring

Priority scoring is configured by the `PRIORITY_*` environment settings. Defaults
are also shown in `.env.example`.

## Score formula

```text
score = seriousness weight + min(elapsed unresolved days × daily bonus, bonus cap)
```

Defaults:

| Seriousness | Weight |
|---:|---:|
| 1 | 0 |
| 2 | 10 |
| 3 | 25 |
| 4 | 45 |
| 5 | 65 |

- Daily unresolved-time bonus: 2 points
- Bonus cap: 20 points
- Level 5 seriousness has a minimum label of High.

## Label thresholds

| Label | Score |
|---|---:|
| Low | Below 20 |
| Medium | 20 to below 40 |
| High | 40 to below 70 |
| Critical | 70 or higher |

The periodic job runs at `REASSESS_INTERVAL_MINUTES` (default 15). Automatic
reassessment only raises the current label. A manual override is stored
separately from the AI priority and is never lowered by reassessment. Resolved
and withdrawn complaints are excluded.

The current scorer uses full 24-hour days since complaint creation and does not
decrease score when an authority changes complaint status to In Progress.
