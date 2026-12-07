# Assay for Agents

**Is your AI agent team doing well, or struggling? An evaluator that gives an answer you can rerun and check.**

[![tests](https://github.com/delimiterbob/Assay-for-Agents/actions/workflows/tests.yml/badge.svg)](https://github.com/delimiterbob/Assay-for-Agents/actions/workflows/tests.yml) [![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE) ![Version 0.3.3](https://img.shields.io/badge/version-0.3.3-informational) ![Method v1.4](https://img.shields.io/badge/method-v1.4-informational) ![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-blue)

> **Status:** early, and used on one real team so far. The Anthropic provider has run in production. The OpenRouter provider has been tested live on the invented fixture team. The OpenAI provider is tested offline only. See [LIMITATIONS.md](LIMITATIONS.md).

Assay for Agents reads a frozen snapshot of a team's work tracker, git history and agent session logs. It tests one claim: *the agent team is not struggling*. **Code computes every rate and the verdict. Language models judge only individual cases, and every judgment that drives a conclusion is checked:**
- by planted failures with known answers
- by a second judge from a different model family
- by a skeptic

The output is a report for the team's owner. Every number in it traces to a source file.

## Try it in two minutes (no key, no cost)

```bash
git clone https://github.com/delimiterbob/Assay-for-Agents.git && cd Assay-for-Agents
python -E -s assay/fixture_check_v13.py . ../assay-out/fixture.json ../assay-out/scratch
python -E -s tests/run_offline_stage3.py --out ../assay-out/offline
```

The first command checks the measurement code against 1,782 known answers. It must end with `failed 0`. The second runs the whole model-review stage on a small invented team, with a stand-in model that needs no network:
- build the requests
- price them in a dry run
- send them
- collect the answers

It ends with `all checks passed`. The [first-run tutorial](docs/tutorial/first-run.md) walks through what each output file means.

## How it decides

```mermaid
flowchart LR
  A[Freeze<br/>read-only snapshot,<br/>hash per file] --> B[Count<br/>code computes 8 tests,<br/>twice, must match]
  B --> C[Judge<br/>models review<br/>sampled cases]
  C --> D[Check the judges<br/>planted failures,<br/>second judge, skeptics]
  D --> E[Report<br/>verdict, confidence,<br/>every number traced]
```

- **One question, eight tests, pass lines set before looking.** Each test reads Supported, Not supported or Inconclusive. A fixed rule order turns those into the verdict. See [how it works](docs/explanation/how-it-works.md).
- **Code counts, models judge.** A model never adds up numbers or picks the verdict. So the verdict is reproducible even when model answers vary.
- **Outcomes, not activity.** The tests count confirmed rework, confirmed escaped bugs and real early stops, not follow-up commits, links or idle messages. In our [case study](docs/case-study.md), measuring activity gave the wrong verdict.

## Why trust it

Most evaluators ask you to trust the judge. This one tests the judge on every run and publishes the score. From the first real team ([VALIDATION.md](VALIDATION.md)):

| Check | Result |
|---|---|
| Measurement code against known answers, before every run | 1,782 of 1,782 and 325 of 325 |
| Two measurement runs on the same snapshot | byte-identical |
| Case reviewers catch planted known failures | 5 of 5 (after a fix; 0 of 5 before it) |
| Deep-dive reviewers on planted test cases | 9 of 9 |
| Second judge agrees on confirmed escaped bugs | 18 of 20 |
| Every number in the report traced to a source | 142 checked, 0 unmatched |

The exact figures and fingerprints of each frozen snapshot are in [evidence/first-team/](evidence/first-team/). When the two judges disagree too much, the test reads Inconclusive, whatever its rate. [Trust and validity](docs/explanation/trust-and-validity.md) lists each threat to validity and what handles it.

## What it costs

Model reviews go through a provider's batch API, at about half price, after a free dry run and under a spend cap you set. Nothing is sent until the owner says go. A full run on a small team cost about $14 to $32. See [choosing model providers](docs/how-to/choose-model-providers.md).

| Provider | Status |
|---|---|
| Anthropic | Used on real runs |
| OpenAI | Built from the API docs, tested offline |
| OpenRouter | Tested live (Dec 2026) in sync and batch mode with Anthropic, OpenAI and Google models on the fixture team |
| Fake | Offline, for tests |

**OpenRouter notes.** A batch costs half the list price, and the dry run reads that batch price from OpenRouter's model list. A judge in `"mode": "sync"` pays the full list price. Each OpenRouter judge can set `reasoning`, either `{"effort": "high"}` (the default) or `{"max_tokens": N}`. In the live test, a Gemini model at high effort spent its whole 32,000-token output budget thinking in 4 of 6 requests. Those answers were cut off and still billed, about $0.65 each. For models that take it (Gemini and Anthropic models; OpenAI models take effort only), `{"max_tokens": 16000}` leaves room for the answer. The cap is a target, not a hard limit: in a later test Gemini once used 23,945 reasoning tokens against it, and still finished. A cut-off is still logged as a problem and is never answered by another model. See [choosing model providers](docs/how-to/choose-model-providers.md).

## Know its limits

- **It has been used on one team.** It reads Linear, git and Claude Code session logs for now. Other tools need an adapter.
- **Small samples.** Five planted failures and twenty double-coded cases per run catch a broken check. They don't give a precise rate.
- **Some things are invisible to it.** For example, a change request made in a comment with no status change.

The full, dated record is [LIMITATIONS.md](LIMITATIONS.md).

## Documentation

| If you want to | Read |
|---|---|
| Try it on the invented team | [Tutorial: your first run](docs/tutorial/first-run.md) |
| Run it on your own team | [How to run on your team](docs/how-to/run-on-your-team.md) |
| Write your pass lines down first | [How to pre-register a run](docs/how-to/preregister.md) |
| Pick and configure model providers | [Choosing model providers](docs/how-to/choose-model-providers.md) |
| Understand the pipeline | [How it works](docs/explanation/how-it-works.md) |
| Decide whether to trust a result | [Trust and validity](docs/explanation/trust-and-validity.md) |
| Read the principles behind it | [Principles](docs/explanation/principles.md) |
| See it on a real team | [Case study](docs/case-study.md) |
| Look up an exact rule | [METHOD.md](METHOD.md), [proxy-measure spec](docs/proxy-measures-spec.md), [rulings](docs/rulings.md) |

## Contributing, security and citing

- To contribute, see [CONTRIBUTING.md](CONTRIBUTING.md), and for AI coding agents working in this repo, [AGENTS.md](AGENTS.md).
- The tool reads private team data. [SECURITY.md](SECURITY.md) covers how that data and your API keys are handled, and how to report a problem.
- If you use it in your work, cite it with [CITATION.cff](CITATION.cff). GitHub shows a "Cite this repository" button.

## License

MIT. See [LICENSE](LICENSE). Part of BeingOS.
