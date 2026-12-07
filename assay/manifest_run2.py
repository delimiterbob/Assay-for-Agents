"""Write run_manifest.json for a METHOD v1.3 run (section 9, with M10's usage readings).

Usage: python manifest_run2.py <root> <unit.json> <run_dir> <proven_code_dir>
Reads <run_dir>/stage2_started.txt, stage2_hashes.json, stage3/*_batch.json, stage3/dry_run.json,
stage3/api_usage.jsonl, stage3/go.txt and usage_readings.json (the operator's plan-usage readings; "pending" when absent).
"""
import datetime
import glob
import hashlib
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import providers as PV  # noqa: E402


def sha(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def jl(p):
    return [json.loads(l) for l in open(p, encoding="utf-8") if l.strip()] if os.path.exists(p) else []


def main(root, unit, rd, proven):
    cfg = json.load(open(unit, encoding="utf-8"))
    outs = ["report.md", "report_tables.md", "report_tables_dd.md", "report_check.json", "metrics.json",
            "metrics_dd.json", "verdict.json", "verdict_dd.json", "stage3.json", "supplementary.json", "cases.jsonl",
            "review_dd.jsonl", "adversarial.jsonl", "issues.csv", "hotspots.csv", "derived.json", "v12/verdict.json",
            "v12/verdict_stage2.json"]
    have = [f for f in outs if os.path.exists(os.path.join(rd, f))]
    end = max(os.path.getmtime(os.path.join(rd, f)) for f in have)
    code = {os.path.basename(p): sha(p) for p in sorted(glob.glob(os.path.join(rd, "code", "*.py")))}
    prov = {os.path.basename(p): sha(p) for p in sorted(glob.glob(os.path.join(proven, "*.py")))}
    changed = sorted(k for k in code if k in prov and code[k] != prov[k])
    added = sorted(k for k in code if k not in prov)
    usage = jl(os.path.join(rd, "stage3", "api_usage.jsonl"))
    by_model = {}
    for u in usage:
        m = by_model.setdefault(u["model"], {"requests": 0, "input_tokens": 0, "output_tokens": 0,
                                             "cache_creation_input_tokens": 0, "cache_read_input_tokens": 0,
                                             "cost_usd": 0.0})
        m["requests"] += 1
        for k in ("input_tokens", "output_tokens", "cache_creation_input_tokens", "cache_read_input_tokens"):
            m[k] += u[k]
        m["cost_usd"] = round(m["cost_usd"] + u["cost_usd"], 4)
    batches = {}
    for p in sorted(glob.glob(os.path.join(rd, "stage3", "*_batch.json"))):
        b = json.load(open(p, encoding="utf-8"))
        batches[os.path.basename(p)[:-len("_batch.json")]] = {k: b.get(k) for k in
                                                              ("batch_id", "batches", "sent_at", "ended_at", "requests",
                                                               "status", "free_commit_gb_at_send") if k in b}
    dr = json.load(open(os.path.join(rd, "stage3", "dry_run.json"), encoding="utf-8"))
    s2 = json.load(open(os.path.join(rd, "stage2_hashes.json"), encoding="utf-8"))
    ur = os.path.join(rd, "usage_readings.json")
    prices = PV.load_prices()
    orp_path = os.path.join(rd, "stage3", "openrouter_prices.json")   # OpenRouter rows the dry run fetched, if any
    orp = json.load(open(orp_path, encoding="utf-8")) if os.path.exists(orp_path) else {}
    for r in orp.get("prices", []):
        prices.setdefault((r["provider"], r["model"]), r)
    man = {
        "run_id": os.path.basename(os.path.abspath(rd)),
        "method_version": "1.4",
        "method_sha256": sha(os.path.join(root, "METHOD.md")),
        "method_notes_sha256": {f: sha(os.path.join(root, "docs", f)) for f in ("rulings.md", "proxy-measures-spec.md")
                                if os.path.exists(os.path.join(root, "docs", f))},
        "unit": os.path.basename(unit),
        "unit_sha256": sha(unit),
        "snapshot_manifest_sha256": sha(os.path.join(rd, "snapshot", "manifest.json")),
        "extractor_version": json.load(open(os.path.join(rd, "snapshot", "manifest.json"), encoding="utf-8")).get("extractor_version"),
        "code_sha256": code,
        "code_vs_proven": {"proven_dir": os.path.relpath(proven, root).replace(os.sep, "/"), "changed": changed,
                           "added": added, "why": "see report.md section 13, method deviations"},
        "seed": cfg["seed"],
        "window": [cfg["window_start"], cfg["window_end"]],
        "as_of": cfg["as_of"],
        "review_models": dict({k: PV.as_recorded(j) for k, j in PV.judges(cfg).items()},
                              method_deviation=(cfg.get("review_models") or {}).get("note")),
        "stage2_runs": s2,
        "api": {"price_basis_usd_per_1M": {"%s/%s" % k: [v["input_per_1M"], v["output_per_1M"], v["batch_discount"]]
                                           for k, v in sorted(prices.items())},
                "openrouter_prices_fetched_at": orp.get("fetched_at"),
                "price_basis_columns": ["input", "output", "batch multiplier"],
                "price_basis_note": "An OpenRouter judge in sync mode pays the list price (multiplier 1.0), whatever "
                                    "its row's batch multiplier; review_models gives each judge's mode.",
                "by_model": by_model,
                "total_cost_usd": PV.cost_totals(usage)["total_cost_usd"],
                "cost_totals": PV.cost_totals(usage),
                "total_input_tokens": sum(u["input_tokens"] for u in usage),
                "total_output_tokens": sum(u["output_tokens"] for u in usage), "requests": len(usage),
                "batches": batches, "cap_usd": dr.get("cap_usd"),
                "dry_run_estimate_usd": {"main": dr.get("est_usd"), "with_worst_case_later_phases": dr.get("est_usd_with_worst_case")},
                "go": open(os.path.join(rd, "stage3", "go.txt"), encoding="utf-8").read().strip(),
                "note": "Costs are computed from usage at the price basis, or taken from the provider's reported "
                        "cost when every row has one (cost_totals.cost_basis); the invoice is the authority "
                        "(METHOD 7.9)."},
        "usage_readings": json.load(open(ur, encoding="utf-8")) if os.path.exists(ur) else "pending",
        "final_output_sha256": {f: sha(os.path.join(rd, f)) for f in have},
        "started": open(os.path.join(rd, "stage2_started.txt"), encoding="utf-8").read().strip(),
        "ended": datetime.datetime.fromtimestamp(end, datetime.timezone.utc).isoformat(timespec="seconds"),
    }
    with open(os.path.join(rd, "run_manifest.json"), "w", encoding="utf-8", newline="\n") as f:
        json.dump(man, f, indent=1, sort_keys=True)
        f.write("\n")


if __name__ == "__main__":
    main(*sys.argv[1:5])
    print("ok")
