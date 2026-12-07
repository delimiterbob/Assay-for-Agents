# Assay for Agents

**Done means done. A work evaluator for AI agent teams. Part of BeingOS.**

Assay for Agents tests one belief about a team of AI agents: that the agents are doing well and aren't struggling. It reads a frozen, read-only snapshot of the team's work tracker, git history and agent session logs. Code computes every rate and the verdict. Models review sampled cases, and every model judgment that drives a conclusion faces an adversarial check. The review models can come from Anthropic, OpenAI or OpenRouter, and each judge role can use a different provider. The output is a report for the team's owner, where every number traces back to a source file.

The full contract is [METHOD.md](METHOD.md).

## Principles

*Grading an AI agent team: principles for a work evaluator that holds up when the judges are AI too.* These principles come from building and running an evaluator for a small company whose day-to-day work is done by AI agents. No project data is included.

**The short version.** You can grade an AI agent team the way a careful auditor grades a human team. Freeze the evidence, let code do all the counting, let models judge single cases, and test the judges on known failures before you trust them.

The biggest risk is measuring activity instead of outcomes. In our first run, normal work patterns such as follow-up commits and status messages looked like failure, and the verdict came out wrong. Once the tests measured confirmed problems, the verdict held steady across three runs on two different snapshots.

### Key takeaways

- **Ask one question you could be wrong about,** and set every pass line before you look at the data.
- **Code counts, models judge.** Every rate and verdict comes from deterministic code. Models only judge individual cases.
- **Measure confirmed outcomes, not activity.** Activity counts punish normal iteration.
- **Test the judges.** Hide known failures among the cases and check that the reviewers catch them.
- **Show the judges the whole story,** including what happened to the work after it was marked done.
- **Treat disagreement as information.** When two judges split, the honest reading is Inconclusive.
- **Keep the reviewer model fixed** across runs you want to compare. Changing it moves the findings.

### The question and the tests

The evaluator answers one question: **is the agent team struggling?** The claim under test is that it is not. Eight tests each check one part of that claim. Each test has a pass line, written down before any data is read. A test reads Supported, Not supported or Inconclusive, and the overall verdict follows a fixed rule order.

| Test | What it measures | Example pass line |
|---|---|---|
| **Work stays done** | Share of finished items reopened | 5% or less |
| **Review passes first time** | Share of reviewed items sent back | 15% or less |
| **Fixes hold** | Share of finished work that needed confirmed rework | 15% or less |
| **Few escapes** | Share of finished work later confirmed as a bug's cause | 10% or less |
| **Done means shown** | Share of items closed with proof: a test, a link, a screenshot | 80% or more |
| **Little redone** | Share of agent effort spent redoing finished work | 15% or less |
| **Reviews don't pile up** | Median wait for a review | 8 hours or less |
| **No idling with work waiting** | Share of agent turns that stopped while startable work was waiting | 10% or less |

*The pass lines are examples. Pick your own before your first run, and change them only between runs, never after seeing a result.*

### How a run works

| 1. Freeze | 2. Count | 3. Judge | 4. Check the judges | 5. Report |
|---|---|---|---|---|
| A read-only snapshot of the tracker, the code history and agent activity, with a hash for every file | Code computes every rate, twice. Both runs must match byte for byte | Models review sampled cases, one case file at a time, with structured answers | Planted failures, a second model and a skeptic for every finding | The verdict, the findings with their confidence, and a check that every number traces to a source file |

### 1. Decide the question and the pass lines before you look

Write the method down, freeze it and record its hash before the first run. Any change becomes a new version with a written reason, and its effect is reported by rerunning old data under the new rules. This stops the quiet drift where pass lines move to fit the result.

### 2. Code counts, models judge

Every count, rate and verdict comes from deterministic code that anyone can rerun. Models are used only where judgment is needed, such as reading a case and deciding whether a later change repaired the earlier work. A model never adds up numbers or picks the verdict. The verdict is then reproducible even when model answers vary.

### 3. Measure confirmed outcomes, not activity

Our first version counted activity: follow-up commits on the same files, bugs linked to earlier work, and idle status messages. All three looked like failure, and all three were mostly normal work. Agents iterate, links aren't causes, and an idle message is often correct. The fixed tests count only what a review confirms: real rework, bugs traced to the work that caused them, and turns that ended while startable work was waiting.

