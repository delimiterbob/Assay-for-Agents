"""METHOD v1.4 plant-check test on an earlier snapshot: does the case review catch the planted cases?
Writes only into <out>.

Steps:
  setup  Draws the v1.4 planted pool from <snap> (prior deep-dive runs given with --prior), takes 5 control cases
         seeded from the earlier run's control list (--earlier), builds all 10 case files with the 7.2 item 7
         section, and writes a stage3 layout that stage3_api.py can run: sample.json (two blind batches of 5 in a
         seeded order), an empty calibration file and an empty DD index.
  show   Builds case files for the issues named with --ids into <out>/show/, for checking (no sample).
  score  After the main and naming phases: the 7.5 catch rate and severity share for the plants, and each control
         case's verdict against the earlier run's first review.

Usage:
  python -I assay/plant_test.py --root . --unit <unit.json> --snap runs/<earlier run>/snapshot
      --prior runs/<earlier deep-dive run> --earlier runs/<earlier run> --out runs/<scratch>/plant_test setup
  python -I assay/stage3_api.py --root . --run <out> --unit <unit.json> --phase main --step build|dryrun|send|poll|collect
  python -I assay/tallies.py collect <out>
  python -I assay/stage3_api.py ... --phase naming --step build|dryrun|send|poll|collect
  python -I assay/tallies.py adv <out>
  python -I assay/plant_test.py ... score
"""
import argparse
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import cases as CS  # noqa: E402
from dd import seeded_sample, rng  # noqa: E402
from evalcore import sort_ids  # noqa: E402
import providers as PV  # noqa: E402


def dump(o, p):
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "w", encoding="utf-8", newline="\n") as f:
        json.dump(o, f, indent=1, sort_keys=True, ensure_ascii=False)
        f.write("\n")


def jl(p):
    return [json.loads(l) for l in open(p, encoding="utf-8") if l.strip()] if os.path.exists(p) else []


def write_cases(run, ids, snap, cases_dir, after):
    """Same text and trim order as cases.build (7.2): diffs first, then machine-line comments; never section 7."""
    hashes = {c["hash"] for k in ids for c in run.by_issue_commits.get(k, [])}
    diffs = CS.load_diffs(snap, hashes)
    os.makedirs(cases_dir, exist_ok=True)
    trims = {}
    for k in ids:
        i = run.issues[k]
        md = CS.case_md(run, i, diffs, after=after)
        how = "none"
        if len(md) / 4 > CS.TOK_LIMIT:
            md = CS.case_md(run, i, diffs, trim_diffs=True, after=after)
            how = "diffs"
            if len(md) / 4 > CS.TOK_LIMIT:
                md = CS.case_md(run, i, diffs, trim_diffs=True, trim_machine=True, after=after)
                how = "diffs+machine_lines"
        trims[k] = {"trim": how, "approx_tokens": int(len(md) / 4),
                    "after_done_rows": len((after.get(k) or {}).get("rows") or [])}
        with open(os.path.join(cases_dir, k + ".md"), "w", encoding="utf-8", newline="\n") as f:
            f.write(md)
    return trims


def load(a):
    S = CS.pool_only(a.unit, a.snap, os.path.join(a.out, "stage3", "planted_pool.json"), a.prior)
    run, ddo, K4 = S.pop("_ctx")
    after = CS.after_done_index(run, ddo, K4)
    return S, run, after


