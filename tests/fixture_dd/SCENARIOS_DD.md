# Fixture scenarios: deep-dive known-answer test (SPEC.md DD1 to DD3)

Unit `FIX` (`units/fixture.json`, with `review_models` and two notes added). Snapshot in `snapshot/`, written by `make_fixture_dd.py` (literal data only). Expected values in `expected_dd.json`. Everything was derived by hand from the design below. No metric code was written.

**What this folder holds.** It began as a copy of `tests/fixture/`. `make_fixture_dd.py` keeps the base data and adds the deep-dive data, so the base cases still exist, but many base answers change (for example K1, K2, Q4, E5 and the cohort counts). `expected.json`, `SCENARIOS.md` and `make_fixture.py` here are the base files, copied unchanged, for reference only. **Run `make_fixture_dd.py`, not `make_fixture.py`, in this folder.** The second would overwrite `snapshot/` with the base snapshot.

**Size:** 91 issues (45 base, 46 new), 65 commits (one new pre-window seed), 60 diff rows, 37 provenance rows, 472 turn rows, 27 turn-end rows (26 in the window). Extractor version 1.1.

## 0. Conventions

- All times UTC. `D8 17:40` means 2026-01-08T17:40:00Z. ET is UTC-5, so D8 17:40 is 12:40 ET.
- Window: **D5 05:00** to **D9 05:00**. `as_of` **D10 17:00**. Mature means completed before **D6 05:00**.
- **C1 rule change: D7 12:00**, the unit's `rule_changes.C1.at`. SPEC.md names the real unit's own instant. For the fixture, the unit's own instant applies.
- `done(X)` is X's first done entry inside the window. Every X here has one done entry.
- Boundaries tested on purpose: 5 touch-back lines (FIX-57), 10 hotspot issues (`src/orders.py`), a due date equal to the ET date (FIX-93), and a due date equal to the UTC date but not the ET date (FIX-84). Nothing else sits on a boundary: no commit at exactly 72 h, no turn end at 07:55 or 08:45 ET, no silence of exactly 30 minutes, no CLAIM or move at exactly 15 minutes, no latency of exactly 2 h.
- Rounding to 4 decimals. Percentiles are type 7 (METHOD rule 13).

## 1. Provenance and the seed commit

