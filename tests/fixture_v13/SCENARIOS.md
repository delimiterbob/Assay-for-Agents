# Fixture scenarios: METHOD.md v1.2 known-answer test

Updated for v1.2: section 4.9 edge rules, the merge rule in 4.5, the Q5 regex and C7. Rule numbers below ("rule 7") are 4.9's. Additions for v1.2 are marked **(v1.2)**.

Unit `FIX` (`units/fixture.json`). Snapshot in `snapshot/`, written by `make_fixture.py` (literal data only). Expected values in `expected.json`. Everything was derived by hand from the scenario design below. No metric code was written.

**Size:** 45 issues, 128 comments, 32 commits (28 diff rows), 157 turn rows.

## 0. Conventions

- All times UTC. `D5 08:00` means 2026-01-05T08:00:00Z.
- Window: `window_start` 2026-01-05T00:00-05:00 = **D5 05:00**. `window_end` 2026-01-09T00:00-05:00 = **D9 05:00**. `as_of` = **D10 17:00**. Halves split at D7 05:00.
- **Mature** = completed before **D6 05:00** (more than 72 h before D9 05:00).
- C1 rule change at **D7 12:00**.
- Lanes: Build (seats Ada, Bea via prefix `build-2`), Docs (Ben), Ops (Cy). Owner account: `Olive Owner`. Unknown account: `Zed Guest`.
- Nothing sits on a boundary: no event at window start, window end, the half split, the rule change, or exactly 2 h, 24 h, 30 min, 72 h or 10 min from the thing it is compared with.
- Every comment is inside the window. Every turn row is inside the window. So "all comments", "comments in window", "all tokens" and "tokens in window" agree.
- Effort tokens = `input + cache_create + output + 0.1 × cache_read`. A standard row is (100, 50, 50, 1000) = 100 + 50 + 50 + 100 = **300**. The big row is (1000, 300 output, 200 cache_create, 5000) = 1000 + 200 + 300 + 500 = **2000**. The multi row is (200, 100, 100, 2000) = 200 + 100 + 100 + 200 = **600**.
- Rounding: 4 decimals. Percentiles and medians: type 7, linear interpolation (rule 13). With sorted values x[0..n-1], position h = (n-1)p.

State abbreviations below: TR Triage, BL Backlog, RD Ready, IP In Progress, IR In Review, BK Blocked, DN Done, CA Canceled, DU Duplicate.

## 1. Stages and timelines

**Issues:** FIX-39, FIX-6, FIX-11, FIX-30, FIX-44, FIX-45.

Rule 2: intervals start at `created_at`, with the first change's `from_state`. The interval lists in expected.json `timelines` include that first interval.

