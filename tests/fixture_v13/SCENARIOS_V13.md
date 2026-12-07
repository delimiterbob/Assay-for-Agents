# Fixture scenarios: METHOD.md v1.3 known-answer test (M5, M7, M8)

Unit `FIX` (`units/fixture.json`, notes updated, no key changed). Snapshot in `snapshot/`, written by `make_fixture.py` (literal data only). Expected values in `expected_v13.json`. Every value was derived by hand from the rules and the design below. No metric code was written or run. The only code run was the generator, and a dump of the rows it wrote to check them against this design.

**What this folder holds.** It began as a copy of `tests/fixture/` (v1.2). `make_fixture.py` here keeps every base issue, comment, turn and commit, and adds the v1.3 scenarios. `expected.json` and `SCENARIOS.md` here are the v1.2 files, copied unchanged, for reference. They describe the base snapshot only and are **not** the answer for this snapshot. Run `python -I tests/fixture_v13/make_fixture.py`. It writes only `tests/fixture_v13/snapshot/`.

**Size:** 87 issues (45 base, 42 new), 148 comments (128 base, 20 new), 67 commits (32 base, 1 seed, 34 new), 56 diff rows, 26 provenance rows, 157 turn rows (unchanged). Manifest `extractor_version` is `1.1`, because `provenance.jsonl.gz` is an extractor 1.1 file.

## 0. Conventions

- All times UTC. `D6 09:30` means 2026-01-06T09:30:00Z. Window **D5 05:00** to **D9 05:00**. `as_of` **D10 17:00**. Mature means completed before **D6 05:00**. Halves split at D7 05:00. C1 rule change D7 12:00.
- Every new completed issue goes Triage → In Progress → Done by a seat account (never Olive), is done after D6 05:00 (never mature), never enters Ready, Review, Blocked or Needs Human, and has no turns. So Q1 to Q5, F4w, F5, F8, C1, C6, E5 and E6 keep their v1.2 values.
- New commits: on main, commit time = author time, never on the window start, end, half split or rule change.
- **Boundaries tested on purpose:** Q8 exactly 2 h (FIX-50) and 2 h 1 min (FIX-51). Q6 exactly 24 h before (FIX-56) and exactly 2 h after (FIX-59). K4 exactly 90% and 90% (a2a2), exactly 7 days (a3a3), 7 days 1 h (a4a4), exactly 5 lines (base 27b), 4 lines (a6a6). Owner split exactly 10 min after (FIX-70), exactly 10 min before (FIX-71), 11 min (FIX-72). Rule 1 settles each: "more than" is strict, "within" and "at least" are inclusive, a window `[start, end)` includes its start and excludes its end.

## 1. Changes to the base data

- **Seed commit `0b0b…`** (D1 11:00, Olive, no ID, on main), as in `tests/fixture_dd`. It writes the lines the base commits delete: config.yml 12, auth.py 40, cart.py 60, header.py 20, import.py 50, pricing.py 80, report.py 40, search.py 60, util.py 30, version.txt 1 (393 lines). It is pre-window, so it is in no K1, K2 or K3 count and has no provenance row.
- **Provenance.** One row per (commit, file) for exactly the commits `do_provenance` picks: on main, one parent, `commit_at` in [window_start, as_of], with a deleted line in a non-ignored file. Base origins are those of `tests/fixture_dd` (18 rows). 8 new rows. The generator asserts the set and the line sums.
- **Parents.** New on-main commits sit between base commits, so some base `parents` values change (for example `13a…` now follows `64a…`). Main's head is now `52b…` (D9 08:00). Parents feed no metric except the merge rule, and `e1e1…` is still the only merge.
- Base issues, comments, turns and commit files are unchanged.

## 2. M5, Q8: late commits must be led by the issue's own ID

Rule: a completed code issue counts if it has a linked commit **more than 2 h** after completion whose **subject's first issue ID** is its own ID. Rule 5: commits up to `as_of` count.

All are Build issues: created c−3 h, In Progress c−2 h, an on-time commit c−1 h (c−45 min for FIX-48 and FIX-50), Done at c.