- **Seed `0b0b…`** (D1 11:00, Olive, no issue ID) writes the files the base commits edit, plus `src/orders.py` (120 lines) and `src/checkout.py` (260 lines). It is pre-window, so it gets no provenance row. Lines it wrote belong to no issue.
- `provenance.jsonl.gz` has one row per (commit, file) for exactly the commits `do_provenance` would pick: on main, one parent, `commit_at` in [window_start, as_of], with a deleted line in a file that isn't an ignore or secret path. Each row's `old_lines` equals that file's `deleted` count, and the origins add up to it. Rows are sorted by (hash, path). Origins are sorted by (lines descending, hash). `error` is null. The generator asserts all of this.
- `09a…` changes `package-lock.json` too. That path is ignored, so its only row is `src/pricing.py`.
- Commits that only add lines (`52a`, `54a`, `56a`, `59a`, `61a`, `63a`, `68a`, `70a`, the hotspot commits `105a`, `82a`, `100a`, `101a`, `87a`, and the base `21a`, `24a` and others) have no row.
- **Base commits.** Their origins are the seed, with four exceptions: `14a` (3 lines of FIX-13's `13a`), `18a` (2 lines of FIX-17's `17a`), `20a` (1 line of FIX-19's `19a`), and the own-issue rows `13b5e7c0aa` (1 line of `13a`), `27b` (5 lines of `27a`, the revert) and `28b` (2 lines of `28a`).

## 2. DD1: rework, or just architecture?

**Denominator: 18** mature completed code issues. Base FIX-13, 15, 16, 17, 19, 21, 23. New FIX-50, 52, 54, 55, 56, 59, 61, 63, 64, 68, 72. FIX-55 (Bug, done D5 20:30) and FIX-64 (Bug, done D5 12:30) are in it because they are completed code issues done before D6 05:00. Nothing touches their lines later.

Reactive means Y created at or after done(X), and Y has the Bug label or fix wording. The wording regex is SPEC's.

| # | X (done) | Y (created, labels) | Y's commit(s) | Touch-back on X | Result |
|---|---|---|---|---|---|
| D1-1 | FIX-50 Coupon codes (D5 10:30) | FIX-51 (D5 14:00, Bug) | `51a` D5 18:00 (4), `51b` D6 07:00 (2) | **6, summed over two commits** | reactive, **qualifying**. No single commit reaches 5 |
| D1-2 | FIX-52 Shipping estimate (D5 11:30) | FIX-53 (D5 15:00, Bug) | `53a` D6 09:00 | 4 | reactive, not qualifying (4 lines) |
| D1-3 | FIX-54 Gift wrap (D5 12:30) | FIX-55 (**D5 09:00, before done**, Bug) | `55a` D5 20:00 | 7 | **planned**: created before done, even with the Bug label |
| D1-4 | FIX-56 Order history (D5 13:30) | FIX-57 "Order history shows **incorrect** dates" (D5 16:00, Improvement, no Bug) | `57a` D6 11:00 | **5** | reactive by wording, **qualifying** (boundary: 5 or more) |
| D1-5 | FIX-56 | FIX-58 "**Prefix** filter on order history" (D5 17:00, Feature) | `58a` D6 14:00 | 6 | **planned**. "prefix" has no word boundary before "fix", so the regex does not match. A substring match would wrongly make it reactive |
| D1-6 | FIX-59 Address autocomplete (D5 14:30) | FIX-60 (D5 18:00, Bug) | `60a` D6 08:00, subject names **FIX-59 and FIX-60** | 8 | **no pair**: the commit names X |
| D1-7 | FIX-61 Saved carts (D5 15:00) | FIX-62 (D6 10:00, Bug) | `62a` **D8 16:00 = 73 h** | 6 | **no pair**: outside (done, done + 72 h] |
| D1-8 | FIX-63 Wishlist sharing (D5 16:00) | FIX-64 (D5 08:00, Bug) | `64a` **D5 12:00, before done** | 5 | **no pair**: commit before done(X) |
| D1-9 | FIX-68 Promo banners (D5 17:00) | FIX-69 (D6 12:00, Bug, **parent FIX-68**) | `69a` D6 15:00 | 3 | reactive, not qualifying. DD1 has no family rule, so the pair stands |
| D1-10 | FIX-72 Reformat checkout (D5 19:00) | FIX-73 (D6 16:00, Bug) | `73a` D7 09:00 | 4 | reactive, not qualifying |
| D1-11 | FIX-72 | FIX-74 (D6 20:00, Bug) | `74a` D7 14:00 | 4 (2 from `72a`, 2 from `72b`) | reactive, not qualifying. X has 8 reactive lines in total, but the 5-line rule is per pair |
| D1-12 | FIX-50 | FIX-65 Coupon admin list (D5 20:00, Feature) | `65a` D6 13:00 | 1 (plus 2 seed lines) | planned |
| D1-13 | FIX-50 | FIX-66 Coupon expiry check broken (D6 06:00, Bug) | `66a` D6 15:00 | 0 (seed lines only) | no pair. **Baseline** reactive commit with no touch-back |
| D1-14 | FIX-50 | FIX-67 Coupon usage report (D6 07:00, Feature) | `67a` D6 16:00 | 0 (seed lines only) | no pair. **Baseline** planned commit with no touch-back |
| D1-15 | FIX-70 Pickup slots (done **D6 10:00**, not mature) | FIX-71 (Bug) | `71a` D7 10:00 | 4 | no pair: X is not in the denominator |
| base | FIX-13 (D5 10:00) | FIX-14 (D5 12:00, Bug) | `14a` D5 20:00 | 3 | reactive, not qualifying |
| base | FIX-17 (D5 12:00) | FIX-18 (D5 05:50, before done) | `18a` D5 16:00 | 2 | planned |
| base | FIX-19 (D5 13:00) | FIX-20 (D6 09:00, Bug) | `20a` D8 09:00 (68 h) | 1 | reactive, not qualifying |
| base | FIX-13 | FIX-9 Pricing tiers (D6 06:00) | `09a` D6 09:00 | 0 | baseline planned, no touch-back |
| base | FIX-15 (D5 11:00) | FIX-16 (child of FIX-15) | `16a` D5 22:00 | 0 | baseline planned, no touch-back |

- **Pairs: 12** (8 reactive, 4 planned). **Qualifying: 2** (FIX-50/51, FIX-56/57). **Rework = 2 / 18 = 0.1111.** With fewer than 30 qualifying pairs the reading is Inconclusive and both pairs go to review.
- **Baseline.** Commits on main in (done(X), done(X) + 72 h] that don't name X and change an old line in a file X's commits touched. Reactive: `14a`, `20a`, `51a`, `51b`, `53a`, `57a`, `69a`, `73a`, `74a` with touch-back, `66a` without: **9 / 10 = 0.9**. Planned: `18a`, `55a`, `58a`, `65a` with, `09a`, `16a`, `67a` without: **4 / 7 = 0.5714**. **Ratio (reactive share ÷ planned share) = 1.575.** Each baseline commit relates to one X only, and every one names an issue, so counting per (X, commit) or per distinct commit gives the same numbers. Left out: `13b5e7c0aa` and `60a` (name X), `62a` (73 h), `64a` (before done), and commits that only add lines.
- **Hotspots.** `src/orders.py` is changed by linked commits on main of **10** distinct issues: FIX-50, 51, 65, 66, 67 and the DD2 issues FIX-82, 87, 100, 101, 105, whose commits only add lines (so they create no provenance and no baseline entries). Pairs with touch-back in that file: reactive 1 (FIX-50/51), planned 1 (FIX-50/65). No other file reaches 10 (the next are 3).

## 3. DD2: idle while work waits, or a good stop?

### 3.1 Turn ends

`turn_ends.csv.gz` covers the DD2 sessions only (`ada-dd1`, `bea-dd1`, `ben-dd1`, `ben-dd2`, `cy-dd1`). The base sessions in `turns.csv.gz` have no turn rows. This is a fixture simplification: no DD2 rule needs them. Rows are written per folder, then session, then turn number, as `do_turn_ends` writes them. Each turn's messages are also rows in `turns.csv.gz` (main, no issue IDs). One more turn (Ada, D9 06:10 to 06:25) ends after the window. It is not a turn end, but it is Ada's next turn for latency.

| Seat | End (ET) | IDLE line or stop | Class (rule that fired) | Period |
|---|---|---|---|---|
| Ben | D5 14:00 (09:00) | `queue empty` | queue empty | before |
| Ben | D6 10:00 (05:00) | `queue empty` | queue empty | before |
| Cy | D6 13:50 (**08:50**) | `queue empty` | queue empty (5 minutes after the meeting window) | before |
| Cy | D6 14:30 (09:30) | `meeting` | meeting (word) | before |
| Cy | D6 15:30 (10:30) | `rest until the meeting` | **stop** (rule 2 before rule 3) | before |
| Cy | D7 10:00 (05:00) | `waiting on Olive …` | waiting | before |
| Cy | D7 13:10 (**08:10**) | `queue empty` | **meeting by time** (rule 3 before rule 5) | after |
| Cy | D7 15:00 (10:00) | `handed log rotation notes to Ben` | other line | after |
| Ben | D8 12:30 (07:30) | `checked: … · nothing workable` | queue empty | after |
| Ben | D8 13:05 (**08:05**) | blank | **meeting by time** (rule 3 before rule 7) | after |
| Ben | D8 14:10 | `waiting on Olive for FIX-96 sign-off` | waiting | after |
| Bea | D8 17:25 | blank | no line | after |
| Ben | D8 17:30 | `queue empty` | queue empty | after |
| Ada | D8 17:40 | `checked: … · nothing workable` | queue empty | after |
| Bea | D8 17:50 | `[build-2] IDLE · queue empty` (prefix before IDLE) | queue empty | after |
| Ada | D8 18:30 | `queue empty` | queue empty | after |
| Bea | D8 19:00 | `queue empty`, **stop_reason max_tokens** | **error stop** (rule 1 before rule 5) | after |
| Ada | D8 20:00 | `waiting on Bea for FIX-100 review` | waiting | after |
| Bea | D8 20:30 | `paused, usage limit` | stop | after |
| Ada | D8 21:00 | `rest` | stop | after |
| Ada | D8 23:00 | `queue empty` | queue empty, **left out** (PC off) | after |
| Ada | D9 00:30 | blank | no line | after |
| Bea | D9 01:00 | `checked: … · waiting on Olive for FIX-81 scope` | **waiting** (rule 4 before rule 5) | after |
| Ada | D9 02:00 (D8 21:00) | `handed FIX-87 notes to Bea` | other line | after |
| Bea | D9 03:00 | blank, **api_error 1**, stop_reason end_turn | error stop | after |
| Ada | D9 04:00 (D8 23:00) | blank | no line | after |

Counts (all 26): error stop 2, stop 3, meeting 3, waiting 4, queue empty 9, other line 2, no line 3. Stops 8, decision ends 18. No line in the fixture changes class between substring and whole-word matching of the stop words.

### 3.2 PC off

A monitor subagent of Cy's (`agent-ddwatch`) writes a turn row every 10 minutes (at :05, :15, …) over D5 13:05–15:25, D6 09:05–16:55, D7 09:05–16:25 and D8 10:05–D9 04:55, except six skipped slots. That makes two silences on D8:
- **(23:00, 23:45), 45 minutes.** Ada's D8 23:00 end overlaps it: **left out (1)**. No other turn end is within 15 minutes before it.
- **(21:00, 21:25), 25 minutes.** Ada's D8 21:00 end is kept (near miss).

### 3.3 Startable items

**Build pool for D8 17:00 to D9 05:00** (all base and DD1 Build issues are done or in Backlog by then; FIX-62, the last, is done D8 16:30):

| Issue | Priority, created | Stage and assignee | Startable? |
|---|---|---|---|
| FIX-80 | 3, D7 14:00 | Ready. Unassigned until **D9 02:45**, then Bea | Ada and Bea until D9 02:45, then Bea only |
| FIX-81 | 2, D7 15:00 | Ready, assigned Bea (history D7 15:05). Bea's CLAIM D9 01:10, In Progress D9 01:30 | Bea only, while Ready |
| FIX-82 | 2, D7 16:00 | Blocked by FIX-83 (**done D7 20:00**). Ada moves it to In Progress D8 18:40 and is assigned then. Olive closes it D9 01:30 | yes until 18:40 (blockers done) |
| FIX-84 | **1**, D7 16:30 | Ready, **due 2026-01-09** | never: every turn end's ET date is Jan 8 or earlier. At D9 01:00 to 04:00 UTC the UTC date is Jan 9, so a UTC-date check would wrongly make it the top item |
| FIX-85 | 1 | Ready, **Decision** label | never |
| FIX-86 | 1 | Ready, **Approval** label | never |
| FIX-87 | 2, D7 18:00 | Ready, assigned **Ada**. Ada moves it to In Progress D9 00:00 | Ada only, while Ready |
| FIX-88 | 1 | Blocked by FIX-89 (**Backlog**) | never |
| FIX-90 | 1 | Blocked, **no blocks relation** | never (METHOD rule 9) |
| FIX-91 | **0**, D7 10:00 (oldest) | Ready, unassigned | yes. Ranks last: priority 0 comes after 4 |
| FIX-92 | 4, D7 21:00 | Ready, unassigned | yes |
| FIX-93 | 2, D7 22:00 | Ready, **due 2026-01-08**. Bea moves it to In Progress and is assigned D9 02:40 | yes until 02:40 (due date on the ET date: boundary) |
| FIX-100 | 3 | **Assigned Ada** (D8 16:00), but **CLAIM by Bea** D8 17:05, In Progress D8 17:10 (Bea), In Review D9 00:35 | owned by **Bea** (CLAIM beats assignee) |
| FIX-101 | 3 | No assignee. CLAIM by Bea D8 17:15, In Progress 17:20, Done D9 00:45 | owned by Bea |
| FIX-102 | 3 | In Progress from D8 16:00 (moved by Olive). No CLAIM, no assignee | owned by **nobody** (Build has two seats) |
| FIX-105 | 3 | Assigned Ada (D8 16:20), In Progress 16:30 to 19:30 | owned by Ada |

**Docs (one seat, Ben):** base FIX-3 (In Progress to D8 12:00, Ben), FIX-8 (In Progress from D5 20:00, Ben), FIX-39 (Ready from D5 12:00, Ben). New: FIX-96 (priority 2, Ready, CLAIM by Ben D8 12:40, In Progress 14:00, Done 16:00), FIX-95 (priority 3, Ready, In Progress D8 16:30 with **no CLAIM and no assignee**: owned by Ben as the lane's only seat), FIX-97 (priority 3, Ready).

**Ops:** nothing is Ready or Blocked before FIX-30 turns Ready at D7 16:00, and every Cy turn end is before that. So Cy never has a startable item.

### 3.4 Each decision end and stop

| Seat, end | Owned and active (cap) | Startable (top first) | Early stop? |
|---|---|---|---|
| Ben D5 14:00 | FIX-3 (1) | **FIX-39** | **yes** (before) |
| Ben D6 10:00 | FIX-3, FIX-8 (2, by assignee) | none | no |
| Cy, all six | — | none | no |
| Ben D8 12:30 | FIX-8 (1) | **FIX-96**, 95, 97 | no: Ben's CLAIM at 12:40 |
| Ben D8 13:05 (meeting) | FIX-8 (1) | FIX-96, 95, 97 | (stop) |
| Ben D8 14:10 | FIX-8, FIX-96 (2, CLAIM) | none | no |
| Bea D8 17:25, 17:50, 19:00, 20:30 | FIX-100, FIX-101 (2, **CLAIM**) | none | no. Reading ownership from the assignee first would leave Bea at 0 and make 17:25 and 17:50 early stops |
| Ben D8 17:30 | FIX-8, FIX-95 (2, **single-seat lane**) | none | no. Skipping the single-seat rule makes FIX-97 startable and this an early stop |
| Ada D8 17:40 | FIX-105 (1). FIX-100 is Bea's by CLAIM | **FIX-82**, 87, 93, 80, 92, 91 | **yes** |
| Ada D8 18:30 | FIX-105 (1) | FIX-82, … | no: Ada moved FIX-82 to In Progress at 18:40 |
| Ada D8 20:00 | FIX-82 (1) | **FIX-87**, 93, 80, 92, 91 | **yes** |
| Ada D8 21:00 (stop) | FIX-82 (1) | FIX-87, … | (stop) |
| Ada D8 23:00 | FIX-82 (1) | FIX-87, … | left out |
| Ada D9 00:30 | FIX-82, FIX-87 (2, **by assignee**) | none | no |
| Bea D9 01:00 | none | **FIX-81**, 93, 80, 92, 91 | no: Bea's CLAIM at 01:10 |
| Ada D9 02:00 | FIX-87 (1) | **FIX-93**, 80, 92, 91 | **yes** |
| Bea D9 03:00 (error) | FIX-81, FIX-93 (2) | none | (stop) |
| Ada D9 04:00 | FIX-87 (1) | **FIX-92**, 91 (FIX-80 is now Bea's, FIX-93 is active) | **yes**. Priority 4 beats priority 0 |

- **Before D7 12:00:** decision ends 4 (Ben D5 14:00, Ben D6 10:00, Cy D6 13:50, Cy D7 10:00), early stops 1. **Rate 0.25.**
- **After:** decision ends not left out 13, early stops 4. **Rate 4 / 13 = 0.3077.** All 4 go to review (fewer than 30).
- Early stops are checked in (end, end + 15 min]. No CLAIM or move by the seat falls in any early stop's 15 minutes. Moves by other seats (Bea's at D9 02:40 and 02:45) don't count for Ada.

### 3.5 Wake latency

Turn ends not left out with a startable item: 10. Minutes to the seat's next turn start, with that turn's wake value:

| End | Next turn | Minutes | Wake |
|---|---|---|---|
| Ben D5 14:00 | D6 09:48 | 1188 | peer |
| Ben D8 12:30 | D8 12:35 | 5 | peer |
| Ben D8 13:05 | D8 13:55 | 50 | scheduled |
| Ada D8 17:40 | D8 18:18 | 38 | peer |
| Ada D8 18:30 | D8 18:35 | 5 | peer |
| Ada D8 20:00 | D8 20:48 | 48 | scheduled |
| Ada D8 21:00 | D8 22:48 (the left-out turn still counts as a next turn) | 108 | human |
| Bea D9 01:00 | D9 01:05 | 5 | peer |
| Ada D9 02:00 | D9 03:33 | 93 | peer |
| Ada D9 04:00 | D9 06:10 (after window end) | 130 | scheduled |

All: median 49 min = **0.8167 h**, p90 (h = 8.1) 130 + 0.1 × 1058 = 235.8 min = **3.93 h**. Over 2 h: **2 / 10 = 0.2**. By seat and wake value in `expected_dd.json` (for example Ada median 1.175 h, p90 1.9833 h; peer median 0.3583 h, p90 10.675 h).

**Wake share** over the 26 turn ends in the window (left-out one included): peer 12, scheduled 6, human 4, task_notification 1, host_synthetic 1, system 1, blank 1.

## 4. DD3: did finished work cause later bugs?

Bugs created in the window: 14 (FIX-14, 20, 22, 51, 53, 55, 60, 62, 64, 66, 69, 71, 73, 74).

| Bug B (created) | Fix commit and origins | X | Result |
|---|---|---|---|
| FIX-14 (D5 12:00) | `14a`: 3 lines of `13a` | FIX-13 (done D5 10:00) | **candidate**, 2 h |
| FIX-20 (D6 09:00) | `20a`: 1 line of `19a` | FIX-19 (D5 13:00) | **candidate**, 20 h |
| FIX-51 (D5 14:00) | `51a` 4 + `51b` 2 lines of `50a` | FIX-50 (D5 10:30) | **candidate**, 3.5 h |
| FIX-53 (D5 15:00) | `53a`: 4 lines of `52a` | FIX-52 (D5 11:30) | **candidate**, 3.5 h |
| FIX-62 (D6 10:00) | `62a`: 6 lines of `61a` | FIX-61 (D5 15:00) | **candidate**, 19 h. DD3 has no 72-hour limit, so the DD1 near miss counts here |
| FIX-73 (D6 16:00) | `73a`: 4 lines of `72a` (**560 lines changed**) | FIX-72 (D5 19:00) | **candidate, bulk flag**, 21 h |
| FIX-74 (D6 20:00) | `74a`: 2 lines of `72a`, 2 of `72b` (12 lines) | FIX-72 | **candidate, no flag** (not every line is from a commit over 500), 25 h |
| FIX-55 (D5 09:00) | `55a`: 7 lines of `54a` | FIX-54 (done **D5 12:30**) | excluded: done(X) after B was created |
| FIX-64 (D5 08:00) | `64a`: 5 lines of `63a` | FIX-63 (done D5 16:00) | excluded: done(X) after B was created |
| FIX-60 (D5 18:00) | `60a` names FIX-59 | FIX-59 | excluded: the fix commit names X |
| FIX-69 (D6 12:00) | `69a`: 3 lines of `68a` | FIX-68, **B's parent** | excluded |
| FIX-71 (D6 18:00) | `71a`: 4 lines of `70a` | FIX-70, **not mature** | excluded |
| FIX-66, FIX-22 | seed lines only | none | **no earlier issue's lines** |

- **Candidates 7, candidate bugs 7, bulk-flagged 1.** All 7 are reviewed (no more than 60 bugs), and the second model codes all 7 (fewer than 20). Agreement needs 5 of 7 (70% of 7 is 4.9).
- Candidate bugs' creators: Olive (human) 5, agents 2 (FIX-51 by Bea, FIX-62 by Ada).
- Q5 escapes in this snapshot: FIX-14 → FIX-13 and FIX-22 → FIX-21. One of the two (FIX-14/13) is a DD3 candidate.

## 5. Not tested by this fixture

Everything that depends on random sampling or a model: samples, reviewer verdicts, confirmed shares, adjusted rates, Wilson ranges, readings other than DD1's Inconclusive, the skeptic pass, confirmed escapes and their medians, and the planted-case gate. Also untested, with no case either way: standing issues in the cap count, a standing issue in Ready, Needs Human items, a seat with no next turn, X as B's child, a Bug created before the window, ignore paths in fix commits, blame onto a commit that names two issues, and PLAN's 14-day second view.

## 6. Readings chosen where SPEC.md allows two

| # | Question | Reading used here | Does the fixture depend on it? |
|---|---|---|---|
| R1 | Which C1 instant for the fixture | The unit's `rule_changes.C1.at` (D7 12:00) | yes (before and after split) |
| R2 | Assignee "at t" from history | Before the first assignee event, the issue's assignee is that event's `from_assignee`. With no assignee event, the current assignee. State events with null assignee fields don't change it | yes (FIX-80, 87, 93, 100, 105) |
| R3 | "S posted no CLAIM line" | A CLAIM machine line on any issue whose author seat (METHOD 4.4) is S | yes |
| R4 | Baseline unit and ratio | Per (X, commit), commits with no issue ID left out, ratio = reactive share ÷ planned share | ratio direction only; the design makes the unit and the no-ID rule moot |
| R5 | Hotspot pair counts per file | Pairs whose touch-back includes origin lines in that file | yes (orders.py 1 and 1) |
| R6 | DD1 family | No family exclusion in DD1 (only in DD3) | FIX-68/69 is a pair, but not qualifying, so the rework rate doesn't move |
| R7 | Class counts with left-out ends | Given both ways | no |
| R8 | Wake share base | Turn ends in the window, left-out included | yes |
| R9 | Next turn after the window | Counts as the next turn start | yes (Ada D9 04:00) |
| R10 | Stop words as substrings or words | Either: no fixture line differs | no |
| R11 | Cap and standing issues | Not decided by the fixture | no |
