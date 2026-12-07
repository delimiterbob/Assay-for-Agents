"""Stage 2: measure (METHOD v1.3). Usage: python measure.py <unit.json> <snapshot_dir> <out_dir>

Writes metrics.json, verdict.json, issues.csv, hotspots.csv, timeline/, derived.json.
"""
import csv
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from evalcore import H, Run, iso, r4, sort_ids, num_key, pct  # noqa: E402
import metrics as MX  # noqa: E402


def dump(obj, path):
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        json.dump(obj, f, sort_keys=True, indent=1, ensure_ascii=False)
        f.write("\n")


def per_issue_view(run, i, reverted=()):
    x = i.x
    if i.standing:
        return {"standing": True, "lane": i.lane, "bulk_touched": x["bulk_touched"],
                "overhead_tokens": r4(x["overhead_tokens"])}
    d = {"standing": False, "lane": i.lane, "bulk_touched": x["bulk_touched"], "touched": x["touched"],
         "completion": iso(x["completion"]), "completed_cohort": x["completed"],
         "work_reverted": i.id in reverted,
         "effort_tokens": r4(x["effort_tokens"]), "code_issue": x["code_issue"],
         "abandoned": x["abandoned"], "de_start": x["de_start"],
         "canceled_in_window": x["canceled_in_window"], "duplicate": x["duplicate"],
         "reopened": x["reopened"], "reopen_hours": r4(x["reopen_hours"]),
         "q1_cohort": x["q1_cohort"], "bounces": x["bounces"], "rework_tokens": r4(x["rework_tokens"]),
         "evidence_at_done": x["evidence_at_done"], "cycle_hours": r4(x["cycle_hours"]),
         "mature": x["mature"], "has_follow_up": x["has_follow_up"]}
    if x["code_issue"] and x["completed"]:
        d["done_before_code"] = bool(x["done_before_code"])
    return d


def friction(run):
    """Section 5.7 friction score for completed-cohort issues."""
    lanes_p90 = {}
    groups = {}
    for i in run.completed:
        for L in (i.lanes or ["none"]):
            groups.setdefault(L, []).append(i)
    for L, g in groups.items():
        lanes_p90[L] = {
            "E1": pct([i.x["effort_tokens"] for i in g], 0.9),
            "F2": pct([i.x["cycle_hours"] for i in g if i.x["cycle_hours"] is not None], 0.9),
            "E2": pct([i.x["active_minutes"] for i in g], 0.9)}
    for i in run.ns:
        i.x["friction"] = None
    for i in run.completed:
        x = i.x
        s, why = 0, []
        if x["reopened"]:
            s += 3; why.append("reopened")
        if x["bounces"]:
            s += 2 * x["bounces"]; why.append("bounces:%d" % x["bounces"])
        if x["has_follow_up"]:
            s += 3; why.append("follow_up")
        if x["escaped_defects"]:
            s += 3; why.append("escaped_defect")
        if x["code_issue"] and x["done_before_code"]:
            s += 2; why.append("done_before_code")
        Ls = i.lanes or ["none"]

        def above(key, v):
            return v is not None and any(lanes_p90[L][key] is not None and v > lanes_p90[L][key] for L in Ls)
        if above("E1", x["effort_tokens"]):
            s += 2; why.append("E1_p90")
        if above("F2", x["cycle_hours"]):
            s += 1; why.append("F2_p90")
        if x["stale_hours"] > 24:
            s += 1; why.append("stale_blocked")
        if above("E2", x["active_minutes"]):
            s += 1; why.append("E2_p90")
        if not x["evidence_at_done"]:
            s += 1; why.append("no_evidence")
        x["friction"] = s
        x["friction_why"] = why
    return {L: {k: r4(v) for k, v in d.items()} for L, d in sorted(lanes_p90.items())}


