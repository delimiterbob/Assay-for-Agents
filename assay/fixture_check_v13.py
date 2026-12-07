"""Stage 2a for METHOD v1.3: run the measurement code on tests/fixture_v13 and compare with expected_v13.json.

Usage: python -I fixture_check_v13.py <eval_root> <out_json> <scratch_dir>

Every leaf value in expected_v13.json is checked, alt_* values included (the code computes the other reading
of each ambiguity as a side value). Leaves under keys named "why" or "note", and "_about", are prose: they
are listed as annotations and not compared. Three prose maps are checked by meaning:
  Q8.not_counted.<issue>        -> the issue is a completed code issue that Q8 does not count
  bulk_events.not_bulk.<range>  -> no issue in the range is bulk_touched
  owner_account_split.cases     -> per issue (or issue group) class, lane, comment, minutes and event count
"""
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from evalcore import iso, r4, sort_ids, num_key  # noqa: E402
from measure import run_all, per_issue_view, dump  # noqa: E402
from fixture_check import same, timeline_view  # noqa: E402

PROSE = {"why", "note", "_about"}


def compare(exp, got, path, out, notes):
    if isinstance(exp, dict):
        if not isinstance(got, dict):
            out.append({"path": path, "expected": exp, "computed": got, "pass": False})
            return
        for k, v in exp.items():
            if k in PROSE:
                notes.append({"path": path + "." + k, "text": v})
                continue
            compare(v, got.get(k, "<missing>"), path + "." + k, out, notes)
    elif isinstance(exp, list):
        if not isinstance(got, list) or len(exp) != len(got):
            out.append({"path": path, "expected": exp, "computed": got, "pass": False})
            return
        for n, (a, b) in enumerate(zip(exp, got)):
            compare(a, b, "%s[%d]" % (path, n), out, notes)
    else:
        out.append({"path": path, "expected": exp, "computed": got, "pass": same(exp, got)})


def expand(key, pre="FIX"):
    """'FIX-77..FIX-81' or 'FIX-82,FIX-83' or 'FIX-70' -> list of IDs."""
    if ".." in key:
        a, b = key.split("..")
        lo, hi = int(a.split("-")[1]), int(b.split("-")[1])
        return ["%s-%d" % (pre, n) for n in range(lo, hi + 1)]
    return [k.strip() for k in key.split(",")]


def owner_cases(run, exp_cases):
    ev = run.owner_events
    got = {}
    for key, e in exp_cases.items():
        ids = e.get("issues") if key == "base" else expand(key)
        es = [x for x in ev if x["issue"] in set(ids)]
        cls = sorted({x["class"] for x in es})
        lanes = sorted({x["lane"] for x in es if x["lane"]})
        if len(ids) == 1 and len(es) == 1:
            x = es[0]
            d = {"at": iso(x["at"]), "class": x["class"], "minutes": None if x["minutes"] is None else
                 (int(x["minutes"]) if float(x["minutes"]).is_integer() else x["minutes"])}
            if x["class"] == "agent":
                d["comment"] = x["comment"]
                d["lane"] = x["lane"]
            got[key] = d
        else:
            got[key] = {"class": cls[0] if len(cls) == 1 else "mixed:" + ",".join(cls), "events": len(es),
                        "lane": lanes[0] if len(lanes) == 1 else (None if not lanes else lanes),
                        "issues": [x for x in ids if any(y["issue"] == x for y in es)]}
    return got


