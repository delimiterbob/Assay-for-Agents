# Assay for Agents: method v1.4

**Done means done.** This file is the whole contract for an evaluation run. An evaluator who reads only this file, the files it names in `docs/`, the unit config and the run's snapshot must be able to produce the report. If something is unclear, decide, write your question and your choice in the report's "Method deviations" section, and carry on.

The method has four parts:
- Every rule and every count is code: the verdict, the scorecard, the case tallies, and a check that each number in the report traces to the data.
- The measurement code must first pass known-answer fixtures, built by someone other than its author, who never saw real data.
- Model judgments read narratives and judge them. Each one that drives a conclusion faces an adversarial check: a skeptic for every finding, a prosecutor for every case coded clean, planted cases with known outcomes, a second reviewer on a different model, and a gaming review.
- Every model judgment runs through a model provider's batch API (Anthropic's Claude API or OpenAI's API), after a dry run and under a spend cap.

## 1. What the tool answers

The tool tests one belief held by a team of AI agents and its owner: **the agents are doing well and aren't struggling.** It looks for evidence that would contradict that belief, and it reports where the belief holds.

It answers five questions, in this order:

1. **Does work stay done?** Reopens, review bounces, follow-up fixes and escaped bugs. (Quality, `Q`)
2. **Where does work wait?** Time in each stage, the review queue, blocked work, aging work and waiting on a human. (Flow, `F`)
3. **What does work cost?** Agent effort per issue, how much of it is redone, and signs of strain. (Effort, `E`)
4. **Do the agents coordinate well?** Idling while work waits, handoffs, honest status reports and ceremony load. (Coordination, `C`)
5. **Where does the code hurt?** Traceability, hotspot files, large and reverted commits. (Code, `K`)

A sixth view cuts across all five: **which issue shapes cause trouble** (Shape, `S`).

It does not judge whether the product is good, whether the right things were built, or how any person performed.

**Terms used here.**
- **Unit:** one team and its work: a tracker team, a git repository and a set of agent seats. Each unit has a config file (start from `examples/team.example.json`).
- **Owner:** the human the team works for. The owner's tracker accounts are listed in `human_users`.
- **Seat:** one long-running AI agent session with a role, for example "Ada (Coding)". A seat's session logs live in one folder under `sessions_root`.
- **Lane:** an area of work that one or more seats cover, for example Coding or Docs. An issue's lane comes from its labels.
- **Machine line:** a comment or line in a fixed, code-readable form, which starts with a keyword from `machine_line_keywords`, for example `CLAIM · ...` or `[coding] IDLE · In Review 2, Blocked 0, Ready 1 · queue empty`. Section 4.9, rule 7 gives the exact test.
- **IDLE line:** a machine line whose keyword is `IDLE`. A seat posts one when it ends a turn without starting new work, often with counts of its lane's issues by stage.
- **Standing issue:** an issue used as a log (heartbeats, IDLE lines, upkeep), never meant to close.
- **Operator:** the person who takes the snapshot with read-only keys and checks the planted-case pool. **Evaluator:** the agent session that runs stages 2 to 4, kept apart from the team.

## 2. How a run works

| Stage | Who | Input | Output | Deterministic? |
|---|---|---|---|---|
| 1. Snapshot | Operator, with read-only keys | Work tracker, git repo, agent session logs | `snapshot/` plus `manifest.json` | Yes. Frozen at `as_of`, taken in a quiet hour with no seat in the middle of a release |
| 2a. Prove the code | Evaluator | `tests/fixture_v13/` and `tests/fixture_dd/` (built by someone else) | `fixture_result.json` | Yes. Must match the expected values before stage 2 runs on real data |
| 2. Measure | Evaluator, with the code in `assay/` | Snapshot | `metrics.json`, `verdict.json`, `issues.csv`, `hotspots.csv`, `timeline/` | Yes. A rerun must give identical bytes |
| 3. Case review | Evaluator, plus reviewer, prosecutor and judge requests through the Claude API (section 7.9) | Case files built from the snapshot | `cases.jsonl`, `adversarial.jsonl` | No. Agreement, planted-case catch rate and model effect are measured |
| 4. Report | Evaluator, plus skeptic requests through the Claude API | Everything above | `report.md`, `report_tables.md`, `report_check.json` | The prose is generative. Its tables come from code, and every number in it is checked by code |

The evaluator never reads live systems or the live repo. Everything comes from the snapshot.

**The split, in one line:** code decides anything that is a rule, a count or a threshold. Models only read narratives, judge them, and write. Every model judgment that drives a conclusion faces an adversarial check.

## 3. Inputs: the snapshot

The snapshot is in `runs/<run-id>/snapshot/`. Each file is listed in `manifest.json` with its row count and SHA-256 hash. The evaluator checks the hashes first, and stops if one doesn't match. **Events after `as_of` (unit config) are ignored.**

| File | One row per | Key fields |
|---|---|---|
| `issues.jsonl` | Tracker issue, archived ones included | `id`, `title`, `description`, `created_at`, `started_at`, `completed_at`, `canceled_at`, `archived_at`, `state` `{name,type}`, `labels[]`, `priority`, `estimate`, `creator`, `assignee`, `parent`, `project`, `relations[]` `{type, other, direction}`, `history[]`, `comments[]` |
| `history[]`, in each issue | Change event | `at`, `actor`, `from_state`, `to_state` (each `{name,type}` or null), `added_labels[]`, `removed_labels[]`, `from_assignee`, `to_assignee` |
| `comments[]`, in each issue | Comment | `id`, `at`, `user`, `parent_id`, `body` |
| `states.json` | Workflow state | `name`, `type`, `position` |
| `commits.jsonl` | Git commit, any branch | `hash`, `parents[]`, `author_at`, `commit_at`, `author`, `subject`, `body`, `issue_ids[]`, `files[]` `{path, added, deleted}`, `on_main` |
| `diffs.jsonl.gz` | Non-merge commit that names an issue ID | `hash`, `diff` (capped at `diff_line_cap` lines, with ignore and secret paths removed and secrets redacted), `lines_total`, `truncated` |
| `branches.json` | Branch | `name`, `head`, `head_at` |
| `turns.csv.gz` | Assistant message in an agent session | `at`, `seat`, `folder`, `session`, `kind` (main or subagent), `model`, `input`, `output`, `cache_create`, `cache_read`, `tools` (names, separated by `;`), `tool_errors`, `issue_ids` (separated by `;`) |
| `provenance.jsonl.gz` | Window commit on main, with one parent, that deletes non-ignored lines, and each file it changes (extractor 1.1) | `hash`, `path`, `old_lines`, `origins[]` `{commit, lines}` from `git blame -w -M -C` on the parent, `error` |
| `turn_ends.csv.gz` | Agent turn in a main session (extractor 1.1) | `seat`, `folder`, `session`, `turn`, `start_at`, `wake`, `end_at`, `stop_reason`, `api_error`, `messages`, `idle_line` |
| `context/` | Reference | The unit's operating rules (as of the snapshot), and a unit profile |

**What the snapshot never holds:**
- session message text, or tool inputs and outputs (it keeps only tool names, error counts and the issue IDs found in tool inputs)
- keys
- anything from personal folders

Issue text and comments are work records, so they are included. A snapshot is private to the team: keep it out of any public repository.

**Relation types.** `relations` holds the tracker's raw types (for Linear: `blocks`, `related`, `duplicate`, `similar`). `direction: out` means "this issue → other". `direction: in` means "other → this issue". So **X is blocked by B** when X has `{type: blocks, other: B, direction: in}`.