def write_issues_csv(run, path):
    cols = ["id", "lane", "labels", "state_at_window_end", "touched", "completed", "completion", "mature",
            "bulk_touched", "q1_cohort", "reopened", "bounces", "entered_review", "has_follow_up", "escaped_defects",
            "evidence_at_done", "done_before_code", "code_issue", "lead_hours", "cycle_hours", "effort_tokens",
            "active_minutes", "rework_tokens", "tool_errors", "stale_hours", "de_start", "abandoned",
            "canceled_in_window", "f_type", "f_from_owner", "f_criteria", "f_desc_len", "f_priority", "f_family",
            "f_safety", "f_files", "friction", "friction_why"]
    with open(path, "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(cols)
        for i in run.ns:
            x = i.x
            if not (x["touched"] or x["completed"]):
                continue
            dbc = bool(x["done_before_code"]) if (x["code_issue"] and x["completed"]) else ""
            row = [i.id, i.lane, ";".join(sorted(i.labels)), x["stage_end"], x["touched"], x["completed"],
                   iso(x["completion"]) if x["completed"] else "", x["mature"], x["bulk_touched"], x["q1_cohort"],
                   x["reopened"], x["bounces"], x["entered_review"],
                   "" if x["has_follow_up"] is None else x["has_follow_up"], ";".join(sort_ids(x["escaped_defects"])),
                   x["evidence_at_done"], dbc, x["code_issue"], r4(x["lead_hours"]), r4(x["cycle_hours"]),
                   r4(x["effort_tokens"]), r4(x["active_minutes"]), r4(x["rework_tokens"]), x["tool_errors"],
                   r4(x["stale_hours"]), x["de_start"], x["abandoned"], x["canceled_in_window"], x["f_type"],
                   x["f_from_owner"], x["f_criteria"], x["f_desc_len"], x["f_priority"], x["f_family"],
                   x["f_safety"], x["f_files"], "" if x["friction"] is None else x["friction"],
                   ";".join(x.get("friction_why") or [])]
            w.writerow(["" if v is None else v for v in row])


def run_all(unit_path, snap, out):
    cfg = json.load(open(unit_path, encoding="utf-8"))
    run = Run(cfg, snap)
    run.derive()
    M, rows, lines = MX.compute(run)
    p90s = friction(run)
    os.makedirs(out, exist_ok=True)
    os.makedirs(os.path.join(out, "timeline"), exist_ok=True)
    # data quality and cohort facts
    born_done = [i.id for i in run.ns if not i.changes and i.state_name == "Done"
                 and i.raw.get("completed_at") and run.in_win(__import__("evalcore").T(i.raw["completed_at"]))]
    unmapped = sorted({iv[3] for i in run.issues.values() for iv in i.intervals if iv[0] == "other"})
    rb = __import__("re").compile(cfg["recovery_branch_regex"])
    rec = sorted([b for b in run.branches if rb.search(b["name"])], key=lambda b: b["name"])
    M["data"] = {
        "issues_total": len(run.issues), "non_standing": len(run.ns),
        "standing_listed": run.standing_listed, "standing_detected": run.standing_detected,
        "standing_50_comments_done": run.standing_50_done,
        "completed": len(run.completed), "mature_completed": len(run.mature),
        "mature_completed_code": len([i for i in run.mature if i.x["code_issue"]]),
        "completed_code": len([i for i in run.completed if i.x["code_issue"]]),
        "touched": len(run.touched), "done_entry_cohort": sum(1 for i in run.ns if i.x["done_entry_cohort"]),
        "q1_cohort": sum(1 for i in run.ns if i.x["q1_cohort"]),
        "bulk_touched_issues": len(run.bulk), "bulk_events": run.bulk_events,
        "bulk_event_classes": {k: sum(1 for e in run.bulk_events if e["class"] == k) for k in ("owner", "agent", "other")},
        "bulk_touched_alt_if_agent_bulk_events_do_not_mark": sort_ids(
            [k for k in run.bulk_nonagent if k in run.issues and not run.issues[k].standing]),
        "owner_account_split": run.owner_split_summary(),
        "q6_calibration_counts_no_control": MX.q6_calibration_counts(run),
        "provenance": {"present": run.provenance_present, "commits_with_rows": len(run.provenance),
                       "error_rows": run.provenance_errors},
        "bulk_touched_completed": sum(1 for i in run.completed if i.x["bulk_touched"]),
        "commit_copies_removed": len(run.dedupe_removed), "merge_commits": run.merge_count,
        "commits_deduped_nonmerge": len(run.commits),
        "commits_in_window": sum(1 for c in run.commits if run.in_win(c["t"])),
        "commit_ids_regex_differs_from_field": run.notes["commit_ids_regex_differs_from_field"],
        "born_done_in_window": len(born_done), "unmapped_states": unmapped,
        "recovery_branches": {"count": len(rec), "first": rec[0]["head_at"] if rec else None,
                              "last": max(b["head_at"] for b in rec) if rec else None},
        "turn_rows": len(run.turns),
        "friction_lane_p90": p90s,
        "completed_no_lane": sum(1 for i in run.completed if i.lane == "none"),
        "completed_multi_lane": sum(1 for i in run.completed if i.lane == "multi"),
        "blocked_intervals_no_blocker": sum(1 for b in run.blocked_intervals if b["no_blocker"]),
        "window": [cfg["window_start"], cfg["window_end"]], "as_of": cfg["as_of"],
        "friction_score_dist": {str(k): sum(1 for i in run.mature if i.x["friction"] == k)
                                for k in sorted({i.x["friction"] for i in run.mature})},
    }
    # K2 full -> hotspots.csv, top 25 in metrics
    files = M["K2"]["all"]["files"]
    order = sorted(files.items(), key=lambda kv: (-kv[1]["retouch_pairs"], -kv[1]["commits"], kv[0]))
    with open(os.path.join(out, "hotspots.csv"), "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(["path", "commits", "issues", "retouch_pairs"])
        for p, v in order:
            w.writerow([p, v["commits"], v["issues"], v["retouch_pairs"]])
    full_files = files
    if len(files) > 60:
        M["K2"]["all"]["files"] = None
    M["K2"]["all"]["top_25"] = [dict(path=p, **v) for p, v in order[:25]]
    M["K2"]["all"]["files_count"] = len(files)
    with open(os.path.join(out, "timeline", "hourly_review_active.csv"), "w", encoding="utf-8", newline="") as f:
        lanes = cfg["lanes"] + ["none"]
        w = csv.writer(f, lineterminator="\n")
        w.writerow(["hour_utc"] + ["review_" + L for L in ["all"] + lanes] + ["active_" + L for L in ["all"] + lanes])
        for t, rv, ac in rows:
            w.writerow([iso(t)] + [rv[L] for L in ["all"] + lanes] + [ac[L] for L in ["all"] + lanes])
    write_issues_csv(run, os.path.join(out, "issues.csv"))
    dump(M, os.path.join(out, "metrics.json"))
    # derived per-issue facts for stage 3 (sampling, case files)
    der = {}
    for i in run.ns:
        x = i.x
        if not (x["completed"] or x["touched"]):
            continue
        der[i.id] = {"completed": x["completed"], "mature": x["mature"], "friction": x["friction"],
                     "friction_why": x.get("friction_why"), "reopened": x["reopened"],
                     "has_follow_up": x["has_follow_up"], "escaped_defects": sort_ids(x["escaped_defects"]),
                     "evidence_at_done": x["evidence_at_done"], "completion": iso(x["completion"]),
                     "lane": i.lane, "code_issue": x["code_issue"]}
    der["_reverted_issues"] = sort_ids([k["issue"] for k in M["K4"]["all"]["list"] if k["issue"]])
    der["_k4"] = [{"hash": k["hash"], "issue": k["issue"], "by_message": k["by_message"],
                   "hand_revert": k["hand_revert"]} for k in M["K4"]["all"]["list"]]
    dump(der, os.path.join(out, "derived.json"))
    return run, M, full_files


if __name__ == "__main__":
    run, M, _ = run_all(sys.argv[1], sys.argv[2], sys.argv[3])
    print("ok", M["data"]["completed"], "completed")
