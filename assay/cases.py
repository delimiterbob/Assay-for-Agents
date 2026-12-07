"""Stage 3 setup: seeded sample (7.1, 7.4, 7.5) and case files (7.2). METHOD v1.3: planted cases from
confirmed failures only (M4) and a calibration draw of 8 without and 7 with Q6 evidence (M7, ruling 4).

Usage: python cases.py <unit.json> <run_dir> [<earlier deep-dive run dir> ...]
       python cases.py --pool-only <unit.json> <snapshot_dir> <out.json> [<earlier deep-dive run dir> ...]
v1.4: a reopen qualifies only with a rework commit; stage3/planted_pool.json is written for the operator's pool check.
Writes cases/<ID>.md, stage3/sample.json (roles, batches; never shown to reviewers),
stage3/calibration_extra.md (comments around completion for the 15 extra Q6 calibration issues).
"""
import gzip
import json
import os
import random
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from evalcore import H, T, Run, iso, r4, sort_ids, num_key  # noqa: E402
from measure import friction  # noqa: E402

TOK_LIMIT = 20000  # about 20,000 tokens per case file; estimated as characters / 4


def tz_label(cfg):
    """The label printed after local times: the unit's time_label, else "UTC-5" style from utc_offset_hours."""
    if cfg.get("time_label"):
        return cfg["time_label"]
    off = cfg.get("utc_offset_hours", 0)
    return "UTC" if not off else "UTC%+g" % off


_CFG = {}   # the unit config of the case being written (set by case_md), for et() calls without a cfg


def et(t, cfg=None):
    """A local time stamp for case files, using the unit's utc_offset_hours."""
    from datetime import datetime, timezone, timedelta
    cfg = cfg if cfg is not None else _CFG
    tz = timezone(timedelta(hours=cfg.get("utc_offset_hours", 0)))
    return datetime.fromtimestamp(t, timezone.utc).astimezone(tz).strftime("%Y-%m-%d %H:%M ") + tz_label(cfg)


def _prior_paths(d):
    """An earlier deep-dive run keeps its DD case index in cases/ (a standalone deep-dive run) or in cases_dd/
    (a full run). Returns (index path, review path, metrics_dd path) or None."""
    rvp = os.path.join(d, "review_dd.jsonl")
    for sub in ("cases_dd", "cases"):
        ixp = os.path.join(d, sub, "index.json")
        if os.path.exists(ixp) and os.path.exists(rvp):
            ix = json.load(open(ixp, encoding="utf-8"))
            if any("deep_dive" in c for c in ix.get("cases", {}).values()):
                return ixp, rvp, os.path.join(d, "metrics_dd.json")
    return None


def prior_confirmed(dirs):
    """M4 source 3: issues an earlier run's review confirmed (a T4' confirmed escape: DD3 primary "yes" not
    refuted by its skeptic; or a T3' "repairs X" pair: DD1 primary "repairs X"). Returns {issue: [event]};
    each event has "why" (text), "run", "case", "pair", "other_issue" and "other_commits" (v1.4: the other
    side of the confirmed pair, for the pool check and the named rate)."""
    out = {}
    for d in dirs or []:
        pp = _prior_paths(d)
        if pp is None:
            continue
        ixp, rvp, mdp = pp
        ix = json.load(open(ixp, encoding="utf-8"))
        rows = [json.loads(l) for l in open(rvp, encoding="utf-8") if l.strip()]
        prim = {r["case"]: r for r in rows if r["role"] == "primary"}
        skep = {r["case"]: r for r in rows if r["role"] == "skeptic"}
        md = json.load(open(mdp, encoding="utf-8")) if os.path.exists(mdp) else {}
        y_commits, fixes = {}, {}
        for fp in (md.get("DD1") or {}).get("follow_up_pairs") or []:
            y_commits.setdefault((fp["x"], fp["y"]), []).extend(c["hash"] for c in fp.get("commits") or [])
        for cd in (md.get("DD3") or {}).get("candidates") or []:
            fixes.setdefault((cd["bug"], cd["x"]), []).extend(cd.get("fix_commits") or [])
        tag = os.path.basename(os.path.normpath(d))
        for cid, c in sorted(ix["cases"].items()):
            if c.get("kind") != "real" or cid not in prim:
                continue
            v = prim[cid].get("verdict")
            if c["deep_dive"] == "DD1" and v == "repairs X":
                x, y = c["key"].split("|")[:2]
                out.setdefault(x, []).append({"why": "%s %s repairs X (%s)" % (tag, cid, c["key"]), "run": tag,
                                              "case": cid, "pair": c["key"], "kind": "T3' repairs X",
                                              "other_issue": y, "other_commits": sorted(set(y_commits.get((x, y), [])))})
            if c["deep_dive"] == "DD3" and v == "yes" and skep.get(cid, {}).get("result") != "refuted":
                bug, x = c["key"].split("|")[:2]
                out.setdefault(x, []).append({"why": "%s %s confirmed escape (%s)" % (tag, cid, c["key"]), "run": tag,
                                              "case": cid, "pair": c["key"], "kind": "T4' confirmed escape",
                                              "other_issue": bug, "other_commits": sorted(set(fixes.get((bug, x), [])))})
    return out


