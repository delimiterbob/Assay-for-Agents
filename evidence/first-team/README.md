# Evidence from the first team

These files back the figures in the [case study](../../docs/case-study.md) and the [validation record](../../VALIDATION.md). They hold numbers only. The team's data itself is not published, because it holds the text of its tracker items, comments, commit messages and session logs.

## What is here

| File | What it holds |
|---|---|
| `snapshots.json` | For each run's frozen snapshot: when it was taken, the extractor version, and every file's SHA-256 hash, size in bytes and row count |
| `results.json` | For each run: the method version, the window, the seed, whether the two measurement passes were identical, every test's rate, interval and reading, the overall verdict, the judge checks from the review stage, the proxy measures where they ran, and the report number check |

Both files were written by a script that copies named fields only: numbers, readings and the method's fixed labels. Case IDs, item titles, commit references, notes and names are left out.

## The runs

| Label | Snapshot | Method | What it was |
|---|---|---|---|
| `run-1` | Dec 3, 2026 | v1.2 | The first full run. It read Not supported, and the method was wrong |
| `run-1-deep-dive` | same as run 1 | proxy measures | Run 1's data under the confirmed-problem measures, which became method v1.3 |
| `run-2a` | Dec 4, 2026 | v1.3 | The first run under the new measures |
| `run-3` | Dec 6, 2026 | v1.4 | Case files gained "what happened after done", and the primary reviewer model changed |

Each snapshot is a different file set, so the three full runs read three snapshots, with overlapping windows.

## What you can check, and what you can't

- **You can check** that every figure in the case study and the validation record matches these files, and that the readings follow from the rates and the rules in [METHOD.md](../../METHOD.md).
- **You can't** recompute the rates, because the snapshot isn't here.
- **The hashes** let anyone who holds the snapshot, such as the team's owner or an auditor they choose, confirm it is the same data these numbers came from. A changed file would give a different hash.

## Names used in the files

- `T1` to `T8` are the belief tests, and `T3'`, `T4'` and `T8'` are the proxy measures (METHOD.md section 6).
- `C1`, `Q1` and the like are metric IDs (METHOD.md section 5).
- `DD1` to `DD3` are the proxy measures in [docs/proxy-measures-spec.md](../../docs/proxy-measures-spec.md).
- `stage3` holds the review-stage checks: the second judge's agreement, the planted cases, the prosecutions, the controls still coded trouble (`t9_controls_still_trouble`) and the proof detector's calibration (`q6_calibration`).
- `report_check` counts the numbers in the run's report traced to a source file. "Explained" numbers are ones the checker can't match, each listed with its reason in the run's allow list.