> **Rule of thumb.** If a healthy team would score badly on a measure, the measure is counting activity.

### 4. Freeze the evidence

The operator takes a read-only snapshot and records a hash for every file. The evaluator reads only the snapshot and never touches live systems. Snapshots keep metadata, not content: times, states, token counts and links, never message text or secrets.

### 5. Prove the code on known answers first

Before it touches real data, the evaluation code must match a set of test cases with known answers. A separate agent that never sees the real data builds them. Our code had to match over two thousand expected values before every run. Test the report-building code too, not only the measurement code. Ours needed fixes mid-run because no test covered it.

### 6. Test the judges with planted failures

Hide a handful of known, confirmed failures among the cases and see whether the reviewers catch them. If they don't, the review findings can't be trusted, whatever they say. Plant only material failures: reverts of shipped work, reopens followed by real rework, and bugs confirmed in earlier runs. A change of plan before the work was done is not a failure, and planting one tests nothing.

### 7. Show the judges what happened after "done"

Our planted-failure check scored zero twice. The cause was simple: each case file stopped at the moment the work was marked done, so the later bug or revert was never in front of the reviewer. Adding a short "what happened to this work after done" section fixed it. Facts only: reverts, later repairs and linked bugs. A second, narrow model check now decides whether a review names the planted failure in its own words, instead of matching exact keywords.

> **Result.** After the fix, the reviewers caught every planted failure in a full run, and rated most of them serious. Before it, they caught none.

### 8. Two judges, and a split jury means Inconclusive

For any test that depends on model judgment, a second model codes a sample of the same cases. If the two agree less than a set threshold, the test reads Inconclusive, even when the rate itself is under the pass line. This is the honest answer, and it tells you where the method is weak.

Keep the reviewer model fixed for runs you want to compare. When we switched the main reviewer to a more capable model on nearly unchanged data, it rated the same cases about twice as harshly. The two models also agreed less. The verdict held, because code computes it, but the case findings moved.

### 9. Every finding meets a skeptic

Each finding from the case review goes to a separate skeptic prompt that argues against it. A finding the skeptic weakens stays low confidence, and low-confidence findings don't drive rule changes. In practice, most first-draft findings came back weaker. Some broke entirely, such as a pattern that was really one waiting item counted many times.

### 10. Credit the actor, not the account

Agents often act through a human's account at first. Counting by account then blames the human for the agents' work. Credit each action to the agent that took it, using signed messages or session records, and report how many events were moved.

### 11. Keep the evaluator outside the team

The evaluator runs in its own isolated session with read-only access. It doesn't change the team's rules or work. The team's owner approves any paid model spend, in the evaluator's own session. Before any paid request, the evaluator also runs:

- a free dry run that counts tokens and estimates the worst case
- a spend cap per run
- a batch API, which costs about half
- memory checks
- usage readings before and after

A full run costs tens of dollars, not hundreds.

### Mistakes worth avoiding

| What went wrong | Why | The fix |
|---|---|---|
| Follow-up commits counted as rework | Normal iteration looks like failure | Count only rework a review confirms |
| Linked bugs counted as escapes | A link is not a cause | Count a bug only when review traces it to the work |
| Idle messages counted as idling | Stopping is often correct | Count stops only when startable work was waiting |
| Reviewers missed every planted failure | Case files ended at done, and the check matched exact words | An after-done section, and a model check for naming |
| A planted failure that wasn't one | A change of plan before done was picked as a revert | Pool rules: only material failures, after done |
| One pattern counted many times | Several turns waited on the same item | Sample at most one case per agent and waiting item |
| Reviewer model changed between runs | A stronger model judges more harshly | Fix the reviewer model across comparable runs |
| A model returned an empty answer | Long reasoning, then blank fields | Log it as a problem, resend once and never swap models silently |

### How often to run it

| Cadence | What runs | Cost |
|---|---|---|
| **Weekly** | Snapshot and the code-only measures. Trends, no verdict | No model spend |
| **Monthly** | The full method with model reviews and all trust checks | Tens of dollars |
| **On a trigger** | A full run after a major rule change, a new agent, a new agent model, or two weeks after a fix | Tens of dollars |

Use a rolling window, for example the last four weeks, plus a "since the last run" cut. A window that grows forever dilutes every new week.

### Open problems

