"""Sensitivity checks the evaluator added beside three official readings. They change no reading.

Usage: python supplementary.py <unit.json> <snapshot_dir> <run_dir>
Writes <run_dir>/supplementary.json.

S-C1  C1 if a lane at its WIP cap is not counted as idle-with-work. The cap is the unit config's
      wip_cap_per_seat (default 2 active issues per seat); the official C1 ignores any cap.
S-Q5  Q5 counting only bugs whose target came from a cause phrase in the bug's description, not from a
      `related`/`similar` relation alone.
S-Q4  Q4 split by how the follow-up refers to the issue, and Q4 with follow-ups excluded when the only shared
      files match the unit config's supplementary_q4_exclude_files (glob patterns, for example generated page
      files that many issues touch). With no patterns, the second figure equals the official one.
S-C4  C4 split by whether the human interval started on the window's first local day or later.
"""
import fnmatch
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from evalcore import Run, H, r4, ratio, sort_ids, num_key  # noqa: E402
import metrics as MX  # noqa: E402

def main(unit, snap, rd):
    cfg = json.load(open(unit, encoding="utf-8"))
    cap = int(cfg.get("wip_cap_per_seat") or 2)
    excl = list(cfg.get("supplementary_q4_exclude_files") or [])

    def excluded_file(p):
        return any(fnmatch.fnmatch(p, g) for g in excl)
    run = Run(cfg, snap)
    run.derive()
    seed = cfg["seed"]
    out = {}

    # ---------- S-C1
    lines, excluded = MX.idle_lines(run)
    seats = {}
    for s, L in cfg["seat_lanes"].items():
        seats[L] = seats.get(L, 0) + 1
    hit, room, by_lane = 0, 0, {}
    for l in lines:
        w = run.workable(l["lane"], l["at"])
        L = l["lane"]
        e = by_lane.setdefault(L, {"lines": 0, "workable": 0, "workable_with_room": 0, "seats": seats.get(L, 1),
                                   "held_on": {}, "skipped": {}})
        e["lines"] += 1
        e["held_on"][l["issue"]] = e["held_on"].get(l["issue"], 0) + 1
        if not w:
            continue
        hit += 1
        e["workable"] += 1
        for k in w:
            e["skipped"][k] = e["skipped"].get(k, 0) + 1
        act = sum(1 for i in run.ns if L in i.lanes and i.stage_at(l["at"]) == "active")
        if act < cap * seats.get(L, 1):
            room += 1
            e["workable_with_room"] += 1
    out["S-C1"] = {
        "what": "IDLE lines with workable issues while the lane had fewer active issues than %d per seat" % cap,
        "cap_per_seat": cap,
        "official_C1": ratio(hit, len(lines)),
        "with_wip_cap": ratio(room, len(lines)),
        "by_lane": {L: {"seats": v["seats"], "official": ratio(v["workable"], v["lines"]),
                        "with_wip_cap": ratio(v["workable_with_room"], v["lines"]),
                        "idle_lines_posted_on": dict(sorted(v["held_on"].items(), key=lambda kv: (-kv[1], num_key(kv[0])))[:3]),
                        "most_skipped_workable": dict(sorted(v["skipped"].items(), key=lambda kv: (-kv[1], num_key(kv[0])))[:5])}
                 for L, v in sorted(by_lane.items())},
    }

    # ---------- S-Q5
    phrase = re.compile(r"(caused by|regress\w*( of| from)?|broke in|introduced (in|by))\s*:?\s*(" + cfg["id_regex"] + ")", re.I)
    den = [i for i in run.mature if i.x["code_issue"]]
    dset = {i.id for i in den}
    off, phr = {}, {}
    for b, tg in sorted(run.q5_bugs.items(), key=lambda kv: num_key(kv[0])):
        tgk = [t for t in tg if t in dset]
        if not tgk:
            continue
        off[b] = tgk[0]
        ph = {m.group(4).upper() for m in phrase.finditer(run.issues[b].raw.get("description") or "")}
        pk = [t for t in tgk if t in ph]
        if pk:
            phr[b] = pk[0]
    cnt = {}
    for b, t in phr.items():
        cnt[t] = cnt.get(t, 0) + 1
    units = [cnt.get(i.id, 0) for i in den]
    lo, hi = MX.boot(units, lambda s: sum(s) / len(s) * 100, seed)
    out["S-Q5"] = {
        "what": "Escaped defects per 100 mature code issues, counting only bugs that name the issue in a cause phrase",
        "official_count": len(off), "relation_only_count": len(off) - len(phr),
        "phrase_count": len(phr), "denominator": len(den),
        "phrase_per_100": r4(len(phr) / len(den) * 100), "phrase_per_100_ci90": [lo, hi],
        "phrase_bugs": phr,
    }

    # ---------- S-Q4
    kinds = {"relation": 0, "id_text_only": 0}
    with_fu, without_page_only = 0, 0
    examples_page_only = []
    for X in den:
        fus = X.x["follow_ups"]
        if not fus:
            continue
        with_fu += 1
        xfiles = set(X.x["files"])
        keep_any = False
        for yid in fus:
            Y = run.issues[yid]
            rel = any(r["other"] == X.id for r in Y.raw.get("relations") or []) or \
                any(r["other"] == Y.id for r in X.raw.get("relations") or [])
            kinds["relation" if rel else "id_text_only"] += 1
            shared = set()
            for c in run.by_issue_commits.get(Y.id, []):
                if X.x["last_commit"] < c["t"] <= X.x["last_commit"] + 72 * H:
                    shared |= xfiles & {p for p, _ in c["files"]}
            if any(not excluded_file(p) for p in shared):
                keep_any = True
        if keep_any:
            without_page_only += 1
        elif len(examples_page_only) < 10:
            examples_page_only.append(X.id)
    units = []
    for X in den:
        units.append(1 if X.x["follow_ups"] else 0)
    out["S-Q4"] = {
        "what": "Q4 follow-up pairs by kind of reference, and Q4 without follow-ups whose only shared files are excluded files",
        "official": ratio(with_fu, len(den)),
        "pairs_by_reference": kinds,
        "exclude_patterns": excl,
        "without_excluded_files_only": ratio(without_page_only, len(den)),
        "excluded_files_only_examples": sort_ids(examples_page_only),
    }
    out["S-Q5"]["bug_labelled_issues_total"] = sum(1 for i in run.issues.values() if set(i.labels) & set(cfg["bug_labels"]))
    out["S-Q5"]["bug_labelled_created_in_window"] = sum(1 for i in run.ns if set(i.labels) & set(cfg["bug_labels"]) and run.in_win(i.created))
    out["S-Q5"]["bug_labelled_with_cause_phrase"] = sum(1 for i in run.issues.values() if set(i.labels) & set(cfg["bug_labels"])
                                                        and phrase.search(i.raw.get("description") or ""))

    # ---------- skeptic follow-up checks (computed here so the report quotes code, not a subagent)
    after_done, after_done_bug = 0, 0
    for X in den:
        ys = [run.issues[y] for y in X.x["follow_ups"]]
        late = [Y for Y in ys if Y.created > X.x["completion"]]
        if late:
            after_done += 1
            if any(set(Y.labels) & set(cfg["bug_labels"]) for Y in late):
                after_done_bug += 1
    out["S-Q4"]["follow_up_created_after_done"] = ratio(after_done, len(den))
    out["S-Q4"]["bug_follow_up_created_after_done"] = ratio(after_done_bug, len(den))

    # C4 by entry day: the window's first local day vs later
    day2 = run.ws + 24 * H
    ent_first, ent_later = set(), set()
    for i in run.touched:
        for iv in i.intervals:
            if iv[0] == "human" and iv[1] < run.we and iv[2] > run.ws:
                (ent_first if iv[1] < day2 else ent_later).add(i.id)
    out["S-C4"] = {"what": "Touched issues with a human-wait interval starting on the window's first local day vs later",
                   "started_first_day": ratio(len(ent_first), len(run.touched)),
                   "started_later": ratio(len(ent_later), len(run.touched))}

    # C6 by lane
    smap = cfg["stage_map"]
    per = {}
    for l in lines:
        st, _ = MX.parse_counts(l["body"])
        for name in ("In Review", "Ready"):
            if name not in st:
                continue
            comp = sum(1 for i in run.ns if l["lane"] in i.lanes and i.stage_at(l["at"]) == smap[name])
            e = per.setdefault(l["lane"], {}).setdefault(name, {"n": 0, "stated": 0, "computed": 0, "exact": 0})
            e["n"] += 1
            e["stated"] += st[name]
            e["computed"] += comp
            e["exact"] += int(st[name] == comp)
    out["S-C6"] = {"what": "C6 In Review and Ready by author lane: mean stated vs mean computed",
                   "by_lane": {L: {nm: {"n": e["n"], "mean_stated": r4(e["stated"] / e["n"]),
                                        "mean_computed": r4(e["computed"] / e["n"]),
                                        "exact_match": ratio(e["exact"], e["n"])} for nm, e in v.items()}
                               for L, v in sorted(per.items())}}

    # Q8 with an own-ID post-done commit
    idre = re.compile(cfg["id_regex"])
    q8, own = [], []
    for i in run.completed:
        if not i.x["code_issue"]:
            continue
        late = [c for c in run.by_issue_commits.get(i.id, []) if (c["t"] - i.x["completion"]) / H > 2]
        if i.x["last_commit"] is not None and (i.x["last_commit"] - i.x["completion"]) / H > 2:
            q8.append(i.id)
            first_ids = [idre.findall(c.get("subject") or "")[:1] for c in late]
            if any(f and f[0] == i.id for f in first_ids):
                own.append(i.id)
    out["S-Q8"] = {"what": "Q8 issues with a commit more than 2 h after done whose subject leads with the issue's own ID",
                   "q8_recount": ratio(len(q8), sum(1 for i in run.completed if i.x["code_issue"])),
                   "own_id_leading": ratio(len(own), sum(1 for i in run.completed if i.x["code_issue"])),
                   "own_id_issues": sort_ids(own)}

    # C1 lane-mix reweighting of the before/after split
    M_c1 = MX.m_C1(run, [dict(l) for l in lines], excluded)
    bl = M_c1["by_lane"]
    bn = sum(v["before"]["denominator"] for v in bl.values())
    rew = sum(v["before"]["denominator"] * (v["after"]["value"] or 0) for v in bl.values() if v["after"]["denominator"]) / bn
    out["S-C1"]["after_rates_on_before_lane_mix"] = r4(rew)
    out["S-C1"]["lines_before_after_by_lane"] = {L: [v["before"]["denominator"], v["after"]["denominator"]] for L, v in sorted(bl.items())}

    # E1: 10+ files vs other code issues
    co = [i for i in run.completed if i.x["code_issue"]]
    big = [i.x["effort_tokens"] for i in co if i.x["f_files"] == "10+"]
    oth = [i.x["effort_tokens"] for i in co if i.x["f_files"] != "10+"]
    from evalcore import med as _med
    out["S-E1"] = {"what": "E1 median for 10+ file issues vs other completed code issues",
                   "ten_plus": {"n": len(big), "median": r4(_med(big))}, "other_code": {"n": len(oth), "median": r4(_med(oth))},
                   "ratio": r4(_med(big) / _med(oth))}

    # ---------- facts the report cites (counts of lists in metrics.json)
    owner = cfg.get("human_users") or []
    bulk = [b for b in run.bulk_events] if hasattr(run, "bulk_events") else []
    by_actor = {}
    for b in bulk:
        a = b["actor"] if isinstance(b, dict) else b[0]
        if a is None and isinstance(b, dict):  # v1.3 (M8): an event split from the owner account is keyed by lane
            a = "lane:%s" % b.get("lane")
        by_actor[a] = by_actor.get(a, 0) + 1
    out["facts"] = {"bulk_event_count": len(bulk), "bulk_events_by_actor": by_actor,
                    "bulk_events_by_human_users": sum(v for a, v in by_actor.items() if a in owner)}
    with open(os.path.join(rd, "supplementary.json"), "w", encoding="utf-8", newline="\n") as f:
        json.dump(out, f, indent=1, sort_keys=True, ensure_ascii=False)


if __name__ == "__main__":
    main(*sys.argv[1:4])
    print("ok")
