"""Deep-dive measures DD1, DD2 and DD3 (docs/proxy-measures-spec.md and the rulings in docs/rulings.md,
METHOD.md terms through evalcore.py).

Unit config keys read here besides the common ones: rule_changes.C1.at (the DD2 split), wip_cap_per_seat
(default 2), owner_review_labels (default ["Approval", "Decision"]) and meeting_windows_local (a list of
["HH:MM", "HH:MM"] local-time spans whose turn ends count as meeting stops; default none).

Deterministic: no wall-clock reads, seeded randomness only (string seeds, which Python hashes with SHA-512),
fixed sort orders, floats rounded to 4 decimals, JSON written with sorted keys.

Usage: python dd.py --unit UNIT.json --snap SNAPDIR --out metrics_dd.json
"""
import argparse
import csv
import gzip
import json
import os
import random
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from evalcore import H, T, iso, r4, pct, med, ratio, sort_ids, num_key, path_ignored, Run  # noqa: E402

REACTIVE_RE = re.compile(r"\b(fix(e[sd])?|broken|break(s)?|regress\w*|revert\w*|wrong|incorrect)\b", re.I)
STOP_RE = re.compile(r"\b(rest|usage|limit|paused|pause|hold|stop)\b")
MEET_RE = re.compile(r"\bmeeting\b")
WAIT_RE = re.compile(r"\bwaiting\b")
QE_RE = re.compile(r"\b(queue empty|nothing workable|checked)\b")
PRIO_RANK = {1: 0, 2: 1, 3: 2, 4: 3, 0: 4}
CLASSES = ["error_stop", "stop", "meeting", "waiting", "queue_empty", "other_line", "no_line"]
STOPS = {"error_stop", "stop", "meeting"}


def c1_at(cfg):
    """The C1 rule-change instant, or the window start when the unit names none."""
    return ((cfg.get("rule_changes") or {}).get("C1") or {}).get("at") or cfg["window_start"]


def _hm(x):
    """Seconds after local midnight for "HH:MM"."""
    h, m = str(x).split(":")
    return int(h) * 3600 + int(m) * 60


def rng(seed, salt):
    return random.Random("%s|%s" % (seed, salt))


def seeded_sample(seed, salt, items, k):
    items = list(items)
    if len(items) <= k:
        return items
    return sorted(rng(seed, salt).sample(items, k), key=lambda z: items.index(z))


def wilson95(k, n):
    import math
    if n == 0:
        return (None, None)
    z = 1.959964
    p = k / n
    d = 1 + z * z / n
    c = p + z * z / (2 * n)
    a = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    return ((c - a) / d, (c + a) / d)