def setup(a):
    cfg = json.load(open(a.unit, encoding="utf-8"))
    S, run, after = load(a)
    E = json.load(open(os.path.join(a.earlier, "stage3", "sample.json"), encoding="utf-8"))
    controls = sort_ids(seeded_sample(cfg["seed"], "plant-test-control", sort_ids(E["control"]), 5))
    planted = list(S["planted"])
    ids = sort_ids(planted + controls)
    order = list(ids)
    rng(cfg["seed"], "plant-test-order").shuffle(order)
    trims = write_cases(run, ids, a.snap, os.path.join(a.out, "cases"), after)
    sample = {"test": "v1.4 plant-check test on %s (not a run)" % a.snap.replace(os.sep, "/"),
              "flagged": [], "control": controls, "planted": planted, "double_coded": [],
              "planted_why": S["planted_why"], "planted_events": S["planted_events"],
              "first_order": order, "second_order": [],
              "batches_first": {"b01": order[:5], "b02": order[5:]}, "batches_second": {},
              "calibration_extra": [], "case_files": trims}
    dump(sample, os.path.join(a.out, "stage3", "sample.json"))
    with open(os.path.join(a.out, "stage3", "calibration_extra.md"), "w", encoding="utf-8", newline="\n") as f:
        f.write("# Q6 calibration: none in this test\n")
    dump({"cases": {}, "queues": {"DD1": [], "DD2": [], "DD3": []}, "trims": {}},
         os.path.join(a.out, "cases_dd", "index.json"))
    print(json.dumps({"planted": planted, "controls": controls, "order": order, "case_files": trims}, indent=1))


def show(a):
    S, run, after = load(a)
    ids = sort_ids(a.ids.split(","))
    trims = write_cases(run, ids, a.snap, os.path.join(a.out, "show"), after)
    print(json.dumps(trims, indent=1))


def score(a):
    from tallies import planted_block
    S = json.load(open(os.path.join(a.out, "stage3", "sample.json"), encoding="utf-8"))
    C = jl(os.path.join(a.out, "cases.jsonl"))
    A = jl(os.path.join(a.out, "adversarial.jsonl"))
    first = {r["case"]: r for r in C if r["pass"] == "first"}
    pl = planted_block(S, first, {r["case"]: r for r in A if r.get("role") == "naming"})
    old = {r["case"]: r for r in jl(os.path.join(a.earlier, "cases.jsonl")) if r["pass"] == "first"}
    ctl = {}
    for k in S["control"]:
        ctl[k] = {"verdict_now": (first.get(k) or {}).get("verdict"), "verdict_earlier_run": (old.get(k) or {}).get("verdict"),
                  "changed": (first.get(k) or {}).get("verdict") != (old.get(k) or {}).get("verdict"),
                  "after_done_rows": S["case_files"][k]["after_done_rows"],
                  "summary_now": (first.get(k) or {}).get("summary")}
    plants_earlier = {k: (old.get(k) or {}).get("verdict") for k in S["planted"] if k in old}
    usage = jl(os.path.join(a.out, "stage3", "api_usage.jsonl"))
    res = {"judges": PV.judges(json.load(open(a.unit, encoding="utf-8"))), "planted": pl, "controls": ctl,
           "controls_changed": sort_ids([k for k, v in ctl.items() if v["changed"]]),
           "plants_reviewed_in_earlier_run": plants_earlier,
           "cost_usd": round(sum(u["cost_usd"] for u in usage), 4), "requests": len(usage),
           "by_kind": {k: round(sum(u["cost_usd"] for u in usage if u["kind"] == k), 4) for k in sorted({u["kind"] for u in usage})},
           "by_provider_model": {k: round(sum(u["cost_usd"] for u in usage
                                              if "%s/%s" % (u.get("provider", "anthropic"), u["model"]) == k), 4)
                                 for k in sorted({"%s/%s" % (u.get("provider", "anthropic"), u["model"]) for u in usage})}}
    dump(res, os.path.join(a.out, "plant_test_result.json"))
    print(json.dumps(res, indent=1, ensure_ascii=False)[:6000])


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=".")
    ap.add_argument("--unit", required=True)
    ap.add_argument("--snap", required=True)
    ap.add_argument("--prior", nargs="*", default=[])
    ap.add_argument("--earlier", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--ids", default="")
    ap.add_argument("step", choices=["setup", "show", "score"])
    a = ap.parse_args()
    {"setup": setup, "show": show, "score": score}[a.step](a)
