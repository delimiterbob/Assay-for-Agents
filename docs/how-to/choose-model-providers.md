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
| `openrouter` | Tested live (Dec 2026) in sync and batch mode with Anthropic, OpenAI and Google models on the fixture team | `OPENROUTER_API_KEY` | none: its REST API through Python's standard library |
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

**OpenRouter.** A judge on OpenRouter names a model by its OpenRouter ID, `<author>/<slug>`, and can add four options: `mode` (`"batch"`, the default, or `"sync"`), `zdr` (default `false`), `data_collection` (default `"deny"`) and `reasoning` (default `{"effort": "high"}`). For example:

```json
"review_models": {
  "primary": {"provider": "openrouter", "model": "anthropic/claude-opus-5.5"},
  "second": {"provider": "openrouter", "model": "openai/gpt-6.2-astra", "mode": "batch"}
}
```

These IDs are examples. Check every ID against OpenRouter's live model list before a run; the dry run stops if a model is not there. The run manifest records each judge's provider, model and options, including the reasoning option in effect.

**The reasoning option.** `reasoning` is either `{"effort": "<level>"}`, with a level of `max`, `xhigh`, `high`, `medium`, `low`, `minimal` or `none`, or `{"max_tokens": N}`. Give exactly one of the two keys. `max_tokens` must be at least 1024 and below the request's output limit (32,000 tokens for most requests), or the run stops before anything is sent. A judge that doesn't set it sends `{"effort": "high"}`, the same bytes as before.

Effort is a share of the output limit (high is about 80%, per OpenRouter's docs), and some models spend all of it. In the live test on Dec 7, 2026, `google/gemini-4-carbon` at effort high and a 32,000-token limit used 31,997 reasoning tokens in 4 of 6 requests. Each ended incomplete with no answer and was still billed, about $0.65. For models that take a token budget (Gemini and Anthropic models), set `"reasoning": {"max_tokens": 16000}`, which leaves room for the answer. The model treats the cap as a target, not a hard limit. In a later test Gemini once used 23,945 reasoning tokens against it, and still finished inside the 32,000-token output limit:

```json
"second": {"provider": "openrouter", "model": "google/gemini-4-carbon", "reasoning": {"max_tokens": 16000}}
```

OpenAI models take effort only. A cut-off is still logged as a problem and is never answered by another model.

**How the OpenRouter adapter works.** It calls OpenRouter's documented REST API (`https://openrouter.ai/api/v1`) through Python's standard library, because the OpenAI SDK cannot send OpenRouter's batch body. Each request is a Responses API body built as for OpenAI (strict `json_schema` output, the judge's `reasoning` (effort "high" by default), `max_output_tokens`), plus a `provider` block with `require_parameters: true` and `data_collection: "deny"` (and `zdr: true` when asked). There is never a `models` array, so OpenRouter never falls back to another model, and an answer from any model other than the one asked for (or that ID with a date suffix) is logged as an error (`model_mismatch`) and not used. Some providers behind OpenRouter treat the schema only as a hint, so each answer is also checked against the schema in code, and an answer off the schema is logged as a problem.
- In batch mode, one batch per model goes to `POST /batches` on `/v1/responses` with a 24-hour window; poll and collect follow it, reading the results page by page. A 402 at submit stops the run and names the limit that was hit.
- In sync mode, `send` sends the requests one at a time in the foreground, retrying a rate limit or an overloaded provider up to 4 times, and keeps the answers in `stage3/openrouter_sync/`; `poll` and `collect` then work as for a batch. Sync mode pays the full price.
- OpenRouter has no token-counting endpoint, so the dry run estimates input tokens at 4 characters per token plus 15%, marked "estimated".
- Prices: a model listed in `assay/prices.json` uses that row. Otherwise the dry run reads OpenRouter's model list once (no key needed), takes the model's list price, and saves it to `stage3/openrouter_prices.json` for the later steps. The batch price comes from the list's `<model>:batch` entry: in the live test each batch cost exactly half the list price, and the row's `batch_discount` is the batch price over the list price (0.5). A model with no `:batch` entry keeps a multiplier of 1.0, so its estimate errs high, and its row says so. A judge in batch mode is priced at the batch rate, and a judge in sync mode at the full list price. A model that is missing, priced `-1` (a router) or priced 0 without `:free` stops the run.
- Before `send --go`, the adapter reads the key's remaining limit (`GET /key`). If the key has a limit below the phase's OpenRouter estimate, it stops and reports both numbers. The remaining limit, never the key, is kept in the batch record.
- The cost log keeps OpenRouter's own reported cost beside the cost computed from usage. The computed cost counts output tokens once: OpenRouter's output count already includes the reasoning tokens. A sync answer reports its own cost. A batch reports its cost only on the batch object, so `collect` reads it once and shares it across the batch's answers by each answer's list-price cost, marked `reported_cost_basis: "batch total, shared by tokens"`. The run total uses the reported cost when every row has one, else the computed cost, and the manifest says which. The spend cap uses the higher of the two on each row.
- In the live test, OpenRouter's reported cost for an OpenAI model ran 0 to 9% above its list price, for reasons not known. The reported cost is the authority.

The live test on Dec 7, 2026 settled several details the docs left open; each is marked "confirmed live 2026-12-07" in `assay/providers/openrouter_provider.py`, and the rest stay marked "unverified". `tests/run_offline_openrouter.py` tests the adapter against a simulated OpenRouter that answers in the shapes seen live, with no network and no key.

**Privacy on OpenRouter.** An OpenRouter batch keeps the prompts for 30 days and cannot use zero data retention, so batch mode with `zdr: true` stops the run. For sensitive team data, use `"mode": "sync", "zdr": true`, at the full price. The case files hold the team's work records, so choose this before the first send.

**How the OpenAI adapter works.** It writes the requests as a JSONL file for the Batch API on `/v1/responses`, uploads it, and creates a batch with a 24-hour window, one model per batch. Each request asks for strict structured output (`text.format` json_schema with `strict: true`; schemas are converted to strict form, and any keyword strict mode does not allow stops the run), `reasoning.effort` "high" and `max_output_tokens`. The dry run counts tokens with the input-token count endpoint, and falls back to an estimate of 4 characters per token, marked "estimated", if that call fails. Whether that endpoint is free is not confirmed. A refusal content part or an incomplete response is logged as a problem. Some details are not yet confirmed against the live API; each is marked "unverified" in `assay/providers/openai_provider.py`. Its cost log adds cached and reasoning tokens on top of the input and output counts, so it may overstate the cost, never understate it. OpenAI batches can take up to 24 hours; run the poll step again later (see `--poll-minutes` in [how to run on your team](run-on-your-team.md)).

**Offline runs.** `--provider-override fake` sends every request to the fake provider and keeps the model names, so a whole stage 3 run can go offline. `--fake-answers <file>` replays answers from a JSON file of custom ID to answer. `tests/run_offline_stage3.py` runs build, dryrun, send, poll and collect on the fixture this way; see [tests/offline_stage3.md](../../tests/offline_stage3.md).

**Review order.** For the double-coded cases, `stage3/review_order.json` records, from the seed, which judge counts as reviewing first on each case (half each way), and every review row carries it (METHOD 7.4).
