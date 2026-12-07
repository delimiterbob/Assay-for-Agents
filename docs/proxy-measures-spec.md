# Proxy-measures spec: exact rules for DD1, DD2 and DD3

This file is part of the method. It gives the rules for the three belief tests that combine a code count with a review of sampled cases: T3′ (DD1), T8′ (DD2) and T4′ (DD3). `METHOD.md` section 6 says how they enter the verdict. Its rulings are in `docs/rulings.md`, part B. Where this file and `METHOD.md` disagree, `METHOD.md` wins and the evaluator records the conflict under "Method deviations".

The code is `assay/dd.py` (measures), `assay/cases_dd.py` (case files), `assay/stage3_api.py` (reviews) and `assay/verdict_dd.py` (readings). The known-answer fixture is `tests/fixture_dd/`, where this file is called `SPEC.md`.

**Why these measures exist.** Simple activity counts, such as "a later issue touched the same file" or "an IDLE line was posted while work was waiting", count activity, not problems. These measures count the same events, then ask a reviewing model whether each sampled event was a real problem, and adjust the rate by the confirmed share.

## 0. Common rules

- **Base.** All `METHOD.md` terms apply unless changed here. That covers lanes, standing issues, linked commits, completion, the mature cohort, code issues, the window, half-open boundaries and machine lines.
- **Data.** The run's snapshot, from extractor 1.1 or later. It must hold `provenance.jsonl.gz` and `turn_ends.csv.gz`. Formats are in `extract/snapshot.py`.
- **Done time of X** is X's first done entry inside the window (METHOD 4.9, rule 3).
- **Denominator set (DD1 and DD3)** is the mature completed code issues. That is the same set Q4 and Q5 use.
- **Commit ownership.** A commit belongs to every issue it names. For touch-back, an origin line counts for X when its origin commit names X. A touching commit C counts for Y when C names Y and doesn't name X.
- **Seed.** All sampling uses the unit's `seed`.
- **Readings.** As in METHOD section 6, a reading whose 95% range crosses the pass line is "Too close". The range is Wilson's interval on the raw rate, multiplied by the reviewed confirmed share.
- **Review models.** Primary reviews use `review_models.primary`. Agreement checks use `review_models.second`.

## 1. DD1: rework, or just architecture? (T3′)

- **Touch-back of commit C on issue X** means: over C's provenance rows, add up `lines` for every origin commit that X owns.
- **Follow-up pair (X, Y)** needs all of these:
  - X is in the denominator set, and Y ≠ X.
  - Y owns a commit C on main with commit_at in (done(X), done(X) + 72 h].
  - C doesn't name X.
  - Touch-back on X, summed over all such commits of Y, is 1 line or more.
- **Reactive vs planned.** Y is **reactive** when both of these hold. Otherwise Y is **planned**.
  - Y.created_at ≥ done(X).
  - Y has a `bug_labels` label, or Y's title or description matches `\b(fix(e[sd])?|broken|break(s)?|regress\w*|revert\w*|wrong|incorrect)\b` (case-insensitive).
- **Qualifying pair.** A reactive pair whose summed touch-back on X is 5 lines or more.
- **Rework rate.** The number of X with at least one qualifying pair, divided by the denominator set.
- **Baseline (reported, no pass line).**
  - For each X, take the commits on main in (done(X), done(X) + 72 h] that don't name X and that change at least one old line in a file X's commits touched.
  - Report the share of those commits with touch-back on X of at least 1, separately for commits of reactive Y and planned Y, and their ratio.
- **Review.**
  - Sample 30 qualifying pairs at random. If there are fewer than 30, review all of them and read DD1 as Inconclusive.
  - The reviewer sees:
    - X's title and description
    - X's diffs for the touched files
    - Y's title and description
    - Y's diffs for those files
    - the hours between done(X) and Y's commit
  - The verdict is "repairs X", "extends X", "unrelated" or "unclear".
  - **Confirmed share** = "repairs X" ÷ all reviewed.
  - The second model codes 10 of the 30, sampled with the seed.