| Issue (c) | Late commit | Gap | Result |
|---|---|---|---|
| FIX-46 (D6 12:00) | `46b` "FIX-46: trim order notes" D6 15:00 | 3 h | **counts**, 3.0 |
| FIX-47 (D6 18:00) | `47b` "FIX-47, FIX-48: label printer margins" D6 22:00 | 4 h | **counts**, 4.0 (first ID FIX-47) |
| FIX-48 (D6 18:00) | the same `47b` | 4 h | no: led by FIX-47, only also names FIX-48 |
| FIX-49 (D7 03:00) | `49b` "Tidy packing slip spacing", body "Follow-up to FIX-49." D7 08:00 | 5 h | no: linked by the body only, the subject has no ID |
| FIX-50 (D7 09:00) | `50b` "FIX-50: return policy link" D7 11:00 | **exactly 2 h** | no: "more than" is strict |
| FIX-51 (D7 15:00) | `51b` "FIX-51: gift message length check" D7 17:01 | 2 h 1 min | **counts**, 2.0167 |
| FIX-52 (D8 20:00) | `52b` "FIX-52: export api pagination" **D9 08:00, after window end** | 12 h | **counts**, 12.0 (rule 5) |
| FIX-53 (D8 03:00) | `53b` "Tidy inventory sync logging, see FIX-53" D8 07:00 | 4 h | **counts** under the literal rule: FIX-53 is the subject's first (only) ID. See ambiguity V1 |

Base: FIX-28 still counts (its late commit "FIX-28: banner copy fix" is led by FIX-28). FIX-9 (1 h) still doesn't. FIX-69's revert `69b` is 1 h after completion, so it doesn't count either. No K4 commit links its P issue late.

Completed code issues: 20 base + 8 (FIX-46 to 53) + 7 K4 issues (FIX-61, 62, 63, 66, 67, 68, 69) = **35**. **Q8 = 6 / 35 = 0.1714.** Positives 5 new (46, 47, 51, 52, 53), negatives 3 new (48, 49, 50).

## 3. M7, Q6: evidence comments

Rule: posted in `[completion − 24 h, completion + 2 h)`, by any **agent lane** (a lane from the prefix or from `user_seats`), with a matching hash, a non-`linear.app` URL, or a `linear.app` URL whose path contains `/document/`.

Each new issue: created c−3 h, In Progress c−2 h (FIX-56: c−25 h), Done at c. No commits.

| Issue (lane, c) | Comment | Author → lane | Result |
|---|---|---|---|
| FIX-54 (Build, D6 08:30) | D6 08:00 by `Cy (FIX Ops)`: "Deployed and checked: https://status.fix.test/checks/54" | seat Cy → **Ops** | **evidence**: another lane's proof counts |
| FIX-55 (Build, D6 20:00) | D6 19:30 Olive: "[build-2] Bea: test results in https://linear.app/fix/document/checkout-test-results" | Build | **evidence**: `/document/` path |
| FIX-56 (Docs, D7 16:00) | **D6 16:00 (exactly −24 h)** "[docs] Ben: preview checked at https://preview.fix.test/56" | Docs | **evidence**: the window start is inclusive |
| FIX-57 (Build, D8 06:00) | D8 05:30 "[build] Ada: done, tracked in https://linear.app/fix/issue/FIX-57/help-links and listed at https://linear.app/fix/documents" | Build | no: an issue URL, and `/documents` doesn't contain `/document/` |
| FIX-58 (Build, D8 08:00) | D8 07:30 Olive, no prefix: "I checked the live page myself: https://www.fix.test/pricing" | **owner** | no: the owner is not an agent lane |
| FIX-59 (Docs, D8 09:00) | **D8 11:00 (exactly +2 h)** "[docs] Ben: verified https://staging.fix.test/size-guide" | Docs | no: the window end is exclusive (rule 1). See V2 |
| FIX-60 (Ops, D8 14:00) | D8 13:30 Olive: "RELEASE · shipped, see https://status.fix.test/r/60" | **agent_unknown** (machine keyword, no bracket) | no: no lane |

Base, under v1.3: FIX-19's "[docs] Ben: verified 19a0000000 on staging" on a Build issue now **counts** (it failed v1.2's lane test). FIX-17 (`linear.app/fix/issue/…`) still doesn't. FIX-4, 13 and 23 still count. No other base comment has a hash or URL in its window.

**Q6 = 7 / 48 = 0.1458** (FIX-4, 13, 19, 23, 54, 55, 56). Positives 3 new + FIX-19, negatives 4 new.