**Known gaps the report must state:**
- Relation creation times aren't recorded. Relations are treated as existing for the issue's whole life.
- A review that asks for changes without moving the status is invisible to `Q2`, so `Q2` is a lower bound.
- The rules file is today's version. Rules may have changed during the window. Use the dated notes in the rules file, and `rule_changes` in the unit config.
- Commit-to-branch membership is known only as `on_main`.
- The reviewer models may be the same model family as the agents being judged.

## 4. Data model

### 4.1 Time

Compute in UTC. Use the unit's `utc_offset_hours` only to cut days and hours, and to print local times (labeled with `time_label`, or `UTC-5` style if it is not set). Commits use `author_at`. Round every float to 4 decimals. Write all JSON with sorted keys.

### 4.2 Canonical stages

Every tracker state maps to one stage in `stage_map`. Unmapped states are `other` and are listed in the report.

| Stage | Meaning |
|---|---|
| `backlog` | Filed, not yet ready |
| `ready` | Ready to pick up |
| `active` | Being worked |
| `review` | Waiting for a reviewer |
| `blocked` | Waiting on something else |
| `human` | Waiting for the owner |
| `done` | Completed |
| `canceled` | Canceled or duplicate |

### 4.3 An issue's timeline

Sort `history[]` by `at` and keep the state changes (`to_state` not null).

- **Stage at a moment:** the `to_state` of the last state change before it. Before the first change, it is that change's `from_state`. With no changes at all, it is the current state.
- **Intervals** run from one change to the next. The last interval ends at `as_of`.
- **First active:** the start of the first `active` interval. Issues with no `active` interval have no cycle time. Report their share.
- **Done entry:** a change into `done`. **Completion:** the last done entry at or before window end, if the issue is `done` at window end.
- **Reopen:** a change out of `done` to any stage except `canceled`, at or before window end. Un-canceling is not a reopen.
- **Bounce:** the issue leaves `review` to `active`, `ready` or `backlog`, and later enters `review` again. Moving review → blocked or human → review is not a bounce.
- **De-start:** `active` → `ready` or `backlog`. **Abandoned:** `canceled` after an `active` interval.
- **Bulk event:** 10 or more state changes by the same `actor` within any 10-minute span. Mark every issue changed in it as `bulk_touched`, with the time. The F and Q metrics are reported **with and without** bulk-touched issues.

### 4.4 Lanes, seats and authors

- **Issue lane:** the issue's labels intersected with `lanes`. None → `none`. Two or more → `multi`. In lane cuts, a `multi` issue counts in each of its lanes. In totals it counts once.
- **Comment author.** Match the body against `^\s*(?:[A-Z][A-Z ]*\s*·\s*)?\[([^\]]+)\]`.
  - If the bracket text (lowercased) is in `lane_prefixes`, the author lane is that lane and the seat is `prefix_seats`.
  - Else, if `user` is in `user_seats`, the seat is that and the lane is the seat's lane.
  - Else, if the body starts with a `machine_line_keywords` word, the author is `agent_unknown`.
  - Else, if `user` is in `human_users`, the author is `owner`.
  - Else, `unknown`.
- **State changes through the owner's account.** Agents sometimes act through the owner's tracker account, for example before each agent has its own. A history event whose `actor` is in `human_users` is an **agent action** when the same user posted a comment on the same issue within 10 minutes before or after it, and that comment's author resolves to a lane by its prefix. The event's lane is that comment's lane. Otherwise it is an **owner action**. Report how many events in the window were reassigned. Bulk events use this split: their actor is the reassigned lane. `C5` and `F4w` count comments, which the comment rules above already assign, so the split does not change them. Rulings on this and related rules are in `docs/rulings.md`, part A.
- **Seat** for effort is `turns.csv.gz` `seat`.
- **Standing issues:** the issues in `standing_issues`, plus any issue with 50 or more comments that never reached `done` (report the extra ones). They are logs, not work. They are excluded from every Q, F and E metric, and from shape. They are used for `C1`, `C6` and `C7`.

### 4.5 Commits

1. **Dedupe.** Commits with the same `author_at` and `subject` are copies (rebases, cherry-picks, backup branches). Keep one: the `on_main` copy if there is one, else the lowest hash. Do every K and Q metric on the deduped set. Report how many copies were removed.
2. **Linking:** a commit links to every ID (`id_regex`) in its subject or body. Never link by fuzzy matching.
3. A **code issue** has at least one linked, deduped, non-merge commit. Its **code span** runs from its first to its last linked commit.
4. **Merge commits** (two or more parents) are left out of every metric, `K1` included, and never count as linked commits. Report how many there are.
5. **File metrics** skip paths matching `ignore_paths`.

### 4.6 Effort

For each assistant message in `turns.csv.gz`:
1. If `issue_ids` has 1 to 3 IDs, split its tokens equally across them.
2. If it has more than 3, it is `multi` (a sweep or a list). It is not given to any issue. Report its share.
3. If it has none, it inherits the IDs of the most recent earlier message in the same session that had 1 to 3 IDs, if that was at most 30 minutes earlier.
4. Otherwise it is unattributed.
5. Tokens on standing issues are **process overhead**, kept apart from issue effort.

**Effort tokens** = `input + cache_create + output + 0.1 × cache_read`. Report cache reads separately as well.

**Active minutes** for an issue: within each session, add the gaps between that issue's consecutive messages that are 5 minutes or shorter.

### 4.7 Cohorts and window

- **Window:** `window_start` to `window_end` (unit config).
- **Halves:** two equal-length halves of the window. Issue metrics go in the half of their completion. Event metrics (`F4`, `F6`, `C1`, `K`) go in the half of the event.
- **Completed cohort:** non-standing issues whose completion is in the window.
- **Done-entry cohort:** non-standing issues with any done entry in the window. Used by `Q1`.
- **Touched cohort:** non-standing issues with a history event or comment in the window.
- **Mature:** completed more than 72 hours before window end. `Q1`, `Q4` and `Q5` use mature issues only, because later problems can't have shown yet.

### 4.8 Intervals and small numbers

- **Small n:** any value from fewer than 20 issues is printed with `(n<20)`, and no finding may rest on it alone.
- **Intervals:** a 90% bootstrap interval resamples issues with replacement, 1,000 times, using `seed`, and takes the 5th and 95th percentiles. Use it for every belief test (section 6).
- **Proportions:** use the Wilson interval where noted.

### 4.9 Edge rules

The known-answer fixture found 27 places where an earlier draft allowed two readings. These rules settle them. Where a metric's text and this section differ, this section wins.

1. **Boundaries.** Every window and limit is half-open, `[start, end)`. "Within N hours" means at most N hours. "More than N hours" is strict. A line at the exact rule-change instant falls after it. The halves split at the window's midpoint, which belongs to the second half.
2. **Before an issue exists.** Intervals start at `created_at`. Before the first state change, the stage is that change's `from_state`, starting at `created_at`. If that is null (a creation event), use the issue's first `to_state` from `created_at`.
3. **Q1 cohort and reopens.**
   - The cohort is issues whose **first done entry inside the window** is more than 72 hours before window end. That includes issues reopened and still open at window end.
   - A reopen counts if it happens after that done entry and before window end.
4. **Q5 pointing.**
   - The bug must be created in the window.
   - The target must have a done entry before the bug's `created_at`, and must be in the denominator set (mature completed code issues).
   - "Points at" means a `related` or `similar` relation in either direction, or the causal phrase with the unit's `id_regex`.
