# Notes for AI coding agents

Read this before you change anything in this repository.

## What this is

A work evaluator for AI agent teams. [METHOD.md](METHOD.md) is the contract. The code must do what it says, and the fixtures prove it.

## Rules

- **Never edit anything under `tests/fixture*/`.** If an expected value looks wrong, stop and report it, quoting the METHOD text.
- **Code counts, models judge.** Don't move a count, rate, sample or verdict into a model call.
- **Run with `python -E -s`.** Stages 1 and 2 use only the standard library. Don't add dependencies.
- **No network in tests.** Use the `fake` provider (`--provider-override fake`) or the mocked transport in `tests/run_offline_openrouter.py`.
- **Never read, print or create API keys,** and never send a paid request. Paid sends need `--go` and the owner's word.
- **Keep requests byte-identical** for existing providers unless the task is to change them.
- **A change that can move a verdict is a method change:** a new version and a written reason.

## Checks to run before you finish

```bash
python -E -s assay/fixture_check_v13.py . <scratch>/v13.json <scratch>/sc        # ends: failed 0
python -E -s assay/fixture_check_dd_v13.py . <scratch>/dd.json                    # 325 of 325
python -E -s tests/run_offline_stage3.py --out <scratch>/offline                  # all checks passed
python -E -s tests/run_offline_stage3.py --out <scratch>/offline_mixed --mixed    # all checks passed
python -E -s tests/run_offline_openrouter.py --out <scratch>/openrouter           # all checks passed
python -E -s tools/package_check.py                                               # 0 findings
```

Use scratch folders outside the repository. Delete any `__pycache__` folders you create.

## Map

- `extract/`: the snapshot
- `assay/`: measures, cases, review stage, verdict, tables and report check
- `assay/providers/`: model providers
- `tests/`: fixtures and offline tests
- `docs/`: tutorial, how-to guides and explanations