class DD:
    def __init__(self, cfg, snap):
        self.cfg = cfg
        self.cap = int(cfg.get("wip_cap_per_seat") or 2)
        self.gate_labels = set(cfg.get("owner_review_labels") or ["Approval", "Decision"])
        self.meetings = [(_hm(a), _hm(b)) for a, b in (cfg.get("meeting_windows_local") or [])]
        self.snap = snap
        self.R = R = Run(cfg, snap)
        R.derive()
        self.seed = cfg["seed"]
        self.c1 = T(c1_at(cfg))   # no C1 rule change: the whole window counts as "after"
        self.idre = re.compile(cfg["id_regex"])
        self.bug_labels = set(cfg["bug_labels"])
        self.deviations = []
        self.ids_as_words = False
        self._load_raw_commits()
        self._load_prov()
        self.denom = sort_ids(R.q5_denom)
        self.done = {}
        for x in self.denom:
            de = [t for t in R.issues[x].x["done_entries"] if R.ws <= t < R.we]
            self.done[x] = de[0]

    # ------------------------------------------------------------ loading
    def _load_raw_commits(self):
        cfg = self.cfg
        self.raw = {}
        with open(os.path.join(self.snap, "commits.jsonl"), encoding="utf-8") as f:
            for line in f:
                if not line.strip():
                    continue
                c = json.loads(line)
                ids = []
                for m in self.idre.findall((c.get("subject") or "") + "\n" + (c.get("body") or "")):
                    if m not in ids:
                        ids.append(m)
                size = sum((fl.get("added") or 0) + (fl.get("deleted") or 0) for fl in c.get("files") or []
                           if not path_ignored(fl["path"], cfg["ignore_paths"] + cfg["secret_paths"]))
                self.raw[c["hash"]] = {"ids": ids, "commit_at": T(c["commit_at"]), "author": c.get("author"),
                                       "subject": c.get("subject") or "", "size": size,
                                       "on_main": bool(c.get("on_main")), "parents": c.get("parents") or [],
                                       "files": c.get("files") or []}
        # the commit set: METHOD 4.5 deduped, non-merge commits, on main
        self.main = []
        for c in self.R.commits:
            if not c["on_main"]:
                continue
            rc = self.raw[c["hash"]]
            self.main.append({"hash": c["hash"], "t": rc["commit_at"], "ids": c["ids"], "linked": c["linked"],
                              "files": c["files"]})
        self.main.sort(key=lambda c: (c["t"], c["hash"]))

    def _load_prov(self):
        self.prov = {}
        n = errs = 0
        with gzip.open(os.path.join(self.snap, "provenance.jsonl.gz"), "rt", encoding="utf-8") as f:
            for line in f:
                if not line.strip():
                    continue
                r = json.loads(line)
                n += 1
                if r.get("error"):
                    errs += 1
                self.prov.setdefault(r["hash"], []).append(r)
        self.prov_rows = n
        self.prov_errors = errs

    def owners(self, h):
        rc = self.raw.get(h)
        return rc["ids"] if rc else []

    def touch(self, h, x):
        """Touch-back of commit h on issue x: (total lines, {path: lines}, {origin commit: lines})."""
        tot, byp, byo = 0, {}, {}
        for r in self.prov.get(h, []):
            for o in r.get("origins") or []:
                if x in self.owners(o["commit"]):
                    tot += o["lines"]
                    byp[r["path"]] = byp.get(r["path"], 0) + o["lines"]
                    byo[o["commit"]] = byo.get(o["commit"], 0) + o["lines"]
        return tot, byp, byo

    def is_reactive(self, y, dx):
        Y = self.R.issues[y]
        if Y.created < dx:
            return False
        if set(Y.labels) & self.bug_labels:
            return True
        txt = (Y.raw.get("title") or "") + "\n" + (Y.raw.get("description") or "")
        # Issue IDs are links, not wording: the unit's IDs are blanked before the wording regex runs
        # (Method deviation 1). With ids_as_words=True the literal regex is used, for the comparison count.
        if not self.ids_as_words:
            txt = self.idre.sub(" ", txt)
        return bool(REACTIVE_RE.search(txt))

    # ------------------------------------------------------------ DD1
    def dd1(self, days=3, full=True):
        R = self.R
        span = days * 24 * H
        pairs = {}
        base = {"reactive": [], "planned": []}
        base_left_out_no_issue = 0
        for x in self.denom:
            dx = self.done[x]
            xfiles = set(R.issues[x].x["files"])
            for c in self.main:
                if not (dx < c["t"] <= dx + span):
                    continue
                if c["hash"] not in self.prov or x in c["ids"]:
                    continue
                tb, byp, _ = self.touch(c["hash"], x)
                ys = [y for y in c["linked"] if y != x]
                if full and any(r["path"] in xfiles for r in self.prov[c["hash"]]):
                    if not ys:
                        base_left_out_no_issue += 1
                    else:
                        cls = "reactive" if any(self.is_reactive(y, dx) for y in ys) else "planned"
                        base[cls].append({"x": x, "commit": c["hash"], "ys": ys, "touch_back": tb})
                for y in ys:
                    p = pairs.setdefault((x, y), {"x": x, "y": y, "touch_back": 0, "commits": [], "files": {}})
                    if tb > 0:
                        p["touch_back"] += tb
                        p["commits"].append({"hash": c["hash"], "commit_at": iso(c["t"]),
                                             "hours_after_done_x": r4((c["t"] - dx) / H), "touch_back": tb})
                        for k, v in byp.items():
                            p["files"][k] = p["files"].get(k, 0) + v
        plist = []
        for (x, y), p in pairs.items():
            if p["touch_back"] >= 1:
                p["label"] = "reactive" if self.is_reactive(y, self.done[x]) else "planned"
                plist.append(p)
        plist.sort(key=lambda p: (num_key(p["x"]), num_key(p["y"])))
        qual = [p for p in plist if p["label"] == "reactive" and p["touch_back"] >= 5]
        xq = sort_ids({p["x"] for p in qual})
        out = {
            "window_days": days,
            "denominator": len(self.denom),
            "pair_counts": {"all": len(plist), "reactive": sum(p["label"] == "reactive" for p in plist),
                            "planned": sum(p["label"] == "planned" for p in plist)},
            "qualifying_pair_count": len(qual),
            "rework": dict(ratio(len(xq), len(self.denom)), x_with_qualifying_pair=xq),
        }
        if not full:
            return out
        out["denominator_list"] = list(self.denom)
        out["done_x"] = {x: iso(self.done[x]) for x in self.denom}
        out["follow_up_pairs"] = [{"x": p["x"], "y": p["y"], "label": p["label"], "touch_back": p["touch_back"],
                                   "commits": p["commits"], "files": dict(sorted(p["files"].items()))} for p in plist]
        out["qualifying_pairs"] = [{"x": p["x"], "y": p["y"], "touch_back": p["touch_back"]} for p in qual]
        rs = base["reactive"]
        ps = base["planned"]
        rsh = ratio(sum(b["touch_back"] >= 1 for b in rs), len(rs))
        psh = ratio(sum(b["touch_back"] >= 1 for b in ps), len(ps))
        rv = (rsh["numerator"] / rsh["denominator"]) if rsh["denominator"] else None
        pv = (psh["numerator"] / psh["denominator"]) if psh["denominator"] else None
        out["baseline"] = {"unit": "(X, commit)", "reactive": rsh, "planned": psh,
                           "ratio_reactive_to_planned": r4(rv / pv) if (rv is not None and pv) else None,
                           "left_out_no_issue": base_left_out_no_issue,
                           "entries": {"reactive": rs, "planned": ps}}
        # hotspots: files changed by linked commits on main of 10 or more distinct issues in the window
        fi = {}
        for c in self.main:
            if not R.in_win(c["t"]) or not c["linked"]:
                continue
            for pth, _ in c["files"]:
                fi.setdefault(pth, set()).update(c["linked"])
        hs = {}
        for pth, iss in fi.items():
            if len(iss) >= 10:
                hs[pth] = {"issues": len(iss), "planned_pairs": 0, "reactive_pairs": 0}
        for p in plist:
            for pth in p["files"]:
                if pth in hs:
                    hs[pth][p["label"] + "_pairs"] += 1
        out["hotspots"] = dict(sorted(hs.items(), key=lambda kv: (-kv[1]["issues"], kv[0])))
        out["hotspot_count"] = len(hs)
        top = sorted(((p, len(s)) for p, s in fi.items() if len(s) < 10), key=lambda z: (-z[1], z[0]))[:5]
        out["largest_non_hotspot_files"] = {p: n for p, n in top}
        self._dd1_pairs = plist
        self._dd1_qual = qual
        return out

    # ------------------------------------------------------------ DD2 helpers
    def _dd2_prepare(self):
        R, cfg = self.R, self.cfg
        us = cfg["user_seats"]
        self.lane_seats = {}
        for s, l in cfg["seat_lanes"].items():
            self.lane_seats.setdefault(l, []).append(s)
        self.assign_ev = {}
        self.claims_by_issue = {}
        self.claim_times_by_seat = {}
        self.moves = {}  # (lane, seat) -> times
        smap = cfg["stage_map"]
        for i in R.issues.values():
            hist = sorted([h for h in i.raw.get("history") or [] if T(h["at"]) <= R.as_of], key=lambda h: T(h["at"]))
            ev = [(T(h["at"]), h.get("from_assignee"), h.get("to_assignee")) for h in hist
                  if h.get("from_assignee") is not None or h.get("to_assignee") is not None]
            self.assign_ev[i.id] = ev
            for h in hist:
                ts = h.get("to_state")
                if not ts:
                    continue
                to = smap.get(ts["name"], "other")
                fr = smap.get(h["from_state"]["name"], "other") if h.get("from_state") else None
                if to == "active" and fr != "active":
                    seat = us.get(h.get("actor"))
                    if seat:
                        for l in i.lanes:
                            self.moves.setdefault((l, seat), []).append(T(h["at"]))
            cl = []
            for c in i.comments:
                if R.machine_kw(c.get("body")) == "CLAIM":
                    kind, seat, lane = R.cauth[c["id"]]
                    if seat:
                        t = T(c["at"])
                        cl.append((t, seat))
                        self.claim_times_by_seat.setdefault(seat, []).append(t)
            self.claims_by_issue[i.id] = cl
        for v in self.claim_times_by_seat.values():
            v.sort()
        for v in self.moves.values():
            v.sort()
        self.ns_by_lane = {}
        for i in R.ns:
            for l in i.lanes:
                self.ns_by_lane.setdefault(l, []).append(i)
        # all turn-row times, for the PC-off gaps
        ts = sorted(r["t"] for r in R.turns)
        self.gaps = [(a, b) for a, b in zip(ts, ts[1:]) if b - a >= 1800]

    def assignee_at(self, iid, t):
        ev = self.assign_ev.get(iid) or []
        if not ev:
            return self.R.issues[iid].raw.get("assignee")
        if t < ev[0][0]:
            return ev[0][1]
        cur = ev[0][1]
        for (et, fa, ta) in ev:
            if et <= t:
                cur = ta
            else:
                break
        return cur

    def owner_at(self, i, t):
        cl = [s for (ct, s) in self.claims_by_issue.get(i.id, []) if ct < t]
        if cl:
            return cl[-1]
        a = self.assignee_at(i.id, t)
        if a is not None:
            return self.cfg["user_seats"].get(a)
        if len(i.lanes) == 1 and len(self.lane_seats.get(i.lanes[0], [])) == 1:
            return self.lane_seats[i.lanes[0]][0]
        return None

    def owned_active(self, seat, t):
        return sort_ids([i.id for i in self.R.ns if i.stage_at(t) == "active" and self.owner_at(i, t) == seat])

    def startable(self, seat, t):
        R, cfg = self.R, self.cfg
        lane = cfg["seat_lanes"].get(seat)
        if lane is None:
            return [], []
        owned = self.owned_active(seat, t)
        if len(owned) >= self.cap:
            return [], owned
        day = R.day(t)
        out = []
        for i in self.ns_by_lane.get(lane, []):
            s = i.stage_at(t)
            if s == "ready":
                pass
            elif s == "blocked" and i.blockers:
                if not all(b in R.issues and R.issues[b].stage_at(t) in ("done", "canceled") for b in i.blockers):
                    continue
            else:
                continue
            dd = i.raw.get("due_date")
            if dd and dd > day:
                continue
            if self.gate_labels & set(i.labels):
                continue
            a = self.assignee_at(i.id, t)
            if a is not None and cfg["user_seats"].get(a) != seat:
                continue
            out.append(i)
        out.sort(key=lambda i: (PRIO_RANK.get(i.raw.get("priority"), 4), i.created, num_key(i.id)))
        return [i.id for i in out], owned

    def stop_class(self, row, t):
        line = (row["idle_line"] or "").lower()
        if row["api_error"] == "1" or row["stop_reason"] != "end_turn":
            return "error_stop"
        if STOP_RE.search(line):
            return "stop"
        tod = (t + self.R.off) % 86400
        if MEET_RE.search(line) or any(a <= tod < b for a, b in self.meetings):
            return "meeting"
        if WAIT_RE.search(line):
            return "waiting"
        if QE_RE.search(line):
            return "queue_empty"
        if line.strip():
            return "other_line"
        return "no_line"

    def left_out(self, t):
        e0, e1 = t, t + 900
        for (a, b) in self.gaps:
            if a >= e1:
                break
            if e0 < b and e1 > a:
                return True
        return False

    # ------------------------------------------------------------ DD2
    def dd2(self):
        R, cfg = self.R, self.cfg
        self._dd2_prepare()
        rows = []
        with gzip.open(os.path.join(self.snap, "turn_ends.csv.gz"), "rt", encoding="utf-8", newline="") as f:
            for r in csv.DictReader(f):
                rows.append(r)
        starts_by_seat = {}
        for r in rows:
            if r["start_at"]:
                starts_by_seat.setdefault(r["seat"], []).append((T(r["start_at"]), r["wake"] or "blank"))
        for v in starts_by_seat.values():
            v.sort()
        ends = []
        outside = 0
        for r in rows:
            if not r["end_at"]:
                outside += 1
                continue
            t = T(r["end_at"])
            if not R.in_win(t):
                outside += 1
                continue
            ends.append((t, r))
        ends.sort(key=lambda z: (z[0], z[1]["seat"], z[1]["session"], int(z[1]["turn"])))
        recs = []
        for t, r in ends:
            seat = r["seat"]
            cls = self.stop_class(r, t)
            lo = self.left_out(t)
            st, owned = self.startable(seat, t)
            rec = {"seat": seat, "lane": cfg["seat_lanes"].get(seat), "end_at": iso(t), "end_et": iso(t + R.off)[:16].replace("T", " "),
                   "class": cls, "left_out": lo, "period": "after" if t >= self.c1 else "before",
                   "startable": sort_ids(st), "top_item": st[0] if st else None, "cap_owned": owned,
                   "idle_line": r["idle_line"], "wake": r["wake"] or "blank", "session": r["session"], "turn": int(r["turn"])}
            if cls not in STOPS:
                es = False
                if not lo and st:
                    claimed = any(t < ct <= t + 900 for ct in self.claim_times_by_seat.get(seat, []))
                    moved = any(t < mt <= t + 900 for mt in self.moves.get((rec["lane"], seat), []))
                    es = not claimed and not moved
                rec["early_stop"] = es
            if st and not lo:
                nxt = [s for s in starts_by_seat.get(seat, []) if s[0] > t]
                if nxt:
                    rec["latency_hours"] = r4((nxt[0][0] - t) / H)
                    rec["next_wake"] = nxt[0][1]
                    rec["_lat"] = (nxt[0][0] - t) / H
                else:
                    rec["latency_hours"] = None
                    rec["next_wake"] = "no next turn"
            rec["_t"] = t
            recs.append(rec)
        self._dd2_recs = recs

        def cnt(rs):
            out = {c: 0 for c in CLASSES}
            for x in rs:
                out[x["class"]] += 1
            return out

        out = {"turn_ends_in_window": len(recs), "turn_rows_outside_window": outside,
               "left_out_pc_off": {"count": sum(x["left_out"] for x in recs)},
               "pc_off_gaps": len(self.gaps),
               "counts_by_class_all": cnt(recs),
               "counts_by_class_not_left_out": cnt([x for x in recs if not x["left_out"]])}
        bys = {}
        for x in recs:
            bys.setdefault(x["seat"], []).append(x)
        out["counts_by_seat_and_class_all"] = {s: {c: v for c, v in cnt(rs).items() if v} for s, rs in sorted(bys.items())}
        out["counts_by_seat_and_class_not_left_out"] = {s: {c: v for c, v in cnt([x for x in rs if not x["left_out"]]).items() if v}
                                                        for s, rs in sorted(bys.items())}
        out["stops_all"] = sum(x["class"] in STOPS for x in recs)
        out["decision_ends_all"] = sum(x["class"] not in STOPS for x in recs)
        dec = [x for x in recs if x["class"] not in STOPS and not x["left_out"]]
        out["decision_ends_not_left_out"] = len(dec)
        for per in ("before", "after"):
            d = [x for x in dec if x["period"] == per]
            e = sum(x["early_stop"] for x in d)
            out[per + "_rule_change"] = {"decision_ends": len(d), "early_stops": e,
                                         "early_stop_rate": r4(e / len(d)) if d else None}
        e = sum(x["early_stop"] for x in dec)
        out["all_window"] = {"decision_ends": len(dec), "early_stops": e, "early_stop_rate": r4(e / len(dec)) if dec else None}
        # by seat after the rule change
        bsa = {}
        for x in dec:
            if x["period"] == "after":
                b = bsa.setdefault(x["seat"], {"decision_ends": 0, "early_stops": 0})
                b["decision_ends"] += 1
                b["early_stops"] += int(x["early_stop"])
        for b in bsa.values():
            b["early_stop_rate"] = r4(b["early_stops"] / b["decision_ends"]) if b["decision_ends"] else None
        out["after_rule_change_by_seat"] = dict(sorted(bsa.items()))
        # by class after the rule change
        bca = {}
        for x in dec:
            if x["period"] == "after":
                b = bca.setdefault(x["class"], {"decision_ends": 0, "early_stops": 0})
                b["decision_ends"] += 1
                b["early_stops"] += int(x["early_stop"])
        out["after_rule_change_by_class"] = dict(sorted(bca.items()))
        es_list = [x for x in dec if x["early_stop"]]
        out["early_stop_count"] = len(es_list)
        out["early_stops"] = [{k: x[k] for k in ("seat", "lane", "end_at", "end_et", "class", "top_item", "period")} for x in es_list]
        # wake latency
        lat = [x for x in recs if "latency_hours" in x]
        withn = [x for x in lat if x["latency_hours"] is not None]

        def summ(xs):
            v = [x["_lat"] for x in xs]
            return {"n": len(v), "median_hours": r4(med(v)), "p90_hours": r4(pct(v, 0.9))}

        allv = summ(withn)
        allv["share_over_2h"] = ratio(sum(x["_lat"] > 2 for x in withn), len(withn))
        wl = {"n": len(withn), "no_next_turn": len(lat) - len(withn), "all": allv, "by_seat": {}, "by_next_wake": {}}
        for k, field in (("by_seat", "seat"), ("by_next_wake", "next_wake")):
            g = {}
            for x in withn:
                g.setdefault(x[field], []).append(x)
            for kk in sorted(g):
                s = summ(g[kk])
                s["share_over_2h"] = ratio(sum(x["_lat"] > 2 for x in g[kk]), len(g[kk]))
                wl[k][kk] = s
        # also the after-rule-change view
        wa = [x for x in withn if x["period"] == "after"]
        wl["after_rule_change"] = summ(wa)
        wl["after_rule_change"]["share_over_2h"] = ratio(sum(x["_lat"] > 2 for x in wa), len(wa))
        out["wake_latency"] = wl
        ws = {}
        for x in recs:
            ws[x["wake"]] = ws.get(x["wake"], 0) + 1
        out["wake_share_of_turn_ends_in_window"] = dict({"denominator": len(recs)},
                                                        **{k: {"numerator": v, "value": r4(v / len(recs))} for k, v in sorted(ws.items())})
        out["turn_ends"] = [{k: v for k, v in x.items() if not k.startswith("_") and k not in ("session", "turn")} for x in recs]
        out["limits"] = {"check_again_date": "due_date is the only check-again date in the snapshot",
                         "labels_at_t": "current labels used for the owner-review label gate (label history not replayed)"}
        return out

    # ------------------------------------------------------------ DD3
    def dd3(self):
        R, cfg = self.R, self.cfg
        denom = set(self.denom)
        bugs = [B for B in R.ns if set(B.labels) & self.bug_labels and R.in_win(B.created)]
        bugs.sort(key=lambda B: num_key(B.id))
        cands = []
        for B in bugs:
            fam = set(B.children) | ({B.parent} if B.parent else set())
            fix = [c for c in self.main if B.id in c["linked"] and c["hash"] in self.prov]
            per_x = {}
            for c in fix:
                xs = set()
                for r in self.prov[c["hash"]]:
                    for o in r.get("origins") or []:
                        xs.update(self.owners(o["commit"]))
                for x in xs:
                    if x not in denom or x == B.id or x in fam or x in c["ids"]:
                        continue
                    if not self.done[x] < B.created:
                        continue
                    tb, byp, byo = self.touch(c["hash"], x)
                    if tb < 1:
                        continue
                    d = per_x.setdefault(x, {"touch_back": 0, "commits": [], "files": {}, "origins": {}})
                    d["touch_back"] += tb
                    d["commits"].append(c["hash"])
                    for k, v in byp.items():
                        d["files"][k] = d["files"].get(k, 0) + v
                    for k, v in byo.items():
                        d["origins"][k] = d["origins"].get(k, 0) + v
            for x in sort_ids(per_x):
                d = per_x[x]
                bulk = all(self.raw[o]["size"] > 500 for o in d["origins"]) if d["origins"] else False
                creator = B.raw.get("creator")
                cands.append({"bug": B.id, "x": x, "touch_back": d["touch_back"], "bulk_flag": bulk,
                              "hours_done_x_to_bug_created": r4((B.created - self.done[x]) / H),
                              "bug_creator": creator,
                              "creator_kind": "human_users" if creator in cfg["human_users"] else "agents",
                              "fix_commits": d["commits"], "files": dict(sorted(d["files"].items())),
                              "origin_commits": dict(sorted(d["origins"].items()))})
        cbugs = sort_ids({c["bug"] for c in cands})
        bycre = {"human_users": 0, "agents": 0}
        for b in cbugs:
            cr = R.issues[b].raw.get("creator")
            bycre["human_users" if cr in cfg["human_users"] else "agents"] += 1
        q5 = []
        for b, tg in sorted(R.q5_bugs.items(), key=lambda kv: num_key(kv[0])):
            for t in tg:
                q5.append((b, t))
        cset = {(c["bug"], c["x"]) for c in cands}
        q5c = [f"{b}/{t}" for (b, t) in q5 if (b, t) in cset]
        out = {"denominator": len(self.denom),
               "bugs_in_window": [B.id for B in bugs],
               "bugs_in_window_count": len(bugs),
               "bugs_with_fix_commits_with_provenance": sum(1 for B in bugs if any(B.id in c["linked"] and c["hash"] in self.prov for c in self.main)),
               "candidates": cands,
               "candidate_count": len(cands),
               "candidate_bug_count": len(cbugs),
               "candidate_bugs": cbugs,
               "bulk_flagged_candidates": sum(c["bulk_flag"] for c in cands),
               "candidate_bugs_by_creator": bycre,
               "q5_escape_pairs": len(q5),
               "q5_escape_bugs": len(R.q5_bugs),
               "q5_escapes_that_are_candidates": {"numerator": len(q5c), "denominator": len(q5), "list": q5c},
               "candidate_bug_ratio_raw": ratio(len(cbugs), len(self.denom))}
        self._dd3_cands = cands
        return out

    # ------------------------------------------------------------ review sets (seeded)
    def review_sets(self, dd1, dd2, dd3):
        seed = self.seed
        q = [f"{p['x']}|{p['y']}" for p in self._dd1_qual]
        dd1_rev = seeded_sample(seed, "dd1-review", q, 30)
        dd1_sec = seeded_sample(seed, "dd1-second", dd1_rev, 10)
        es = [f"{x['seat']}|{x['end_at']}" for x in self._dd2_recs
              if x.get("early_stop") and x["period"] == "after"]
        dd2_rev = seeded_sample(seed, "dd2-review", es, 30)
        dd2_sec = seeded_sample(seed, "dd2-second", dd2_rev, 20)  # v1.4 D2: 20, not 10
        cb = dd3["candidate_bugs"]
        sampled = len(cb) > 60
        dd3_bugs = seeded_sample(seed, "dd3-bugs", cb, 60)
        bs = set(dd3_bugs)
        dd3_rev = [f"{c['bug']}|{c['x']}" for c in self._dd3_cands if c["bug"] in bs]
        dd3_sec = seeded_sample(seed, "dd3-second", dd3_rev, 20)
        return {"DD1": {"review": dd1_rev, "second": dd1_sec, "population": len(q)},
                "DD2": {"review": dd2_rev, "second": dd2_sec, "population": len(es)},
                "DD3": {"review": dd3_rev, "second": dd3_sec, "bugs_sampled": sampled, "review_bugs": dd3_bugs,
                        "population_bugs": len(cb), "population_candidates": len(self._dd3_cands)}}


