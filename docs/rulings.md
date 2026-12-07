# Rulings

These rulings settle places where the method's wording allowed two readings. Each was found by the builder of a known-answer fixture, who never saw real data, and each was written before the rule it settles was computed on real data. They clarify the rules and change no pass line or window. The code follows them. A report lists them under "Method deviations: none, rulings applied".

Part A covers `METHOD.md` (metrics M5, M7 and M8 as numbered in the fixture notes: `Q8`, `Q6` and `K4` with the owner-account split). Part B covers the proxy measures in `docs/proxy-measures-spec.md`.

## Part A. METHOD.md rulings (V1 to V13)

The fixture `tests/fixture_v13/` lists these as open questions in `SCENARIOS_V13.md`, section 9.

1. **Q8 first ID (V1).** The first `id_regex` match anywhere in the subject, not only at its start. This is the literal rule.
2. **Q6 window (V2).** Half-open, `[completion − 24 h, completion + 2 h)`, by section 4.9 rule 1.
3. **Q6 lane (V3).** The comment's author must resolve to a lane, by prefix or by `user_seats`. `agent_unknown` and `owner` don't count.
4. **Q6 calibration pool (V4).** The 15 extra issues come from the completed cohort, with the 25 control cases left out.
5. **Hand-revert sums (V5).** Summed over the whole commit, non-ignored files only.
6. **Hand-revert time (V6).** Use `author_at`. "Within the previous 7 days" means at most 168 hours, by rule 1.
7. **Double marks (V7).** A `Revert` commit that also meets the hand-revert test carries both marks. It counts once.
8. **P outside the window (V8).** P may be before the window. Only the reverting commit must be a window commit on main.
9. **Bulk actor (V9).** After reassignment, the bulk event's actor is the lane.
10. **Agent bulk events (V10).** These still mark their issues `bulk_touched`. Bulk is defined by actor and time, and the split only names the actor.
11. **Reassigned count (V11).** Count every history event in the window by a `human_users` actor. Report how many were reassigned, and the owner actions left.
12. **C5 (V12).** C5 counts `owner` comments only. The split doesn't change it. Section 4.4 is worded that way.
13. **F4w (V13).** The owner-review test uses labels and `owner` comments. The split doesn't change it.

## Part B. Proxy-measure rulings (S1 to S13)

The fixture `tests/fixture_dd/` gives the readings its builder chose in `SCENARIOS_DD.md`, section 6. The numbers S1 to S13 are this file's own. In the fixture files, `SPEC.md` means `docs/proxy-measures-spec.md`.

1. **C1 instant (S1).** Use the unit config's `rule_changes.C1.at`.
2. **Cap and standing issues (S2).** Standing issues never count toward the in-progress cap (`wip_cap_per_seat`), as METHOD keeps them out of work metrics.
3. **Stop words (S3)** (DD2 class 2, and the words in classes 3 to 5) match whole words, case-insensitive, with `\b` on both sides. Phrases such as `queue empty` match as whole phrases.
4. **Assignee at time t (S4).** Before the first assignee event, use that event's `from_assignee`. State events with empty assignee fields don't change it.
5. **"S posted no CLAIM line" (S5)** means a CLAIM machine line on any issue, by a comment author `user_seats` maps to S.
6. **DD1 baseline (S6).**
   - The unit is the (X, commit) pair.
   - Commits that name no issue are left out, since they can't be called reactive or planned.
   - The ratio is reactive share ÷ planned share.
7. **Hotspot pair counts (S7).** A pair counts for a file when its touch-back includes origin lines in that file.
8. **DD1 family (S8).** DD1 has no parent, child or sibling exclusion. Reactive vs planned does that work.
9. **Counts and shares (S9).**
   - Class counts are given without left-out ends, with the left-out count shown beside them.
   - The share of turns by wake value uses all turn ends in the window.
   - Wake latency uses ends with a startable item that were not left out. A next turn after the window counts.
   - An end with no next turn is reported as "no next turn" and kept out of the medians.
10. **Small second-model samples (S10).** When a review set has fewer cases than the second-model count, the second model codes all of them. Agreement must then be at least 70%. With 0 cases there is no agreement check.
11. **Commit time (S11).**
    - Use `commit_at`, which is what the provenance step's window uses.
    - "Within 72 h" is (done, done + 72 h], which matches METHOD rule 1's "within N hours means at most N".
12. **Bulk flag size (S12)** counts only files outside `ignore_paths` and `secret_paths`.
13. **Fixture limit noted (S13).** The fixture's `turn_ends.csv.gz` covers only the DD2 sessions. That's expected and not an error.
