# Known-answer fixtures

Each folder is a small fake unit (`FIX`) with a literal snapshot, a unit config and hand-derived expected values. They were built by an agent that never saw real data, from the method's text alone. The code must match them before it runs on real data (METHOD section 10). Never edit a fixture to make the code pass.

| Folder | Tests | Expected values |
|---|---|---|
| `fixture/` | The v1.2 base measures | `expected.json` |
| `fixture_v13/` | The current measures (v1.3 and later: `Q6`, `Q8`, hand reverts, the owner-account split) on top of the base data | `expected_v13.json` |
| `fixture_dd/` | The proxy measures DD1 to DD3 (`docs/proxy-measures-spec.md`, called `SPEC.md` in these files) | `expected_dd.json` |

Each folder's `SCENARIOS*.md` explains every case and the readings chosen where the wording allowed two. The rulings that settle those readings are in `docs/rulings.md`. `make_fixture*.py` rebuilds a snapshot from literal data. The snapshot hashes are in each `snapshot/manifest.json`.

## Running the checks

From the repository root:

```
python -E -s assay/fixture_check_v13.py . <out dir>/fixture_result_v13.json <scratch dir>
python -E -s assay/fixture_check_dd_v13.py . <out dir>/fixture_result_dd.json
```

The first must end with `failed 0`, and the second with every value passing. They write a JSON file with each expected value, the computed value, and pass or fail.

`assay/fixture_check_dd.py --root . --out <file>` runs the base deep-dive checks on their own (the second command above includes them).

`assay/fixture_check.py . <out> <scratch>` checks `fixture/expected.json`, the v1.2 answers. Four `Q6` values there were changed on purpose in v1.3 (evidence posted by another lane now counts), so this check reports 4 known failures. `fixture_check_v13.py` checks the same base data with the current answers.

## Offline stage 3

`run_offline_stage3.py` runs the API review stage end to end on `fixture_dd/` with the fake provider: no network, no key, no cost. `run_offline_openrouter.py` tests the OpenRouter adapter against a simulated OpenRouter, and runs the review stage end to end with the primary judge on it. See [offline_stage3.md](offline_stage3.md).
