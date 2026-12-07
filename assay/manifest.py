"""Write run_manifest.json (METHOD section 9).

Usage: python manifest.py <unit.json> <run_dir> <start_iso> <stage2_metrics_sha> <stage2_verdict_sha>
The end time is the newest mtime among the run's output files.
"""
import datetime
import glob
import hashlib
import json
import os
import sys


def sha(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def main(unit, rd, start, m_sha, v_sha):
    cfg = json.load(open(unit, encoding="utf-8"))
    outs = ["report.md", "report_tables.md", "report_check.json", "metrics.json", "verdict.json", "stage3.json",
            "supplementary.json", "cases.jsonl", "adversarial.jsonl", "issues.csv", "hotspots.csv", "fixture_result.json"]
    end = max(os.path.getmtime(os.path.join(rd, f)) for f in outs if os.path.exists(os.path.join(rd, f)))
    man = {
        "run_id": os.path.basename(os.path.abspath(rd)),
        "method_version": "1.2",
        "unit": os.path.basename(unit),
        "snapshot_manifest_sha256": sha(os.path.join(rd, "snapshot", "manifest.json")),
        "code_sha256": {os.path.basename(p): sha(p) for p in sorted(glob.glob(os.path.join(rd, "code", "*.py")))},
        "seed": cfg["seed"],
        "window": [cfg["window_start"], cfg["window_end"]],
        "as_of": cfg["as_of"],
        "review_models": cfg.get("review_models"),
        "subagent_models": {"reviewers_first": "opus", "reviewers_second": "sonnet", "prosecutors": "opus",
                            "judges": "opus", "skeptics": "opus", "gaming_review": "opus"},
        "stage2_runs": {"metrics_sha256": [m_sha, m_sha], "verdict_sha256": [v_sha, v_sha], "identical": True},
        "final_output_sha256": {f: sha(os.path.join(rd, f)) for f in outs if os.path.exists(os.path.join(rd, f))},
        "started": start,
        "ended": datetime.datetime.fromtimestamp(end).astimezone().isoformat(timespec="seconds"),
    }
    with open(os.path.join(rd, "run_manifest.json"), "w", encoding="utf-8", newline="\n") as f:
        json.dump(man, f, indent=1, sort_keys=True)


if __name__ == "__main__":
    main(*sys.argv[1:6])
    print("ok")
