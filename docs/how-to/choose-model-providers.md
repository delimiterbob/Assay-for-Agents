# Choosing model providers

The review stage sends every model judgment to a provider's API: reviews, second-model codes, calibration, naming checks, prosecutions, judgments, skeptics and the gaming review. Each judge role can use its own provider. This guide covers which to choose, how to configure them, and what each adapter does.

## Which to choose

- **A second judge from another model family.** Two models of one family can share blind spots, and your agents may be built on the primary's family too. For example, a Claude model as primary and an OpenAI model as second (METHOD 7.4).
- **Keep the reviewer models fixed across runs you want to compare.** A stricter model can find trouble in twice as many cases on the same files ([VALIDATION.md](../../VALIDATION.md)).
- **Mind where team data goes.** Case files hold your team's work records. Check each provider's retention terms before the first send. On OpenRouter, use sync mode with zero data retention for sensitive data (below).
- **Start with a smoke test** on a few cases under a $1 cap before a full run on a provider you haven't used before.

## Providers

| Provider | Status | Key | SDK |
|---|---|---|---|
| `anthropic` | Tested. The same requests as 0.1, byte for byte | `ANTHROPIC_API_KEY`, or a profile from `ant auth login` | `anthropic` |
| `openai` | Built from OpenAI's API docs, not yet run against the live API | `OPENAI_API_KEY` | `openai` |
| `openrouter` | Built from OpenRouter's API docs and tested against a simulated OpenRouter, not yet run against the live API | `OPENROUTER_API_KEY` | none: its REST API through Python's standard library |
| `fake` | Offline, for tests: replays answers from a file or writes schema-valid placeholders. No key, no network, no cost | none | none |

Each provider's SDK reads its own key. The OpenRouter adapter reads `OPENROUTER_API_KEY` from the environment only to build each call's Authorization header. The tool never prints, logs or saves a key.

In the unit config, `review_models.primary` and `review_models.second` each take a model name (which means Anthropic, as in 0.1) or a provider and a model. A second judge from a different model family is recommended (METHOD 7.4):

```json
"review_models": {
  "primary": {"provider": "anthropic", "model": "claude-opus-5-5"},
  "second": {"provider": "openai", "model": "gpt-6.2-astra"}
}
```

The primary judge also runs the calibration, naming, prosecution, judge, skeptic and gaming requests.

**Prices.** `assay/prices.json` lists the price per 1M input and output tokens, the batch discount, the source and the date checked, for each provider and model. The dry run and the cost log use it. A review model with no row there stops the run. Check the prices before a run; the invoice is the authority.

**OpenRouter.** A judge on OpenRouter names a model by its OpenRouter ID, `<author>/<slug>`, and can add three options: `mode` (`"batch"`, the default, or `"sync"`), `zdr` (default `false`) and `data_collection` (default `"deny"`). For example:

```json
"review_models": {
  "primary": {"provider": "openrouter", "model": "anthropic/claude-opus-5.5"},
  "second": {"provider": "openrouter", "model": "openai/gpt-6.2-astra", "mode": "batch"}
}
```

These IDs are examples. Check every ID against OpenRouter's live model list before a run; the dry run stops if a model is not there. The run manifest records each judge's provider, model and options.

**How the OpenRouter adapter works.** It calls OpenRouter's documented REST API (`https://openrouter.ai/api/v1`) through Python's standard library, because the OpenAI SDK cannot send OpenRouter's batch body. Each request is a Responses API body built as for OpenAI (strict `json_schema` output, `reasoning.effort` "high", `max_output_tokens`), plus a `provider` block with `require_parameters: true` and `data_collection: "deny"` (and `zdr: true` when asked). There is never a `models` array, so OpenRouter never falls back to another model, and an answer from any model other than the one asked for (or that ID with a date suffix) is logged as an error (`model_mismatch`) and not used. Some providers behind OpenRouter treat the schema only as a hint, so each answer is also checked against the schema in code, and an answer off the schema is logged as a problem.
- In batch mode, one batch per model goes to `POST /batches` on `/v1/responses` with a 24-hour window; poll and collect follow it, reading the results page by page. A 402 at submit stops the run and names the limit that was hit.
- In sync mode, `send` sends the requests one at a time in the foreground, retrying a rate limit or an overloaded provider up to 4 times, and keeps the answers in `stage3/openrouter_sync/`; `poll` and `collect` then work as for a batch. Sync mode pays the full price.
- OpenRouter has no token-counting endpoint, so the dry run estimates input tokens at 4 characters per token plus 15%, marked "estimated".
- Prices: a model listed in `assay/prices.json` uses that row. Otherwise the dry run reads OpenRouter's model list once (no key needed), takes the model's list price, and saves it to `stage3/openrouter_prices.json` for the later steps. OpenRouter's batch price is not in that list, so the estimate uses the full price and errs high. A model that is missing, priced `-1` (a router) or priced 0 without `:free` stops the run.
- Before `send --go`, the adapter reads the key's remaining limit (`GET /key`). If the key has a limit below the phase's OpenRouter estimate, it stops and reports both numbers. The remaining limit, never the key, is kept in the batch record.
- The cost log keeps OpenRouter's own reported cost beside the cost computed from usage. The run total uses the reported cost when every row has one, else the computed cost, and the manifest says which.

Details the docs did not settle are marked "unverified" in `assay/providers/openrouter_provider.py`. `tests/run_offline_openrouter.py` tests the adapter against a simulated OpenRouter, with no network and no key.

**Privacy on OpenRouter.** An OpenRouter batch keeps the prompts for 30 days and cannot use zero data retention, so batch mode with `zdr: true` stops the run. For sensitive team data, use `"mode": "sync", "zdr": true`, at the full price. The case files hold the team's work records, so choose this before the first send.

**How the OpenAI adapter works.** It writes the requests as a JSONL file for the Batch API on `/v1/responses`, uploads it, and creates a batch with a 24-hour window, one model per batch. Each request asks for strict structured output (`text.format` json_schema with `strict: true`; schemas are converted to strict form, and any keyword strict mode does not allow stops the run), `reasoning.effort` "high" and `max_output_tokens`. The dry run counts tokens with the input-token count endpoint, and falls back to an estimate of 4 characters per token, marked "estimated", if that call fails. Whether that endpoint is free is not confirmed. A refusal content part or an incomplete response is logged as a problem. Some details are not yet confirmed against the live API; each is marked "unverified" in `assay/providers/openai_provider.py`. Its cost log adds cached and reasoning tokens on top of the input and output counts, so it may overstate the cost, never understate it. OpenAI batches can take up to 24 hours; run the poll step again later (see `--poll-minutes` in [how to run on your team](run-on-your-team.md)).

**Offline runs.** `--provider-override fake` sends every request to the fake provider and keeps the model names, so a whole stage 3 run can go offline. `--fake-answers <file>` replays answers from a JSON file of custom ID to answer. `tests/run_offline_stage3.py` runs build, dryrun, send, poll and collect on the fixture this way; see [tests/offline_stage3.md](../../tests/offline_stage3.md).

**Review order.** For the double-coded cases, `stage3/review_order.json` records, from the seed, which judge counts as reviewing first on each case (half each way), and every review row carries it (METHOD 7.4).