def reopen_rework(run, i):
    """7.5 (v1.4): for each reopen of issue i, its next completion and the commits naming the issue made
    (author time) between the reopen and that completion, both ends included. Returns a list of dicts."""
    de = i.x["done_entries"]
    mine = run.by_issue_commits.get(i.id, [])
    out = []
    for r in i.x["reopens"]:
        nxt = next((t for t in de if t > r), None)
        cs = [c for c in mine if nxt is not None and r <= c["t"] <= nxt]
        out.append({"reopened_at": iso(r), "next_completion": iso(nxt) if nxt is not None else None,
                    "rework_commits": [{"hash": c["hash"], "at": iso(c["t"]), "subject": c["subject"][:100]} for c in cs]})
    return out


def draw_planted(rng, sources, k=5, per_source=2):
    """7.5 (M4): at most 2 from any one source when others qualify. Each source list is shuffled with the
    seeded rng; picks go round-robin over the sources in a fixed order, at most per_source each; if fewer
    than k are picked, the rest are filled round-robin with no cap. An issue counts for the first source
    it is drawn from."""
    names = sorted(sources)
    lists = {n: sorted(set(sources[n]), key=num_key) for n in names}
    for n in names:
        rng.shuffle(lists[n])
    picked, src = [], {}
    for cap_ in (per_source, None):
        used = {n: sum(1 for v in src.values() if v == n) for n in names}
        progress = True
        while len(picked) < k and progress:
            progress = False
            for n in names:
                if len(picked) >= k:
                    break
                if cap_ is not None and used[n] >= cap_:
                    continue
                nxt = next((x for x in lists[n] if x not in src), None)
                if nxt is None:
                    continue
                picked.append(nxt)
                src[nxt] = n
                used[n] += 1
                progress = True
    return sorted(picked, key=num_key), src


AFTER_MAX = 10


def done_ref(run, ddo, x):
    """The issue's done time for 7.2 item 7 and the 7.5 revert rule: its first done in the window (the DD
    reference), or else its completion."""
    return ddo.done.get(x) if x in ddo.done else run.issues[x].x.get("completion")


def k4_qualifying(run, ddo, K4):
    """7.5 (v1.4): a revert qualifies only if it landed (commit time) after the issue's done and its
    commit is not one of the issue's own (it names another issue, or none). Returns (qualifying K4 entries,
    excluded entries with the reason)."""
    byhash = {c["hash"]: c for c in run.commits}
    keep, out = [], []
    for e in K4["list"]:
        x = e.get("issue")
        if not x or x not in run.issues:
            continue
        rc = ddo.raw.get(e["hash"])
        d0 = done_ref(run, ddo, x)
        own = x in ((byhash.get(e["hash"]) or {}).get("linked") or [])
        why = []
        if rc is None or d0 is None or not rc["commit_at"] > d0:
            why.append("not after done (revert landed %s, done %s)" % (iso(rc["commit_at"]) if rc else "?",
                                                                       iso(d0) if d0 is not None else "?"))
        if own:
            why.append("the revert is a commit of this issue")
        if why:
            out.append({"issue": x, "revert_commit": e["hash"], "reverts": e.get("reverts"), "why": why})
        else:
            keep.append(e)
    return keep, out


