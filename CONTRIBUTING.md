# Contributing

Thanks for helping. Assay for Agents is a small, careful tool, and its value is that its numbers can be trusted. So the bar for a change is less "does it work" and more "can we still prove it works".

## Ways to help

- **Run it on your team** and add your trust-check numbers to [VALIDATION.md](VALIDATION.md). This is the most useful contribution: the method has been used on one team so far.
- **Report a problem** with an issue. Include the tool and method versions, the command, and the error. Never paste private team data, keys or snapshot files. Describe the shape instead.
- **Add an adapter** for another tracker or agent runtime. It must write the same snapshot files (METHOD section 12).
- **Confirm the OpenAI or OpenRouter adapter** on a live run, and remove the `unverified` notes you can settle.
- **Improve the docs.** If something confused you, that's a docs bug.

## The rules for code changes

1. **Fixtures must still pass, and you never edit one to make the code pass.** Run:
   ```bash
   python -E -s assay/fixture_check_v13.py . <out>/v13.json <scratch>
   python -E -s assay/fixture_check_dd_v13.py . <out>/dd.json
   python -E -s tests/run_offline_stage3.py --out <scratch>/offline
   python -E -s tests/run_offline_openrouter.py --out <scratch>/openrouter
   ```
   If you think an expected value is wrong, open an issue that quotes the METHOD text and explains your reading. A ruling goes in [docs/rulings.md](docs/rulings.md) before any fixture changes.
2. **Requests to existing providers stay byte-identical** unless the change is the point of the PR. Say so if it is.
3. **A change that can move a verdict is a method change.** It needs a new method version, a reason in METHOD.md's version history, and old data rerun under the new rule, with the old reading kept beside the new one.
4. **Code counts, models judge.** Don't move a count, rate or verdict into a model call.
5. **Standard library first.** Stages 1 and 2 use only the standard library. A provider may use its official SDK.
6. **Keys never appear** in output, logs, errors or saved files. Tests use fake keys and check for leaks.
7. **Run the leak check** before you push: `python -E -s tools/package_check.py`. Keep your own deny list in `tools/package_check.deny.txt`, which git ignores.

## Style

- Python: small functions, no hidden global state, and seeded randomness only.
- Docs: plain words and short sentences. Define a measure where it first appears. Give a source for every number.
- Commit messages say what changed and why. Add a [CHANGELOG.md](CHANGELOG.md) line under Unreleased.

## Conduct

Be kind and specific. See [CODE_OF_CONDUCT.md](CODE_OF_CONDUCT.md).
