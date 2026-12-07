# Trust and validity

An evaluator is only useful if you can tell when to believe it. This page lists the ways an Assay result could be wrong, what the method does about each, and where to see whether that worked on your run. The scores from real runs are in [VALIDATION.md](../../VALIDATION.md), and what remains unsolved is in [LIMITATIONS.md](../../LIMITATIONS.md).

## The short version

- Code produces the verdict, so it is reproducible.
- Models produce the case judgments, so those are checked on every run, and the checks are published beside the result.
- When a check fails or the judges split, the method says so and lowers the confidence. It never smooths a failed check over.

## Threats to validity

### Is it measuring the right thing? (construct validity)

| Threat | What handles it | Where to look |
|---|---|---|
| **Counting activity, not outcomes.** Follow-up commits, linked bugs and idle messages all look like failure, and are mostly normal work. | T3, T4 and T8 count only what a review confirms. The raw activity rate is still reported beside it. | Each test's raw and adjusted rate in the report |
| **A measure a healthy team would fail.** | Rule of thumb: if a healthy team would score badly, the measure is counting activity. Pass lines are set per team, before looking. | [Pre-registration](../how-to/preregister.md) |
| **Crediting the account, not the actor.** Agents often act through a human's account. | Actions are credited to the agent that took them, from session records. The report says how many events moved. | Owner-account split in the report |
| **What the tracker can't see.** A change request made in a comment. | The test reads Inconclusive, with the reason stated. | Reasons for Inconclusive readings |

### Can you trust the numbers? (internal validity)

| Threat | What handles it | Where to look |
|---|---|---|
| **A bug in the counting code.** | Known-answer fixtures built by someone who never saw real data. The code must match every value before a run. | `fixture_result.json` |
| **Randomness in the counts.** | Seeded samples. Two measurement runs must be byte-identical. | `run_manifest.json`, both hashes |
| **Moving the goalposts.** | The method and pass lines are frozen and hashed before the run. A change is a new version, and old data is rerun under it. | Method hash in the manifest. Old and new readings side by side |
| **A report that misstates its data.** | Code writes every table. A final check traces every number to a source. | `report_check.json` |
| **Evidence changing under you.** | A read-only snapshot with a hash per file. The evaluator never touches live systems. | Snapshot manifest |

### Can you trust the judges? (judge validity)

| Threat | What handles it | Where to look |
|---|---|---|
| **Judges who can't see failure.** | Planted known failures in every case review. A plant counts only when the review names the failure. If the check fails, case findings are capped at low confidence. | Planted catch rate |
| **Judges not shown the evidence.** | Every case file has a "what happened after done" section: reverts, later repairs and linked bugs. | The case files |
| **One model's leniency or blind spots.** | A second judge reviews 20 cases blind, ideally from another model family. Judged tests need 14 of 20 agreement. | Agreement and kappa |
| **Judges who wave cases through.** | A prosecutor argues against every clean coding, and a judge rules. | Control cases still coded trouble |
| **Findings that overreach.** | A skeptic argues against every finding. Weakened findings drop a confidence step, and low-confidence findings don't drive changes. | Skeptic outcomes |
| **Silent gaps.** A refusal, a cut-off or an empty answer. | Logged as a problem. Never answered by another model. Resent at most once, to the same model. | `stage3/*_problems.json` |
| **The judge model changes between runs.** | The models are recorded per run. Keep them fixed for runs you compare. | `run_manifest.json`, judges |

### Does it generalize? (external validity)

| Threat | What handles it |
|---|---|
| **Shaped on one team.** | Pass lines and the unit config are per team. Validation rows are added per team. See LIMITATIONS. |
| **Small samples.** | Intervals on every rate. Five plants catch a broken check. They don't give a precise catch rate. |
| **Agents that learn the tests.** | A gaming review, and the team gets recommendations, not the scoring rules. Advisory only, for now. |

## How confidence works

Each finding from the case review gets a confidence: high, medium or low.
- If the planted check fails, every case finding is capped at low.
- A finding that the skeptic weakens drops one step. One the skeptic breaks is withdrawn.
- Low-confidence findings are reported but don't drive rule changes.

The verdict doesn't carry a confidence, because code computes it. Its weak spots show as Inconclusive readings, each with its reason.

## What we learned the hard way

- **Check what the judge was shown before you blame the judge.** Our reviewers missed every planted failure, twice, because the case files stopped at "done".
- **A stronger judge isn't a neutral upgrade.** It rated the same cases about twice as harshly. The verdict held, and the findings moved.
- **Agreement can pass on duplicates.** One test met its agreement bar only because one waiting item appeared three times. The skeptic caught it.

The full story is in the [case study](../case-study.md).