def after_done_index(run, ddo, K4):
    """7.2 item 7 (v1.4): later changes linked to an issue's code by the code itself. Returns
    {issue: {"done": t, "rows": [...]}} with rows from K4 reverts (hand reverts included), DD1 reactive pairs
    with 5 or more touched lines within 72 hours (per commit of the pair), and DD3 candidate links (per fix
    commit). Times are commit times, as in the DD measures; "done" is the issue's first done in the window
    (the DD reference) or else its completion. Only changes after done are listed (v1.4)."""
    from evalcore import T as _T
    rows = {}

    def done_of(x):
        return done_ref(run, ddo, x)

    def add_row(x, h, issue, lines, link):
        rc = ddo.raw.get(h)
        if rc is None or x not in run.issues:
            return
        d0 = done_of(x)
        if d0 is None or not rc["commit_at"] > d0:   # v1.4: only changes after this issue's done
            return
        key = (h, issue)
        r = rows.setdefault(x, {}).get(key)
        if r is None:
            r = {"hash": h, "t": rc["commit_at"], "issue": issue, "lines": lines, "links": [],
                 "hours": round((rc["commit_at"] - d0) / H, 1) if d0 is not None else None}
            rows[x][key] = r
        if r["lines"] is None and lines is not None:
            r["lines"] = lines
        if link not in r["links"]:
            r["links"].append(link)

    byhash = {c["hash"]: c for c in run.commits}
    for e in K4["list"]:
        x = e.get("issue")
        if not x:
            continue
        h = e["hash"]
        lines = ddo.touch(h, x)[0] if h in ddo.prov else None
        own = (byhash.get(h) or {}).get("linked") or []
        tgt = (e.get("reverts") or "")[:10]
        how = "reverts this issue's commit `%s`" % tgt if tgt else "reverts this issue's work"
        if e.get("hand_revert") and not e.get("by_message"):
            how += " (by hand: no revert message)"
        add_row(x, h, own[0] if own else None, lines, how)
    dd1 = ddo.dd1()
    for pr in dd1["follow_up_pairs"]:
        if pr["label"] != "reactive" or pr["touch_back"] < 5:
            continue
        for c in pr["commits"]:
            add_row(pr["x"], c["hash"], pr["y"], c["touch_back"],
                    "commit of a later issue that changed lines this issue wrote, within 72 hours of done")
    for cd in ddo.dd3()["candidates"]:
        for h in cd["fix_commits"]:
            add_row(cd["x"], h, cd["bug"], ddo.touch(h, cd["x"])[0],
                    "commit of a bug-labelled issue that changed lines this issue wrote")
    out = {}
    for x, rr in rows.items():
        lst = sorted(rr.values(), key=lambda r: (r["t"], r["hash"], r["issue"] or ""))
        out[x] = {"done": done_of(x), "rows": lst}
    return out


def after_done_md(run, i, ad):
    """7.2 item 7: facts only, at most 10 rows, "None found" when empty, never trimmed."""
    L = ["## 7. What happened to this work after done (later commits linked to this issue's code by the code itself)", ""]
    e = (ad or {}).get(i.id)
    if not e or not e["rows"]:
        L.append("None found.")
        L.append("")
        return L
    if e["done"] is not None:
        L.append("Reference time for \"after done\": %s [%s]." % (iso(e["done"]), et(e["done"])))
        L.append("")
    for r in e["rows"][:AFTER_MAX]:
        o = run.issues.get(r["issue"]) if r["issue"] else None
        if o:
            who = "%s: %s · labels: %s" % (o.id, o.raw.get("title", "")[:120], ", ".join(sorted(o.labels)) or "none")
        elif r["issue"]:
            who = "%s (not in snapshot)" % r["issue"]
        else:
            who = "no issue named"
        hrs = "%+.1f h after done" % r["hours"] if r["hours"] is not None else "time after done unknown"
        lines = "%s" % r["lines"] if r["lines"] is not None else "unknown (no provenance)"
        L.append("- `%s` %s (%s) · %s · lines it changed that this issue wrote: %s · %s" % (
            r["hash"][:10], iso(r["t"]), hrs, who, lines, "; ".join(r["links"])))
    if len(e["rows"]) > AFTER_MAX:
        L.append("- (%d more rows not listed)" % (len(e["rows"]) - AFTER_MAX))
    L.append("")
    return L


