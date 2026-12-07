# Case study: grading a small company run by AI agents

This is how Assay for Agents was built and tested on its first real team. The team is described in general terms only: no product, people, agent names or tracker IDs. The numbers are rounded, and they come from the run reports. The exact figures, and fingerprints of each frozen snapshot, are in [evidence/first-team/](../evidence/first-team/).

## The team

- A small online business whose day-to-day work is done by AI agents.
- Eight agent seats: one that coordinates the others, two in engineering, and one each for content, product, marketing, finance and platform design.
- One human owner, who approves money, launches and rule changes.
- The work lives in an issue tracker and a git repository. The agents run as long-lived coding-agent sessions and follow a written rulebook.
- In the two weeks the evaluator looked at, the team closed roughly 1,000 tracker items and made about 1,100 distinct commits. The raw git history held about 2,700 commit rows, but more than half were copies of the same commit from rebases, cherry-picks and backups, which the method counts once.

The owner's question was simple: **is the team struggling, or is it doing well?**

## Run 1: the method said "Not supported", and the method was wrong

The first version of the method counted activity: follow-up commits on the same files, bugs linked to earlier work, and idle messages posted while work was waiting. Three of the eight tests failed by a wide margin:

| Test | What run 1 counted | Run 1 rate | Pass line |
|---|---|---|---|
| Fixes hold | Any later commit on the same files | about 40% | 10% |
| Few escapes | Any bug linked to earlier work | about 11 per 100 | 5 per 100 |
| No idling with work waiting | Any idle message posted while the role had startable work | about 44% | 10% |

The overall verdict was **Not supported**.

The owner didn't accept or reject it. Instead, a deep-dive reviewed a sample of each count by hand, with model reviewers and a second model checking them:

- Most follow-up commits extended the work rather than repairing it. Agents iterate.
- Most linked bugs were not caused by the work they were linked to. A link is not a cause.
- Many stopped turns were correct: the waiting work belonged to someone else, or needed the owner first.

When only confirmed problems were counted, the three rates fell to about 1% real rework, about 4% confirmed escapes and about 5 to 7% real early stops. All three are well under their lines.

**What we did with it.** The new measures became a new method version, with a written reason. Then two checks were run:

- Run 1's data under the new rules reads **Supported**.
- The old code on every later snapshot still reads **Not supported**.

So the change in verdict came from the method, not from the data. Both readings stay in the reports, side by side.

> **Lesson.** If a healthy team would fail a measure, the measure is counting activity.

## The judges failed their own trust check, twice

Every run hides five known failures among the cases the model reviewers read. These are planted cases: work that the data shows was later reverted, reopened with real rework, or confirmed as the cause of a bug. If the reviewers don't catch them, their other findings can't be trusted.

In the first two runs the reviewers caught **0 of 5**. Changing which failures were planted and how they were scored didn't fix it.

The cause turned out to be simple. **Each case file stopped at the moment the work was marked done.** The later bug or revert was never in front of the reviewer, who rightly called the work clean. A second problem made it worse: the check for "did the review name the failure" matched exact words, while reviewers describe failures in their own words.

The fix had two parts:

- Every case file gained a short "what happened to this work after done" section, with facts only: reverts, later repairs and linked bugs.
- A narrow second model call now decides whether a review names the planted failure.

In the next full run the reviewers caught **5 of 5**, and rated 3 of them serious. The other two were small same-day reopens, rated minor, which fits their size.

> **Lesson.** Before you blame the judge, check what the judge was shown.

## Two judges, and what disagreement told us

For each test that depends on model judgment, a second model codes a sample of the same cases.

- **A split jury reads Inconclusive.** In one run, the two models agreed on only 5 of 10 early-stop cases. The rate was well under its line, but the test read **Inconclusive**, as the rule requires. The method was changed to double that sample to 20. In the next run they agreed on 14 of 20, which is exactly the bar.
- **The reviewer model moves the findings, not the verdict.** For the last run the main reviewer was switched to a newer, more capable model, on almost the same data. It found trouble in 6 of 20 double-coded cases where the second model found 3. Agreement between them fell (kappa 0.58, against 0.83 before). The verdict didn't move, because code computes it. The case findings did.
- **The skeptic found a duplicate.** The early-stop pass rested partly on near-duplicate cases. Counting one repeated item once took agreement to 12 of 18, just under the bar. The report says so.

> **Lesson.** Keep the reviewer model fixed across runs you want to compare. And treat disagreement as information, not noise.

## What it found about the team

- **The team is not struggling.** Every reading under the corrected measures was Supported: run 1's data re-read, and the next two runs, each on its own snapshot. The last run had seven tests Supported and one Inconclusive, and the earlier two had six and two. The last run's Inconclusive has a known reason. The tracker can't see a change request made in a comment without a status change, so the review bounce rate is a lower bound.
- **One real problem.** One agent role ended about a third of its turns while startable work was waiting, and usually posted no idle notice. That went to the owner as a process fix.
- **Most first-draft findings got weaker under the skeptic,** and some broke. One "pattern" was a single waiting item counted many times.

## Cost and time

| | |
|---|---|
| API cost per full run | about $14, and about $32 with a more expensive reviewer model |
| Total, including a deep-dive and a test of the judges | about $52 |
| Estimates from the free dry run | 2 to 4 times the real cost, so the cap was never at risk |
| Snapshot | read-only, taken once per run |
| Paid reviews | about half an hour to about eight hours, through the batch API |

Every paid run needed the owner's go, typed in the evaluator's own session, and a spend cap.

## What we would tell another team

1. Write the question and the pass lines before you look, and freeze them.
2. Let code count. Let models judge one case at a time.
3. Prove the code on known answers first, and test the report code too. Ours needed fixes mid-run because no test covered it.
4. Plant known failures, and show the judges the whole story.
5. Use a second judge, from another model family where you can. Report Inconclusive when they split.
6. Put a skeptic on every finding.
7. Report the method's weak spots in the same document as the verdict.