**Calibration draw (7.4).** The completed cohort has 48 issues: 7 marked with evidence, **41 marked without**. 41 ≥ 8, so the draw takes 8 without and 7 with. If the pool is the mature completed cohort (7.1 says picks come from it), it has 4 with (FIX-4, 13, 19, 23) and **6 without** (FIX-5, 6, 15, 16, 17, 21): fewer than 8, so all 6 are taken and 2 filled from the rest. The draw itself is seeded and depends on the control set, so the fixture gives only these counts.

## 4. M8, K4: hand reverts from provenance

Rule: a commit R on main whose deleted lines come at least 90% from one earlier commit P, P made within the previous 7 days (at most 168 h, `author_at`), those lines at least 90% of P's added lines and at least 5 lines. Every commit here changes one file, so "per file" and "per commit" readings agree.

| R (time) | R's subject | Deleted, origins | P (time, issue), P's added | Hours | Test | K4? |
|---|---|---|---|---|---|---|
| base `27b` (D6 16:00) | `Revert "FIX-27: tweak header"` | 5: all `27a` | `27a` (D6 11:00, FIX-27), 5 | 5 | 5/5, 5/5, **exactly 5 lines**: met | yes, message and hand |
| `62a` (D7 10:00) | "FIX-62: remove promo banner from home" | 20: all `61a` | `61a` (D6 10:00, **FIX-61**), 20 | 24 | met | **yes, hand**. Undid FIX-61, not R's own FIX-62 |
| `a2a2` (D7 16:00) | "Back out coupon stacking" (no ID) | 10: 9 `63a`, 1 `63b` | `63a` (D6 14:00, FIX-63), 10 | 26 | 9/10 = **90%**, 9/10 = **90%**: met | **yes, hand** |
| `a3a3` (D8 13:00) | "Drop legacy exporter" | 12: all `64a` | `64a` (**D1 13:00**, pre-window, FIX-64), 12 | **168, exactly 7 days** | met | **yes, hand** |
| `69b` (D8 09:30) | `Revert "FIX-69: tooltip copy"`, body "This reverts commit 69a0…" | 3: all `69a` | `69a` (D8 07:00, FIX-69), 3 | 2.5 | 3 < 5: not met | **yes, by message only** |
| `a4a4` (D8 12:30) | "Remove a/b test scaffolding" | 8: all `65a` | `65a` (D1 11:30, FIX-65), 8 | **169** | P older than 7 days | no |
| `a5a5` (D7 21:00) | "Remove gift card module" | 100: 89 `66a`, 11 `66b` | `66a` (D6 20:00, FIX-66), 89 | 25 | 89/100 = **89%** | no. Both P's are FIX-66, so an issue-level count would wrongly say 100% |
| `a6a6` (D7 18:30) | "Remove footer link" | 4: all `67a` | `67a` (D7 05:30, FIX-67), 4 | 13 | **4 lines** | no |
| `a7a7` (D8 06:00) | "Trim search filters" | 10: 9 `68a`, 1 `68b` | `68a` (D7 11:00, FIX-68), 18 | 19 | 9/10 = 90%, but 9/18 = **50% of P** | no |

No base commit meets the test except `27b`: the seed's per-file sizes keep every seed-origin deletion under 90% of the seed's lines, and every other in-window origin gives fewer than 5 lines.

**K4 count = 5** (27b, 62a, a2a2, 69b, a3a3). By message 2. Hand-revert test met 4. Hand only 3. Undone issues: FIX-27, 61, 63, 69, 64. Positives 4 (3 new), negatives 4 new plus the by-message-only `69b`.

## 5. M8, owner-account split

Rule: a history event by a `human_users` actor (Olive) is an **agent action** if Olive posted a comment on the **same issue** within 10 minutes before or after it (inclusive) whose author resolves to a lane by its **prefix**. Otherwise it is an **owner action**. All issues here have no lane label and stay in Backlog, Ready or Triage.

| Issue | Olive event | Nearest comment by Olive on the same issue | Result |
|---|---|---|---|
| FIX-70 | D6 09:30 TR→BL | D6 09:40 "[ops] Cy: …" (**+10 min**) | **agent, Ops** |
| FIX-71 | D6 10:30 TR→BL | D6 10:20 "[build] Ada: …" (**−10 min**) | **agent, Build** |
| FIX-72 | D6 11:30 TR→BL | D6 11:41 "[ops] Cy: …" (**+11 min**) | owner |
| FIX-73 | D6 12:30 TR→BL | D6 12:32 "Parking this for now." (no prefix, author owner) | owner |
| FIX-74 | D6 13:30 TR→BL | none. The "[ops] Cy: pager rota moved to backlog" at D6 13:31 is on **FIX-75** | owner |
| FIX-76 | D6 14:30 TR→BL | none by Olive. "[ops] Cy: moved to backlog" at D6 14:33 is by **`Cy (FIX Ops)`** | owner |