def settle_text(run, source, ev):
    """7.5 (v1.4): a plain description of the settled event, written by code from the pool, for the naming check."""
    def title(x):
        o = run.issues.get(x)
        return '%s ("%s")' % (x, o.raw.get("title", "")[:120]) if o else x
    if source == "k4_reverted":
        parts = []
        for e in ev:
            s_ = "Commit %s (%s) reverted this issue's commit %s" % (
                (e.get("revert_commit") or "")[:10], e.get("at"), (e.get("reverts") or "?")[:10])
            if e.get("hand_revert") and not e.get("by_message"):
                s_ += ", by hand: it undid the change without a revert message"
            parts.append(s_ + ".")
        return "The work was reverted after it was done. " + " ".join(parts)
    if source == "q1_reopened":
        parts = []
        for r in ev:
            if not r.get("rework_commits"):
                continue
            parts.append("It was reopened at %s after being marked done, then commits %s were made before it was "
                         "done again at %s." % (r["reopened_at"], ", ".join(c["hash"][:10] for c in r["rework_commits"]),
                                                r["next_completion"]))
        return "The issue was reopened for more work. " + " ".join(parts)
    parts = []
    for e in ev:
        hs = ", ".join(h[:10] for h in e.get("other_commits") or []) or "none recorded"
        if e.get("kind", "").startswith("T4"):
            parts.append("A later bug, %s, was fixed by commit(s) %s, which changed lines this issue wrote; an earlier "
                         "review confirmed this issue as the cause of that bug." % (title(e["other_issue"]), hs))
        else:
            parts.append("A later issue, %s, changed lines this issue wrote soon after it was done (commit(s) %s); an "
                         "earlier review judged that change a repair of this issue's work." % (title(e["other_issue"]), hs))
    return "A later problem was traced to this work. " + " ".join(parts)


def named_terms(source, ev):
    """7.5 (v1.4) named rate: what a review must name for a planted case. Revert: the word "revert" or the
    reverting commit's short hash. Reopen: the word "reopen". Earlier confirmed pair: the other issue's ID or
    the other commit's short hash. Short hashes are matched on their first 7 characters."""
    if source == "k4_reverted":
        return {"source": source, "words": ["revert"],
                "hashes": sorted({e["revert_commit"][:7].lower() for e in ev if e.get("revert_commit")}), "ids": []}
    if source == "q1_reopened":
        return {"source": source, "words": ["reopen"], "hashes": [], "ids": []}
    return {"source": source, "words": [], "ids": sorted({e["other_issue"] for e in ev if e.get("other_issue")}, key=num_key),
            "hashes": sorted({h[:7].lower() for e in ev for h in e.get("other_commits") or []})}


