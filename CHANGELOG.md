# Changelog

All notable changes to Assay for Agents. The tool version and the method version are separate. A method change can move a verdict, so it gets its own version and a written reason in [METHOD.md](METHOD.md).

The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and versions follow [Semantic Versioning](https://semver.org/).

## [Unreleased]

## [0.3.1] - 2026-12-07

Method v1.4, unchanged. Fixes from a live OpenRouter test on the invented fixture team, in sync and batch mode with Anthropic, OpenAI and Google models.

### Added
- Documentation set: tutorial, how-to guides, explanations, case study, validation and limitations records, CONTRIBUTING, SECURITY, AGENTS, CODE_OF_CONDUCT and CITATION.
- GitHub Actions workflow (`.github/workflows/tests.yml`) that runs the known-answer checks, the offline tests and the leak check on every push and pull request, on Python 3.10 and 3.13.
- A per-judge OpenRouter option `reasoning`: `{"effort": "<level>"}` or `{"max_tokens": N}`, exactly one. N must be at least 1024 and below the output limit, or the run stops. The default stays `{"effort": "high"}`, and a judge that doesn't set it sends the same request bodies as 0.3.0. The manifest records the option in effect.
- Batch prices for OpenRouter models, from the model list's `<model>:batch` entries (`batch_input_per_1M`, `batch_output_per_1M`, and `batch_discount` as the batch-to-list ratio). With no `:batch` entry the multiplier stays 1.0, and the price row says so.
- A batch's reported cost: `collect` reads `usage.cost` from the batch object once and shares it across the batch's rows by each row's list-price cost, marked `reported_cost_basis: "batch total, shared by tokens"`.

### Changed
- OpenRouter pricing follows the judge's mode: a sync judge at the full list price, a batch judge at the batch price.

### Fixed
- The OpenRouter computed cost no longer adds reasoning tokens on top of the output tokens, which already include them. It overstated the cost by about 24% in the test.

### Documented
- A model can spend its whole output budget on reasoning at high effort (a Gemini model did in 4 of 6 requests), so the answer is cut off and still billed. `{"max_tokens": 16000}` is recommended for models that support it.
- OpenRouter's reported cost for OpenAI models ran 0 to 9% above list price. The reported cost is the authority.
- The points the live test settled are marked `confirmed live 2026-12-07` in the adapter. The rest stay `unverified`.
- `tests/run_offline_openrouter.py`: 140 checks, with the simulated OpenRouter answering in the shapes seen live.

## [0.3.0] - 2026-12-07

Method v1.4, unchanged.

### Added
- OpenRouter provider (`assay/providers/openrouter_provider.py`). It uses OpenRouter's REST API through the standard library and reads `OPENROUTER_API_KEY`.
- Each judge chooses `mode` (`batch` or `sync`), `zdr` and `data_collection`. Batch mode can't use zero data retention, so that combination stops the run.
- Answers from OpenRouter are checked against the request's schema in code.
- The key's remaining spend limit is checked before sending.
- `--poll-minutes`. Running `poll` again follows the recorded batches without resending.
- `tests/run_offline_openrouter.py`: 95 checks against a simulated OpenRouter.

### Changed
- Error rows that were billed now count toward the run's cost (this also affects OpenAI).

### Not yet verified
- The OpenRouter adapter has not run against the live API. Points the docs leave open are marked `unverified` in the code.

## [0.2.0] - 2026-12-07

Method v1.4, unchanged.

### Added
- Provider layer (`assay/providers/`) with `anthropic`, `openai` and an offline `fake` provider. Each judge role picks its provider in the unit config.
- `assay/prices.json` for the dry run and the cost log.
- Review order is recorded per double-coded case (`stage3/review_order.json`).
- `tests/run_offline_stage3.py`: the whole review stage offline, with no key and no cost.

### Changed
- Each provider reads its standard key. `ASSAY_API_KEY` is removed.
- `send` won't overwrite an existing batch record.
- A second judge from another model family is recommended (METHOD 7.4).

### Not yet verified
- The OpenAI adapter has not run against the live API.

## [0.1.0] - 2026-12-07

First public release, method v1.4.

### Added
- The method (`METHOD.md`), the proxy-measure spec and the rulings.
- The measurement, case-file, review, verdict, table and report-check code.
- The snapshot extractor for Linear, git and Claude Code session logs.
- Known-answer fixtures: 1,782 values for the base measures and 325 for the proxy measures.
- `tools/package_check.py`, a leak check to run before publishing.