def run(unit_path, snap):
    cfg = json.load(open(unit_path, encoding="utf-8"))
    d = DD(cfg, snap)
    dd1 = d.dd1()
    dd1_14 = d.dd1(days=14, full=False)
    # Deviation 1 check: how many pair labels change if issue IDs count as wording
    lab = {(p["x"], p["y"]): p["label"] for p in d._dd1_pairs}
    d.ids_as_words = True
    alt = {(p["x"], p["y"]): ("reactive" if d.is_reactive(p["y"], d.done[p["x"]]) else "planned") for p in d._dd1_pairs}
    d.ids_as_words = False
    dd1["ids_as_words_check"] = {"pairs_whose_label_changes": sum(lab[k] != alt[k] for k in lab)}
    dd2 = d.dd2()
    dd3 = d.dd3()
    rs = d.review_sets(dd1, dd2, dd3)
    out = {"unit": cfg["unit"], "as_of": cfg["as_of"], "window_start": cfg["window_start"], "window_end": cfg["window_end"],
           "seed": cfg["seed"], "c1_rule_change": c1_at(cfg),
           "DD1": dd1, "DD1_14day_view": dd1_14, "DD2": dd2, "DD3": dd3, "review_sets": rs,
           "data": {"provenance_rows": d.prov_rows, "provenance_errors": d.prov_errors,
                    "provenance_commits": len(d.prov), "main_commits_deduped": len(d.main),
                    "dedupe_removed": len(d.R.dedupe_removed), "merge_commits": d.R.merge_count,
                    "standing_listed": d.R.standing_listed, "standing_detected": d.R.standing_detected}}
    return out, d


def dump(obj, path):
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        json.dump(obj, f, sort_keys=True, indent=1, ensure_ascii=False)
        f.write("\n")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--unit", required=True)
    ap.add_argument("--snap", required=True)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    out, _ = run(a.unit, a.snap)
    dump(out, a.out)
    print("wrote", a.out)