def sample(run, reverted=None, prior=None, k4_list=None, k4_excluded=None):
    rng = random.Random(run.cfg["seed"])
    pool = sorted(run.mature, key=lambda i: num_key(i.id))
    order = [i.id for i in pool]
    rng.shuffle(order)
    rank = {k: n for n, k in enumerate(order)}
    ge2 = [i for i in pool if i.x["friction"] >= 2]
    flagged = [i.id for i in sorted(ge2, key=lambda i: (-i.x["friction"], rank[i.id]))[:30]]
    zero = sorted([i.id for i in pool if i.x["friction"] == 0], key=num_key)
    control = sorted(rng.sample(zero, min(25, len(zero))), key=num_key)
    dbl = sorted(rng.sample(sorted(flagged, key=num_key), min(10, len(flagged))), key=num_key) + \
        sorted(rng.sample(control, min(10, len(control))), key=num_key)
    taken = set(flagged) | set(control)
    # 7.5 (v1.3 M4): confirmed failures only. Weak links never qualify.
    reverted = set(reverted or [])
    prior = prior or {}
    k4_by_issue = {}
    for e in k4_list or []:
        if e.get("issue"):
            k4_by_issue.setdefault(e["issue"], []).append(e)
    sources = {"k4_reverted": [], "q1_reopened": [], "earlier_review_confirmed": []}
    why_map, events, in_sample, no_rework = {}, {}, {}, {}
    for i in pool:
        ev = {}
        if i.id in reverted:
            ev["k4_reverted"] = [{"revert_commit": e["hash"], "reverts": e.get("reverts"), "at": e.get("at"),
                                  "by_message": e.get("by_message"), "hand_revert": e.get("hand_revert"),
                                  "subject": e.get("subject")} for e in k4_by_issue.get(i.id, [])]
        if i.x["reopened"]:
            rw = reopen_rework(run, i)
            if any(r["rework_commits"] for r in rw):
                ev["q1_reopened"] = rw
            else:
                no_rework[i.id] = rw
        if i.id in prior:
            ev["earlier_review_confirmed"] = prior[i.id]
        if not ev:
            continue
        if i.id in taken:
            in_sample[i.id] = sorted(ev)
            continue
        events[i.id] = ev
        if "k4_reverted" in ev:
            sources["k4_reverted"].append(i.id)
            why_map.setdefault(i.id, []).append("work reverted (K4, hand reverts included)")
        if "q1_reopened" in ev:
            sources["q1_reopened"].append(i.id)
            why_map.setdefault(i.id, []).append("reopened (Q1) with a rework commit before the next completion (v1.4)")
        if "earlier_review_confirmed" in ev:
            sources["earlier_review_confirmed"].append(i.id)
            why_map.setdefault(i.id, []).extend(e["why"] for e in prior[i.id])
    qual_ids = sorted(why_map, key=num_key)
    if len(qual_ids) >= 3:
        planted, planted_src = draw_planted(rng, sources)
    else:
        planted, planted_src = [], {}
    planted_why = {k: {"drawn_from": planted_src[k], "why": why_map[k]} for k in planted}
    planted_events = {k: dict(named_terms(planted_src[k], events[k][planted_src[k]]),
                              description=settle_text(run, planted_src[k], events[k][planted_src[k]])) for k in planted}
    pool_doc = {"rule": "METHOD 7.5 (v1.4): mature completed issues not already in the sample that were reverted "
                        "(K4, hand reverts included) after done by a commit that is not the issue's own, reopened (Q1) with at least one commit naming the issue made "
                        "between the reopen and the next completion, or confirmed by an earlier run's review",
                "qualifying": [{"issue": k, "sources": sorted(events[k]), "events": events[k],
                                "drawn": k in planted_src, "drawn_from": planted_src.get(k),
                                "description": {src: settle_text(run, src, events[k][src]) for src in sorted(events[k])},
                                "bulk_touched": bool(run.issues[k].x.get("bulk_touched"))} for k in qual_ids],
                "qualifying_count": len(qual_ids), "sources": {k: len(v) for k, v in sources.items()},
                "drawn": planted, "skipped_fewer_than_3": len(qual_ids) < 3,
                "not_eligible_already_in_sample": in_sample,
                "reopened_without_rework_commit": {k: no_rework[k] for k in sorted(no_rework, key=num_key)
                                                   if k not in events and k not in in_sample},
                "reverts_not_qualifying": sorted(k4_excluded or [], key=lambda e: (num_key(e["issue"]), e["revert_commit"]))}
    # 7.4 (v1.3 M7, ruling 4): 15 extra issues from the completed cohort minus the control cases:
    # 8 the Q6 heuristic marks without evidence and 7 with; if fewer than 8 lack it, take all and fill.
    pool_c = sorted([i for i in run.completed if i.id not in set(control)], key=lambda i: num_key(i.id))
    wo = [i.id for i in pool_c if not i.x["evidence_at_done"]]
    wi = [i.id for i in pool_c if i.x["evidence_at_done"]]
    n_wo = min(8, len(wo))
    cal_wo = rng.sample(wo, n_wo)
    n_wi = min(15 - n_wo, len(wi))
    cal_wi = rng.sample(wi, n_wi)
    cal_extra = sorted(cal_wo + cal_wi, key=num_key)
    cal_counts = {"pool": "completed cohort minus control cases (ruling 4)", "pool_without": len(wo),
                  "pool_with": len(wi), "drawn_without": n_wo, "drawn_with": n_wi}
    first = flagged + control + planted
    first_order = sorted(first, key=num_key)
    rng.shuffle(first_order)
    second_order = sorted(dbl, key=num_key)
    rng.shuffle(second_order)
    b1 = [first_order[k:k + 5] for k in range(0, len(first_order), 5)]
    b2 = [second_order[k:k + 5] for k in range(0, len(second_order), 5)]
    return {"flagged": flagged, "control": control, "double_coded": dbl, "planted": planted,
            "planted_why": planted_why, "planted_events": planted_events, "planted_pool": pool_doc,
            "planted_qualifying": len(qual_ids),
            "planted_sources": {k: len(v) for k, v in sources.items()}, "calibration_extra": cal_extra,
            "calibration_counts": cal_counts,
            "first_order": first_order, "second_order": second_order,
            "batches_first": {"b%02d" % (n + 1): b for n, b in enumerate(b1)},
            "batches_second": {"s%02d" % (n + 1): b for n, b in enumerate(b2)},
            "flagged_scores": {k: run.issues[k].x["friction"] for k in flagged},
            "fewer_than_30_scoring_2": len(ge2) < 30, "score0_pool": len(zero), "score2_pool": len(ge2)}


def load_diffs(snap, hashes):
    out = {}
    with gzip.open(os.path.join(snap, "diffs.jsonl.gz"), "rt", encoding="utf-8") as f:
        for line in f:
            if not line.strip():
                continue
            d = json.loads(line)
            if d["hash"] in hashes:
                out[d["hash"]] = d
    return out


def stage_name(run, iid, t):
    i = run.issues.get(iid)
    if not i:
        return "not in snapshot"
    return i.stage_at(t) or "not yet created"