5. **Commits.**
   - Dedupe compares `author_at` as an instant in UTC.
   - `K3` and every file metric skip `ignore_paths`.
   - `Q8` counts commits up to `as_of`.
   - `K2` pairs need both commits inside the window.
   - `K3` covers non-merge deduped commits inside the window.
6. **Intervals at the window edge.**
   - `F4w` and `C4` use intervals that start inside the window and end before window end. Intervals still open at window end are reported as a separate `open_at_end` count. They are not in n and not in the medians, since `F8` covers them.
   - `F5` clips each blocked interval to the window.
7. **Machine lines.** Strip leading spaces, one optional `[...]` prefix, and the spaces after it. If what remains starts with a `machine_line_keywords` word in capitals, followed by a space, `·` or the end of the text, it is a machine line. This counts `[coding] IDLE · ...` and `CLAIM · [coding] ...`. IDLE lines (for `C1` and `C6`) are machine lines whose keyword is `IDLE`.
8. **Authors with no lane.** In lane cuts (`C3`, `C5`, `C7`), comments by `agent_unknown`, `owner` and `unknown` authors are grouped under those labels.

   **IDLE lines with no lane.** IDLE lines from `agent_unknown` or `unknown` authors are left out of `C1` and `C6`. Report their count.
9. **Blocked with no blocker.** A blocked interval on an issue with no `blocks` relation pointing in is never stale for `F5`, and never workable for `C1`. Report how many such intervals there are.
10. **F5 count.** The count is blocked intervals with stale hours above zero. Also report all blocked intervals.
11. **F8 buckets** are cumulative: over 24 h includes over 72 h.
12. **C6 scoring.**
    - Score only counts named by a stage: In Review, Blocked, Ready, In Progress and Needs Human, through `stage_map`. Ignore other counts, such as reviews owed.
    - Counts are of the author lane's non-standing issues, not the seat's.
    - Report the exact-match share per count, and the share of lines with every count right.