- **Stage before the first change (FIX-39).** Created D5 12:00. Its only history: D6 20:00 RD→IP, D7 02:00 IP→DN. Before D6 20:00 its stage is the first change's `from_state`, Ready, so `ready`. At D6 07:00 it is `ready`. This makes it workable for the Docs IDLE line at D6 07:00 (section 13). An implementation that uses the current state (Done) or ignores pre-history gets C1 wrong.
- **Last interval ends at as_of (FIX-6).** D5 07:00 BL→IP, D5 10:00 IP→DN, D9 12:00 DN→IP (after window end, before as_of). Intervals: backlog D5 05:20–07:00 (from created_at, rule 2), active D5 07:00–10:00 (3 h), done D5 10:00–D9 12:00, active D9 12:00–**D10 17:00** (as_of). At window end its stage is `done`, so it is not in F8, although its current state is In Progress.
- **No active interval (FIX-11, F2 share).** Only change: D6 14:00 BL→DN. Stage before is `backlog`. No first active, so no cycle time. F2 no-active share = 1 / 26 completed = **0.0385**. Every other completed issue has an `active` interval (FIX-5's un-cancel CA→IP at D5 06:00 is its active start).
- **Non-state history event (FIX-30).** A D7 13:30 assignee change has `to_state` null. It is dropped from the timeline, but it is still a history event.
- **F2 median.** Cycle hours (first active → completion) of the 25 completed issues with an active interval, sorted: 1 (28), 3 (5), 3 (6), 3 (20), 4.5 (13), 5.25 (15), 5.5 (17), 6 (39), 6.25 (33), 6.75 (19), 6.75 (21), 7 (23), 7 (32), 9.5 (10), 11 (31), 12 (4), 13.5 (16), 14 (24), 17 (34), 19 (14), 19 (22), 23 (9), 28 (7), 51 (18), 78 (3). The 13th of 25 (h = 12) is **7.0**. p75: h = 18, x[18] = **17.0**. p90: h = 21.6, 23 + 0.6 × (28 − 23) = **26.0**. Check two: FIX-4 first active D5 06:00, completion is the last done entry D5 18:00, so 12 h. FIX-5 first active D5 06:00 (un-cancel to IP), completion D5 09:00, so 3 h.

## 2. Cohorts

- **Standing:** FIX-1 (listed), FIX-2 (detected). Non-standing: 45 − 2 = **43**.
- **Completed** (done at D9 05:00, last done entry in the window): FIX-3, 4, 5, 6, 7, 9, 10, 11, 13, 14, 15, 16, 17, 18, 19, 20, 21, 22, 23, 24, 28, 31, 32, 33, 34, 39 = **26**. FIX-6 counts: it is done at window end, and its reopen at D9 12:00 is after window end.
- **Mature completed** (completion before D6 05:00): FIX-4 (D5 18:00), 5 (D5 09:00), 6 (D5 10:00), 13 (D5 10:00), 15 (D5 11:00), 16 (D6 02:00), 17 (D5 12:00), 19 (D5 13:00), 21 (D5 14:00), 23 (D5 15:00) = **10**. Near misses: FIX-14 (D6 08:00), FIX-7 (D6 12:00 first done).
- **Done-entry cohort:** the 26 completed plus FIX-8 (done entry D5 11:00, reopened, open at window end) = **27**.
- **Touched** (history event or comment in the window): all 43 except FIX-38 (its only event is D2 03:00) = **42**. FIX-44 and FIX-45 (v1.2) are touched and in no other cohort. FIX-5 and FIX-6 have pre- or post-window events too, but also in-window ones.
- **Code issues** (at least one linked, deduped, non-merge commit): FIX-3, 9, 11, 13–24, 27, 28, 30, 31, 32, 33, 34 = 22. Completed code issues: those minus FIX-27 and FIX-30 = **20**. Mature completed code issues: FIX-13, 15, 16, 17, 19, 21, 23 = **7** (FIX-4, 5, 6 have no commits).

## 3. Q1 reopen rate (rule 3)

**Issues:** FIX-4, 5, 6, 7, 8.

| Issue | History | Reopen? | Mature (done entry before D6 05:00)? |
|---|---|---|---|
| FIX-4 | D5 06:00 TR→IP, D5 08:00 IP→DN, **D5 14:00 DN→IP**, D5 18:00 IP→DN | Yes, 6 h after done entry | Yes |
| FIX-5 | D4 10:00 BL→DN, D4 12:00 DN→CA, D5 06:00 CA→IP, D5 09:00 IP→DN | No. DN→CA is excluded, CA→IP is an un-cancel | Yes |
| FIX-6 | D5 10:00 IP→DN, D9 12:00 DN→IP | No. The reopen is after window end | Yes |
| FIX-7 | D6 12:00 IP→DN, D7 10:00 DN→IP, D7 14:00 IP→DN | Yes, but excluded | **No** (D6 12:00) |
| FIX-8 | D5 11:00 IP→DN, **D5 20:00 DN→IP**, open at window end | Yes, 9 h | Yes by its done entry. No completion exists |

Rule 3: the cohort is issues whose first done entry inside the window is before D6 05:00. FIX-5's first in-window done entry is D5 09:00 (its D4 entry is outside). Cohort = the 10 mature completed issues + FIX-8 = 11. Reopens after that done entry and before window end: FIX-4, FIX-8. **Q1 = 2 / 11 = 0.1818.** (Without rule 3, a completion-based reading gave 1 / 10.) Per-issue `reopened` flags are unconditional: FIX-4, 7, 8 true. FIX-5, 6 false.

## 4. Q2 bounce and Q3

**Issues:** FIX-9 (positive), FIX-10 (near miss).

- FIX-9: IP→IR D6 10:00, **IR→IP** D6 12:00, IP→IR D6 16:00 (bounce 1), **IR→RD** D6 18:00, RD→IP D6 20:00, IP→IR D6 22:00 (bounce 2), IR→DN D7 06:00. Bounces = **2**. IR→RD is a bounce, and it is not a de-start (it leaves review, not active).
- FIX-10: IP→IR D6 08:00, **IR→BK** D6 09:00, BK→IR D6 15:00, IR→DN D6 17:00. Review → blocked → review is **not** a bounce. Bounces = 0.
- Completed issues that entered review: FIX-9, 10, 13, 31, 32, 33 = 6. With a bounce: FIX-9. **Q2 = 1 / 6 = 0.1667.** Q3: 0 bounces 5, 1 bounce 0, 2 bounces 1, 3+ 0.

## 5. Q4 follow-up

Each X is a mature completed code issue. Each near miss Y fails exactly one condition and passes the others.

| X (files, linked commits) | Y | Y created | Y commit | Family | Shared file | Reference | Result |
|---|---|---|---|---|---|---|---|
| FIX-13 (src/pricing.py, tests/test_pricing.py; D5 06:00, D5 08:00) | FIX-14 | D5 12:00 (after D5 06:00) | D5 20:00 pricing.py (12 h) | no | yes | "Caused by FIX-13" in description | **follow-up** |
| FIX-15 (src/cart.py; D5 07:00) | FIX-16 | D5 12:00 | D5 22:00 cart.py (15 h) | **child** (`parent` FIX-15) | yes | "Part of FIX-15" | no |
| FIX-17 (src/auth.py; D5 09:30) | FIX-18 | **D5 05:50, before X's first commit** | D5 16:00 auth.py | no | yes | "Follow-up to FIX-17" | no |
| FIX-19 (src/search.py; D5 08:30) | FIX-20 | D6 09:00 | **D8 09:00 = 72.5 h after** | no | yes | "See FIX-19" | no |
| FIX-21 (src/export.py; D5 10:00) | FIX-22 | D5 16:00 | D6 10:00 **src/import.py** | no | **no** | `related` relation | no |
| FIX-23 (src/report.py; D5 11:00) | FIX-24 | D5 18:00 | D6 08:00 report.py (21 h) | no | yes | **none** | no |
| FIX-16 (src/cart.py; D5 22:00) | none | | | | | | no |

FIX-9 also touches src/pricing.py (D6 09:00, after FIX-13's first commit, within 72 h) but never references FIX-13, so it adds nothing. **Q4 = 1 / 7 = 0.1429.** No Y commit mentions X's ID, so no X's last commit moves.

## 6. Q5 escaped defects (rule 4)

**Bugs:** FIX-14, FIX-20, FIX-22 (the only issues with label `Bug`).

- FIX-14: description "Caused by FIX-13." Phrase match. FIX-13 completed D5 10:00, FIX-14 created D5 12:00: **2 h**.
- FIX-22: relation `related` → FIX-21 (no phrase). FIX-21 completed D5 14:00, FIX-22 created D5 16:00: **2 h**.
- FIX-20: description "See FIX-19 for context." A mention only, no relation: **not** an escaped defect.

Rule 4 checks: both bugs are created in the window, both targets have a done entry before the bug's `created_at` and are mature completed code issues, and `related` counts in either direction. The phrase now uses `id_regex`. Count 2, per 100 mature completed code issues = 2 / 7 × 100 = **28.5714**. Median hours = **2.0**.

## 7. Q6 evidence at done

Window per issue: 24 h before to 2 h after completion. Comment lane from section 4.4.

| Issue (lane, completion) | Comment | Result |
|---|---|---|
| FIX-13 (Build, D5 10:00) | D5 09:30 Olive: "[build] Ada: Shipped in 13b5e7c0aa, tests pass." Prefix of commit `13b5e7c0aa…`, has digits | **evidence** |
| FIX-15 (Build, D5 11:00) | D5 10:30 "[build-2] Bea: Done, see deadbeef." `deadbeef` is a prefix of commit `deadbeef15…` but has **no digit** | no |
| FIX-17 (Build, D5 12:00) | D5 11:30 "[build] … https://linear.app/fix/issue/FIX-17" | no (linear.app) |
| FIX-19 (Build, D5 13:00) | D5 12:30 "**[docs]** Ben: verified 19a0000000 on staging" | no (wrong lane) |
| FIX-21 (Build, D5 14:00) | **D5 16:30** (+2.5 h) "[build] Ada: Shipped 21a0000000" | no (outside window) |
| FIX-23 (Build, D5 15:00) | D5 14:30 "[build-2] Bea: Live check https://staging.fix.test/report passed." | **evidence** (URL) |
| FIX-4 (Build, D5 18:00) | D5 17:30 by account `Ada (FIX Build)`, no prefix: "Verified live: https://example.com/run/4 …" Seat Ada, lane Build | **evidence** |

No other completed issue has a comment with a URL or a 7+ char hex string. FIX-3's 50 comments end D7 07:30, before its window opens (D7 12:00). **Q6 = 3 / 26 = 0.1154.**

## 8. Q7 canceled share

Canceled in the window: FIX-25 (TR→**DU** D6 11:00, also a `duplicate` relation to FIX-3), FIX-27 (IP→CA D6 18:00), FIX-35 (BL→CA D6 12:00). FIX-5's cancel was D4 12:00, before the window, and it was later un-canceled: not counted. **Q7 = 3 / (26 + 3) = 0.1034.** Duplicate 1, not duplicate 2. (Duplicate by state name and by relation agree.)

## 9. Q8 done before code

Rule 5: commits up to as_of count. No commit is after D8 18:00, so this changes nothing here.

Completed code issues: 20. FIX-28 completed D7 10:00, commits D7 09:30 and **D7 14:00** (4 h after): counts, gap 4.0 h. Near miss FIX-9: completed D7 06:00, last commit D7 07:00 (1 h): not counted. Every other completed code issue's commits are before its completion. **Q8 = 1 / 20 = 0.05.**

## 10. Q9 de-starts and abandonment

- De-start: FIX-30 IP→RD D7 16:00. Near misses: FIX-9 IR→RD (from review), FIX-41..43 RD→BL (from ready).
- Abandoned: FIX-27 IP→CA. Near misses: FIX-35 BL→CA, FIX-25 TR→DU, FIX-5 DN→CA (no active interval before it).
- Rule 18: both events are in the window, and FIX-27 is canceled at window end.
- **Q9 = 1 / 42 = 0.0238** for each. Without bulk-touched issues: 1 / 37 = 0.027 (1/37 = 0.02703).

## 11. F4w review wait

All review intervals open and close inside the window.

| Issue | Interval | Hours | Group | Why |
|---|---|---|---|---|
| FIX-13 | D5 09:00–10:00 | 1 | agent | comment inside is "[build] …" by Olive's account: lane Build, not owner |
| FIX-9 | D6 10:00–12:00, 16:00–18:00, D6 22:00–D7 06:00 | 2, 2, 8 | agent | comment inside (D7 05:30) is by `Cy (FIX Ops)`: a seat, not owner |
| FIX-10 | D6 08:00–09:00, D6 15:00–17:00 | 1, 2 | agent | |
| FIX-33 | D7 09:00–13:00 | 4 | agent | owner comment at D7 06:30 is **before** the interval. "[docs] …" at 10:30 inside is lane Docs |
| FIX-31 | D6 08:00–18:00 | 10 | owner | `Approval` label |
| FIX-32 | D7 08:00–14:00 | 6 | owner | owner comment "Looks right to me, ship it." at D7 10:00 inside |
| FIX-45 **(v1.2)** | D8 22:00 – still open at D9 05:00 | — | agent | rule 6: counted and reported as open, left out of the medians |


Agent (closed): [1, 1, 2, 2, 2, 4, 8], n 7, **median 2.0** (h = 3), **p90 5.6** (h = 5.4: 4 + 0.4 × 4). Owner: [6, 10], n 2, **median 8.0** (h = 0.5), **p90 9.6** (h = 0.9: 6 + 0.9 × 4). Open at window end: 1 (FIX-45, agent).

## 12. F5 stale blocked, F8 aging

- **F5.** FIX-34 blocked D6 08:00–20:00, blocked by FIX-11 (done D6 14:00) and FIX-35 (**canceled** D6 12:00). All blockers resolved at D6 14:00: stale 20:00 − 14:00 = **6 h**. FIX-10 blocked D6 09:00–15:00 by FIX-8, which is active the whole time: 0 h. **(v1.2)** FIX-44 (Build) TR→BK D6 11:00, BK→BL D6 15:00, with **no** `blocks` relation: never stale (rule 9). Total **6 h**. Count (stale > 0, rule 10) = **1**. All blocked intervals: 3. No-blocker intervals: 1. All intervals lie inside the window, so clipping (rule 6) changes nothing.
- **F8** at D9 05:00, issues in active, review, blocked or human: FIX-8 (active since D5 20:00: **81 h**), FIX-37 (since D8 20:00: **9 h**), FIX-38 (since D2 03:00: **170 h**), FIX-45 **(v1.2)** (review since D8 22:00: **7 h**). Not counted: FIX-2 (standing, active), FIX-6 (done at window end), FIX-44 (backlog). Cumulative (rule 11): over 24 h **2**, over 72 h **2**, over 168 h **1**. n 4.

## 13. C1 idle with work waiting, C6

IDLE lines are machine lines whose keyword is IDLE (rule 7). "Workable" = non-standing issues of the lane in `ready`, plus `blocked` ones whose blockers were all done or canceled before t.

| Comment | t | Author → lane | Workable at t | Note |
|---|---|---|---|---|
| cmt-001-03 "IDLE · [docs] Ben: queue empty" | D6 07:00 | prefix → Docs | **FIX-39** (ready before its first change) | before rule |
| cmt-001-04 "IDLE · [build] Ada: waiting on FIX-11" | D6 13:00 | Build | none. FIX-34 blocked, FIX-35 canceled but FIX-11 still backlog. FIX-10 blocked by active FIX-8 | before rule |
| cmt-001-05 "IDLE · [build] Ada: queue empty" | D6 16:30 | Build | **FIX-34** (both blockers resolved by 14:00) | before rule |
| cmt-001-08 **(v1.2)** "[ops] IDLE · queue empty" | D7 08:00 | prefix → Ops | none. FIX-11 and FIX-31 done, FIX-35 canceled, FIX-38 active, FIX-30 not yet created | before rule |
| cmt-001-06 by `Ben (FIX Docs)` "IDLE · checked: In Review 0, Blocked 0, Ready 0 · …" | D7 20:00 | no bracket after `·`, so user_seats → Docs | none | after rule |
| cmt-002-53 (on FIX-2) "IDLE · [ops] Cy: checked: In Review 0, Blocked 0, Ready 1 · …" | D8 10:00 | Ops | **FIX-30** (ready since D7 16:00) | after rule |
| cmt-001-07 "IDLE· [build] Ada: checked: In Review 1, Blocked 0, Ready 2, reviews 0 · …" | D8 12:00 | Build | none | after rule |

**(v1.2)** cmt-001-09 "IDLE · nothing to do" by Olive (D8 13:00): no bracket, owner account, starts with IDLE → `agent_unknown`. Left out of C1 and C6, reported as 1 (rule 8).

Stage tables used (lane issues and their stage at t): at D6 13:00 Build has FIX-9 active, FIX-10 blocked, FIX-44 blocked with no blocker (never workable, rule 9), FIX-18 active, FIX-27 active, FIX-34 blocked, FIX-20 backlog, the rest done. At D6 16:30: FIX-9 review, FIX-10 review, FIX-34 blocked, FIX-18 and FIX-27 active, FIX-44 backlog. At D7 20:00 Docs: FIX-3 and FIX-8 active, FIX-25 canceled, the rest done, FIX-37 not yet created (and created in Triage). At D8 10:00 Ops: FIX-30 ready, FIX-38 active, FIX-11 and 31 done, FIX-35 canceled. At D8 12:00 Build: all done or canceled (FIX-20 done at 11:00). None-lane issues (FIX-12, 26, 29, 36, 40, 41–43) never count for a lane.

**C1 = 3 / 7 = 0.4286.** Before D7 12:00: 2 / 4 = 0.5. After: 1 / 3 = 0.3333. By lane: Build 1/3, Docs 1/2, Ops 1/2.

**C6** (the three lines with counts). Computed counts are the lane's non-standing issues in that stage at t.

| Line | Stated (Review, Blocked, Ready) | Computed |
|---|---|---|
| cmt-001-06 Docs | 0, 0, 0 | 0, 0, 0 |
| cmt-002-53 Ops | 0, 0, 1 | 0, 0, 1 |
| cmt-001-07 Build | 1, 0, 2 | 0, 0, 0 |

In Review: exact 2/3 = 0.6667, MAE (0+0+1)/3 = 0.3333. Blocked: 3/3 = 1.0, MAE 0. Ready: 2/3 = 0.6667, MAE (0+0+2)/3 = 0.6667. Lines with every count right: 2/3 = 0.6667. The "reviews 0" item in cmt-001-07 is not scored (rule 12), and a parser must not read it as "In Review". FIX-44 is backlog at all three times, so it changes no count.

## 14. C7 ceremony, comment authors

- **Authors** (`comment_authors` in expected.json): `[docs]` prefix → Docs/Ben. `CLAIM · [docs]` → Docs/Ben. `[build-2]` → Build/Bea. `IDLE· [build]` → Build/Ada. Seat accounts (`Ada (FIX Build)`, `Cy (FIX Ops)`, `Ben (FIX Docs)`) without a matching bracket → their seat and lane. `HEARTBEAT · ok` and `HEARTBEAT [ops] tick` by Olive (no `·` before the bracket, so the regex fails) → **agent_unknown**. Plain text by Olive → **owner**. `[Legal] check …` by Olive: bracket not a prefix, not a seat, not a keyword → **owner**. `Zed Guest` → **unknown**.
- **C7** (rule 7: strip leading spaces and one `[...]` prefix, then a capitalized keyword followed by a space, `·` or the end). Comments 128: FIX-1 9, FIX-2 53, FIX-3 50, one each on FIX-4, 9, 10, 11, 13, 15, 17, 19, 21, 23 (10), two each on FIX-24, 32, 33 (6). Machine lines: FIX-1's 9 (HEARTBEAT ×2, IDLE ×7, including "[ops] IDLE · …" after the prefix is stripped), FIX-2's 53, FIX-32's CLAIM = **63**. Near miss "[ops] Cy: not IDLE, working FIX-11 now": after the prefix it starts "Cy:". **C7 = 63 / 128 = 0.4922.** By author lane: Build 3/10 = 0.3 (cmt-001-04, 05, 07 vs. 7 plain), Docs 3/55 = 0.0545 (cmt-001-03, 06, CLAIM vs. 50 notes, FIX-19, FIX-33), Ops 54/56 = 0.9643 (52 heartbeats, cmt-002-53, cmt-001-08 vs. FIX-9 and FIX-11 comments), agent_unknown 3/3, owner 0/3, unknown 0/1. Process-overhead token share = 2850 / 49100 = **0.058** (section 18).
- **C2** 0 / 26 (no label changes at all). **C4** 0 / 42 (no Needs Human). **C5** owner comments on FIX-24, FIX-32, FIX-33: 3 / 26 = **0.1154**.

## 15. Standing issues

- FIX-1 listed in `standing_issues`.
- FIX-2: 53 comments, never done → detected. It is active at window end (excluded from F8), its turns are overhead, and its IDLE line still counts for C1 and C6.
- FIX-3: exactly 50 comments but reached done → **not** standing. It stays in every cohort.

## 16. Bulk event

- FIX-12, 26, 29, 36, 40 (no lane): Olive makes TR→BL at D8 15:00, 15:01, 15:02, 15:03, 15:04 and BL→RD at 15:05 … 15:09. 10 changes in 9 minutes → all five **bulk_touched**.
- Near miss FIX-41, 42, 43 (no lane): Cy makes 9 changes D8 16:00 … 16:08. Cy has no other change within 10 minutes of these. Not bulk.
- No other actor has more than 2 state changes in any 10 minutes. The bulk issues are in no Q or F cohort (only touched, Q9's denominator), so the with- and without-bulk values of Q and F match, except Q9: without bulk, 1 / 37 = 0.027 each.

## 17. Commits, K1, K2, K4

- **Dedupe:** `13a0…` (on_main) and `13ac…` (backup branch, commit_at D7 09:00) share author_at D5 06:00 and subject "FIX-13: price rounding core". Keep `13a0…`. Copies removed: **1**.
- **Merge:** `e1e1…` has 2 parents, no files, no ID. **Unlinked:** `c0ffee12…` "Tidy imports", `ab12…` "Bump version", root `0a0a…` (before the window).
- **Revert (K4):** `27b0…` subject `Revert "FIX-27: tweak header"`, body "This reverts commit 27a0…". It undoes FIX-27's work. Its subject also links it to FIX-27.
- **K1** (4.5 item 4: merges left out everywhere, 1 merge reported): in-window, deduped, non-merge commits: 32 − root − copy − merge = 29. With an ID: 29 − 2 unlinked = 27. **27 / 29 = 0.931.** On main 26 / 28 = 0.9286, off main (`30a…`) 1 / 1.
- **K3** (rule 5: ignore_paths skipped). Sizes of the 29 in-window commits, sorted: 2, 4, 4, 5, 6, 6, 6, 7, 7, 8, 9, 10, 10, 15, 15, 16, 18, 20, 25, 25, 28, 30, 30, 33, 36, 40, 50, 60, 120. FIX-9's `09a…` is 22 + 6 = **28**, not 1528 with package-lock.json. **Median 15.0** (x[14]; also 15 if the pre-window root commit of 10 lines is included). **Share above 500 = 0** (it would be 1 with the lockfile). Per code issue: FIX-9 = 28 + 10 = **38**, FIX-13 = 50 + 36 = **86** (the copy is deduped). p90 is not given: see open item O2.
- **K2** (in-window, deduped, non-merge, ignore_paths skipped). src/pricing.py: FIX-13 (D5 06:00, 08:00), FIX-14 (D5 20:00), FIX-9 (D6 09:00). Pairs within 72 h: (13,14) 12 h, (13,9) 25 h, (14,9) 13 h = **3 pairs**, 4 commits (the copy is gone), 3 issues. One pair each: tests/test_pricing.py (13 at D5 08:00, 9 at D7 07:00: 47 h), src/cart.py (15 h), src/auth.py (6.5 h), src/report.py (21 h). src/search.py: 72.5 h apart, **0 pairs**. `package-lock.json` (in FIX-9's commit) is skipped. Total 7 pairs. Full table in expected.json.

## 18. Effort attribution (E1, E5, E6)

Rows (157): 155 standard (300), 1 big (2000), 1 multi (600). Total = 155 × 300 + 2000 + 600 = **49,100**.

- **1 ID:** most blocks, for example ada-s1 FIX-13 ×10 = 3000.
- **2 IDs (split):** ada-s3 D6 08:40 "FIX-9;FIX-13": 150 each.
- **3 IDs (split):** ada-s3 D6 17:10 "FIX-9;FIX-13;FIX-14": 100 each.
- **4 IDs (multi):** ada-s3 D6 17:20: 600 to `multi`.
- **Inheritance 29 min (yes):** ben-s2 D7 09:00 FIX-33, D7 09:29 no IDs → FIX-33 (+300).
- **Inheritance 31 min (no):** ben-s3 D7 11:00 FIX-32, D7 11:31 no IDs → unattributed (300).
- **No earlier message:** bea-s3 D6 10:30, first row of the session, no IDs → unattributed (300).
- **Standing (overhead):** cy-s1 FIX-1 ×5 = 1500, FIX-2 ×3 = 900, and D6 06:25 no IDs inherits FIX-2 (5 min) = 300.
- **(v1.2) Mixed standing + non-standing (rule 15):** cy-s2 D6 10:00 "FIX-2;FIX-11": 150 overhead, 150 to FIX-11. Overhead **2850**.
- **(v1.2) No chained inheritance (rule 15):** ben-s2 D7 09:45, no IDs. The last message that named IDs itself is 09:00 (45 min), so unattributed (300), even though 09:29 inherited 16 min earlier. Unattributed total **900**.
- **(v1.2) Bounce timing (rule 14):** ada-s3 D6 13:00 and 13:10 FIX-9, between review exit (12:00) and re-entry (16:00): rework.
- **(v1.2) Completed cohort only (rule 14):** ben-s1 D5 21:00 and 21:10 FIX-8, after its reopen (D5 20:00). FIX-8 is not completed: attributed, not rework.
- **Formula check:** ben-s4 D7 08:00 FIX-32 big row = 2000.

Per issue (expected.json `per_issue.effort_tokens`): FIX-9 = 3000 + 150 + 600 + 1800 + 100 + 1200 + 900 (Cy's subagent) = 7750. FIX-13 = 3000 + 150 + 100 = 3250. FIX-4 = 1500 + 1800 = 3300. FIX-8 = 1500 + 600 = 2100. FIX-11 = 1500 + 150 = 1650. FIX-32 = 300 + 2000 = 2300. FIX-33 = 600. FIX-14 = 100. FIX-10, 28, 37 = 900. Fourteen issues at 1500. Attributed total = 43,400 (v1.1) + 600 + 600 + 150 = **44,750**.

**E5:** attributed 44750 / 49100 = 0.9114, multi 600 / 49100 = 0.0122, overhead 2850 / 49100 = 0.058, unattributed 900 / 49100 = 0.0183. Check: 44750 + 600 + 2850 + 900 = 49100.

**E6:** FIX-4 reopened D5 14:00: its 6 rows D5 14:10–15:00 = 1800. FIX-9's first bounce starts when it leaves review, D6 12:00 (rule 14): rows D6 13:00–13:10 (600) + D6 16:10–17:00 (1800) + its 3-way share at 17:10 (100) + rows D6 20:00–20:30 (1200) = 3700. Its subagent rows (D6 11:00–11:20) and split at 08:40 are before. FIX-8's rows after its reopen don't count (not completed). FIX-7 has no tokens. Rework = **5500**. **E6 = 5500 / 44750 = 0.1229** (denominator: all attributed tokens in the window, as the E6 text says).

## Ambiguities: resolved in v1.2

All 27 from the v1.1 fixture are settled. Where a rule is now tested, the case is named.

| # | Ambiguity | Settled by | Tested here |
|---|---|---|---|
| A1 | Q1 maturity without a completion | rule 3 | FIX-8 in the cohort: Q1 = 2/11 |
| A2 | Reopen timing | rule 3 | FIX-6 (after window end) |
| A3 | Q5 regex hardcoded to the real unit's ID pattern, relation types | Q5 text, rule 4 | FIX-14 (phrase), FIX-22 (`related`) |
| A4 | Q5 "earlier completed" | rule 4 | both targets done before the bug |
| A5 | Merges in K1, merges as linked commits | 4.5 item 4 | K1 = 27/29, merge count 1 |
| A6 | K3 and ignore_paths | rule 5 | FIX-9's lockfile: share above 500 = 0 |
| A7 | C7 "starts with a keyword", by lane | rule 7, C7 text | cmt-001-08 `[ops] IDLE · …`, C7 by author lane |
| A8 | IDLE line with no lane | rule 8 | cmt-001-09 left out, count 1 |
| A9 | Blocked with no blocker | rule 9 | FIX-44 (F5 and C1 at D6 13:00) |
| A10 | Stage before `created_at`, null `from_state` | rule 2 | timelines start at `created_at` (null `from_state` not tested) |
| A11 | C6 count types, scoring | rule 12 | "reviews 0" ignored, lines-all-right 2/3 |
| A12 | F8 buckets | rule 11 | cumulative 2, 2, 1 |
| A13 | Intervals at the window edge | rule 6 | FIX-45 review open at window end (F5 clipping not tested) |
| A14 | F5 count | rule 10 | count 1 of 3 blocked intervals |
| A15 | Percentiles | rule 13 | F2 p75/p90, F4w p90 |
| A16 | E6 bounce timing, cohort | rule 14 | FIX-9 rows at D6 13:00, FIX-8 rows at D5 21:00 |
| A17 | Mixed standing and non-standing message | rule 15 | cy-s2 D6 10:00 |
| A18 | Inheritance chains | rule 15 | ben-s2 D7 09:45 |
| A19 | Q7 "canceled in the window" | rule 17 | not tested beyond v1.1 cases |
| A20 | Q9 window and abandonment | rule 18 | FIX-27, FIX-30 |
| A21 | Boundaries | rule 1 | not tested (data avoids every boundary) |
| A22 | Q8 commits after window end, K2 pairs across the window edge | rule 5 | not tested |
| A23 | Seat → lane | rule 16, `seat_lanes` | config key added |
| A24 | Touched cohort and creation | rule 19 | not tested (every new issue also has a history event) |
| A25 | Dedupe key as an instant | rule 5 | not tested (all `Z`) |
| A26 | Q2 "entered review" | rule 20 | unchanged |
| A27 | Q6 hex and link details | rule 21 | unchanged |

## Still open

- **O1. Rule 7, space after the prefix.** Rule 7 says to strip leading spaces and one `[...]` prefix. `[ops] IDLE · …` then leaves ` IDLE · …`, with a leading space. The rule's own example only works if spaces after the prefix are stripped too. I assumed they are (C7 = 63/128). Literally it would be 62/128.
- **O2. K3 window.** K1 and K2 say "in the window". K3 doesn't. With the 29 in-window commits, p90 = 42.0 (h = 25.2: 40 + 0.2 × 10). With the pre-window root commit too (30 commits), p90 = 41.0. The median (15) and the share above 500 (0) are the same either way, so only those are in expected.json.
- **O3. C7 by author lane for authors with no lane.** The keys for `agent_unknown`, `owner` and `unknown` aren't named. expected.json uses those words as keys.
- **O4. F4w "counted".** Rule 6 says open intervals are "counted, reported". It doesn't say whether that count joins the n beside the median. expected.json gives n = 7 closed agent intervals, plus a separate `open_at_window_end` list.
- **O5. `per_issue.mature` for FIX-8.** Rule 3 puts FIX-8 in Q1's cohort, but 4.7's "mature" still means "completed". expected.json gives FIX-8 `q1_cohort: true` and no `mature` flag.