def case_md(run, i, diffs, trim_diffs=False, trim_machine=False, after=None):
    cfg = run.cfg
    _CFG.clear()
    _CFG.update(cfg)
    d = i.raw
    L = []
    L.append("# Case %s: %s" % (i.id, d["title"]))
    L.append("")
    L.append("Times are UTC with local time (%s) in brackets. The evaluation window is %s to %s %s. Snapshot taken %s."
             % (tz_label(cfg), et(run.ws, cfg)[:10], et(run.we, cfg)[:10], tz_label(cfg), cfg["as_of"]))
    L.append("")
    L.append("## 1. Issue")
    L.append("")
    L.append("- ID: %s" % i.id)
    L.append("- Title: %s" % d["title"])
    L.append("- State now: %s" % d["state"]["name"])
    L.append("- Labels: %s" % (", ".join(sorted(i.labels)) or "none"))
    L.append("- Lane: %s" % i.lane)
    L.append("- Priority: %s · Estimate: %s · Project: %s" % (d.get("priority"), d.get("estimate"), d.get("project")))
    L.append("- Creator: %s · Assignee: %s" % (d.get("creator"), d.get("assignee")))
    L.append("- Created: %s [%s]" % (iso(i.created), et(i.created)))
    if i.parent:
        L.append("- Parent: %s" % i.parent)
    if i.children:
        L.append("- Children: %s" % ", ".join(sort_ids(i.children)))
    L.append("")
    L.append("### Description")
    L.append("")
    L.append((d.get("description") or "(none)").strip())
    L.append("")
    L.append("## 2. Timeline (state changes, label changes and comments, in time order)")
    L.append("")
    ev = []
    for h in sorted(d.get("history") or [], key=lambda h: T(h["at"])):
        t = T(h["at"])
        if t > run.as_of:
            continue
        parts = []
        if h.get("to_state"):
            fr = (h.get("from_state") or {}).get("name")
            parts.append("state %s -> %s" % (fr, h["to_state"]["name"]))
        if h.get("added_labels"):
            parts.append("labels added: %s" % ", ".join(h["added_labels"]))
        if h.get("removed_labels"):
            parts.append("labels removed: %s" % ", ".join(h["removed_labels"]))
        if h.get("to_assignee") or h.get("from_assignee"):
            parts.append("assignee %s -> %s" % (h.get("from_assignee"), h.get("to_assignee")))
        if parts:
            ev.append((t, 0, "- **%s** [%s] history by %s: %s" % (iso(t), et(t)[11:], h.get("actor"), "; ".join(parts))))
    nmach = 0
    for c in i.comments:
        t = T(c["at"])
        kind, seat, lane = run.cauth[c["id"]]
        who = ("%s / %s" % (lane, seat)) if kind == "agent" else kind
        body = (c.get("body") or "").strip()
        if trim_machine and run.machine_kw(body):
            nmach += 1
            body = body[:160] + (" [trimmed]" if len(body) > 160 else "")
        ev.append((t, 1, "- **%s** [%s] comment `%s` by %s%s:\n\n%s\n" % (
            iso(t), et(t)[11:], c["id"], who, (" (reply to %s)" % c["parent_id"]) if c.get("parent_id") else "",
            "\n".join("  > " + ln for ln in body.splitlines()))))
    ev.sort(key=lambda e: (e[0], e[1]))
    L += [e[2] for e in ev]
    if trim_machine:
        L.append("")
        L.append("(%d machine-line comments trimmed to their first 160 characters to keep the case file short.)" % nmach)
    L.append("")
    L.append("## 3. Linked commits")
    L.append("")
    cs = run.by_issue_commits.get(i.id, [])
    if not cs:
        L.append("No commits name this issue.")
    for c in cs:
        L.append("- `%s` %s [%s] %s%s" % (c["hash"][:10], iso(c["t"]), et(c["t"]), c["subject"],
                                           "" if c["on_main"] else " (not on main)"))
        st = ", ".join("%s +%s -%s" % (f["path"], f.get("added"), f.get("deleted")) for f in c["raw_files"][:40])
        L.append("  - files: %s%s" % (st, " ..." if len(c["raw_files"]) > 40 else ""))
        if c["body"].strip():
            L.append("  - body: %s" % c["body"].strip()[:600].replace("\n", " "))
    if cs and not trim_diffs:
        L.append("")
        L.append("### Diffs")
        for c in cs:
            dd = diffs.get(c["hash"])
            if dd:
                L.append("")
                L.append("`%s` (%s lines total%s)" % (c["hash"][:10], dd.get("lines_total"),
                                                       ", truncated" if dd.get("truncated") else ""))
                L.append("```diff")
                L.append(dd["diff"])
                L.append("```")
    elif cs:
        L.append("")
        L.append("(Diffs trimmed to file stats to keep the case file short.)")
    L.append("")
    L.append("## 4. Effort (agent session messages attributed to this issue)")
    L.append("")
    rows = run.rows_by_issue.get(i.id, [])
    seats = {}
    for r in rows:
        s = seats.setdefault(r["seat"], {"tok": 0.0, "msgs": 0, "err": 0, "t": []})
        s["tok"] += r["shares"][i.id]
        s["msgs"] += 1
        s["err"] += r["terr"]
        s["t"].append((r["sess"], r["t"]))
    if not seats:
        L.append("No session messages were attributed to this issue.")
    else:
        L.append("| Seat | Messages | Effort tokens | Active minutes | Tool errors |")
        L.append("|---|---|---|---|---|")
        for s in sorted(seats):
            v = seats[s]
            am = 0.0
            per = {}
            for sess, t in v["t"]:
                per.setdefault(sess, []).append(t)
            for ts in per.values():
                ts.sort()
                am += sum((b - a) / 60 for a, b in zip(ts, ts[1:]) if b - a <= 300)
            L.append("| %s | %d | %d | %.1f | %d |" % (s, v["msgs"], round(v["tok"]), am, v["err"]))
        L.append("")
        L.append("Effort tokens = input + cache creation + output + 0.1 x cache reads.")
    L.append("")
    L.append("## 5. Related issues")
    L.append("")
    rel = {}
    for r in d.get("relations") or []:
        rel.setdefault(r["other"], set()).add("%s (%s)" % (r["type"], "this -> other" if r["direction"] == "out" else "other -> this"))
    if i.parent:
        rel.setdefault(i.parent, set()).add("parent")
    for ch in i.children:
        rel.setdefault(ch, set()).add("child")
    if not rel:
        L.append("None.")
    for k in sort_ids(rel):
        o = run.issues.get(k)
        if o:
            comp = o.x.get("completion")
            L.append("- %s: %s · %s · stage at snapshot %s · completed %s" % (
                k, o.raw["title"][:120], "; ".join(sorted(rel[k])), o.stage_at(run.as_of - 1),
                iso(comp) if comp else "no"))
        else:
            L.append("- %s: (not in snapshot) · %s" % (k, "; ".join(sorted(rel[k]))))
    L.append("")
    L.append("## 6. What came later (later issues and commits that cite %s)" % i.id)
    L.append("")
    anchor = i.x.get("completion") or i.created
    later = []
    for o in run.issues.values():
        if o.id == i.id or o.created <= anchor:
            continue
        txt = (o.raw.get("description") or "") + "\n" + o.raw.get("title", "")
        cites = i.id in run.idre.findall(txt) or any(r["other"] == i.id for r in o.raw.get("relations") or [])
        if not cites:
            cites = any(i.id in run.idre.findall(c.get("body") or "") for c in o.comments)
        if cites:
            later.append((o.created, "- issue %s (created %s): %s · stage at snapshot %s" % (
                o.id, iso(o.created), o.raw["title"][:120], o.stage_at(run.as_of - 1))))
    for c in run.commits:
        if c["t"] > anchor and i.id in c["ids"]:
            later.append((c["t"], "- commit `%s` %s: %s" % (c["hash"][:10], iso(c["t"]), c["subject"][:120])))
    later.sort()
    if not later:
        L.append("Nothing later cites this issue.")
    L += [x[1] for x in later]
    L.append("")
    L += after_done_md(run, i, after)
    return "\n".join(L)


