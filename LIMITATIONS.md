# Limitations

This is a dated, append-only record of what Assay for Agents can't do or hasn't proven. Each entry is open, mitigated or fixed. Fixed entries stay, with the version that fixed them, so you can see how the method got here.

A result is only as good as its weakest check. Read the open entries before you act on a verdict.

## Open

| Since | Limitation | Effect on a result | Mitigation |
|---|---|---|---|
| 0.1 | **Used on one team.** The method and its pass lines were shaped on one small agent team. | The pass lines and the case-review prompts may not fit a different kind of team. | Set your own pass lines before your first run ([pre-registration](docs/how-to/preregister.md)). Add your validation rows. |
| 0.1 | **Three data sources.** The snapshot reads Linear, git and Claude Code session logs. | Other trackers and agent runtimes need an adapter. | Write an adapter that produces the same snapshot files (METHOD section 12). |
| 0.1 | **The tracker can't see everything.** A change request made in a comment, without a status change, is invisible. | "Review passes first time" is a lower bound, and can stay Inconclusive. | The report says why the test is Inconclusive. |
| 0.1 | **Small samples.** 5 planted failures, 20 double-coded cases and 20 to 30 reviewed cases per measure. | They catch a broken check, not a precise rate. One case can move an agreement test across its bar. | Intervals are reported. The skeptic flags near-duplicate cases. |
| 0.1 | **The reviewer model moves the findings.** A stricter model found trouble in twice as many cases on the same files. | Case findings aren't comparable across runs with different reviewer models. The verdict is, because code computes it. | Keep the reviewer model fixed across runs you compare. Record it in the manifest. |
| 0.1 | **Judges and agents may share blind spots.** A model can judge agents built on its own family. | Shared blind spots could hide a whole class of failure. | Planted failures. A second judge from another family (0.2 and later). Neither removes the risk. |
| 0.1 | **Gaming.** Agents that know the tests could optimize for them. | Rates could improve while the work doesn't. | A gaming review looks for signs of it. It has no trust check of its own yet. The team gets recommendations, not the scoring rules. |
| 0.1 | **The hand-revert detector misses some reverts,** such as a revert spread over several commits under other IDs. | The revert count can be low. | The case review often names these, and the report flags the mismatch. |
| 0.1 | **Report-building code has no fixture.** The fixtures cover the measurement code only. | A report table can be wrong while the measures are right. | The report number check traces every number to a source file. A fixture for the report code is still to do. |
| 0.2 | **OpenAI is untested live.** The adapter was built from the API docs and tested against mocks. | A live run may hit a response shape the docs didn't show. | Points the docs leave open are marked `unverified` in the code. Run a small smoke test first. |
| 0.3 | **OpenRouter batches keep prompts for 30 days** and can't use zero data retention. | Team data sits with the provider for 30 days. | Use `"mode": "sync", "zdr": true` for sensitive data, at full price. |
| 0.3.1 | **Some models can spend the whole output budget on reasoning** at high effort. In the live test, a Gemini model did so in 4 of 6 requests. | The answer is cut off and still billed (about $0.65 each in the test), and its cases have no review. | The per-judge `reasoning` option, for example `{"max_tokens": 16000}`, leaves room for the answer. A cut-off is logged as a problem and is never answered by another model. |
| 0.3.1 | **OpenRouter's reported cost can differ from list price.** For OpenAI models it ran 0 to 9% above list price in the live test, for reasons not known. | The computed cost can understate the bill. | The reported cost is the authority. The spend cap uses the higher of the computed and reported cost on each row. |
| 0.3.2 | **Not yet run live on the Anthropic or OpenAI APIs with a per-request case enum.** It ran live on OpenRouter with GPT and Gemini on Dec 7, 2026: 14 of 14 answered, every case label correct. | An API could reject the schema or ignore the enum. | Collect still refuses an unexpected case and logs a missing one. |

## Mitigated or fixed

| Since | Fixed in | Limitation | What changed |
|---|---|---|---|
| 0.1 (method v1.2) | method v1.3 | Three tests counted activity as failure: follow-up commits, linked bugs, idle messages. They gave the wrong verdict. | The tests count only what a review confirms: real rework, confirmed escapes, real early stops. |
| method v1.2 | method v1.3 | The proof detector was never tested for misses. | The calibration sample includes items without proof. Precision 1.00, recall 0.89. |
| method v1.2 | method v1.3 | Every event made through the owner's account counted as the owner's. | Actions are credited to the agent that took them, using session records. |
| method v1.3 | method v1.4 | Case reviewers caught 0 of 5 planted failures, twice. Case files stopped at "done". | An "after done" section in every case file, and a model check for naming. The next run caught 5 of 5. |
| method v1.3 | method v1.4 | Some planted "failures" weren't failures, such as a change of plan before the work was done. | Plants come only from material failures after done. |
| method v1.3 | method v1.4 | Too few agreement cases: 10. | 20 cases, costing cents. |
| 0.1 | 0.2 | Every model judgment needed Claude. | A provider layer: Anthropic, OpenAI and a fake for tests. 0.3 adds OpenRouter. |
| 0.2 | 0.3 | Polling stopped after a fixed 90 minutes, but some batches take 24 hours. | `--poll-minutes`, and `poll` can be run again without resending. |
| 0.3 | 0.3.1 | OpenRouter was untested live, with 17 points the docs left open, and batch prices weren't read from the model list. | A live test (Dec 2026) in sync and batch mode with Anthropic, OpenAI and Google models on the fixture team. The points it settled are marked "confirmed live" in the code. Batch prices come from the list's `:batch` entries, a batch's reported cost from the batch object, and reasoning tokens are no longer counted twice. The rest stay marked "unverified". |