FIX-75 has no history, only the misplaced comment.

Base: Olive's 15 events (FIX-4, 6, 7, 8, 31 and the 10 bulk changes) have no Olive comment on the same issue within 10 minutes. All stay owner actions. So no base value changes.

**Totals.** Olive history events: 42 in the window (43 with FIX-6's D9 12:00 event after window end). **Reassigned: 16** (FIX-70, FIX-71, the 10 B1 changes, the 4 B2 changes on FIX-82 and 83). By lane: Ops 11, Build 5. Owner actions: 26 in the window (27 all).

## 6. Bulk events with the split

- **B1, agent bulk (FIX-77 to 81).** Olive: issue k makes TR→BL at D7 22:0k and BL→RD at D7 22:0(5+k). Each issue has "[ops] Cy: sorting the ops intake queue" by Olive at D7 22:05, at most 5 minutes from both its events. All 10 are Ops agent actions: 10 changes by one actor (Ops) in 9 minutes, a **bulk event of class agent**. All five are `bulk_touched`.
- **B2, split below the line (FIX-82 to 87).** Olive: issue j makes TR→BL at D8 02:0j and BL→RD at D8 02:0(4+j), 12 changes in 9 minutes. FIX-82 and 83 have "[build] Ada: taking these into the build backlog" at D8 02:05, so their 4 changes are Build agent actions. The other 8 stay owner. Neither reaches 10: **no bulk event**. Under v1.2 all six would be bulk-touched.
- Base: the D8 15:00–15:09 sweep (FIX-12, 26, 29, 36, 40) is still an **owner** bulk event. Cy's 9-change near miss (FIX-41 to 43) is unchanged.
- No seat account has a state change within 10 minutes of B1 or B2, so the result is the same whether the reassigned actor is the lane or the seat.

Bulk events: owner 1, agent 1. `bulk_touched` = FIX-12, 26, 29, 36, 40, 77, 78, 79, 80, 81. None of these is in a Q or F cohort except Q9's denominator.

## 7. Recomputed values (how)

- **Cohorts.** Completed: 26 + 22 (FIX-46 to 63 and 66 to 69) = **48**. FIX-64 and 65 were done on D1, outside the window. Done-entry 27 + 22 = **49**. Non-standing 87 − 2 = **85**. Touched: 42 + 40 (every new issue but the pre-window FIX-64 and 65) = **82**. Mature lists and the Q1 cohort are unchanged.
- **F2.** New cycle hours: 21 issues at 2.0, FIX-56 at 25.0. With the 25 base values, n = 47, sorted: 1, 2 (×21), 3, 3, 3, 4.5, 5.25, 5.5, 6, 6.25, 6.75, 6.75, 7, 7, 9.5, 11, 12, 13.5, 14, 17, 19, 19, 23, 25, 28, 51, 78. Median h = 23: x[23] = **3.0**. p75 h = 34.5: 9.5 + 0.5 × 1.5 = **10.25**. p90 h = 41.4: 19 + 0.4 × 4 = **20.6**. No-active share 1/48 = **0.0208**.
- **K1.** In-window, deduped, non-merge: 29 base + 14 Q8 commits (`52b` is after window end) + 17 K4 commits (`64a`, `65a` are pre-window) = **60**. With an ID: 27 + 14 (`49b` by its body) + 11 (the six `a?a?` commits have none) = **52**. 52/60 = **0.8667**. On main 51/59 = **0.8644**. Off main (`30a`) 1/1.
- **K2.** 16 new files, each touched only by new commits. Two new pairs: `src/promo.py` (FIX-61 and FIX-62, 24 h) and `src/labels.py` (FIX-47 by `47a` D6 17:00 and FIX-48 by `47b` D6 22:00). Total 7 + 2 = **9**. Files touched only by unlinked commits (`legacy_export.py`, `abtest.py`) have 0 issues.
- **K3.** New sizes (31): 2 ×4, 3 ×4, 4 ×3, 5, 8 ×2, 9, 10 ×4, 11, 12 ×2, 14, 15, 18, 20 ×3, 25, 89, 100. Combined 60, h = 29.5, x[29] = x[30] = 10: **median 10.0** (positions 26 to 31 are all 10). With pre-window and post-window commits too (O2), 65 values and x[32] is still 10. Share above 500 is **0** either way (the seed is 393).
- **Q7** 3/(48 + 3) = **0.0588**. **Q9** 1/82 = **0.0122** each. Without bulk-touched: 1/72 = 0.0139. **C2** 0/48. **C4** 0/82.
- **C5** owner comments on completed issues: FIX-24, 32, 33 and **FIX-58**: 4/48 = **0.0833**.
- **C7.** 20 new comments: Ops 10 (FIX-54 seat account, FIX-70, 72, 75, 76, B1 ×5), Build 5 (FIX-55, 57, 71, 82, 83), Docs 2 (FIX-56, 59), owner 2 (FIX-58, 73), agent_unknown 1 (FIX-60, a RELEASE machine line). Only FIX-60's is a machine line. **64/148 = 0.4324.** Build 3/15 = 0.2, Docs 3/57 = 0.0526, Ops 54/66 = 0.8182, agent_unknown 4/4, owner 0/5, unknown 0/1.

## 8. v1.2 expected values that changed

**Changed by the v1.3 rules on the base data alone:**

| Value | v1.2 | v1.3 | Reason |
|---|---|---|---|
| `per_issue.FIX-19.evidence_at_done` | false | true | M7: proof by another agent lane (Docs on a Build issue) counts |
| `Q6` on the base data | 3/26 = 0.1154 | 4/26 = 0.1538 | the same (the full-snapshot value is below) |
| `K4.list[27b]` | no hand mark | `by_message` true, `hand_revert` true | M8: 27b also meets the hand-revert test (5 of 27a's 5 lines, 5 h) |

Q8, bulk events, C5 and F4w are unchanged on the base data: FIX-28's late commit is led by FIX-28, and no base Olive event has a same-issue prefixed Olive comment within 10 minutes.

**Changed by the new scenario data** (full-snapshot values in `expected_v13.json`):

| Value | v1.2 | v1.3 |
|---|---|---|
| `cohorts.completed` / `completed_code_issues` / `done_entry` | 26 / 20 / 27 | 48 / 35 / 49 |
| `cohorts.non_standing_issues` / `touched` | 43 / 42 | 85 / 82 |
| `cohorts.completed_list` | 26 issues | + FIX-46 to 63, 66 to 69 |
| `bulk_touched` | FIX-12, 26, 29, 36, 40 | + FIX-77 to 81 |
| `Q6` | 3/26 = 0.1154 | 7/48 = 0.1458 |
| `Q7` | 3/29 = 0.1034 | 3/51 = 0.0588 |
| `Q8` | 1/20 = 0.05 | 6/35 = 0.1714 |
| `Q9` abandoned, de_start | 1/42 = 0.0238 | 1/82 = 0.0122 |
| `C2` denominators | 26 | 48 |
| `C4` | 0/42 | 0/82 |
| `C5` | 3/26 = 0.1154 | 4/48 = 0.0833 (+FIX-58) |
| `C7` | 63/128 = 0.4922 | 64/148 = 0.4324 |
| `C7` Build / Docs / Ops | 3/10 = 0.3 / 3/55 = 0.0545 / 54/56 = 0.9643 | 3/15 = 0.2 / 3/57 = 0.0526 / 54/66 = 0.8182 |
| `C7` agent_unknown / owner | 3/3 / 0/3 | 4/4 / 0/5 |
| `F2` n, median, p75, p90 | 25, 7.0, 17.0, 26.0 | 47, 3.0, 10.25, 20.6 |
| `F2.no_active_share` | 1/26 = 0.0385 | 1/48 = 0.0208 |
| `K1` | 27/29 = 0.931 | 52/60 = 0.8667 |
| `K1.on_main` | 26/28 = 0.9286 | 51/59 = 0.8644 |
| `K2.total_retouch_pairs` | 7 | 9 (16 files added) |
| `K3.median_lines` | 15.0 | 10.0 |
| `K4.count` | 1 | 5 |
| `comment_authors`, `per_issue` | 18 comments, 45 issues | + 20 comments, + 42 issues |

**Unchanged:** C1, C6, E5, E6, F4w, F5, F8, Q1, Q2, Q3, Q4, Q5, commit_dedupe, standing, timelines, K3 per_code_issue and share above 500, K2 base files.

**New keys:** `owner_account_split`, `bulk_events`, `Q6.scenarios`, `Q6.calibration`, `Q8.not_counted`, `K4.hand_test` and its counts, `Q9.without_bulk_touched`, `K3.n_commits`, and `alt_*` values for each ambiguity below.

## 9. Ambiguities in the v1.3 wording, and the reading used

| # | Rule | Ambiguity | Reading used | Alternative in expected_v13.json |
|---|---|---|---|---|
| V1 | Q8, M5 | "subject's first issue ID" vs. "led by the issue's own ID" (section 15). Is an ID that is first but not at the start of the subject ("Tidy …, see FIX-53") leading? | Literal: the first `id_regex` match anywhere in the subject. FIX-53 counts | `Q8.alt_if_id_must_lead_the_subject`: 5/35 = 0.1429 |
| V2 | Q6, M7 | "between 24 h before and 2 h after". Rule 1 says windows are half-open, but also that "within N hours" is at most N | Half-open `[c − 24 h, c + 2 h)`. FIX-56 (−24 h) counts, FIX-59 (+2 h) doesn't | `Q6.alt_if_2h_after_is_inclusive`: 8/48 = 0.1667 |
| V3 | Q6, M7 | "by any agent lane": does `agent_unknown` count? Does a seat account count? | A lane is needed: a prefix or `user_seats` lane. agent_unknown (FIX-60) doesn't count. The seat account (FIX-54) does | none |
| V4 | Q6 calibration | Pool for the 15 extra issues: completed cohort or mature completed (7.1), and minus the control cases? | Counts given for both pools. The draw itself isn't fixed | `Q6.calibration` |
| V5 | K4, M8 | Are deleted lines and P's added lines summed over all files of R and P, or per file? | Summed over the commit (non-ignored files). Every scenario is single-file, so both readings agree. Not discriminated | none |
| V6 | K4, M8 | "made within the previous 7 days": which time, and is exactly 7 days in? | `author_at` (4.1), at most 168 h (rule 1). Commit time = author time on every new commit | none |
| V7 | K4, M8 | "mark hand reverts": is a `Revert` commit that also meets the hand test (27b) marked? | Yes, both flags. Count is per commit, so 27b counts once | `K4.alt_if_message_reverts_are_not_also_marked_hand`: 3 marked |
| V8 | K4, M8 | Is P limited to the window? | No. P may be pre-window (`64a`, D1). Only R must be a window commit on main | none |
| V9 | Split, M8 | After reassignment, who is the bulk "actor": the lane, the seat or the account? | The lane. No seat account changes a state within 10 minutes of B1 or B2, so lane and seat agree. Not discriminated | none |
| V10 | Bulk, M8 | Does an agent bulk event (B1) mark its issues `bulk_touched`? | Yes: 4.3 defines bulk by actor, and the split only changes the actor | `bulk_events.alt_if_agent_bulk_events_do_not_mark_bulk_touched` |
| V11 | Split, M8 | "Report how many events were reassigned": in the window, or all? Does "history event" include non-state events? | 16 either way. Owner actions 26 in the window, 27 to as_of. Every Olive event here is a state change, so non-state events aren't tested | both in `owner_account_split` |
| V12 | C5, M8 | 4.4 says C5 uses the split, but C5's text counts only `owner` comments, which the split doesn't touch | C5's text: owner comments only (4/48) | `C5.alt_if_owner_actions_count_as_touches`: 7/48 = 0.1458 (8/48 with FIX-6's post-window action) |
| V13 | F4w, M8 | How the split enters the owner-review test (only comments are named) | Not tested: the only Olive event in a review interval is FIX-31's, which has the Approval label. F4w is the same under every reading | none |

**Other notes.** K2: `47b` links FIX-47 and FIX-48, but the labels.py pair holds either way, since FIX-47 also touched the file through `47a`. O1 to O5 from the v1.2 SCENARIOS.md still apply as written there. The C1 and C6 lines and the stages they read are unchanged: no new issue is in a lane's Ready, Review or Blocked stage at any IDLE line.

## 10. Not tested here

- Per-file vs per-commit sums for hand reverts (V5), lane vs seat as the reassigned actor (V9), non-state history events in the split (V11), F4w under the split (V13).
- A hand revert of a commit off main, a provenance row with an `error`, or a multi-parent R. The extractor never writes those rows.
