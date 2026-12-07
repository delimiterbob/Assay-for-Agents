# Principles

*Grading an AI agent team: principles for a work evaluator that holds up when the judges are AI too.* These principles come from building and running an evaluator for a small company whose day-to-day work is done by AI agents. No project data is included.

**The short version.** You can grade an AI agent team the way a careful auditor grades a human team. Freeze the evidence, let code do all the counting, let models judge single cases, and test the judges on known failures before you trust them.

The biggest risk is measuring activity instead of outcomes. In our first run, normal work patterns such as follow-up commits and status messages looked like failure, and the verdict came out wrong. Once the tests measured confirmed problems, the verdict held steady: Supported on run 1's data re-read, and on each of the next two runs, each with its own snapshot.

## Key takeaways

- **Ask one question you could be wrong about,** and set every pass line before you look at the data.
- **Code counts, models judge.** Every rate and verdict comes from deterministic code. Models only judge individual cases.
- **Measure confirmed outcomes, not activity.** Activity counts punish normal iteration.
- **Test the judges.** Hide known failures among the cases and check that the reviewers catch them.
- **Show the judges the whole story,** including what happened to the work after it was marked done.
- **Treat disagreement as information.** When two judges split, the honest reading is Inconclusive.
- **Keep the reviewer model fixed** across runs you want to compare. Changing it moves the findings.

## The question and the tests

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

## How a run works

| 1. Freeze | 2. Count | 3. Judge | 4. Check the judges | 5. Report |
|---|---|---|---|---|
| A read-only snapshot of the tracker, the code history and agent activity, with a hash for every file | Code computes every rate, twice. Both runs must match byte for byte | Models review sampled cases, one case file at a time, with structured answers | Planted failures, a second model and a skeptic for every finding | The verdict, the findings with their confidence, and a check that every number traces to a source file |

## 1. Decide the question and the pass lines before you look

Write the method down, freeze it and record its hash before the first run. Any change becomes a new version with a written reason, and its effect is reported by rerunning old data under the new rules. This stops the quiet drift where pass lines move to fit the result.

## 2. Code counts, models judge

Every count, rate and verdict comes from deterministic code that anyone can rerun. Models are used only where judgment is needed, such as reading a case and deciding whether a later change repaired the earlier work. A model never adds up numbers or picks the verdict. The verdict is then reproducible even when model answers vary.

## 3. Measure confirmed outcomes, not activity

Our first version counted activity: follow-up commits on the same files, bugs linked to earlier work, and idle status messages. All three looked like failure, and all three were mostly normal work. Agents iterate, links aren't causes, and an idle message is often correct. The fixed tests count only what a review confirms: real rework, bugs traced to the work that caused them, and turns that ended while startable work was waiting.

> **Rule of thumb.** If a healthy team would score badly on a measure, the measure is counting activity.

## 4. Freeze the evidence

The operator takes a read-only snapshot and records a hash for every file. The evaluator reads only the snapshot and never touches live systems. Snapshots keep metadata, not content: times, states, token counts and links, never message text or secrets.

## 5. Prove the code on known answers first

Before it touches real data, the evaluation code must match a set of test cases with known answers. A separate agent that never sees the real data builds them. Our code had to match over two thousand expected values before every run. Test the report-building code too, not only the measurement code. Ours needed fixes mid-run because no test covered it.

## 6. Test the judges with planted failures

Hide a handful of known, confirmed failures among the cases and see whether the reviewers catch them. If they don't, the review findings can't be trusted, whatever they say. Plant only material failures: reverts of shipped work, reopens followed by real rework, and bugs confirmed in earlier runs. A change of plan before the work was done is not a failure, and planting one tests nothing.

## 7. Show the judges what happened after "done"

Our planted-failure check scored zero twice. The cause was simple: each case file stopped at the moment the work was marked done, so the later bug or revert was never in front of the reviewer. Adding a short "what happened to this work after done" section fixed it. Facts only: reverts, later repairs and linked bugs. A second, narrow model check now decides whether a review names the planted failure in its own words, instead of matching exact keywords.

> **Result.** After the fix, the reviewers caught every planted failure in a full run, and rated most of them serious. Before it, they caught none.

## 8. Two judges, and a split jury means Inconclusive

For any test that depends on model judgment, a second model codes a sample of the same cases. If the two agree less than a set threshold, the test reads Inconclusive, even when the rate itself is under the pass line. This is the honest answer, and it tells you where the method is weak.

Keep the reviewer model fixed for runs you want to compare. When we switched the main reviewer to a more capable model on nearly unchanged data, it rated the same cases about twice as harshly. The two models also agreed less. The verdict held, because code computes it, but the case findings moved.

## 9. Every finding meets a skeptic

Each finding from the case review goes to a separate skeptic prompt that argues against it. A finding the skeptic weakens stays low confidence, and low-confidence findings don't drive rule changes. In practice, most first-draft findings came back weaker. Some broke entirely, such as a pattern that was really one waiting item counted many times.

## 10. Credit the actor, not the account

Agents often act through a human's account at first. Counting by account then blames the human for the agents' work. Credit each action to the agent that took it, using signed messages or session records, and report how many events were moved.

## 11. Keep the evaluator outside the team

The evaluator runs in its own isolated session with read-only access. It doesn't change the team's rules or work. The team's owner approves any paid model spend, in the evaluator's own session. Before any paid request, the evaluator also runs:

- a free dry run that counts tokens and estimates the worst case
- a spend cap per run
- a batch API, which costs about half
- memory checks
- usage readings before and after

A full run costs tens of dollars, not hundreds.

## Mistakes worth avoiding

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

## How often to run it

| Cadence | What runs | Cost |
|---|---|---|
| **Weekly** | Snapshot and the code-only measures. Trends, no verdict | No model spend |
| **Monthly** | The full method with model reviews and all trust checks | Tens of dollars |
| **On a trigger** | A full run after a major rule change, a new agent, a new agent model, or two weeks after a fix | Tens of dollars |

Use a rolling window, for example the last four weeks, plus a "since the last run" cut. A window that grows forever dilutes every new week.

## Open problems

- **Same-family judges.** When the reviewers come from the same model family as the agents, they may share blind spots. Planted failures and a second model reduce this risk but don't remove it. Since version 0.2 the second judge can come from another family.
- **Gaming.** Agents that know the tests could optimize for them. A gaming review looks for signs of this, but it needs its own trust check.
- **Small samples.** Five planted failures and twenty double-coded cases per run are enough to catch a broken check, not to give a precise rate.
- **What the tracker can't see.** A change request made in a comment, without a status change, is invisible to the counts. Some tests stay Inconclusive for that reason.

## Start small

1. Write the question, the tests and the pass lines. Freeze them.
2. Build a read-only snapshot with hashes.
3. Build test cases with known answers, made by someone who never sees the real data.
4. Code the measures until they match every known answer.
5. Add model review of a small sample, with planted failures and a second model.
6. Report the verdict, the confidence of each finding, and the method's weak spots, in plain words.

> **The point is not a score.** It is a repeatable answer you can trust, from evidence you can rerun, that tells you honestly where it is unsure.