- **Adjusted rework rate** = rework rate × confirmed share.
- **Reading.**
  - Pass if the adjusted rate is at or below 15%, and Fail otherwise. Too close as in section 0.
  - Inconclusive if there are fewer than 30 qualifying pairs, or the two models agree on fewer than 7 of 10.
- **Hotspots (reported, no reading).** Files changed by linked commits on main of 10 or more distinct issues in the window, with the issue count and the planned and reactive pair counts for each.

## 2. DD2: idle while work waits, or a good stop? (T8′)

- **Turn ends.** Rows of `turn_ends.csv.gz` whose end_at is in the window. Seat to lane uses `seat_lanes`.
- **Stop class.** Apply the first rule that fits, from the turn's `idle_line`, lowercased, and its timing:
  1. **error stop:** `api_error` = 1, or `stop_reason` isn't `end_turn`.
  2. **stop:** the line contains `rest`, `usage`, `limit`, `paused`, `pause`, `hold` or `stop`.
  3. **meeting:** the line contains `meeting`, or end_at falls in one of the unit's `meeting_windows_local` spans (local time, half-open; none if the key is absent).
  4. **waiting:** the line contains `waiting`.
  5. **queue empty:** the line contains `queue empty`, `nothing workable` or `checked`.
  6. **other line:** any other IDLE line.
  7. **no line:** `idle_line` is blank.
- Classes 1 to 3 are **stops**. The rest are **decision ends**.
- **Machine off.** A turn end is left out when [end_at, end_at + 15 min) overlaps a gap of 30 minutes or more with no `turns.csv.gz` row from any seat (main or subagent). This catches the host machine being off or asleep. Report how many were left out.
- **Startable item at time t for seat S (lane L).** A non-standing issue I that meets all of these:
  - I's lane is L (METHOD lane rules).
  - I's stage at t is `ready`, or `blocked` with every in-pointing `blocks` relation's issue `done` or `canceled` before t (METHOD rule 9 applies).
  - I's due_date is empty or on or before t's local date. That is the only check-again date in the snapshot. Report this limit.
  - I has no label in `owner_review_labels` (default `Approval` and `Decision`).
  - Taken from history: I's assignee at t is nobody, or a user that `user_seats` maps to S.
  - S is under the cap: fewer than `wip_cap_per_seat` (default 2) issues are in `active` at t and owned by S. Ownership comes from the author of the issue's latest CLAIM line before t, then from the assignee at t, then from the lane's only seat if the lane has one seat. Otherwise the issue isn't counted.
  - The **top item** is the startable item with the best priority (1 first, then 2, 3, 4, then 0), then the oldest created_at.
- **Early stop.** A decision end, not left out, where all of these hold:
  - A startable item existed at end_at.
  - In (end_at, end_at + 15 min], S posted no CLAIM line.
  - In that same time, no issue of lane L moved into `active` with an actor `user_seats` maps to S.
