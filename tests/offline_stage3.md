# Offline stage 3 test

`tests/run_offline_stage3.py` runs the whole stage 3 pipeline of `assay/stage3_api.py` on the deep-dive fixture (`tests/fixture_dd/`) with the fake provider. It needs no network, no key and no model SDK, and it costs nothing. Use it after any change to `stage3_api.py` or `assay/providers/`.

## Run it

From the repository root, with a new, empty scratch folder outside the repository:

```
python -E -s tests/run_offline_stage3.py --out <scratch>/offline
python -E -s tests/run_offline_stage3.py --out <scratch>/offline_mixed --mixed
```

- The first run uses the example config's judges (primary `anthropic` `claude-opus-5-5`, second `openai` `gpt-6.2-astra`) and sends everything to the fake provider with `--provider-override fake`. The model names stay, so the main phase goes out as two fake batches, one per model.
- `--mixed` sets fake as primary (`fake-primary`) and fake as second (`fake-second`) in the config itself, with no override. It also makes two batches in the main phase, one per model.

Both must end with `all checks passed` and exit code 0. Each takes a few seconds.

## What it does

1. Copies the fixture snapshot into `<out>/run/snapshot` and writes `<out>/unit.json` from `tests/fixture_dd/units/fixture.json` with the judges above.
2. Builds the case files with `assay/cases.py` and `assay/cases_dd.py` (no planted DD cases, so the DD planted gate is not tested here).
3. For each of the phases `main`, `adv` and `judge`, runs `build`, `dryrun`, `send --go`, `poll` and `collect`.
4. Replays a few answers from `<out>/fake_answers.json`, so every path runs:
   - the first reviews code every case `clean`, so the control cases go to the prosecutor
   - the DD3 primary reviews answer `yes`, so the DD3 skeptic runs
   - every prosecution claims `failure`, so the judge runs
   - `cal-02` is a refusal: it must be logged as a problem and never answered by another model

   Every other request gets a schema-valid placeholder answer, made from the request's schema and custom ID.
5. Checks:
   - every batch ended, with one fake batch per model, and every request sent once
   - the only problem in the main phase is the refusal, and its cases have no answer
   - every dry run is priced at $0 and says send
   - every expected stage 3 output file exists: the requests, dry runs, batch records, raw results, problems and `api_usage.jsonl` of each phase, `review_order.json`, `calibration_judgments.json`, `raw/b*.json` and `raw/s*.json`, `adv/p*.json` and `adv/j*.json`, and `review_dd.jsonl` with primary, second and skeptic rows
   - `review_order.json` covers every double-coded case, half of them `second_first`, and every review row of those cases carries its order and provider
   - `assay/tallies.py collect` and `adv` read the answers without problems

## Using the fake provider by hand

Any stage 3 command takes `--provider-override fake`, and `--fake-answers <file>` with a JSON object of custom ID to answer: a string is the raw answer text, an object is written out as JSON, and `null` stands for a refusal. Sent fake batches are kept in `<run>/stage3/fake_batches/`. A unit config can also name the fake provider directly, for example `"primary": {"provider": "fake", "model": "fake-primary"}`.
