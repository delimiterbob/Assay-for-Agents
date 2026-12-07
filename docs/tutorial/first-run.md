# Tutorial: your first run

In about ten minutes you'll run Assay for Agents end to end on an invented team, called `FIX`, with no API key and no cost. You'll see the two things the tool insists on before it trusts any result:
- the counting code must match known answers
- the model-review stage must build, price and check every request before anything is sent

You need Python 3.10 or later and git. Nothing else to install.

## 1. Get the code

```bash
git clone https://github.com/delimiterbob/Assay-for-Agents.git
cd Assay-for-Agents
```

Run Python with `-E -s`, as below, so that stray environment settings and user packages can't change a result.

## 2. Prove the counting code

The invented team lives in `tests/fixture_v13/`. It is a small, literal snapshot of a tracker, commits and agent sessions, plus `expected_v13.json`. That file holds the value every measure *should* produce, worked out by hand from the method's text by someone who never saw real data.

```bash
python -E -s assay/fixture_check_v13.py . ../assay-out/fixture.json ../assay-out/scratch
```

Expected last line:

```
checked 1782 failed 0 annotations 32
```

1,782 values matched, and none failed. The 32 annotations are values the fixture records for context but doesn't compare.

Open `../assay-out/fixture.json` to see each expected value beside the computed one. On a real run this check comes first. If one value fails, the run stops there.

The confirmed-outcome measures have their own fixture:

```bash
python -E -s assay/fixture_check_dd_v13.py . ../assay-out/fixture_dd.json
```

```
dd total 325 of 325 pass (base 283/283, extra 42/42); leaves 770, annotations 24, unchecked 0
```

## 3. Run the review stage offline

On a real run, language models review sampled cases. Here a stand-in "fake" model answers instead, so the whole pipeline runs with no network:

```bash
python -E -s tests/run_offline_stage3.py --out ../assay-out/offline
```

It takes a few seconds and runs 48 checks. The last line is `all checks passed`.

## 4. Look at what it made

Everything is in `../assay-out/offline/run/`.

**A case file** (`cases/FIX-13.md`). This is what a reviewer reads: one item's timeline, linked commits and what happened after it was marked done. No message text from agents' private sessions, no secrets.

```markdown
# Case FIX-13: Price rounding
...
## 2. Timeline (state changes, label changes and comments, in time order)
- 2026-01-05T05:30:00Z history by Ada (FIX Build): state Triage -> In Progress
- 2026-01-05T09:30:00Z comment by Ada (Build): "[build] Ada: Shipped in 13b5e7c0aa, tests pass."
- 2026-01-05T10:00:00Z history by Cy (FIX Ops): state In Review -> Done
```

**The dry run** (`stage3/dry_run.json`). Before anything is sent, every request is built and priced:

| Field | Value here | Meaning |
|---|---|---|
| `requests` | 14 | Review requests in this phase |
| `input_tokens` | 24,026 | Counted (or estimated) before sending |
| `est_usd` / `est_usd_with_worst_case` | 0.0 | Cost now, and a worst-case bound for the later phases. 0 because the fake model is free |
| `cap_usd` | 25.0 | The run's spend cap |
| `decision` | `send` | Under the cap. Over it, the run stops here |

**The problems log** (`stage3/main_problems.json`). The fake model was told to refuse one request, `cal-02`. A refusal is logged and its cases stay unanswered. **No other model is ever asked to fill the gap.**

```json
[{"custom_id": "cal-02", "problem": "refusal", "all_cases": ["FIX-16", "FIX-32", "FIX-54", "FIX-62", "FIX-63"]}]
```

**The review order** (`stage3/review_order.json`). Six cases are reviewed twice, by the primary judge and by a second judge on a different model. A seeded draw records which judge counts as first on each case: three each way.

**The answers.** The raw reviews are in `stage3/raw/`. The prosecutions and judgments are in `stage3/adv/`: a prosecutor argues that each clean-coded control case was really trouble, and a judge decides. The deep-dive reviews, second-model codes and skeptic results are in `review_dd.jsonl`.

## 5. What you just saw

- The code proved itself on known answers before doing anything else.
- Every model request was built and priced before sending, against a cap.
- A refusal was logged, not papered over.
- Two judges reviewed the same cases blind.
- A prosecutor challenged cases coded clean.

On a real team, the same steps run on a snapshot of your tracker, git history and session logs, with a real model and your go.

## Next

- [Run it on your team](../how-to/run-on-your-team.md)
- [How it works](../explanation/how-it-works.md)
- [Trust and validity](../explanation/trust-and-validity.md)