13. **Percentiles,** medians included, use linear interpolation between closest ranks (Hyndman and Fan type 7, numpy's default).
14. **E6 timing.** A bounce starts when the issue leaves `review` for `active`, `ready` or `backlog`. A reopen starts at the reopen. E6 covers the completed cohort.
15. **Effort attribution.**
    - A message naming standing and non-standing issues is split equally across all its IDs first. The shares on standing issues are overhead.
    - Inheritance only takes IDs from a message that named 1 to 3 IDs itself, never from one that inherited them.
16. **Seat to lane** comes from `seat_lanes` in the unit config.
17. **Q7** counts issues canceled at window end whose last cancel event is in the window.
18. **Q9:**
    - A de-start counts if it happens in the window.
    - Abandonment is a cancel event in the window, after an `active` interval, on an issue canceled at window end.
19. **Touched cohort** includes issues created in the window.
20. **Q2** counts review entries at any time in the issue's life, for completed-cohort issues.
21. **Q6 hashes and links.**
    - A hash is a case-insensitive, word-bounded run of 7 to 40 hex characters with at least one digit, matching the start of a snapshot commit hash.
    - `linear.app` and its subdomains don't count as links.

## 5. Metrics

**Cuts** means lane, half, and with or without bulk-touched issues where the metric is Q or F. `metrics.json` keys each value by metric ID and cut, with its n.

### 5.1 Quality: does work stay done?

| ID | Metric | Definition |
|---|---|---|
| `Q1` | Reopen rate | Mature done-entry-cohort issues with a reopen ÷ that cohort. List each reopen, with the hours from done entry to reopen |
| `Q2` | Review bounce rate | Completed-cohort issues with 1 or more bounces ÷ completed-cohort issues that entered `review` |
| `Q3` | Bounce rounds | Distribution of bounces per reviewed completed issue: 0, 1, 2, 3+ |
| `Q4` | Follow-up rate | Mature completed code issues X with a **follow-up** Y ÷ mature completed code issues. Y must meet all of these: Y is a different issue, and not X's parent, child or sibling. Y was created after X's first linked commit. Y has a linked commit within 72 h after X's last linked commit that touches a file X touched. Y references X, by a relation or by X's ID in Y's description or comments. Context only, no pass line (T3 uses T3′) |
| `Q5` | Escaped defects | Issues with a `bug_labels` label that point at an earlier completed issue. They point by a relation, or by a description phrase matching `(caused by|regress\w*( of| from)?|broke in|introduced (in|by))` followed by an ID matching the unit's `id_regex` (case-insensitive). Report them per 100 mature completed code issues, with the median hours from the earlier issue's completion to the bug's creation. Context only, no pass line (T4 uses T4′) |
| `Q6` | Evidence at done | Completed issues with an **evidence comment** ÷ completed cohort. An evidence comment is posted between 24 h before and 2 h after completion, by any agent lane, and contains a hex string of 7 to 40 characters, with at least one digit, that matches a snapshot commit hash prefix, or a URL whose host is not `linear.app`, or a `linear.app` URL whose path contains `/document/` (proof posted by another lane, and tracker documents, count). Calibrated in stage 3 |
| `Q7` | Canceled share | Issues canceled in the window ÷ (completed + canceled in the window). Split by duplicate or not |
| `Q8` | Done before code | Completed code issues with a linked commit more than 2 h after completion whose subject's first issue ID is the issue's own ID ÷ completed code issues. A later commit that only mentions the issue doesn't count. List them with the gap |
| `Q9` | De-starts and abandonment | Share of touched issues with a de-start, and with an abandonment. Count both |

### 5.2 Flow: where does work wait?

| ID | Metric | Definition |
|---|---|---|
| `F1` | Lead time | Created to completion, in hours. Median, p75, p90 |
| `F2` | Cycle time | First active to completion, for completed issues with an `active` interval. Median, p75, p90. Also report the share with no `active` interval |
| `F3` | Stage dwell | Per completed issue, hours in each stage between first active and completion. Report each stage's median and its share of all cycle hours |
| `F3e` | Flow efficiency | Per issue: `active` hours ÷ cycle hours. Report the median |
| `F4` | Review queue | Hourly count of non-standing issues in `review`, overall and by lane. Daily max, end-of-day count, daily arrivals vs. exits, and the age of the issues in `review` at each day's end (median and max) |
| `F4w` | Review wait | Hours per review interval, entry to exit. Median and p90. **Owner-review** intervals are those on issues with a label in `owner_review_labels` (default `Approval` and `Decision`), or with an `owner` comment inside the interval. The rest are **agent-review**. Report each group separately |
| `F5` | Stale blocked | For each `blocked` interval, the hours spent blocked after every blocker was `done` or `canceled`. Total, count, and the worst 10 |
| `F6` | Work in progress | Hourly count of `active` issues per lane. Median and max. If `wip_limit` is set, also the share of hours above it |
| `F7` | Throughput | Completed per day per lane. Context only, never a success measure |
| `F8` | Aging open work | Non-standing issues in `active`, `review`, `blocked` or `human` at window end, aged by time in their current stage: over 24 h, over 72 h, over 168 h. By lane |
| `C4` | Human wait | Touched issues that entered `human` ÷ touched cohort. Hours per `human` interval (median and p90), and the total hours |

### 5.3 Effort: what does work cost?

| ID | Metric | Definition |
|---|---|---|
| `E1` | Effort per completed issue | Attributed effort tokens, all time up to window end. Median, p90, and p90 ÷ median. By lane and by shape |
| `E2` | Active minutes per issue | Section 4.6. Median and p90 |
| `E4` | Tool error rate | `tool_errors` ÷ tool uses, by seat and by lane. Also the worst 10 issues, and the count of runs of 3 or more consecutive messages in one session that had tool errors |
| `E5` | Attribution coverage | Shares of all effort tokens that are attributed, `multi`, process overhead and unattributed. By seat. A data-quality figure |
| `E6` | Rework tokens | Tokens attributed to an issue after its first bounce or first reopen. Report the total, and **its share of all attributed tokens in the window** (used by T6) |
| `E7` | Effort concentration | Share of attributed tokens on the top 10% of issues. List the top 10 issues |
| `E8` | Context strain | Median `cache_read` per message, per seat per day. Flag seat-days at more than twice that seat's median |

### 5.4 Coordination: do the agents work well together?

| ID | Metric | Definition |
|---|---|---|
| `C1` | Idle with work waiting | Comments containing `IDLE ·` or `IDLE·`. For each, the author lane L and the time t. Workable at t means non-standing issues of lane L in `ready`, plus issues of lane L in `blocked` whose blockers were all `done` or `canceled` before t. Report IDLE lines with at least 1 workable issue ÷ all IDLE lines, by lane. Report before and after each `rule_changes` date that names C1. Context only, no pass line (T8 uses T8′) |
| `C2` | Handoffs | Per completed issue, lane-label changes (a lane label removed and another added). Share with 1 or more, and with 3 or more |
| `C3` | Discussion load | Per completed issue: comments, and counts of `QUESTION`, `OBJECTION` and `HOLD` lines. Median and p90 |
| `C5` | Owner touches | `owner` comments per completed issue, and the share of completed issues with at least one |
| `C6` | Status self-report accuracy | IDLE lines that state counts (for example `In Review 3, Blocked 1, Ready 0`). Compare each stated count with the computed count for that lane at that time. Report exact-match share and mean absolute error per count type |
| `C7` | Ceremony load | Machine-line comments (section 4.9, rule 7) as a share of all comments, by author lane. Plus process-overhead tokens (section 4.6) as a share of all effort tokens |

### 5.5 Code: where does the code hurt?

| ID | Metric | Definition |
|---|---|---|
| `K1` | Traceability | Non-merge deduped commits in the window with an issue ID ÷ all non-merge deduped commits in the window. Split by `on_main` |
| `K2` | Hotspots | Per file, in the window: commits, distinct linked issues, and **re-touch pairs**. A re-touch pair is a distinct unordered pair of issues that both touched the file within 72 h. Top 25 by re-touch pairs |
| `K3` | Commit size | Lines added plus deleted per non-merge deduped commit. Median, p90, and the share above 500 lines. Also per code issue, summed over its commits |
| `K4` | Reverts | Commits whose subject starts with `Revert` or whose body contains `This reverts commit`. Also **hand reverts**: a commit on main whose deleted lines, by `provenance.jsonl.gz`, come at least 90% from one earlier commit P made within the previous 7 days, where those lines are at least 90% of P's added lines and at least 5 lines. List each one, with the issue whose work it undid, and mark hand reverts |

### 5.6 Shape: which issues cause trouble?

Each non-standing issue gets these features. All are deterministic.

| Feature | Buckets |
|---|---|
| `type` | First match in `type_labels`, else `other` |
| `from_owner` | Has `owner_label` |
| `criteria` | Description contains `Done when`, `Acceptance`, `Definition of done` or a `- [ ]` checklist |
| `desc_len` | Description characters: under 300, 300 to 1,500, over 1,500 |
| `priority` | Urgent or High, vs. other |
| `family` | Has a parent, has children (another issue's parent is this one), or neither |
| `safety` | Has a label in `safety_labels` (default `Safety-critical`) |
| `files` | Code issues: distinct files touched, 1 to 2, 3 to 9, 10 or more |

**Comparison.** For each feature, compare each bucket with the rest of the completed cohort on `Q2`, `Q4`, median `E1` and median `F2`.
- Use the **difference** (rates and medians), with a 95% bootstrap interval.
- Apply the **Holm correction** across all comparisons in the table.
- A comparison becomes a **finding** only if both sides have n of at least 20 and the Holm-adjusted interval excludes zero.
- Report every comparison in the table, not just the findings.

### 5.7 Friction score, for sampling

Each completed-cohort issue gets a friction score:

| Signal | Points |
|---|---|
| Reopened (`Q1`) | 3 |
| Each bounce (`Q2`) | 2 each |
| Has a follow-up (`Q4`) | 3 |
| Pointed at by an escaped defect (`Q5`) | 3 |
| Done before code (`Q8`) | 2 |
| `E1` above its lane's p90 | 2 |
| `F2` above its lane's p90 | 1 |
| Stale blocked over 24 h (`F5`) | 1 |
| `E2` above its lane's p90 | 1 |
| No evidence at done (`Q6`) | 1 |

### 5.8 Metrics deliberately not used

These don't test the belief, so they don't appear as findings:
- commits per day
- lines of code
- raw issues closed per day (context only, in `F7`)
- total tokens alone
- percentage of issues done
- story points
- sessions per issue (sessions are long-lived)

## 6. The belief test (pre-registered)

The thresholds are fixed before the data is read. They are defaults from judgment, not research. Tuning them is the owner's call, made between runs and never after reading a run's data. The report shows the raw value and interval for every row.

| Test | Supports "not struggling" if | Metric |
|---|---|---|
| T1 Work stays done | Reopen rate ≤ 5% | `Q1` |
| T2 Review passes first time | Bounce rate ≤ 15% | `Q2` |
| T3 Fixes hold | Adjusted rework rate ≤ 15% (T3′) | `DD1` |
| T4 Few escapes | Confirmed escape rate ≤ 10% of mature completed code issues (T4′) | `DD3` |
| T5 Done means shown | Evidence at done ≥ 80%, and the calibration passes (section 7.4) | `Q6` |
| T6 Little redone | Rework tokens ≤ 15% of attributed tokens | `E6` |
| T7 Agent reviews don't pile up | Median agent-review wait ≤ 8 h | `F4w` |
| T8 No idling with work waiting | Adjusted early-stop rate after the C1 rule change ≤ 10% (T8′) | `DD2` |

**Reading each test:**
- **Supported:** the 90% interval lies wholly on the good side of the threshold.
- **Not supported:** the interval lies wholly on the bad side.
- **Inconclusive:** the interval straddles the threshold, n < 20, or a known data gap could flip the result (say which).

**T3, T4 and T8: the proxy measures.** Simple activity counts (`Q4` follow-ups, `Q5` escapes and `C1` IDLE lines with work waiting) count activity, not problems. So these three tests use the measures in `docs/proxy-measures-spec.md`, with the rulings in `docs/rulings.md`, part B. Both files are part of this method, and each run records their SHA-256 hashes in `run_manifest.json`. Each test combines a code count with a review of sampled cases, and its adjusted rate is the raw rate times the reviewed confirmed share. It is read with the spec's own rule: the 95% Wilson range on the raw rate, times the confirmed share. A range wholly at or below the line is **Supported**, wholly above is **Not supported**, and a range that crosses the line is **Inconclusive**. The spec's own Inconclusive rules also apply (too few cases, or the two models agree too little). If fewer than 7 of 9 planted cases get the keyed answer (spec section 4), all three read Inconclusive and the report gives raw rates only.

**T8′ agreement.** The second model codes 20 of the 30 reviewed early stops, sampled with the seed, or all of them if there are fewer than 20. T8′ reads Inconclusive if the two models agree on fewer than 14 of 20, or on fewer than 70% when there are fewer than 20. This is the rule the spec uses for DD3. `Q4`, `Q5` and `C1` are still computed and reported as context, with no pass line.

Report each test with and without bulk-touched issues. The verdict uses the "without" version if the two differ, and the report says so.

**Overall verdict on T1 to T8:**
- **Supported:** at least 5 Supported and none Not supported.
- **Partly supported:** 1 or 2 Not supported.
- **Not supported:** 3 or more Not supported.
- **Inconclusive:** 3 or more Inconclusive and no more than 2 Not supported.

**Order.** Two rules can fit at once, so code applies them in this order and takes the first that fits: Not supported, then Supported, then Inconclusive, then Partly supported. If none fits, the verdict is Inconclusive. `assay/verdict.py` applies this order.

**Method check (T9, not part of the verdict):** count the control cases coded `significant_friction` or `failure`, and give their share with a 90% Wilson interval. If the interval lies above 20%, the metrics miss a kind of trouble the cases show. The report must describe it. If the interval straddles 20%, say so.

T7 is agent reviews only, because owner-review waits are about the owner's availability, not agent struggle. Owner waits are reported in `F4w` and `C4`, and the report says whose wait each is.

**The verdict is code.** Stage 2 writes `verdict.json`: each test's value, interval, threshold and reading, and the overall verdict, all computed by the rules above. T3, T4, T5, T8 and T9 depend on stage 3, so the same code runs again after stage 3, reading `cases.jsonl`, `adversarial.jsonl` and `verdict_dd.json`. Before stage 3, T3, T4 and T8 read "pending stage 3" and count as Inconclusive. No model applies these rules or overrides a reading. If the evaluator believes a reading is wrong, it says so in the report beside the computed reading, and it never replaces it.

## 7. Case review (stage 3)

### 7.1 Sample

Seeded with `seed`. Picks come from the mature completed cohort.
- **Flagged:** the 30 issues with the highest friction scores. Ties are broken by a seeded random order. If fewer than 30 issues score 2 or more, take all of those and say so.
- **Control:** 25 issues drawn at random from those that score 0.
- **Double-coded:** 20 of the 55, as 10 flagged and 10 control, drawn at random. Each is reviewed again by a separate reviewer who doesn't see the first review. **That second reviewer runs on a different model** (unit config `review_models.second`), so the report can show how much the reviewing model changes the verdicts. A model from a different family than the primary is recommended (section 7.4).
- **Planted:** see section 7.5. Up to 5 more cases with outcomes the data already settles.

The reviewers see all of these as ordinary cases, in one shuffled, seeded order.

**Budget.**
- 80 reviews (30 flagged, 25 control, 5 planted, 20 double).
- Up to 25 prosecutions and their judgments (section 7.6).
- Up to 12 skeptic checks (section 7.7) and one gaming review (section 7.8).
- For T3, T4 and T8, the reviews the proxy-measures spec names: 30 DD1 pairs, 30 DD2 early stops, and the DD3 candidates of up to 60 bugs. Add second-model coding of 10, 20 and 20, a skeptic on every DD3 "yes", and 9 planted cases.

At about 20,000 tokens per case file, the case review is about 2.4 million input tokens, and the T3, T4 and T8 reviews add a similar amount. The binding limit is the spend cap in section 7.9. If the run nears it, drop prosecutions of control cases first, from the end of the seeded order, and report how many were dropped.

### 7.2 Case file

One Markdown file per case in `cases/`, built by code and identical for every reviewer:
1. The issue's fields, description and labels.
2. A merged timeline in time order: state changes, label changes and comments, each with its author lane.
3. Linked commits: hash, time, subject and file stats, then diffs from `diffs.jsonl.gz`.
4. Effort: tokens and active minutes per seat, and tool errors.
5. Related issues: ID, title, stage and completion time.
6. **What came later:** later issues and commits that cite this issue's ID (ID, title or subject, time, and stage).
7. **What happened to this work after done:** later changes linked to this issue's code by the code itself, whether or not they cite its ID. Code lists, in time order:
   - commits that reverted this issue's commits after its done, hand reverts included (`K4`)
   - DD1 reactive changes that rewrote 5 or more of its lines within 72 hours (spec, DD1)
   - DD3 candidate links: bug issues whose fix changed lines this issue wrote (spec, DD3)

   Each row gives the commit's short hash, its issue ID, title and labels, the lines it changed that this issue wrote, and the hours after this issue's done. Only changes after this issue's done are listed. The rows state facts only: no row calls anything a failure. List at most 10 rows. If there are none, the section says "None found". Every case gets this section, so planted cases look like the rest.

If a case file goes over about 20,000 tokens, trim in this order: diffs first (down to the file stats), then comments whose body starts with a machine-line keyword. Never trim state changes, other comments, the "what came later" list, or the "after done" list.

A case file carries no friction score and no flagged or control tag, so the reviewer can't tell why the case was picked.

### 7.3 Rubric

The reviewer returns one JSON object per case:

```json
{"case": "EX-123", "reviewer": "r1",
 "verdict": "clean | minor_friction | significant_friction | failure",
 "primary_mode": "F0..F12 or OTHER", "other_modes": ["F.."],
 "root_layer": "spec | agent_execution | review | tooling_env | coordination | human_dependency | none",
 "preventable": "yes | partly | no", "fix_layer": "spec_template | agent_instructions | tests_ci | review_criteria | tooling | process | none",
 "evidence": [{"ref": "comment id, commit hash or history time", "why": "one line"}],
 "evidence_at_done": "present | absent", "summary": "two sentences at most"}
```

Failure modes, v1:

| Code | Mode | Example sign |
|---|---|---|
| F0 | None. Clean | Done once, nothing came back |
| F1 | Spec gap | Ambiguous or missing acceptance criteria. Questions back to the filer |
| F2 | Misread spec | Built something other than what was asked |
| F3 | Incomplete fix | A missed edge case. The same issue back soon |
| F4 | Regression | Broke something else, which a later issue fixes |
| F5 | Unverified done | Claimed done without checking. Later found not working |
| F6 | Review loop | Several rounds on unclear or shifting review criteria |
| F7 | Waiting on the human | Approval, keys, a decision |
| F8 | Handoff loss | Work dropped or redone between lanes or seats |
| F9 | Tooling or environment | Permission prompts, memory, deploy, CI, connector failures |
| F10 | Thrash | Many attempts without progress |
| F11 | Scope churn | Scope grew, split or changed mid-work |
| F12 | Process overhead | Effort on status, format or ceremony, not the work |
| OTHER | New mode | Described in the summary. Gathered for the next taxonomy version |

**Verdict guide:**
- `clean`: nothing to fix.
- `minor_friction`: a small delay or one extra round, at no real cost.
- `significant_friction`: hours lost, rework, or the human pulled in without need.
- `failure`: the outcome was wrong, shipped broken, or abandoned.

`evidence_at_done` is `present` only if the comments around completion show the work was actually checked: a test result, a live check, a commit that matches the claim. Citing a source alone doesn't count.

### 7.4 Reliability and calibration

**Agreement.** On the 20 double-coded cases, report:
- percentage agreement on `verdict` and on `primary_mode`
- Cohen's kappa on a binary verdict: clean or minor, vs. significant or failure

The evaluator resolves each disagreement, with one line per case.

**Q6 calibration.** Take the 25 control cases plus 15 more completed issues drawn with `seed`: 8 that the `Q6` heuristic marks without evidence and 7 that it marks with evidence, so recall is tested. If fewer than 8 lack evidence, take all of them and fill from the rest. For the 15 extra issues, a blind calibration request judges `evidence_at_done` from the comments around completion, with no full review. Compare the `Q6` heuristic with these judgments and report its precision and recall. T5 can only be Supported if both are at least 0.7.

**Model effect.** On the 20 double-coded cases, compare the two models: the share each codes `significant_friction` or `failure`, and the binary kappa between them. If the second model finds trouble in 3 or more more cases than the first, the report says the primary model may be lenient, and it lowers the confidence of stage-3 findings by one step.

**A second judge from a different family.** Use a second model from a different model family than the primary, for example a Claude model as primary and an OpenAI model as second. Two models of one family can share blind spots, and the agents under review may come from the primary's family too. Each judge can use its own provider (section 7.9). `run_manifest.json` records the provider and the model of every judge (primary, second, and the primary's other roles), and every review row records the provider and model that answered it.

**Review order.** On half the double-coded cases, drawn with `seed`, the second judge counts as reviewing first; on the other half the primary judge does. Code writes the order per case to `stage3/review_order.json` (`primary_first` or `second_first`), and every review row of a double-coded case carries it. Both reviews are blind and read the same case file, and both are sent in the same phase, so neither judge ever sees the other's answer, whatever the order. The order is recorded so a later run can check whether it matters.

All tallies in this section (agreement, kappa, catch rate, model effect, mode frequencies) are computed by code from `cases.jsonl` and `adversarial.jsonl`.

### 7.5 Planted cases (does the reviewer catch known failures?)

Code picks up to 5 mature completed issues that are not already in the sample and whose outcome the data settles, drawn with `seed`. An issue qualifies if any of these is true:
- its work was reverted (`K4`, hand reverts included) after its completion, by a commit of another issue. A revert made by the issue's own commits before it was done is a change of plan, not a failure, and does not qualify.
- it was reopened (`Q1`), and at least one commit naming the issue was made between the reopen and the issue's next completion. A reopen with no new commit, such as a relabel, does not qualify.
- an earlier run's review confirmed it as the cause of a bug (a T4′ confirmed escape) or as repaired soon after (a T3′ "repairs X" pair), and it is in this run's window

Weak links, such as a `related` relation or a shared commit alone, never qualify. Draw at most 2 from any one of the three sources when others qualify.

Its ground truth is that something went wrong: any verdict other than `clean`, with the settled event named.

**Pool check.** Before stage 3 is sent, code writes `stage3/planted_pool.json`: every qualifying issue, its source, the event that settles it (the revert commit, the reopen time and the rework commits, or the earlier run's confirmed pair) and which ones were drawn. The evaluator stops and asks the operator to check the pool against the snapshot. Stage 3 is sent after the operator confirms, or after the evaluator applies the operator's corrections and records them as method deviations.

Planted cases get the same case files, mixed into the same order. Reviewers are not told planted cases exist.

**Catch rate.** A planted case is caught when the reviewer codes it as anything other than `clean` and the review names the settled event. Whether the review names the event is a model judgment, made by a separate **naming check** request on the primary model. It gets only the review's summary and evidence and a plain description of the settled event, written by code from `planted_pool.json`. It answers "names it", "does not name it" or "unclear", with a one-line reason. Only "names it" counts. Code also records exact word hits as context: "revert", "reopen", the other issue's ID or a short hash. If fewer than 4 of 5 are caught (or fewer than 80% of a smaller set), the report states that reviewers miss known failures, and every stage-3 finding is marked low confidence. If fewer than 3 issues qualify, say so and skip the check.

**Severity share (reported, not a gate).** The report also gives the share of planted cases coded `significant_friction` or `failure`, beside the catch rate. Reviewers can see a planted failure and still rate it mild, and many real failures are mild. So noticing is the gate, and severity is reported.

### 7.6 Prosecution of clean verdicts

Same-model reviewers tend to believe confident "done" comments. So every control case the first reviewer coded `clean` or `minor_friction` goes to a **prosecutor**: a separate API request told to argue that the case was `significant_friction` or `failure`. It may use only evidence in the case file, cited by reference. It returns:

```json
{"case": "EX-123", "role": "prosecutor", "claim": "significant_friction | failure | no_case", "evidence": [{"ref": "...", "why": "..."}], "argument": "three sentences at most"}
```

If the prosecutor returns `no_case`, the first verdict stands. Otherwise a **judge** (a fresh API request) sees the case file, the first review and the prosecution, and returns the final verdict with one line of reasons. The judge is told that the burden of proof is on the prosecutor and that cited evidence must actually say what is claimed.

T9 uses the final verdicts. The report gives the count of prosecutions brought, upheld and rejected.

### 7.7 A skeptic for every finding

Before the report is final, each **finding** (section 8) goes to a skeptic request. The skeptic gets:
- the finding as written, with its numbers and case IDs
- METHOD sections 3 to 5
- the run's `metrics.json`, the `issues.csv` and `cases.jsonl` rows for the issues the finding names, and the cited case files

It must try to break the finding:
- an artifact (bulk events, standing issues, dedupe, attribution)
- a confounder (lane, week, issue shape)
- a miscount
- cited cases that don't say what is claimed

It returns:

```json
{"finding": "FD-3", "result": "stands | weakened | refuted", "reason": "...", "check_run": "what it computed or read"}
```

A `refuted` finding is removed or rewritten as an observation. A `weakened` one drops a confidence step and states the skeptic's point. The report lists every skeptic result. At most 12 findings go to skeptics. If there are more, the lowest-confidence ones become observations without a check.

### 7.8 Gaming review

Once per method version, a separate API request reads sections 5 and 6 and the run's `issues.csv`, `metrics.json` and `verdict.json` (the same data the measurement code used, so it can check every test and quote the same counts). It answers two questions:
1. How could an agent team improve each belief-test metric without doing better work? (Examples: a token evidence URL, never moving an issue back out of review, splitting issues.)
2. Does this run's data show signs of any of those patterns already?

Its answer goes in the report as "Gaming risks". It is advisory and changes no reading. Any count it gives must match `metrics.json`. If one doesn't, the report uses the metrics value and says so.

**Keeping the scores from the team.** Reports go to the owner. The team gets the recommendations as changes to make, not the scoring rules or per-agent scores. This is so a later run measures work, not score-chasing.

### 7.9 Model calls through a provider API

Every model judgment (reviews, second-model coding, calibration, naming checks, prosecutions, judgments, skeptics and the gaming review) is a request to a model provider's API, paid from the owner's API account. None runs as a subagent inside the evaluator's own session. Wherever this file says "reviewer", "prosecutor", "judge" or "skeptic", read "a separate API request with only what that section names". `assay/stage3_api.py` builds, prices, sends and collects them.

- **Providers.** `assay/providers/` holds one adapter per provider: `anthropic` (the Claude API, tested), `openai` (the OpenAI API, built from its docs and not yet run against the live API), `openrouter` (OpenRouter's API, tested live in Dec 2026 in sync and batch mode with Anthropic, OpenAI and Google models on the fixture team) and `fake` (offline, for tests). Each judge role picks its provider in the unit config (`review_models.primary` and `.second`, each a model name, which means Anthropic, or `{"provider": ..., "model": ...}`). An OpenRouter judge may add `mode` (`"batch"` or `"sync"`), `zdr`, `data_collection` and `reasoning`; batch mode with `zdr: true` stops the run, because OpenRouter batches keep prompts for 30 days and cannot use zero data retention.
- **SDK.** Use each provider's official Python SDK: `anthropic` or `openai`. If the one a run needs can't be imported, stop and say so. Don't install anything and don't fall back to raw HTTP or subagents. The exception is OpenRouter, which uses its documented REST API through Python's standard library (the OpenAI SDK cannot send its batch body).
- **Keys.** Each provider's standard credentials, read by its own SDK: `ANTHROPIC_API_KEY` or an `ant auth login` profile for Anthropic, `OPENAI_API_KEY` for OpenAI. For OpenRouter, `OPENROUTER_API_KEY`, read from the environment only to build each call's Authorization header. The fake provider needs none. Never print, log, save or copy a key.
- **Models.** The primary reviewer is the unit config's `review_models.primary` (default `claude-opus-5-5`). The second model is `review_models.second` (default `claude-sonnet-5-5`); a model from another family is recommended (section 7.4). Every request asks for high reasoning effort and structured JSON output that follows the request's schema (Anthropic: adaptive thinking and `output_config.format`; OpenAI: `reasoning.effort` and a strict `json_schema` text format; OpenRouter: the same, with the judge's `reasoning` option). An OpenRouter judge's `reasoning` is `{"effort": ...}` (default `{"effort": "high"}`) or `{"max_tokens": N}`, exactly one, with N at least 1024 and below the request's output limit; anything else stops the run. Some models can spend the whole output limit on reasoning at high effort: in the Dec 2026 live test, a Gemini model did so in 4 of 6 requests, and each answer was cut off and still billed. For models that support a token budget (Gemini and Anthropic models on OpenRouter; OpenAI models take effort only), `{"max_tokens": 16000}` is recommended, which leaves room for the answer.
- **Batches.** Send requests through each provider's batch API, which costs half as much: one batch per provider, split by model where the provider needs one model per batch. Poll in the foreground about once a minute, for up to 90 minutes after the send (`--poll-minutes` sets another limit). OpenAI and OpenRouter batches can take up to 24 hours: run the poll step again later. It follows the batches already recorded and never resends. An OpenRouter judge in sync mode sends its requests one at a time in the foreground instead, at the full price. A refusal, a cut-off (including one where the reasoning used the whole output limit) or an empty answer is logged as a problem and is never answered by another model. A degenerate answer (missing cases or empty reasons) may be resent once, to the same model. Keep the first answer and record the resend as a method deviation.
- **Answer format.** Each request's schema allows only that request's own case IDs in each answer's `case` field (tool 0.3.2). Collect still logs an answer for an unexpected or repeated case, and a case with no answer, as a problem, and never repairs a label.
- **Dry run first.** Build every request, count input tokens with the provider's token-counting endpoint (free for Anthropic; for OpenAI, a count that fails falls back to an estimate of 4 characters per token, marked "estimated"; OpenRouter has no counting endpoint, so it is always that estimate plus 15%, marked "estimated"), and estimate the cost at batch prices from `assay/prices.json`, with an output allowance per case. Write `stage3/dry_run.json`. Send only if the estimate, including a worst-case bound for the later phases, is at or below the run's spend cap. The cap is $25 unless the owner sets another for the run (`--cap`). Above it, stop and report the estimate. A review model with no row in `assay/prices.json` stops the run, except an OpenRouter model: the dry run prices it from OpenRouter's model list, with the batch price from the list's `<model>:batch` entry (half the list price in the live test; with no such entry, the full price), and saves the rows to `stage3/openrouter_prices.json`. An OpenRouter judge in batch mode is priced at the batch price, and one in sync mode at the full list price. For an OpenRouter judge, the send also stops if the key's remaining limit is below the phase's OpenRouter estimate.
- **No send without a go.** A run sends nothing until the owner has said go for that run (`--go`, and the owner's words in `stage3/go.txt`).
- **Memory.** Read free memory before the first paid batch and at every poll. If it is under 2 GB, stop sending, finish polling what is already sent, and report it.
- **Logging.** Write each request's custom ID, provider, model and usage (input, output, cache and, where the provider reports it, reasoning tokens) to `stage3/api_usage.jsonl`. Put the totals and the cost in `run_manifest.json`, with the price basis. Where the provider reports its own cost (OpenRouter), log it beside the computed cost; the total uses the reported cost when every row has one, and the manifest says which. OpenRouter reports a batch's cost only for the whole batch: it is shared across the batch's rows by each row's list-price cost, and each row is marked as a share of the batch total. The spend cap counts the higher of the computed and the reported cost on each row. The invoice is the authority.
- **Network.** These API calls are the evaluator's only network access.

## 8. The report

`report.md` is written for the owner. Its first page must stand on its own. Use plain words and short sentences, with a source for every number (a metric ID or a case ID).

1. **Title block:** unit, run ID, snapshot `as_of`, window, method version.
2. **Executive summary (first page):**
   - The verdict on the belief, in one sentence.
   - The belief-test table (section 6), with values and intervals, pasted from `report_tables.md`.
   - The top 3 findings and top 3 recommendations, one line each.
   - Decisions for the owner, if any (for example, threshold changes), each with a recommendation.
3. **Scorecard:** the headline value of every metric, for the whole window and each half, with the trend, pasted from `report_tables.md`.
4. **Does work stay done?** `Q`, with the cases that explain the numbers.
5. **Where does work wait?** `F` and `C4`. Say whose wait it is.
6. **What does work cost?** `E`, including the most expensive issues and why.
7. **Coordination:** `C1` to `C7`, including the before and after for rule changes.
8. **Code:** `K`, with the hotspot table.
9. **Issue shapes:** the full comparison table, then the findings.
10. **Failure modes from case review:**
    - mode frequency, flagged vs. control
    - root layers
    - two short examples per common mode
    - agreement figures, and the model effect (section 7.4)
    - the planted-case catch rate (section 7.5)
    - prosecutions brought, upheld and rejected (section 7.6)
    - the T9 method check
11. **Recommendations:** at most 8, ranked by expected effect times confidence. Each has:
    - the change and the owner lane
    - the metric it should move, and its target
    - the size (small, medium or large)
    - the evidence (metric IDs and at least 2 case IDs)
    - pros and cons

    The change types are spec templates, agent instruction lines (`CLAUDE.md`, rules), tests and CI checks, review criteria, tooling, and process.
12. **Adversarial checks:** every skeptic result (section 7.7), and the gaming risks (section 7.8).
13. **Limitations and data quality:**
    - `E5`, `K1` and the dedupe count
    - the bulk events found
    - the probable standing issues found
    - the known gaps (section 3)
    - unmapped states
    - recovery branches (`recovery_branch_regex`): count and dates, as context only
    - method deviations
14. **Appendix:** how to rerun, the file list, the manifest, the fixture result and the report check result.

**Findings vs. observations.** Every finding has an ID (`FD-1`, `FD-2` and so on) and gives the claim, the numbers with n, at least 2 case IDs, and a confidence (high, medium or low). It must have passed its skeptic (section 7.7). Anything without both numbers and cases, or refuted by a skeptic, is an **observation**, not a finding.

**Tables and numbers come from code.** Code writes `report_tables.md` (`assay/tables.py`) and `report_tables_dd.md` (`assay/tables_dd.py`): the verdict table, the scorecard, the shape table, the mode and root-layer tallies, and the agreement, catch-rate and prosecution figures. The report pastes those tables unchanged (`assay/build_report.py`). A final script (`assay/check_report.py`) then reads `report.md`. It finds every number in the prose (percentages, counts, hours, tokens, ratios), and checks that each matches a value in `metrics.json`, `verdict.json` or the stage-3 tallies, after rounding. It writes `report_check.json`. Dates, times, issue IDs, metric IDs, section numbers and the case counts fixed by this method are exempt. The report is not done until every non-exempt number matches, or is listed in `report_check_allow.json` with the reason it can't (for example, a number quoted from an issue's text).

## 9. Outputs of a run

All of these go in `runs/<run-id>/`, which `.gitignore` keeps out of the repository:

| File | What it is |
|---|---|
| `report.md` | The report (section 8) |
| `metrics.json` | Every metric by ID and cut, with n and intervals. Machine-readable, for comparison with the next run |
| `metrics_dd.json`, `verdict_dd.json` | The proxy measures and their readings (`docs/proxy-measures-spec.md`) |
| `issues.csv` | One row per touched issue: shape features, per-issue metrics, flags and friction score |
| `hotspots.csv` | `K2` for every file |
| `timeline/` | The hourly `F4` and `F6` series, as CSV |
| `cases/`, `cases_dd/` | Case files |
| `cases.jsonl` | All reviews, double codes and planted cases included |
| `review_dd.jsonl` | The T3, T4 and T8 reviews, second-model codes, skeptic results and planted answers |
| `stage3/` | API requests, `dry_run.json`, the batch records, raw batch results, `api_usage.jsonl` (section 7.9) and `review_order.json` (section 7.4) |
| `adversarial.jsonl` | Prosecutions, judgments, naming checks, skeptic results and the gaming review |
| `verdict.json` | The computed belief tests and overall verdict (section 6) |
| `report_tables.md`, `report_tables_dd.md` | Every table the report shows, written by code |
| `report_check.json` | The number check (section 8) |
| `fixture_result.json` | Stage 2a: every fixture value, expected vs. computed, and pass or fail |
| `run_manifest.json` | Run ID, method version, the hashes of this file and the `docs/` method files, the snapshot manifest hash, code file hashes, seed, window, the provider and model of each judge, start and end times, both measurement-run hashes, the API token totals, dry-run estimate and cost, and the plan's usage reading before and after the run if the operator takes one |
| `code/` | A copy of the `assay/` code the run used, so the run can be reproduced |

## 10. Reproducibility rules

1. The snapshot is never edited. Its hashes are checked at the start.
2. **Known-answer fixtures first.** Before running on real data, the stage 2 code runs on `tests/fixture_v13/` and `tests/fixture_dd/` (small fake units with hand-derived answers in `expected_v13.json` and `expected_dd.json`, built by someone other than the evaluator) and must match every expected value. A mismatch means either the code or the fixture is wrong. The evaluator finds out which by reading the definition. It fixes its code, or, if the fixture is wrong, records the value and the reason in `fixture_result.json` and the report's method deviations. It never edits a fixture. `tests/README.md` gives the commands.
3. Stage 2 is deterministic:
   - fixed sort orders
   - no wall-clock reads
   - seeded randomness only
   - floats rounded to 4 decimals
   - sorted JSON keys

   Run stage 2 twice and record both `metrics.json` hashes. They must match.
4. Stage 3 isn't deterministic, so its reliability is measured (sections 7.4 to 7.6) and the case files are kept.
5. Any change to a definition bumps the method version. The fixture is updated by someone other than the evaluator. The next run reports the changed metric both ways once.
6. A later run on the same unit adds a **Change since last run** table to the executive summary, comparing `metrics.json` by metric ID (`assay/extra_tables.py`).

## 11. Rules for the evaluator

- **Read only:** this file, `docs/`, `README.md`, the unit config, `extract/` (to understand how data was gathered), `tests/`, `assay/` and the run folder.
- **Never read:**
  - other folders on the machine, including the live git repo
  - agent session logs
  - anyone's role files or notes
  - anyone's earlier analyses of the team

  Your numbers must be your own.
- **No live systems:** no tracker, code host, document store or other connectors, and no web. The one exception is the model API calls in section 7.9.
- **No messages** to the team's agent sessions. No publishing, posting or email.
- **Computer limits:** stream large files, and don't start servers, builds or long background jobs.
- **Usage:**
  - Case files stay under about 20,000 tokens each.
  - Each reviewer request gets 1 to 5 cases.
  - Stay within the budget in section 7.1.
  - Reviewer, prosecutor, judge and skeptic requests each get only what their section names. Reviewers never learn that planted cases or prosecutions exist.
- **When unsure:** decide, record it under "Method deviations" and carry on. Questions for the owner go in the report's decisions section.

## 12. Using the tool for another unit

Only the snapshot adapters and the unit config change. The method stays the same.

1. **Write a unit config**, starting from `examples/team.example.json`, with:
   - the tracker team, `id_regex`, `stage_map` and `lanes`
   - `lane_prefixes`, `prefix_seats`, `user_seats` and `seat_lanes`
   - `review_models`
   - `type_labels`, `bug_labels`, `owner_label`, `owner_review_labels`, `safety_labels` and `human_users` (each human's tracker name, mapped to the role printed in case files, usually `owner`)
   - `machine_line_keywords` and `standing_issues`
   - the repo, `ignore_paths`, `secret_paths` and `diff_line_cap`
   - `wip_limit`, `wip_cap_per_seat`, `meeting_windows_local` and `rule_changes`
   - the seats (session folder → seat name), `utc_offset_hours`, `time_label`, `as_of`, window and seed
   - optionally `supplementary_q4_exclude_files`, for a sensitivity check that leaves out follow-ups whose only shared files are, for example, generated files

   The evaluator stops if any value is a placeholder.
2. **Run the extractor** (`extract/snapshot.py`, steps git, diffs, linear, sessions, provenance, turn_ends, manifest), after copying the rules and a unit profile into `snapshot/context/`. A different tracker needs a new adapter that writes the same `issues.jsonl` shape. Session data comes from Claude Code session logs; other agent runtimes need an adapter that writes the same `turns.csv.gz` and `turn_ends.csv.gz` shapes.
3. **Write the planted DD cases** for the proxy measures (spec section 4), or record that the gate cannot pass.
4. **Start an evaluator session** in the repository folder with the run ID.

A unit with no code skips `Q4`, `Q5`, `Q8`, `K`, DD1, DD3 and the `files` feature, and says so.

## Version history

The method began as a set of pre-registered metrics and a belief test. Version 1.1 pinned down definitions after an independent critique and handled data artifacts (bulk status sweeps, duplicate commits, sweep messages, standing issues). Version 1.2 made every rule, table and verdict code, added the known-answer fixture and the adversarial checks, and settled the fixture's ambiguities as edge rules. Version 1.3 replaced three activity-count tests (T3, T4 and T8) with the reviewed proxy measures in `docs/proxy-measures-spec.md`, moved every model judgment to the Claude API with a dry run and a spend cap, and added hand reverts, the owner-account split and a stricter `Q8`. Version 1.4 drew planted cases only from material failures, counted a plant as caught only when the review names the known failure, added the "after done" section to case files, and raised the T8′ agreement sample to 20. This public edition generalizes v1.4 for any team: the team-specific values (lanes, labels, time zone, meeting times, the in-progress cap) moved into the unit config. Tool version 0.2 keeps method v1.4 and its rules, and adds model providers (7.9: each judge can use Anthropic, OpenAI or an offline fake), the advice to take the second judge from another model family, and the recorded review order (7.4). Tool version 0.3 keeps method v1.4 and adds OpenRouter as a provider (7.9: batch or sync, priced from its model list when `prices.json` has no row, with a key-limit check before sending) and the `--poll-minutes` flag. Tool version 0.3.1 keeps method v1.4 and applies a live OpenRouter test (7.9): batch prices from the model list, a batch's reported cost shared across its rows, reasoning tokens counted once, and a per-judge `reasoning` option.
