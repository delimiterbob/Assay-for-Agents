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

## The OpenRouter test

`tests/run_offline_openrouter.py` tests the OpenRouter adapter (`assay/providers/openrouter_provider.py`) with no network and no real key. The adapter sends every call through one transport function; the test replaces it with a simulated OpenRouter that answers in the shapes seen in the live test of Dec 7, 2026, and records each call in memory. A made-up key string is set in the test's own process so the Authorization header can be checked, and is never passed to the steps it runs as subprocesses.

```
python -E -s tests/run_offline_openrouter.py --out <scratch>/offline_openrouter
```

It must end with `all checks passed` and exit code 0. It takes a few seconds.

Part 1 checks the adapter piece by piece:
- the batch body: keys in the order `endpoint`, `model`, `completion_window`, `requests` (in the bytes sent), endpoint `/v1/responses`, the `provider` block, no `models` array, the headers and the timeout
- the judge options: defaults, and `zdr` with batch mode refused
- the `reasoning` option: the default body unchanged byte for byte, effort and `max_tokens` bodies that change only `reasoning`, the effective option recorded for the manifest, and a stop for each bad value (both keys, no key, an unknown key, an unknown effort, `max_tokens` under 1024, not a whole number, or not below `max_output_tokens`)
- the answer check against the schema the request sent: a valid answer passes, a wrong enum value, an extra key, a missing key or a wrong type fails
- results read across two pages with the cursor, then the batch object once; an error object on HTTP 200; `model_mismatch`, and an accepted dated suffix; a refusal, a content filter and a cut-off; a failed response
- a 402 at submit stops with its `limit_source`; a 401 that echoes the key gives a cleaned message
- sync mode: a 429 then success, a transient 402 then success, one request that runs out of its 4 retries, Retry-After honoured, and a 401 that stops further sends
- the price fetch: a good row, a `"-1"` stop, a `"0"` without `:free` stop and a missing-model stop, with the list fetched once and without the key; `:batch` entries giving the batch prices and a multiplier of 0.5, a model with none at 1.0 (and its source says so), input and output ratios that differ (the higher is used), and an unusable `:batch` price
- the cost: output tokens counted once (they already hold the reasoning tokens), cached tokens still added
- a batch in the live shape: its cost read from the batch object and shared by each answer's list-price cost, the shares summing to the batch cost within 1e-6, each row marked `batch total, shared by tokens`; with no cost or a failed batch object, the rows stay null
- the key limit: a stop with both numbers, and the remaining limit recorded

Part 2 runs `main`, `adv` and `judge` in the same process with the primary judge on OpenRouter (batch mode, `anthropic/claude-opus-5.5`, through the simulated OpenRouter) and the second judge on the fake provider, with the same replayed answers as above (`cal-02` is a refusal). It checks that:
- a step before the dry run stops for want of a price; the dry run fetches the model list once and later phases reuse `stage3/openrouter_prices.json`
- a key limit below the estimate stops `send` before anything is sent
- `poll` stops at `--poll-minutes` with the batch running, and a second `poll` finishes it without sending again
- the dry run prices the batch judge at the `:batch` rate, 0.5
- every batch ends, the refusal is the only problem, and `api_usage.jsonl` keeps the reported cost (the rows' shares sum to the batch objects' costs) and the computed cost at the batch rate
- `assay/tallies.py collect` and `adv` read the answers
- a sync judge is priced at the list price and a batch judge at the batch price, and a request's own mode decides when given
- a reasoning `max_tokens` with no room for the answer stops when the run is opened, and `{"max_tokens": 16000}` changes only that judge's requests, and in its bodies only `reasoning`

Last, it searches every output file, everything printed and every error message for the made-up key.

## Using the fake provider by hand

Any stage 3 command takes `--provider-override fake`, and `--fake-answers <file>` with a JSON object of custom ID to answer: a string is the raw answer text, an object is written out as JSON, and `null` stands for a refusal. Sent fake batches are kept in `<run>/stage3/fake_batches/`. A unit config can also name the fake provider directly, for example `"primary": {"provider": "fake", "model": "fake-primary"}`.