def build(unit, run_dir, prior_dirs=()):
    import metrics as MX
    import dd as DDM
    cfg = json.load(open(unit, encoding="utf-8"))
    ddo = DDM.DD(cfg, os.path.join(run_dir, "snapshot"))
    run = ddo.R
    friction(run)
    K4 = MX.m_K(run)[3]
    k4q, k4x = k4_qualifying(run, ddo, K4)
    S = sample(run, reverted=sort_ids({e["issue"] for e in k4q}), prior=prior_confirmed(prior_dirs), k4_list=k4q,
               k4_excluded=k4x)
    after = after_done_index(run, ddo, K4)
    os.makedirs(os.path.join(run_dir, "stage3"), exist_ok=True)
    write_pool(S, os.path.join(run_dir, "stage3", "planted_pool.json"), cfg)
    allcases = sort_ids(S["first_order"])
    hashes = {c["hash"] for k in allcases for c in run.by_issue_commits.get(k, [])}
    diffs = load_diffs(os.path.join(run_dir, "snapshot"), hashes)
    os.makedirs(os.path.join(run_dir, "cases"), exist_ok=True)
    os.makedirs(os.path.join(run_dir, "stage3"), exist_ok=True)
    trims = {}
    for k in allcases:
        i = run.issues[k]
        md = case_md(run, i, diffs, after=after)
        how = "none"
        if len(md) / 4 > TOK_LIMIT:
            md = case_md(run, i, diffs, trim_diffs=True, after=after)
            how = "diffs"
            if len(md) / 4 > TOK_LIMIT:
                md = case_md(run, i, diffs, trim_diffs=True, trim_machine=True, after=after)
                how = "diffs+machine_lines"
        trims[k] = {"trim": how, "approx_tokens": int(len(md) / 4)}
        with open(os.path.join(run_dir, "cases", k + ".md"), "w", encoding="utf-8", newline="\n") as f:
            f.write(md)
    S["case_files"] = trims
    S["after_done_rows"] = {k: len((after.get(k) or {}).get("rows") or []) for k in allcases}
    # calibration extras: comments around completion (evaluator's own judgment, 7.4)
    L = ["# Q6 calibration: the 15 extra completed issues", ""]
    for k in S["calibration_extra"]:
        i = run.issues[k]
        c0 = i.x["completion"]
        L.append("## %s (%s) lane %s, completed %s" % (k, i.raw["title"][:90], i.lane, iso(c0)))
        for c in i.comments:
            t = T(c["at"])
            if c0 - 24 * H <= t < c0 + 2 * H:  # v1.3 ruling 2
                kind, seat, lane = run.cauth[c["id"]]
                L.append("- `%s` %s by %s: %s" % (c["id"][:8], iso(t), lane if kind == "agent" else kind,
                                                  (c.get("body") or "").replace("\n", " ")[:700]))
        L.append("")
    with open(os.path.join(run_dir, "stage3", "calibration_extra.md"), "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(L))
    S["q6_heuristic"] = {k: run.issues[k].x["evidence_at_done"] for k in sort_ids(S["control"] + S["calibration_extra"])}
    with open(os.path.join(run_dir, "stage3", "sample.json"), "w", encoding="utf-8", newline="\n") as f:
        json.dump(S, f, sort_keys=True, indent=1)
        f.write("\n")
    return S


def write_pool(S, out, cfg, note=None):
    doc = dict(S["planted_pool"])
    doc.update({"unit": cfg.get("unit"), "seed": cfg["seed"],
                "window": [cfg["window_start"], cfg["window_end"]], "as_of": cfg["as_of"]})
    if note:
        doc["note"] = note
    with open(out, "w", encoding="utf-8", newline="\n") as f:
        json.dump(doc, f, sort_keys=True, indent=1)
        f.write("\n")


def pool_only(unit, snap_dir, out, prior_dirs=()):
    """Write only the planted pool (no case files, no sample.json), e.g. to test the v1.4 rule on an
    earlier snapshot without writing into that run's folder."""
    import metrics as MX
    import dd as DDM
    cfg = json.load(open(unit, encoding="utf-8"))
    ddo = DDM.DD(cfg, snap_dir)
    run = ddo.R
    friction(run)
    K4 = MX.m_K(run)[3]
    k4q, k4x = k4_qualifying(run, ddo, K4)
    S = sample(run, reverted=sort_ids({e["issue"] for e in k4q}), prior=prior_confirmed(prior_dirs), k4_list=k4q,
               k4_excluded=k4x)
    S["_ctx"] = (run, ddo, K4)
    write_pool(S, out, cfg, note="pool test: snapshot %s, prior runs %s" % (
        snap_dir.replace(os.sep, "/"), [d.replace(os.sep, "/") for d in prior_dirs]))
    return S


if __name__ == "__main__":
    if sys.argv[1] == "--pool-only":
        S = pool_only(sys.argv[2], sys.argv[3], sys.argv[4], sys.argv[5:])
        print(json.dumps({"qualifying": S["planted_pool"]["qualifying_count"], "sources": S["planted_pool"]["sources"],
                          "drawn": S["planted"], "planted_why": S["planted_why"]}, indent=1))
        sys.exit(0)
    S = build(sys.argv[1], sys.argv[2], sys.argv[3:])
    print(json.dumps({k: S[k] for k in ("planted", "planted_why", "planted_qualifying", "score0_pool", "score2_pool")}))
    print(json.dumps(S["batches_first"]))
    print(json.dumps(S["batches_second"]))
    print(sorted((v["approx_tokens"], v["trim"]) for v in S["case_files"].values())[-6:])
