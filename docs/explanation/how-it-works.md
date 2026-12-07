# How it works

Assay for Agents answers one question about a team of AI agents: **is the team struggling?** The claim under test is that it is not. This page explains how the answer is built. The exact rules are in [METHOD.md](../../METHOD.md).

## The five stages

```mermaid
flowchart TD
  S1["1. Freeze<br/>Snapshot of tracker, git and sessions.<br/>Read-only. A hash per file."]
  S2["2. Count<br/>Code computes every measure, twice.<br/>Both runs must match byte for byte."]
  S3["3. Judge<br/>Models review sampled cases,<br/>one case file at a time."]
  S4["4. Check the judges<br/>Planted failures, a second judge,<br/>prosecutors and skeptics."]
  S5["5. Report<br/>Verdict, findings with confidence,<br/>every number traced to a source."]
  F["Known-answer fixtures<br/>must pass first"] --> S2
  S1 --> S2 --> S3 --> S4 --> S5
```

### 1. Freeze

The operator takes a read-only snapshot. It includes:
- tracker items and their history
- commits and diffs
- agent session turn records
- which agent took each action
- the team's written rules

Every file gets a hash in a manifest. The evaluator reads only the snapshot and never touches live systems. The snapshot keeps metadata (times, states, token counts, links), not message content or secrets.

### 2. Count

Code computes the measures, and from them the eight tests. Each test has a pass line written down before the data is read ([pre-registration](../how-to/preregister.md)).

| Test | Measure | Example pass line |
|---|---|---|
| T1 Work stays done | Share of finished items reopened | 5% or less |
| T2 Review passes first time | Share of reviewed items sent back | 15% or less |
| T3 Fixes hold | Share of finished work that needed **confirmed** rework | 15% or less |
| T4 Few escapes | Share of finished work later **confirmed** as a bug's cause | 10% or less |
| T5 Done means shown | Share of items closed with proof (a test, a link, a screenshot) | 80% or more |
| T6 Little redone | Share of agent effort spent redoing finished work | 15% or less |
| T7 Reviews don't pile up | Median wait for an agent review | 8 hours or less |
| T8 No idling with work waiting | Share of agent turns that stopped while startable work was waiting, **confirmed** by review | 10% or less |

**How a test reads.** Each rate has an interval:
- **Supported** when the whole interval is on the right side of the line.
- **Not supported** when the whole interval is on the wrong side.
- **Inconclusive** when the interval straddles the line, when a known gap could flip it, or when the two judges disagree too much on a judged test.

**How the verdict reads.** A fixed rule order decides it:
- 3 or more tests Not supported → **Not supported**.
- Otherwise, 5 or more Supported and none Not supported → **Supported**.
- Otherwise, 3 or more Inconclusive → **Inconclusive**.
- Otherwise → **Partly supported**.

The measurement code runs twice, and both outputs must match byte for byte. Before any of this, the code must match every value in the known-answer fixtures.

### 3. Judge

Three tests (T3, T4 and T8) depend on a judgment that only reading can make. Did a later commit repair the earlier work, or extend it? Was this bug caused by that change? Was the waiting work really startable? For each, code draws a seeded sample of candidates, and a model reviews each one and answers in a fixed JSON schema. The confirmed share then adjusts the raw rate.

A broader **case review** reads 55 sampled items in full:
- 30 with the highest friction scores
- 25 controls with none
- up to 5 planted known failures

It codes each one as clean, minor friction, significant friction or failure, with the failure modes it saw. The reviewers see all of these as ordinary cases, in one shuffled order.

A **case file** holds:
- the item
- its timeline
- linked commits and diffs
- agent effort
- **what happened to the work after it was marked done**

That last section is the one that made the judges trustworthy ([case study](../case-study.md)).

### 4. Check the judges

| Check | What it guards against |
|---|---|
| **Planted failures.** Up to 5 cases whose failure the data already settles (a revert of shipped work, a reopen with real rework, a confirmed bug). | Judges who can't see failure. If they miss the plants, the case findings are low confidence. |
| **A second judge.** 20 double-coded cases, reviewed blind on a different model, ideally from another family. | One model's leniency or blind spots. A judged test needs 14 of 20 agreement, or it reads Inconclusive. |
| **A prosecutor** for each case coded clean, and a judge who rules on the prosecution. | Judges who wave cases through. |
| **A skeptic** for each finding. | Findings that overreach. A weakened finding drops one confidence step. |
| **A gaming review.** | Agents optimizing for the tests. Advisory only. |

### 5. Report

The report gives:
- the verdict, and each test's reading with its interval and sample size
- the trust-check results
- the findings, each with its confidence after the skeptic
- method deviations
- limitations

Code writes every table. A final check traces every number in the report to a source file. `run_manifest.json` records:
- the hashes of the method, the snapshot and the code
- the seed and the window
- the judges
- the dry-run estimate and the actual cost

## Where the models are, and aren't

| Done by code | Done by models |
|---|---|
| Every count, rate, interval and reading | Reading one case and coding it |
| Sampling, seeding and shuffling | Saying whether a review names a planted failure |
| The verdict | Arguing for and against findings |
| Cost estimates and the spend cap | |
| The report's tables and its number check | |

A model never adds up numbers, picks a sample or decides the verdict. When model answers vary from run to run, the verdict can't drift with them. Only the judged inputs can, and the trust checks measure that.

## What a run costs

Every model request is built and priced in a free dry run, with a worst-case bound for the later phases. The request goes out only if the estimate is under the run's cap and the owner has said go. Requests go through batch APIs, at about half the normal price. On the first real team, a full run cost about $14 to $32 ([case study](../case-study.md#cost-and-time)).
