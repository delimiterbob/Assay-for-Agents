# How to run Assay on your team

This guide takes you from a team config to a verdict. It assumes you've done the [first-run tutorial](../tutorial/first-run.md). METHOD.md is the contract, and section numbers below point to it.

**Roles.** The **operator** takes the snapshot and holds the keys. The **evaluator** runs the method, ideally in its own isolated session with read-only access. The **owner** approves the pass lines and any paid model spend. One person can hold all three roles, but the evaluator never changes the team's work or rules.

## What you need

- Python 3.10 or later and `git`. The snapshot and the measures use only the standard library.
- A read-only Linear API key, for the tracker step of the snapshot.
- For the review stage, one provider and its key. See [choosing model providers](choose-model-providers.md).
- Free memory. The tool streams large files. Check it before each paid batch, and stop under 2 GB.

## 1. Pre-register the run

Before you look at any data, write down:
- the question
- the eight tests
- their pass lines
- the window
- the seed
- the reviewer models
- the spend cap

Then record their hash. See [how to pre-register a run](preregister.md). This is what keeps the pass lines from moving to fit the result.

## 2. Write the unit config

Copy `examples/team.example.json` to a file git ignores, for example `team.local.json`, or keep it outside the repository. Fill in:
- the tracker team and ID pattern
- the lanes, seats and labels
- the repository path
- the window, `as_of` and `seed`
- `review_models`

METHOD section 12 lists every key.

## 3. Take the snapshot (operator)

Take it in a quiet hour, when agents aren't mid-change.

```bash
python -E -s extract/snapshot.py --unit team.local.json --run runs/<run-id> git
python -E -s extract/snapshot.py --unit team.local.json --run runs/<run-id> diffs
python -E -s extract/snapshot.py --unit team.local.json --run runs/<run-id> linear
python -E -s extract/snapshot.py --unit team.local.json --run runs/<run-id> sessions
python -E -s extract/snapshot.py --unit team.local.json --run runs/<run-id> provenance
python -E -s extract/snapshot.py --unit team.local.json --run runs/<run-id> turn_ends
```

Copy the team's operating rules and a short unit profile into `runs/<run-id>/snapshot/context/`, then write the hashes:

```bash
python -E -s extract/snapshot.py --unit team.local.json --run runs/<run-id> manifest
```

The snapshot keeps metadata, not content: times, states, token counts and links. It never keeps message text or secrets. `runs/` holds private data, and git ignores it.

## 4. Prove the code

```bash
python -E -s assay/fixture_check_v13.py . runs/<run-id>/fixture_v13.json <scratch dir>
python -E -s assay/fixture_check_dd_v13.py . runs/<run-id>/fixture_dd.json
```

Both must match every value. If one fails, stop. Don't edit a fixture to make it pass.

## 5. Measure, twice

```bash
python -E -s assay/measure.py team.local.json runs/<run-id>/snapshot runs/<run-id>
python -E -s assay/dd.py --unit team.local.json --snap runs/<run-id>/snapshot --out runs/<run-id>/metrics_dd.json
```

Run each twice and check that the outputs are byte-identical (METHOD section 10).

## 6. Review, with a dry run and a cap

Build the case files, then build and price every request:

```bash
python -E -s assay/cases.py team.local.json runs/<run-id>
python -E -s assay/cases_dd.py --root . --run runs/<run-id> --unit team.local.json --planted <planted folder>
python -E -s assay/stage3_api.py --root . --unit team.local.json --run runs/<run-id> --phase main --step build
python -E -s assay/stage3_api.py --root . --unit team.local.json --run runs/<run-id> --phase main --step dryrun --cap 25
```

Read `stage3/dry_run.json`. It holds the estimate and a worst-case bound for the later phases. Before you send:
- check the planted pool (`stage3/planted_pool.json`), as METHOD 7.5 describes
- record the owner's go in `stage3/go.txt`
- if you're on a subscription plan, take a usage reading

Then:

```bash
python -E -s assay/stage3_api.py --root . --unit team.local.json --run runs/<run-id> --phase main --step send --go
python -E -s assay/stage3_api.py --root . --unit team.local.json --run runs/<run-id> --phase main --step poll
python -E -s assay/stage3_api.py --root . --unit team.local.json --run runs/<run-id> --phase main --step collect
```

`poll` checks about once a minute, for up to `--poll-minutes` (default 90). Batches can take up to 24 hours on OpenAI and OpenRouter. Run `poll` again later: it follows the recorded batches and never resends.

The later phases (`adv`, `judge`, `naming`, `stage4`) use the same five steps.

## 7. Compute the verdict and the report

- `assay/tallies.py`, `assay/verdict_dd.py` and `assay/verdict_run2.py` compute the tallies and the verdict.
- `assay/tables.py` and `assay/tables_dd.py` write the report tables.
- `assay/check_report.py` checks every number in the report against its source.

METHOD sections 6 to 9 give the order. The run is done when `report_check.json` is clean and `run_manifest.json` has the hashes, models, cost and usage readings.

## 8. Read the result

Read these, in this order:
1. The verdict and each test's reading.
2. The trust checks: the planted catch rate, the second-judge agreement and the skeptic outcomes. If the planted check fails, treat the case findings as low confidence, whatever they say.
3. The findings, each with its confidence after the skeptic.
4. The method deviations and limitations.

Add your trust-check numbers to [VALIDATION.md](../../VALIDATION.md).

## How often

| Cadence | What runs | Cost |
|---|---|---|
| Weekly | Snapshot and the code-only measures. Trends, no verdict | No model spend |
| Monthly | The full method, with all trust checks | Tens of dollars |
| On a trigger | A full run after a major rule change, a new agent or agent model, or two weeks after a fix | Tens of dollars |

Use a rolling window, for example four weeks, plus a "since the last run" cut. Keep the reviewer models fixed across runs you want to compare.