- **Early-stop rate** = early stops ÷ decision ends not left out. Computed after the C1 rule change (the unit's `rule_changes.C1.at`, the pass line) and before it (reported). A unit with no C1 rule change reads the whole window.
- **Review.**
  - Sample 30 early stops after the rule change at random, or all of them if there are fewer.
  - The reviewer sees:
    - the seat, its lane and the local time
    - the IDLE line, if any
    - the top item (ID, title, priority, stage, labels, and description to 1,500 characters)
    - the seat's issues in `active` at that time
    - the top item's history and comments in the next 2 hours
  - The verdict is "should have started", "reasonable to stop" (with a one-line reason) or "unclear".
  - **Confirmed share** = "should have started" ÷ all reviewed.
  - The second model codes 20, sampled with the seed, or all of them if there are fewer (METHOD section 6).
- **Adjusted early-stop rate** = early-stop rate (after the rule change) × confirmed share.
- **Reading.**
  - Pass if the adjusted rate is at or below 10%, and Fail otherwise. Too close as in section 0.
  - Inconclusive if the two models agree on fewer than 14 of 20, or on fewer than 70% when there are fewer than 20.
  - With 0 early stops, Pass, with no review.
- **Wake latency (orchestration, reported, no reading).**
  - Take every turn end, of any class and not left out, where a startable item existed.
  - Measure the hours to the same seat's next turn start.
  - Report the median and p90 by seat and by the next turn's `wake` value, and the share whose next turn is more than 2 hours away.
- **Also report** the counts by stop class and seat, and the share of turns by `wake` value.

## 3. DD3: did finished work cause later bugs? (T4′)

- **Bug B.** A non-standing issue with a `bug_labels` label, created in the window.
- **Fix commits of B.** B's linked commits on main that have provenance rows.
- **Candidate (B, X)** needs all of these:
  - X is in the denominator set, and X ≠ B.
  - X isn't B's parent or child.
  - done(X) < B.created_at.
  - Some fix commit C of B, which doesn't name X, has touch-back on X of 1 line or more.
- **Bulk flag.** Flag a candidate when every touched origin line comes from X commits whose added plus deleted lines exceed 500. Report the flag. Don't show it to reviewers.
- **Review.**
  - Review every candidate bug's candidates. If there are more than 60 candidate bugs, sample 60 bugs at random, with all of each bug's candidates.
  - The reviewer sees:
    - B's title and description
    - B's fix diffs
    - X's title and description
    - X's diffs for the files B's fix touched
    - the hours from done(X) to B's creation
  - The question: "Did X introduce the defect that B fixes?" Answer yes, no or unclear.
  - A skeptic challenges each "yes" (METHOD 7.7). A yes the skeptic refutes becomes "unclear".
  - The second model codes 20 candidates, sampled with the seed, or all of them if there are fewer.
- **Confirmed escape.** A bug B with at least one candidate still "yes" after the skeptic. If bugs were sampled, estimated confirmed bugs = candidate bugs × (confirmed sampled bugs ÷ sampled bugs).
- **Confirmed escape rate** = confirmed escapes ÷ denominator set, also given per 100.
- **Reading.**
  - Pass if the rate is at or below 10%, and Fail otherwise. Too close as in section 0, with the range taken on the confirmed count.
  - Inconclusive if the two models agree on fewer than 14 of 20, or on fewer than 70% when there are fewer than 20 candidates.
- **Also report:**
  - the median hours from done(X) to B's creation for confirmed escapes
  - who created B (`human_users` vs agents)
  - the candidate count with no reviewer "yes"
  - how many of the run's Q5 escapes (the relation-linked ones) became confirmed escapes

## 4. Planted review cases

- The operator supplies a folder of made-up review cases with known answers, 3 per deep-dive and 9 in all. Someone who never sees the team's data should write them. The folder holds:
  - `KEY.json`: `{"P1": {"deep_dive": "DD1", "answer": "repairs X"}, ...}`, with each answer one of that deep-dive's verdicts
  - `P1.md`, `P2.md` and so on: each case in the same layout as a real case file, starting with `# Case P1`
- Pass the folder with `--planted` to `cases_dd.py` and `verdict_dd.py` (default `<repo root>/planted`, which `.gitignore` keeps out of the repository). Never show the key to reviewers.
- The case builder mixes each deep-dive's planted cases into that deep-dive's review queue, in a seeded random order, formatted like the real cases, and gives every case a neutral ID.
- **Gate.** Reviewers must give the keyed answer on at least 7 of 9 (with a different number of planted cases, the same share, rounded up), or the report says the review is not trustworthy and gives no adjusted rates, only raw ones. With no planted cases the gate cannot pass.
- Planted cases never count in any rate.

## 5. Outputs

These go in the run folder, beside the outputs in METHOD section 9:

- `metrics_dd.json`, written twice and identical
- `verdict_dd.json`
- `cases_dd/` (case files and `index.json`, the case map, which is never sent to a model)
- `review_dd.jsonl`
- `report_tables_dd.md`, written by `tables_dd.py`

A standalone deep-dive run (these three tests only) also writes `report_dd.md` (what changed from the earlier run, a results table with the earlier readings beside the new ones, what each deep-dive found, method deviations and limits), a clean `report_check_dd.json` from `check_report_dd.py`, and `run_manifest.json` from `manifest_dd.py`.
