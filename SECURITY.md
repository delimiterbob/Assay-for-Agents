# Security and data handling

Assay for Agents reads private material: a team's tracker, git history and agent session logs. It also sends case files to model providers with your API keys. This page says how that is handled, and how to report a problem.

## Reporting a vulnerability

Please don't open a public issue. Use GitHub's private vulnerability reporting: the **Security** tab, then **Report a vulnerability**. Include the version, what an attacker could do, and steps to reproduce. Never include real team data or keys. You'll get an acknowledgement within a week.

## What the tool does with your data

| Data | Where it goes | Kept |
|---|---|---|
| Tracker items, history and comments | The snapshot, then case files | Locally, in `runs/<run-id>/`, which git ignores |
| Git commits and diffs | The snapshot. Diffs are capped per file (`diff_line_cap`) | Locally |
| Agent session logs | Metadata only: times, token counts, turn ends. No message text | Locally |
| Case files | Sent to the model providers you configure, for review | By the provider, under its own terms |

**Before the first paid send, read your provider's retention terms.** On OpenRouter, batch mode keeps prompts for 30 days and can't use zero data retention. For sensitive data, use `"mode": "sync", "zdr": true`. Case files hold work records, not secrets. Still, check a sample before sending.

## Keys

- Each provider's key is read from its standard environment variable (`ANTHROPIC_API_KEY`, `OPENAI_API_KEY`, `OPENROUTER_API_KEY`) or by its own SDK.
- The tool never prints, logs, saves or copies a key. Network error messages drop request details. The OpenRouter test checks that a fake key never appears in any output.
- Use a key just for evaluations, with a spend limit set at the provider.
- The snapshot's tracker key should be read-only.

## Spend

Nothing is sent without a dry run under a spend cap and an explicit go (`--go`). Set a hard limit at the provider too. The cap is a check in this tool, not a guarantee from the provider.

## Publishing

Reports contain team data. Before you publish anything from a run or a fork of this repo, run `python -E -s tools/package_check.py` with your own deny list (`tools/package_check.deny.txt`, which git ignores).
