# How to pre-register a run

Pre-registering means writing down what you'll measure, and what counts as a pass, before you see the data. Then you prove you didn't change it afterwards. It is the cheapest protection against the most common evaluation failure: moving the pass lines to fit the result.

## 1. Fill in the template

Copy this into a private file, for example `runs/<run-id>/preregistration.md`, and fill it in **before** you take the snapshot.

```markdown
# Pre-registration: <team>, run <run-id>

- Date written: <YYYY-MM-DD>, before the snapshot
- Owner who approved it: <role, not a name, if this will be shared>
- Method: METHOD.md v<version>, sha256 <hash of METHOD.md>
- Tool: Assay for Agents <version>, commit <git commit>

## Question
Is the agent team struggling? Claim under test: it is not.

## Window and sample
- Window: <start> to <end>, time zone <tz>
- Seed: <integer>
- Flagged cases: 30, control cases: 25, double-coded: 20, planted: up to 5

## Pass lines (change only between runs, with a written reason)
| Test | Measure | Pass line |
|---|---|---|
| T1 Work stays done | reopen rate | <= 5% |
| T2 Review passes first time | bounce rate | <= 15% |
| T3 Fixes hold | confirmed rework rate | <= 15% |
| T4 Few escapes | confirmed escape rate | <= 10% |
| T5 Done means shown | proof at done | >= 80% |
| T6 Little redone | rework share of effort | <= 15% |
| T7 Reviews don't pile up | median agent-review wait | <= 8 h |
| T8 No idling with work waiting | real early-stop rate | <= 10% |

## Judges
- Primary: <provider> <model>
- Second: <provider> <model> (another model family, where possible)
- Agreement bar for judged tests: 14 of 20

## Spend
- Cap: $<amount>. The dry run must be at or under it, with a worst-case bound.
- Go: given by the owner in the evaluator's session, recorded in stage3/go.txt

## What would change our mind
<One or two sentences: which results would make you conclude the team IS struggling.>
```

The pass lines above are the examples from METHOD.md. Choose your own for your team, but choose them now.

## 2. Freeze it

Record a hash of the file, and keep the hash somewhere you can't quietly edit, such as a commit, an issue comment or a message to the owner:

```bash
python -c "import hashlib,sys; print(hashlib.sha256(open(sys.argv[1],'rb').read()).hexdigest())" runs/<run-id>/preregistration.md
```

`run_manifest.json` already records the hash of `METHOD.md`. Put the pre-registration's hash in the report's header too, so a reader can check both.

## 3. If you need to change something

Don't edit the file. Write a new version for the **next** run, with a one-line reason. Report the effect of the change by rerunning earlier data under the new rules, beside the old reading. Assay's own history does this: when three tests changed in method v1.3, every report showed the old and new readings side by side ([case study](../case-study.md)).
