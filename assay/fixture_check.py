"""Stage 2a: run the measurement code on tests/fixture and compare with expected.json.

Usage: python fixture_check.py <eval_root> <out_json> [<scratch_dir>]
Writes fixture_result.json: every expected value, the computed value, and pass or fail.
"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from evalcore import H, iso, r4, sort_ids  # noqa: E402
from measure import run_all, per_issue_view, dump  # noqa: E402


def same(a, b):
    if isinstance(a, bool) or isinstance(b, bool):
        return a is b or a == b
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        return abs(r4(float(a)) - r4(float(b))) < 1e-9
    return a == b


def compare(exp, got, path, out):
    if isinstance(exp, dict):
        if not isinstance(got, dict):
            out.append({"path": path, "expected": exp, "computed": got, "pass": False})
            return
        for k, v in exp.items():
            compare(v, got.get(k, "<missing>"), path + "." + k, out)
    elif isinstance(exp, list):
        if not isinstance(got, list) or len(exp) != len(got):
            out.append({"path": path, "expected": exp, "computed": got, "pass": False})
            return
        for n, (a, b) in enumerate(zip(exp, got)):
            compare(a, b, "%s[%d]" % (path, n), out)
    else:
        out.append({"path": path, "expected": exp, "computed": got, "pass": same(exp, got)})


def timeline_view(run, iid, exp):
    i = run.issues[iid]
    d = {"intervals": [[iv[0], iso(iv[1]), iso(iv[2])] for iv in i.intervals],
         "first_active": iso(i.x["first_active"]), "stage_at_window_end": i.stage_before(run.we)}
    if "stage_at" in exp:
        from evalcore import T
        d["stage_at"] = {k: i.stage_at(T(k)) for k in exp["stage_at"]}
    if "note" in exp:
        d["note"] = exp["note"]
    return d


def main(root, out_json, scratch):
    fx = os.path.join(root, "tests", "fixture")
    run, M, full_files = run_all(os.path.join(fx, "units", "fixture.json"), os.path.join(fx, "snapshot"), scratch)
    exp = json.load(open(os.path.join(fx, "expected.json"), encoding="utf-8"))
    got = {}
    for k, v in M.items():
        if isinstance(v, dict) and "all" in v:
            got[k] = v["all"]
    got["K2"] = {"files": full_files, "total_retouch_pairs": M["K2"]["all"]["total_retouch_pairs"]}
    got["bulk_touched"] = sort_ids(run.bulk)
    got["cohorts"] = {
        "completed": len(run.completed), "completed_list": [i.id for i in run.completed],
        "completed_code_issues": sum(1 for i in run.completed if i.x["code_issue"]),
        "done_entry": sum(1 for i in run.ns if i.x["done_entry_cohort"]),
        "mature_completed": [i.id for i in run.mature],
        "mature_completed_code_issues": [i.id for i in run.mature if i.x["code_issue"]],
        "non_standing_issues": len(run.ns),
        "q1_mature_done_entry": [i.id for i in run.ns if i.x["q1_cohort"]],
        "touched": len(run.touched)}
    ca = {}
    for cid in exp["comment_authors"]:
        kind, seat, lane = run.cauth[cid]
        ca[cid] = {"author": kind, "seat": seat, "lane": lane}
    got["comment_authors"] = ca
    got["commit_dedupe"] = {"copies_removed": len(run.dedupe_removed), "removed": run.dedupe_removed,
                            "merge_commits": run.merge_count,
                            "kept": next((c["hash"] for c in run.commits if c["hash"][:4] == exp["commit_dedupe"]["kept"][:4]), None)}
    got["per_issue"] = {k: per_issue_view(run, run.issues[k]) for k in exp["per_issue"]}
    got["standing"] = {"listed": run.standing_listed, "detected": run.standing_detected,
                       "not_standing_50_comments_done": run.standing_50_done}
    got["timelines"] = {k: timeline_view(run, k, v) for k, v in exp["timelines"].items()}
    res = []
    for k, v in exp.items():
        if k.startswith("_"):
            continue
        if k == "K2":
            compare(v["files"], got["K2"]["files"], "K2.files", res)
            compare(v["total_retouch_pairs"], got["K2"]["total_retouch_pairs"], "K2.total_retouch_pairs", res)
            for p in v["absent_files"]:
                res.append({"path": "K2.absent_files." + p, "expected": "absent",
                            "computed": "absent" if p not in full_files else "present", "pass": p not in full_files})
            continue
        compare(v, got.get(k, "<missing>"), k, res)
    fails = [r for r in res if not r["pass"]]
    dump({"checked": len(res), "passed": len(res) - len(fails), "failed": len(fails),
          "status": "pass" if not fails else "fail", "results": res,
          "notes": ["Fixture open item O1 (spaces after the prefix in rule 7): the code strips them, as SCENARIOS.md assumed.",
                    "O2 (K3 window): rule 5 says K3 covers commits inside the window; the code uses in-window commits.",
                    "O3: lane-less C7 keys are agent_unknown, owner and unknown, as expected.json uses.",
                    "O4: F4w n counts closed intervals only; open ones are a separate list and count.",
                    "O5: FIX-8 gets q1_cohort true and mature false (mature means completed)."]},
         out_json)
    print("checked", len(res), "failed", len(fails))
    for r in fails[:60]:
        print("FAIL", r["path"], "expected", json.dumps(r["expected"])[:200], "got", json.dumps(r["computed"], default=str)[:200])


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2], sys.argv[3] if len(sys.argv) > 3 else os.environ.get("TEMP", "."))