- **Same-family judges.** When the reviewers come from the same model family as the agents, they may share blind spots. Planted failures and a second model reduce this risk but don't remove it. Since version 0.2 the second judge can come from another family.
- **Gaming.** Agents that know the tests could optimize for them. A gaming review looks for signs of this, but it needs its own trust check.
- **Small samples.** Five planted failures and twenty double-coded cases per run are enough to catch a broken check, not to give a precise rate.
- **What the tracker can't see.** A change request made in a comment, without a status change, is invisible to the counts. Some tests stay Inconclusive for that reason.

### Start small

1. Write the question, the tests and the pass lines. Freeze them.
2. Build a read-only snapshot with hashes.
3. Build test cases with known answers, made by someone who never sees the real data.
4. Code the measures until they match every known answer.
5. Add model review of a small sample, with planted failures and a second model.
6. Report the verdict, the confidence of each finding, and the method's weak spots, in plain words.

> **The point is not a score.** It is a repeatable answer you can trust, from evidence you can rerun, that tells you honestly where it is unsure.

## Quick start

### Requirements

- Python 3.10 or later. Stages 1 and 2 use only the standard library.
- `git` on the path, for the snapshot.
- For the review stage: the official Python SDK of each provider you use (`anthropic`, `openai`) and its API key. OpenRouter needs no SDK, only `OPENROUTER_API_KEY`. See [Model providers](#model-providers).
- For the Linear step of the snapshot: a read-only Linear API key.

Run Python with `-E -s` (or `-I`) so that no stray environment or user packages change the results.

### 1. Write the unit config

Copy `examples/team.example.json` to a private file outside the repository, or to a name that `.gitignore` keeps out (for example `team.local.json`). Fill in the tracker team, ID pattern, lanes, seats, labels, repository path, window, `as_of` and seed. METHOD section 12 lists every key.

### 2. Take the snapshot (operator)

```
python -E -s extract/snapshot.py --unit team.local.json --run runs/<run-id> git
python -E -s extract/snapshot.py --unit team.local.json --run runs/<run-id> diffs
python -E -s extract/snapshot.py --unit team.local.json --run runs/<run-id> linear
python -E -s extract/snapshot.py --unit team.local.json --run runs/<run-id> sessions
python -E -s extract/snapshot.py --unit team.local.json --run runs/<run-id> provenance
python -E -s extract/snapshot.py --unit team.local.json --run runs/<run-id> turn_ends
```

Copy the team's operating rules and a short unit profile into `runs/<run-id>/snapshot/context/`, then write the hashes:

```
python -E -s extract/snapshot.py --unit team.local.json --run runs/<run-id> manifest
```

The Linear step reads the key from `LINEAR_API_KEY`, or from a helper module named in the config. Keys are never printed or saved. The `runs/` folder holds private data and is ignored by git.

### 3. Prove the code on the fixtures

```
python -E -s assay/fixture_check_v13.py . <out>/fixture_v13.json <scratch dir>
python -E -s assay/fixture_check_dd_v13.py . <out>/fixture_dd.json
```

Both must report every value matching. See [tests/README.md](tests/README.md).

### 4. Measure

```
python -E -s assay/measure.py team.local.json runs/<run-id>/snapshot runs/<run-id>
python -E -s assay/dd.py --unit team.local.json --snap runs/<run-id>/snapshot --out runs/<run-id>/metrics_dd.json
```

Run each twice and check that the outputs are byte-identical (METHOD section 10).

### 5. The API review stage, with a dry run and a cap

Build the case files, then build every request and price it with the provider's token-counting endpoint before anything is sent:

```
python -E -s assay/cases.py team.local.json runs/<run-id>
python -E -s assay/cases_dd.py --root . --run runs/<run-id> --unit team.local.json --planted <planted folder>
python -E -s assay/stage3_api.py --root . --unit team.local.json --run runs/<run-id> --phase main --step build
python -E -s assay/stage3_api.py --root . --unit team.local.json --run runs/<run-id> --phase main --step dryrun --cap 25
```

The dry run writes `stage3/dry_run.json` with the estimate, including a worst-case bound for the later phases. Nothing is sent unless the estimate is under the cap and the owner has said go:

```
python -E -s assay/stage3_api.py --root . --unit team.local.json --run runs/<run-id> --phase main --step send --go
python -E -s assay/stage3_api.py --root . --unit team.local.json --run runs/<run-id> --phase main --step poll
python -E -s assay/stage3_api.py --root . --unit team.local.json --run runs/<run-id> --phase main --step collect
```

`poll` checks about once a minute and stops 90 minutes after the send (`--poll-minutes` sets another limit). OpenAI and OpenRouter batches can take up to 24 hours, so run `poll` again later. It follows the batches already recorded in `stage3/<phase>_batch.json` and never sends anything again.

The later phases (`adv`, `judge`, `naming`, `stage4`) follow the same build, dryrun, send, poll and collect steps. `send` makes one batch per provider (split by model where the provider needs it) and records them all in `stage3/<phase>_batch.json`; `poll` and `collect` follow every batch in that record.

After stage 3, `assay/tallies.py`, `assay/verdict_dd.py` and `assay/verdict_run2.py` compute the tallies and the verdict, `assay/tables.py` and `assay/tables_dd.py` write the report tables, and `assay/check_report.py` checks every number in the report. METHOD sections 6 to 9 give the order.

## Model providers

Version 0.1 needed Claude: every model judgment went to the Claude API. Version 0.2 adds a provider layer (`assay/providers/`), so each judge role can use its own provider. Version 0.3 adds OpenRouter.

| Provider | Status | Key | SDK |
|---|---|---|---|
| `anthropic` | Tested. The same requests as 0.1, byte for byte | `ANTHROPIC_API_KEY`, or a profile from `ant auth login` | `anthropic` |
| `openai` | Built from OpenAI's API docs, not yet run against the live API | `OPENAI_API_KEY` | `openai` |
| `openrouter` | Built from OpenRouter's API docs and tested against a simulated OpenRouter, not yet run against the live API | `OPENROUTER_API_KEY` | none: its REST API through Python's standard library |
| `fake` | Offline, for tests: replays answers from a file or writes schema-valid placeholders. No key, no network, no cost | none | none |

Each provider's SDK reads its own key. The OpenRouter adapter reads `OPENROUTER_API_KEY` from the environment only to build each call's Authorization header. The tool never prints, logs or saves a key.

In the unit config, `review_models.primary` and `review_models.second` each take a model name (which means Anthropic, as in 0.1) or a provider and a model. A second judge from a different model family is recommended (METHOD 7.4):

```json
"review_models": {
  "primary": {"provider": "anthropic", "model": "claude-opus-5-5"},
  "second": {"provider": "openai", "model": "gpt-6.2-astra"}
}
```

The primary judge also runs the calibration, naming, prosecution, judge, skeptic and gaming requests.

**Prices.** `assay/prices.json` lists the price per 1M input and output tokens, the batch discount, the source and the date checked, for each provider and model. The dry run and the cost log use it. A review model with no row there stops the run. Check the prices before a run; the invoice is the authority.

**OpenRouter.** A judge on OpenRouter names a model by its OpenRouter ID, `<author>/<slug>`, and can add three options: `mode` (`"batch"`, the default, or `"sync"`), `zdr` (default `false`) and `data_collection` (default `"deny"`). For example:

```json
"review_models": {
  "primary": {"provider": "openrouter", "model": "anthropic/claude-opus-5.5"},
  "second": {"provider": "openrouter", "model": "openai/gpt-6.2-astra", "mode": "batch"}
}
```

These IDs are examples. Check every ID against OpenRouter's live model list before a run; the dry run stops if a model is not there. The run manifest records each judge's provider, model and options.

**How the OpenRouter adapter works.** It calls OpenRouter's documented REST API (`https://openrouter.ai/api/v1`) through Python's standard library, because the OpenAI SDK cannot send OpenRouter's batch body. Each request is a Responses API body built as for OpenAI (strict `json_schema` output, `reasoning.effort` "high", `max_output_tokens`), plus a `provider` block with `require_parameters: true` and `data_collection: "deny"` (and `zdr: true` when asked). There is never a `models` array, so OpenRouter never falls back to another model, and an answer from any model other than the one asked for (or that ID with a date suffix) is logged as an error (`model_mismatch`) and not used. Some providers behind OpenRouter treat the schema only as a hint, so each answer is also checked against the schema in code, and an answer off the schema is logged as a problem.
- In batch mode, one batch per model goes to `POST /batches` on `/v1/responses` with a 24-hour window; poll and collect follow it, reading the results page by page. A 402 at submit stops the run and names the limit that was hit.
- In sync mode, `send` sends the requests one at a time in the foreground, retrying a rate limit or an overloaded provider up to 4 times, and keeps the answers in `stage3/openrouter_sync/`; `poll` and `collect` then work as for a batch. Sync mode pays the full price.
- OpenRouter has no token-counting endpoint, so the dry run estimates input tokens at 4 characters per token plus 15%, marked "estimated".
- Prices: a model listed in `assay/prices.json` uses that row. Otherwise the dry run reads OpenRouter's model list once (no key needed), takes the model's list price, and saves it to `stage3/openrouter_prices.json` for the later steps. OpenRouter's batch price is not in that list, so the estimate uses the full price and errs high. A model that is missing, priced `-1` (a router) or priced 0 without `:free` stops the run.
- Before `send --go`, the adapter reads the key's remaining limit (`GET /key`). If the key has a limit below the phase's OpenRouter estimate, it stops and reports both numbers. The remaining limit, never the key, is kept in the batch record.
- The cost log keeps OpenRouter's own reported cost beside the cost computed from usage. The run total uses the reported cost when every row has one, else the computed cost, and the manifest says which.

Details the docs did not settle are marked "unverified" in `assay/providers/openrouter_provider.py`. `tests/run_offline_openrouter.py` tests the adapter against a simulated OpenRouter, with no network and no key.

**Privacy on OpenRouter.** An OpenRouter batch keeps the prompts for 30 days and cannot use zero data retention, so batch mode with `zdr: true` stops the run. For sensitive team data, use `"mode": "sync", "zdr": true`, at the full price. The case files hold the team's work records, so choose this before the first send.

**How the OpenAI adapter works.** It writes the requests as a JSONL file for the Batch API on `/v1/responses`, uploads it, and creates a batch with a 24-hour window, one model per batch. Each request asks for strict structured output (`text.format` json_schema with `strict: true`; schemas are converted to strict form, and any keyword strict mode does not allow stops the run), `reasoning.effort` "high" and `max_output_tokens`. The dry run counts tokens with the input-token count endpoint, and falls back to an estimate of 4 characters per token, marked "estimated", if that call fails. Whether that endpoint is free is not confirmed. A refusal content part or an incomplete response is logged as a problem. Some details are not yet confirmed against the live API; each is marked "unverified" in `assay/providers/openai_provider.py`. Its cost log adds cached and reasoning tokens on top of the input and output counts, so it may overstate the cost, never understate it. OpenAI batches can take up to 24 hours; run the poll step again later (see `--poll-minutes` above).

**Offline runs.** `--provider-override fake` sends every request to the fake provider and keeps the model names, so a whole stage 3 run can go offline. `--fake-answers <file>` replays answers from a JSON file of custom ID to answer. `tests/run_offline_stage3.py` runs build, dryrun, send, poll and collect on the fixture this way; see [tests/offline_stage3.md](tests/offline_stage3.md).

**Review order.** For the double-coded cases, `stage3/review_order.json` records, from the seed, which judge counts as reviewing first on each case (half each way), and every review row carries it (METHOD 7.4).

## Repository layout

| Path | What |
|---|---|
| `METHOD.md` | The method: questions, data model, metrics, belief test, case review, report, outputs and rules |
| `docs/proxy-measures-spec.md` | The exact rules for T3′, T4′ and T8′ (DD1 to DD3) |
| `docs/rulings.md` | Rulings that settle ambiguous wording in the method and the spec |
| `assay/` | The measurement, case-file, API review, verdict, table and report-check code |
| `assay/providers/` | The model providers for the review stage: `anthropic`, `openai`, `openrouter` and `fake` |
| `assay/prices.json` | Model prices per provider, with source and date checked |
| `extract/snapshot.py` | The snapshot extractor (Linear, git, Claude Code session logs) |
| `tests/` | Known-answer fixtures with expected values, built without real data, and the offline stage 3 and OpenRouter tests |
| `examples/team.example.json` | An example unit config for an invented team |
| `tools/package_check.py` | A leak check: run it before publishing anything from this folder |
| `LICENSE` | The MIT license |

## Status

Version 0.3. The method is v1.4. Data sources are Linear, git and Claude Code session logs for now. Other trackers and agent runtimes need an adapter that writes the same snapshot files (METHOD section 12).

## License

MIT. See LICENSE.
