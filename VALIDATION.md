# Validation record

Assay for Agents doesn't ask you to trust its judges. It tests them on every run and reports the score beside the verdict. This file collects those scores from real runs, so you can see how the checks behave before you rely on them.

Each row gives the method version, the run, and the count with its sample size (n). The runs are from the first real team, described in the [case study](docs/case-study.md). Every figure here is in [evidence/first-team/results.json](evidence/first-team/results.json), with the snapshot fingerprints beside it. As other teams run it, add their rows. Don't replace old ones.

## 1. The code is checked before it touches real data

| Check | What it proves | Result | Runs |
|---|---|---|---|
| Base and current measures against hand-derived known answers (`tests/fixture_v13/`) | The counting code does what METHOD.md says | 1,782 of 1,782 | every run since v1.3 |
| Proxy measures against known answers (`tests/fixture_dd/`) | The confirmed-outcome measures are coded right | 325 of 325 | every run since v1.3 |
| Two measurement runs on the same snapshot | Nothing random leaks into the counts | byte-identical | every run |
| Every number in the report traced to a source file (`report_check.json`) | The report says what the data says | 142 checked: 127 matched, 15 explained in the allow list, 0 unmatched | run 3 |
| The whole review stage run offline on a stand-in model | The review pipeline runs end to end, with no cost | 54 of 54 checks (0.3.2) | v0.2 and later |

The known answers were built by an agent that never saw real data, working from the method's text alone. Nobody edits a fixture to make the code pass. Ambiguous wording is settled in [docs/rulings.md](docs/rulings.md) first.

## 2. The judges are tested on known failures

| Check | What it proves | v1.2, run 1 | v1.3, run 2a | v1.4, run 3 |
|---|---|---|---|---|
| Case reviewers catch planted known failures | The broad case review can see real failures | 0 of 5 | 0 of 5 | **5 of 5** |
| ...and rate them serious | Severity is calibrated | 0 of 5 | 0 of 5 | 3 of 5 |
| Deep-dive reviewers on planted test cases | The rework, escape and idling reviews can be trusted | 9 of 9 (deep-dive) | 9 of 9 | 9 of 9 |

The jump from 0 to 5 came from one fix. Case files used to stop at "done", so the reviewers never saw the later bug or revert. In v1.4, every case file has a "what happened after done" section. The two reopens still rated minor were small same-day second passes, so minor fits them. See the [case study](docs/case-study.md#the-judges-failed-their-own-trust-check-twice).

**How a catch is scored (v1.4).** A planted case counts as caught when two things hold:
- the review's verdict is not "clean"
- a separate, narrow model check confirms that the review names the known failure in its own words

Severity is reported as a second number, with no gate.

## 3. Two judges, and how often they agree

| Where a second model codes the same cases | Rule | Run 1 | Run 2a | Run 3 |
|---|---|---|---|---|
| Real early stops (idling with work waiting) | 14 of 20 to read Supported | 7 of 10 (deep-dive) | 5 of 10, so Inconclusive | 14 of 20 (12 of 18 counting one repeated item once) |
| Confirmed escaped bugs | reported | 19 of 20 (deep-dive) | 17 of 20 | 18 of 20 |
| Real rework | reported | 8 of 10 (deep-dive) | 8 of 10 | 9 of 10 |
| Broad case review, binary verdict | reported (Cohen's kappa) | 1.00 | 0.83 | 0.58 |
| Broad case review, trouble found by each judge | reported | 3 of 20 vs 3 of 20 | 4 of 20 vs 3 of 20 | 6 of 20 vs 3 of 20 |

Runs 1 and 2a paired two models from one family, a large one and a mid-size one. Run 3 paired a newer, stricter model with the earlier large one. The stricter model found trouble in twice as many cases, and agreement fell. The verdict didn't move, because code computes it. The case findings did. So the method advises keeping the reviewer model fixed across runs you want to compare. Since v0.2 it also recommends a second judge from a different model family.

## 4. The checks on a single measure

| Check | Result | Run |
|---|---|---|
| "Done means shown" proof detector: when it says proof, is it right? (precision) | 1.00 | run 2a |
| ...and does it find real proof? (recall) | 0.89 | run 2a |
| Control cases coded trouble in the end, after a prosecutor argued that clean or minor ones were real failures | 2 of 25 (8%) | run 2a and run 3 |

## 5. Skeptics

Every finding from the case review goes to a skeptic. In run 3, all seven findings came back weakened, so all seven were reported as low confidence. One example: a pattern of early stops turned out to rest partly on near-duplicate cases of one waiting item.

## How to add a row

After a run, copy the numbers from your run's `verdict.json`, `verdict_dd.json`, `stage3.json` and `report_check.json`. Add the method version and the tool version. If a check fails, add the row anyway, and add the failure to [LIMITATIONS.md](LIMITATIONS.md).