def main(root, out_json, scratch):
    fx = os.path.join(root, "tests", "fixture_v13")
    run, M, full_files = run_all(os.path.join(fx, "units", "fixture.json"), os.path.join(fx, "snapshot"), scratch)
    exp = json.load(open(os.path.join(fx, "expected_v13.json"), encoding="utf-8"))
    got = {}
    for k, v in M.items():
        if isinstance(v, dict) and "all" in v:
            got[k] = v["all"]
    data = M["data"]
    # shapes the expected file uses
    got["K2"] = {"files": full_files, "total_retouch_pairs": M["K2"]["all"]["total_retouch_pairs"]}
    got["K3"] = dict(M["K3"]["all"], n_commits=M["K3"]["all"]["n"])
    nb = M["Q9"]["nobulk"]
    got["Q9"] = dict(M["Q9"]["all"], without_bulk_touched={
        "abandoned": nb["abandoned"]["value"], "de_start": nb["de_start"]["value"],
        "denominator": nb["abandoned"]["denominator"]})
    q6 = dict(M["Q6"]["all"])
    q6["scenarios"] = {k: {"evidence": run.issues[k].x["evidence_at_done"]} for k in exp["Q6"]["scenarios"]}
    q6["calibration"] = data["q6_calibration_counts_no_control"]
    got["Q6"] = q6
    q8 = dict(M["Q8"]["all"])
    q8["not_counted"] = {}
    for k in exp["Q8"]["not_counted"]:
        x = run.issues[k].x
        ok = x["completed"] and x["code_issue"] and not x["done_before_code"]
        q8["not_counted"][k] = "not counted" if ok else "counted"
    got["Q8"] = q8
    ob = data["owner_account_split"]
    got["owner_account_split"] = dict(ob, cases=owner_cases(run, exp["owner_account_split"]["cases"]))
    be = {"agent": data["bulk_event_classes"]["agent"], "owner": data["bulk_event_classes"]["owner"],
          "events": run.bulk_events,
          "alt_if_agent_bulk_events_do_not_mark_bulk_touched": data["bulk_touched_alt_if_agent_bulk_events_do_not_mark"],
          "not_bulk": {}}
    for k in exp["bulk_events"]["not_bulk"]:
        ids = expand(k)
        be["not_bulk"][k] = "not bulk" if not any(run.issues[i].x["bulk_touched"] for i in ids) else "bulk"
    got["bulk_events"] = be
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
    rev = set(M["K4"]["all"]["reverted_issues"])
    got["per_issue"] = {k: per_issue_view(run, run.issues[k], rev) for k in exp["per_issue"]}
    got["standing"] = {"listed": run.standing_listed, "detected": run.standing_detected,
                       "not_standing_50_comments_done": run.standing_50_done}
    got["timelines"] = {k: timeline_view(run, k, v) for k, v in exp["timelines"].items()}

    # the expected file writes the prose-map values as prose: check them by meaning
    exp_cmp = json.loads(json.dumps(exp))
    prose_maps = []
    for k, v in exp["Q8"]["not_counted"].items():
        exp_cmp["Q8"]["not_counted"][k] = "not counted"
        prose_maps.append({"path": "Q8.not_counted." + k, "text": v})
    for k, v in exp["bulk_events"]["not_bulk"].items():
        exp_cmp["bulk_events"]["not_bulk"][k] = "not bulk"
        prose_maps.append({"path": "bulk_events.not_bulk." + k, "text": v})

    res, notes = [], []
    for k, v in exp_cmp.items():
        if k in PROSE:
            notes.append({"path": k, "text": v})
            continue
        if k == "K2":
            compare(v["files"], got["K2"]["files"], "K2.files", res, notes)
            compare(v["total_retouch_pairs"], got["K2"]["total_retouch_pairs"], "K2.total_retouch_pairs", res, notes)
            for p in v.get("absent_files", []):
                res.append({"path": "K2.absent_files." + p, "expected": "absent",
                            "computed": "absent" if p not in full_files else "present", "pass": p not in full_files})
            continue
        compare(v, got.get(k, "<missing>"), k, res, notes)
    fails = [r for r in res if not r["pass"]]
    dump({"fixture": "tests/fixture_v13", "expected": "expected_v13.json", "method": "METHOD.md v1.3",
          "checked": len(res), "passed": len(res) - len(fails), "failed": len(fails),
          "status": "pass" if not fails else "fail", "results": res,
          "annotations_not_compared": notes, "prose_maps_checked_by_meaning": prose_maps},
         out_json)
    print("checked", len(res), "failed", len(fails), "annotations", len(notes))
    for r in fails[:80]:
        print("FAIL", r["path"], "expected", json.dumps(r["expected"])[:200], "got", json.dumps(r["computed"], default=str)[:200])


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2], sys.argv[3])
