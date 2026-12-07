"""Write run_manifest.json for a standalone deep-dive run (T3', T4', T8' only).
Usage: python manifest_dd.py --root <repo root> --unit <unit.json> --run <run folder> --started <UTC ISO> --ended <UTC ISO>"""
import argparse
import hashlib
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import providers as PV  # noqa: E402


def sha(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for ch in iter(lambda: f.read(1 << 20), b""):
            h.update(ch)
    return h.hexdigest()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", required=True)
    ap.add_argument("--run", required=True)
    ap.add_argument("--unit", required=True)
    ap.add_argument("--started", required=True)
    ap.add_argument("--ended", required=True)
    a = ap.parse_args()
    run, root = a.run, a.root
    docs = os.path.join(root, "docs")
    cfg = json.load(open(a.unit, encoding="utf-8"))
    judges = {k: PV.as_recorded(j) for k, j in PV.judges(cfg).items()}   # provider, model, options (METHOD 7.4, 7.9)
    use = [json.loads(l) for l in open(os.path.join(run, "stage3", "api_usage.jsonl"), encoding="utf-8")]
    by_model = {}
    for u in use:
        x = by_model.setdefault(u["model"], {"requests": 0, "input_tokens": 0, "output_tokens": 0,
                                             "cache_creation_input_tokens": 0, "cache_read_input_tokens": 0, "cost_usd": 0.0})
        x["requests"] += 1
        for k in ("input_tokens", "output_tokens", "cache_creation_input_tokens", "cache_read_input_tokens"):
            x[k] += u[k]
        x["cost_usd"] += u["cost_usd"]
    for x in by_model.values():
        x["cost_usd"] = round(x["cost_usd"], 4)
    batches = {}
    for ph in ("main", "retry", "skeptic"):
        pth = os.path.join(run, "stage3", f"{ph}_batch.json")
        if os.path.exists(pth):
            batches[ph] = json.load(open(pth, encoding="utf-8"))
    dr = json.load(open(os.path.join(run, "stage3", "dry_run.json"), encoding="utf-8"))
    out = {
        "run": os.path.basename(os.path.normpath(run)), "unit": cfg.get("unit"), "kind": "deep-dive (T3', T4', T8')",
        "contract": {f: sha(os.path.join(docs, f)) for f in ("proxy-measures-spec.md", "rulings.md")
                     if os.path.exists(os.path.join(docs, f))},
        "method": "METHOD.md", "method_sha256": sha(os.path.join(root, "METHOD.md")),
        "snapshot_manifest_sha256": sha(os.path.join(run, "snapshot", "manifest.json")),
        "fixture_manifest_sha256": sha(os.path.join(root, "tests", "fixture_dd", "snapshot", "manifest.json")),
        "fixture_result": json.load(open(os.path.join(run, "fixture_result_dd.json"), encoding="utf-8"))["passed"],
        "fixture_total": json.load(open(os.path.join(run, "fixture_result_dd.json"), encoding="utf-8"))["total"],
        "code_sha256": {f: sha(os.path.join(run, "code", f)) for f in sorted(os.listdir(os.path.join(run, "code"))) if f.endswith(".py")},
        "seed": cfg["seed"], "window_start": cfg["window_start"], "window_end": cfg["window_end"], "as_of": cfg["as_of"],
        "measurement_runs_sha256": [sha(os.path.join(run, "metrics_dd.json")), sha(os.path.join(run, "metrics_dd.run2.json"))],
        "measurement_runs_identical": sha(os.path.join(run, "metrics_dd.json")) == sha(os.path.join(run, "metrics_dd.run2.json")),
        "verdict_sha256": sha(os.path.join(run, "verdict_dd.json")),
        "models": {"primary": judges["primary"], "second": judges["second"], "skeptic": judges["primary"],
                   "settings": "effort high, structured JSON output, max output 32000 tokens, the provider's batch API "
                               "(anthropic: adaptive thinking, Message Batches; openai: reasoning effort, strict "
                               "json_schema, Batch API on /v1/responses; openrouter: the judge's reasoning option, effort "
                               "high by default, strict json_schema, require_parameters, its batch API on "
                               "/v1/responses or sync requests per the judge's mode)"},
        "started_at": a.started, "ended_at": a.ended,
        "api": {"by_model": by_model, "requests": len(use),
                "input_tokens": sum(u["input_tokens"] for u in use), "output_tokens": sum(u["output_tokens"] for u in use),
                "cache_creation_input_tokens": sum(u["cache_creation_input_tokens"] for u in use),
                "cache_read_input_tokens": sum(u["cache_read_input_tokens"] for u in use),
                "cost_usd": PV.cost_totals(use)["total_cost_usd"],
                "cost_totals": PV.cost_totals(use),
                "cost_basis": "usage times the list prices in assay/prices.json (or, for OpenRouter models not listed "
                              "there, stage3/openrouter_prices.json) at each row's batch rate, or the provider's "
                              "reported cost when every row has one (cost_totals.cost_basis); the invoice is the "
                              "authority",
                "dry_run_estimate_usd": dr.get("est_usd_with_worst_case", dr.get("est_usd")), "cap_usd": dr.get("cap_usd"),
                "batches": batches},
    }
    with open(os.path.join(run, "run_manifest.json"), "w", encoding="utf-8", newline="\n") as f:
        json.dump(out, f, sort_keys=True, indent=1)
        f.write("\n")
    print("wrote run_manifest.json; cost", out["api"]["cost_usd"])


if __name__ == "__main__":
    main()
