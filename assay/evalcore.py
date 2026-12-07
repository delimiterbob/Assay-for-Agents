"""Assay for Agents: core measurement (METHOD.md sections 4 to 6, and the rulings in docs/rulings.md).

Deterministic: no wall-clock reads, seeded randomness only, fixed sort orders,
floats rounded to 4 decimals by the writers. Everything is computed in UTC epoch
seconds; the unit's utc_offset_hours is used only to cut local days.
"""
import bisect
import csv
import fnmatch
import gzip
import io
import json
import math
import os
import random
import re
from datetime import datetime, timezone

H = 3600.0


# ---------------------------------------------------------------- helpers
def T(s):
    if s is None:
        return None
    return datetime.fromisoformat(s.replace("Z", "+00:00")).timestamp()


def iso(x):
    if x is None:
        return None
    return datetime.fromtimestamp(round(x, 3), timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def r4(x):
    if x is None:
        return None
    if isinstance(x, float) and (math.isnan(x) or math.isinf(x)):
        return None
    return round(float(x) + 0.0, 4)


def pct(vals, p):
    """Type 7 percentile (rule 13)."""
    s = sorted(vals)
    n = len(s)
    if n == 0:
        return None
    h = (n - 1) * p
    lo = int(math.floor(h))
    hi = min(lo + 1, n - 1)
    return s[lo] + (h - lo) * (s[hi] - s[lo])


def med(vals):
    return pct(vals, 0.5)


def ratio(num, den):
    return {"numerator": num, "denominator": den, "value": r4(num / den) if den else None}


def num_key(iid):
    m = re.search(r"(\d+)$", iid or "")
    return (iid.split("-")[0] if iid else "", int(m.group(1)) if m else 0)


def sort_ids(ids):
    return sorted(set(ids), key=num_key)


def wilson(k, n, z=1.6449):
    if n == 0:
        return (None, None)
    p = k / n
    d = 1 + z * z / n
    c = p + z * z / (2 * n)
    a = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    return (r4((c - a) / d), r4((c + a) / d))


def summary(vals):
    vals = [v for v in vals if v is not None]
    return {"n": len(vals), "median": r4(med(vals)), "p75": r4(pct(vals, 0.75)),
            "p90": r4(pct(vals, 0.9)), "max": r4(max(vals)) if vals else None}


def path_ignored(path, pats):
    base = path.rsplit("/", 1)[-1]
    return any(fnmatch.fnmatchcase(path, p) or fnmatch.fnmatchcase(base, p) for p in pats)


STAGES = ["backlog", "ready", "active", "review", "blocked", "human", "done", "canceled"]


# ---------------------------------------------------------------- issue
class Issue:
    __slots__ = ("id", "raw", "labels", "lanes", "lane", "created", "intervals", "starts",
                 "transitions", "changes", "standing", "comments", "history_times",
                 "blockers", "parent", "children", "state_name", "x", "hist", "change_hist")

    def __init__(self, d, cfg, as_of):
        self.id = d["id"]
        self.raw = d
        self.labels = list(d.get("labels") or [])
        self.lanes = [l for l in cfg["lanes"] if l in self.labels]
        self.lane = "none" if not self.lanes else (self.lanes[0] if len(self.lanes) == 1 else "multi")
        self.created = T(d["created_at"])
        self.parent = d.get("parent")
        self.children = []
        self.state_name = d["state"]["name"]
        self.x = {}
        smap = cfg["stage_map"]

        def st(s):
            return smap.get(s["name"], "other") if s else None

        hist = [h for h in d.get("history") or [] if T(h["at"]) <= as_of]
        hist = sorted(hist, key=lambda h: T(h["at"]))  # stable
        self.history_times = [T(h["at"]) for h in hist]
        ch = [h for h in hist if h.get("to_state")]
        self.hist = hist
        self.change_hist = ch
        self.changes = [(T(h["at"]), st(h["to_state"]), h["to_state"]["name"], h.get("actor")) for h in ch]
        intervals = []
        trans = []
        if not ch:
            intervals.append([st(d["state"]), self.created, as_of, d["state"]["name"]])
        else:
            f = ch[0]
            if f.get("from_state"):
                cur, curname = st(f["from_state"]), f["from_state"]["name"]
            else:
                cur, curname = st(f["to_state"]), f["to_state"]["name"]
            start = self.created
            for i, h in enumerate(ch):
                t = T(h["at"])
                ns, nn = st(h["to_state"]), h["to_state"]["name"]
                if i == 0 and not f.get("from_state"):
                    continue
                if t > start:
                    intervals.append([cur, start, t, curname])
                if ns != cur:
                    trans.append((t, cur, ns))
                cur, curname = ns, nn
                start = max(start, t)
            intervals.append([cur, start, as_of, curname])
        merged = []
        for iv in intervals:
            if iv[2] <= iv[1] and merged:
                continue
            if merged and merged[-1][0] == iv[0]:
                merged[-1][2] = iv[2]
                merged[-1][3] = iv[3]
            else:
                merged.append(list(iv))
        self.intervals = merged
        self.starts = [iv[1] for iv in merged]
        self.transitions = trans
        self.comments = sorted([c for c in d.get("comments") or [] if T(c["at"]) <= as_of],
                               key=lambda c: (T(c["at"]), c["id"]))
        self.blockers = sort_ids([r["other"] for r in d.get("relations") or []
                                  if r["type"] == "blocks" and r["direction"] == "in"])
        self.standing = False

    def stage_at(self, t):
        if t < self.created:
            return None
        i = bisect.bisect_right(self.starts, t) - 1
        if i < 0:
            return self.intervals[0][0]
        return self.intervals[i][0]

    def interval_at(self, t):
        if t < self.created:
            return None
        i = bisect.bisect_right(self.starts, t) - 1
        return self.intervals[max(i, 0)]

    def stage_before(self, t):
        """Stage from changes strictly before t (the window end is exclusive)."""
        return self.stage_at(t - 1e-6)


# ---------------------------------------------------------------- the run
class Run:
    def __init__(self, cfg, snap):
        self.cfg = cfg
        self.snap = snap
        self.as_of = T(cfg["as_of"])
        self.ws = T(cfg["window_start"])
        self.we = T(cfg["window_end"])
        self.mid = self.ws + (self.we - self.ws) / 2
        self.off = cfg["utc_offset_hours"] * H
        self.idre = re.compile(cfg["id_regex"])
        kws = sorted(cfg["machine_line_keywords"], key=len, reverse=True)
        self.kws = kws
        self.rng_seed = cfg["seed"]
        self.notes = {}
        self._load_issues()
        self._load_commits()
        self._load_turns()
        self._load_provenance()

    # ------------------------------------------------------------ util
    def day(self, t):
        return datetime.fromtimestamp(t + self.off, timezone.utc).strftime("%Y-%m-%d")

    def in_win(self, t):
        return t is not None and self.ws <= t < self.we

    def half(self, t):
        return 1 if t < self.mid else 2

    def machine_kw(self, body, strip_prefix=True):
        s = (body or "").lstrip()
        if strip_prefix:
            m = re.match(r"\[[^\]]*\]\s*", s)
            if m:
                s = s[m.end():]
        for kw in self.kws:
            if s.startswith(kw) and (len(s) == len(kw) or s[len(kw)] in " \t\r\n·"):
                return kw
        return None

    AUTH_RE = re.compile(r"^\s*(?:[A-Z][A-Z ]*\s*·\s*)?\[([^\]]+)\]")

    def author(self, c):
        """Section 4.4: (kind, seat, lane). kind in agent, agent_unknown, owner, unknown."""
        cfg = self.cfg
        body = c.get("body") or ""
        m = self.AUTH_RE.match(body)
        if m and m.group(1).lower() in cfg["lane_prefixes"]:
            p = m.group(1).lower()
            return ("agent", cfg["prefix_seats"][p], cfg["lane_prefixes"][p])
        u = c.get("user")
        if u in cfg["user_seats"]:
            seat = cfg["user_seats"][u]
            return ("agent", seat, cfg["seat_lanes"].get(seat))
        if self.machine_kw(body, strip_prefix=False):
            return ("agent_unknown", None, None)
        if u in cfg["human_users"]:
            return ("owner", None, None)
        return ("unknown", None, None)

    # ------------------------------------------------------------ load
    def _load_issues(self):
        cfg = self.cfg
        self.issues = {}
        with open(os.path.join(self.snap, "issues.jsonl"), encoding="utf-8") as f:
            for line in f:
                if line.strip():
                    d = json.loads(line)
                    self.issues[d["id"]] = Issue(d, cfg, self.as_of)
        for i in self.issues.values():
            if i.parent in self.issues:
                self.issues[i.parent].children.append(i.id)
        listed = set(cfg["standing_issues"])
        detected = []
        for i in self.issues.values():
            reached_done = any(iv[0] == "done" for iv in i.intervals)
            if i.id in listed:
                i.standing = True
            elif len(i.comments) >= 50 and not reached_done:
                i.standing = True
                detected.append(i.id)
        self.standing_listed = sort_ids([x for x in listed if x in self.issues])
        self.standing_detected = sort_ids(detected)
        self.standing_50_done = sort_ids([i.id for i in self.issues.values()
                                          if i.id not in listed and len(i.comments) >= 50
                                          and any(iv[0] == "done" for iv in i.intervals)])
        self.ns = [i for i in sorted(self.issues.values(), key=lambda i: num_key(i.id)) if not i.standing]
        # comment authors
        self.cauth = {}
        for i in self.issues.values():
            for c in i.comments:
                self.cauth[c["id"]] = self.author(c)

    def _load_commits(self):
        cfg = self.cfg
        allc = []
        with open(os.path.join(self.snap, "commits.jsonl"), encoding="utf-8") as f:
            for line in f:
                if line.strip():
                    allc.append(json.loads(line))
        self.all_hashes = sorted(c["hash"].lower() for c in allc)
        allc = [c for c in allc if T(c["author_at"]) <= self.as_of]
        ign0 = cfg["ignore_paths"]
        self.raw_commit = {}
        for c in allc:
            ids0 = []
            for m in self.idre.findall((c.get("subject") or "") + "\n" + (c.get("body") or "")):
                if m not in ids0:
                    ids0.append(m)
            self.raw_commit[c["hash"]] = {
                "t": T(c["author_at"]), "on_main": bool(c.get("on_main")),
                "added": sum((f.get("added") or 0) for f in c.get("files") or [] if not path_ignored(f["path"], ign0)),
                "linked": [x for x in ids0 if x in self.issues]}
        merges = [c for c in allc if len(c.get("parents") or []) >= 2]
        nonmerge = [c for c in allc if len(c.get("parents") or []) < 2]
        groups = {}
        for c in nonmerge:
            groups.setdefault((T(c["author_at"]), c["subject"]), []).append(c)
        kept, removed = [], []
        for k in sorted(groups, key=lambda k: (k[0], k[1])):
            g = groups[k]
            onm = sorted([c for c in g if c.get("on_main")], key=lambda c: c["hash"])
            keep = onm[0] if onm else sorted(g, key=lambda c: c["hash"])[0]
            kept.append(keep)
            removed += [c["hash"] for c in g if c is not keep]
        self.merge_count = len(merges)
        self.dedupe_removed = sorted(removed)
        ign = cfg["ignore_paths"]
        regex_vs_field = 0
        self.commits = []
        for c in kept:
            ids = []
            for m in self.idre.findall((c.get("subject") or "") + "\n" + (c.get("body") or "")):
                if m not in ids:
                    ids.append(m)
            if sorted(ids) != sorted(c.get("issue_ids") or []):
                regex_vs_field += 1
            files = [(f["path"], (f.get("added") or 0) + (f.get("deleted") or 0))
                     for f in c.get("files") or [] if not path_ignored(f["path"], ign)]
            self.commits.append({"hash": c["hash"], "t": T(c["author_at"]), "subject": c.get("subject") or "",
                                 "body": c.get("body") or "", "ids": ids,
                                 "linked": [x for x in ids if x in self.issues],
                                 "files": files, "on_main": bool(c.get("on_main")),
                                 "size": sum(n for _, n in files),
                                 "raw_files": c.get("files") or []})
        self.commits.sort(key=lambda c: (c["t"], c["hash"]))
        self.notes["commit_ids_regex_differs_from_field"] = regex_vs_field
        self.by_issue_commits = {}
        for c in self.commits:
            for x in c["linked"]:
                self.by_issue_commits.setdefault(x, []).append(c)
        self.branches = json.load(open(os.path.join(self.snap, "branches.json"), encoding="utf-8"))

    def _load_turns(self):
        rows = []
        with gzip.open(os.path.join(self.snap, "turns.csv.gz"), "rt", encoding="utf-8", newline="") as f:
            for r in csv.DictReader(f):
                t = T(r["at"])
                if t > self.as_of:
                    continue
                ids = [x for x in (r.get("issue_ids") or "").split(";") if x]
                tools = [x for x in (r.get("tools") or "").split(";") if x]
                tok = (float(r["input"] or 0) + float(r["cache_create"] or 0) + float(r["output"] or 0)
                       + 0.1 * float(r["cache_read"] or 0))
                rows.append((r["folder"] + "|" + r["session"], t, r["seat"], ids, tok,
                             float(r["cache_read"] or 0), len(tools), int(float(r["tool_errors"] or 0))))
        rows.sort(key=lambda r: (r[0], r[1]))
        self.turns = []
        last = {}
        for sess, t, seat, ids, tok, cr, ntools, terr in rows:
            kind = None
            use = None
            if 1 <= len(ids) <= 3:
                kind, use = "named", ids
                last[sess] = (t, ids)
            elif len(ids) > 3:
                kind = "multi"
            else:
                l = last.get(sess)
                if l and t - l[0] <= 1800:
                    kind, use = "inherited", l[1]
                else:
                    kind = "unattributed"
            shares = {}
            if use:
                for x in use:
                    shares[x] = shares.get(x, 0) + tok / len(use)
            self.turns.append({"sess": sess, "t": t, "seat": seat, "tok": tok, "cr": cr, "kind": kind,
                               "shares": shares, "ntools": ntools, "terr": terr, "ids": use or []})

    def first_subject_id(self, subject):
        m = self.idre.search(subject or "")
        return m.group(0) if m else None

    def leading_subject_id(self, subject):
        """Alternative reading of V1 (not used for Q8): the ID must start the subject."""
        m = self.idre.match((subject or "").lstrip())
        return m.group(0) if m else None

    def _load_provenance(self):
        """provenance.jsonl.gz (extractor 1.1): rows per (commit, file). Rows with an error are skipped and
        counted. Ignored paths are skipped (ruling 5)."""
        self.provenance = {}
        self.provenance_errors = 0
        self.provenance_present = False
        p = os.path.join(self.snap, "provenance.jsonl.gz")
        if not os.path.exists(p):
            return
        self.provenance_present = True
        ign = self.cfg["ignore_paths"]
        with gzip.open(p, "rt", encoding="utf-8") as f:
            for line in f:
                if not line.strip():
                    continue
                r = json.loads(line)
                if r.get("error"):
                    self.provenance_errors += 1
                    continue
                if path_ignored(r["path"], ign):
                    continue
                self.provenance.setdefault(r["hash"], []).append(r)

    def is_standing(self, x):
        return x in self.issues and self.issues[x].standing

    # ------------------------------------------------------------ per-issue derivation
    def derive(self):
        we, ws, as_of = self.we, self.ws, self.as_of
        cfg = self.cfg
        # owner-account split (4.4, v1.3 M8; rulings V9 to V11)
        self._owner_split()
        # bulk events (4.3). The actor of a reassigned owner-account event is its lane (V9).
        by_actor = {}
        for i in self.issues.values():
            for (t, s, n, a), h in zip(i.changes, i.change_hist):
                key = self.split_actor.get(id(h), ("actor", a))
                by_actor.setdefault(key, []).append((t, i.id))
        bulk = {}
        bulk_events = []
        for key in sorted(by_actor, key=lambda x: (str(x[0]), str(x[1]))):
            ev = sorted(by_actor[key])
            j = 0
            flagged = [False] * len(ev)
            for k in range(len(ev)):
                while ev[k][0] - ev[j][0] >= 600:
                    j += 1
                if k - j + 1 >= 10:
                    for q in range(j, k + 1):
                        flagged[q] = True
            run = None
            for q, (t, iid) in enumerate(ev):
                if flagged[q]:
                    if iid not in bulk:
                        bulk[iid] = t
                    if run and t - run["end"] < 600:
                        run["end"] = t
                        run["changes"] += 1
                        run["issues"].add(iid)
                    else:
                        run = {"key": key, "start": t, "end": t, "changes": 1, "issues": {iid}}
                        bulk_events.append(run)
        bulk_events.sort(key=lambda e: (e["start"], str(e["key"])))
        hu = cfg.get("human_users") or {}
        us, sl = cfg.get("user_seats") or {}, cfg.get("seat_lanes") or {}
        self.bulk_events = []
        self.bulk_nonagent = set()
        for e in bulk_events:
            kind, val = e["key"]
            d = {"start": iso(e["start"]), "end": iso(e["end"]), "changes": e["changes"],
                 "issues": sort_ids(e["issues"]), "n_issues": len(e["issues"])}
            if kind == "lane":
                d.update({"class": "agent", "lane": val, "actor": None, "via": "owner account, reassigned (M8)"})
            elif val in hu:
                d.update({"class": "owner", "actor": val, "lane": None})
            elif val in us:
                d.update({"class": "agent", "actor": val, "lane": sl.get(us[val])})
            else:
                d.update({"class": "other", "actor": val, "lane": None})
            if d["class"] != "agent":
                self.bulk_nonagent |= set(e["issues"])
            self.bulk_events.append(d)
        self.bulk = {k: v for k, v in bulk.items() if k in self.issues and not self.issues[k].standing}

        for i in self.issues.values():
            x = i.x
            x["bulk_touched"] = i.id in self.bulk
            done_entries = [t for (t, a, b) in i.transitions if b == "done"]
            reopens = [t for (t, a, b) in i.transitions if a == "done" and b not in ("done", "canceled") and t < we]
            x["done_entries"] = done_entries
            x["stage_end"] = i.stage_before(we)
            comp = None
            if x["stage_end"] == "done":
                de = [t for t in done_entries if t < we]
                if de:
                    comp = de[-1]
            x["completion"] = comp
            x["completed"] = (not i.standing) and comp is not None and ws <= comp < we
            x["mature"] = x["completed"] and (we - comp) > 72 * H
            x["half"] = self.half(comp) if x["completed"] else None
            act = [iv for iv in i.intervals if iv[0] == "active"]
            x["first_active"] = act[0][1] if act else None
            x["cycle_hours"] = ((comp - x["first_active"]) / H) if (comp is not None and x["first_active"] is not None
                                                                     and x["first_active"] <= comp) else None
            x["lead_hours"] = (comp - i.created) / H if comp is not None else None
            x["reopens"] = reopens
            x["reopened"] = bool(reopens)
            if reopens:
                prev = [t for t in done_entries if t < reopens[0]]
                x["reopen_hours"] = (reopens[0] - prev[-1]) / H if prev else None
            else:
                x["reopen_hours"] = None
            # Q1 cohort (rule 3)
            fin = [t for t in done_entries if ws <= t < we]
            x["q1_cohort"] = (not i.standing) and bool(fin) and (we - fin[0]) > 72 * H
            x["q1_reopen"] = None
            if x["q1_cohort"]:
                ro = [t for t in reopens if t > fin[0]]
                x["q1_reopen"] = ro[0] if ro else None
                x["q1_reopen_hours"] = (ro[0] - fin[0]) / H if ro else None
            x["done_entry_cohort"] = (not i.standing) and bool(fin)
            # bounces
            b = []
            tr = [tt for tt in i.transitions if tt[0] < we]
            for k, (t, a, bb) in enumerate(tr):
                if a == "review" and bb in ("active", "ready", "backlog"):
                    if any(z[2] == "review" for z in tr[k + 1:]):
                        b.append(t)
            x["bounce_times"] = b
            x["bounces"] = len(b)
            x["entered_review"] = any(iv[0] == "review" and iv[1] < we for iv in i.intervals)
            # de-start, abandonment, cancel
            x["de_start"] = any(a == "active" and bb in ("ready", "backlog") and self.in_win(t)
                                for (t, a, bb) in i.transitions)
            cancels = [t for (t, a, bb) in i.transitions if bb == "canceled" and a != "canceled"]
            cancel_end = x["stage_end"] == "canceled"
            last_cancel = [t for t in cancels if t < we]
            x["canceled_in_window"] = (not i.standing) and cancel_end and bool(last_cancel) and self.in_win(last_cancel[-1])
            x["abandoned"] = False
            if cancel_end:
                for t in cancels:
                    if self.in_win(t) and any(iv[0] == "active" and iv[1] < t for iv in i.intervals):
                        x["abandoned"] = True
            x["duplicate"] = False
            if x["canceled_in_window"]:
                iv = i.interval_at(we - 1e-6)
                x["duplicate"] = (iv is not None and iv[3] == "Duplicate") or any(
                    r["type"] == "duplicate" and r["direction"] == "out" for r in i.raw.get("relations") or [])
            # touched (rule 19)
            x["touched"] = (not i.standing) and (self.in_win(i.created) or any(self.in_win(t) for t in i.history_times)
                                                 or any(self.in_win(T(c["at"])) for c in i.comments))
            # code
            cs = self.by_issue_commits.get(i.id, [])
            x["code_issue"] = bool(cs)
            x["first_commit"] = cs[0]["t"] if cs else None
            x["last_commit"] = cs[-1]["t"] if cs else None
            x["files"] = sorted({p for c in cs for p, _ in c["files"]})
            x["code_lines"] = sum(c["size"] for c in cs)
            # Q8 (v1.3 M5, ruling 1): a linked commit more than 2 h after completion whose subject's first
            # id_regex match (anywhere in the subject) is the issue's own ID. Commits up to as_of (rule 5).
            x["done_before_code"] = None
            x["dbc_gap"] = None
            x["dbc_alt_lead"] = None
            if cs and comp is not None:
                late = [c for c in cs if (c["t"] - comp) / H > 2]
                own = [c for c in late if self.first_subject_id(c["subject"]) == i.id]
                x["done_before_code"] = bool(own)
                x["dbc_gap"] = max((c["t"] - comp) / H for c in own) if own else None
                x["dbc_alt_lead"] = any(self.leading_subject_id(c["subject"]) == i.id for c in late)
        self.completed = [i for i in self.ns if i.x["completed"]]
        self.mature = [i for i in self.completed if i.x["mature"]]
        self.touched = [i for i in self.ns if i.x["touched"]]
        self._effort()
        self._evidence()
        self._followups()
        self._escapes()
        self._blocked()
        self._shape()

    # ------------------------------------------------------------ owner-account split (4.4, M8)
    def _owner_split(self):
        """A history event whose actor is in human_users is an agent action when the same user posted a
        comment on the same issue within 10 minutes before or after it (inclusive, rule 1) whose author
        resolves to a lane by its prefix. Its lane is that comment's lane. Otherwise it is an owner action.
        If several comments qualify, the nearest wins; ties go to the earlier comment, then the lower id."""
        cfg = self.cfg
        hu = cfg.get("human_users") or {}
        self.split_actor = {}
        self.owner_events = []
        for i in sorted(self.issues.values(), key=lambda i: num_key(i.id)):
            for h in i.hist:
                a = h.get("actor")
                if a not in hu:
                    continue
                t = T(h["at"])
                best = None
                nearest = None
                for c in i.comments:
                    tc = T(c["at"])
                    dt = tc - t
                    k = (abs(dt), dt, c["id"])
                    if nearest is None or k < nearest[0]:
                        nearest = (k, c)
                    if c.get("user") != a or abs(dt) > 600:
                        continue
                    m = self.AUTH_RE.match(c.get("body") or "")
                    if not (m and m.group(1).lower() in cfg["lane_prefixes"]):
                        continue
                    if best is None or k < best[0]:
                        best = (k, c, cfg["lane_prefixes"][m.group(1).lower()])
                rec = {"issue": i.id, "at": t, "actor": a, "state_change": bool(h.get("to_state")),
                       "in_window": self.in_win(t)}
                if best:
                    rec.update({"class": "agent", "lane": best[2], "comment": best[1]["id"],
                                "minutes": r4(best[0][1] / 60.0)})
                    self.split_actor[id(h)] = ("lane", best[2])
                else:
                    rec.update({"class": "owner", "lane": None, "comment": None,
                                "minutes": r4(nearest[0][1] / 60.0) if nearest else None})
                self.owner_events.append(rec)

    def owner_split_summary(self):
        ev = self.owner_events
        win = [e for e in ev if e["in_window"]]
        by_lane = {}
        for e in win:
            if e["class"] == "agent":
                by_lane[e["lane"]] = by_lane.get(e["lane"], 0) + 1
        return {
            "owner_account_history_events": {"in_window": len(win), "all_to_as_of": len(ev)},
            "owner_account_state_changes": {"in_window": sum(1 for e in win if e["state_change"]),
                                            "all_to_as_of": sum(1 for e in ev if e["state_change"])},
            "reassigned_to_agent": sum(1 for e in win if e["class"] == "agent"),
            "reassigned_to_agent_all_to_as_of": sum(1 for e in ev if e["class"] == "agent"),
            "reassigned_by_lane": dict(sorted(by_lane.items())),
            "owner_actions": {"in_window": sum(1 for e in win if e["class"] == "owner"),
                              "all_to_as_of": sum(1 for e in ev if e["class"] == "owner")},
            "events": [dict(e, at=iso(e["at"])) for e in ev] if len(ev) <= 200 else None,
        }

    # ------------------------------------------------------------ effort (4.6)
    def _effort(self):
        we, ws = self.we, self.ws
        eff, rew, over, rows_by_issue = {}, {}, {}, {}
        tot = {"attributed": 0.0, "multi": 0.0, "process_overhead": 0.0, "unattributed": 0.0}
        seat_tot = {}
        for r in self.turns:
            inw = self.in_win(r["t"])
            st = seat_tot.setdefault(r["seat"], {"attributed": 0.0, "multi": 0.0, "process_overhead": 0.0,
                                                 "unattributed": 0.0})
            if r["kind"] in ("multi", "unattributed"):
                if inw:
                    tot[r["kind"]] += r["tok"]
                    st[r["kind"]] += r["tok"]
                continue
            for x, s in r["shares"].items():
                if self.is_standing(x):
                    if r["t"] < we:
                        over[x] = over.get(x, 0) + s
                    if inw:
                        tot["process_overhead"] += s
                        st["process_overhead"] += s
                else:
                    if r["t"] < we:
                        eff[x] = eff.get(x, 0) + s
                        rows_by_issue.setdefault(x, []).append(r)
                    if inw:
                        tot["attributed"] += s
                        st["attributed"] += s
        self.eff, self.overhead, self.eff_tot, self.eff_seat = eff, over, tot, seat_tot
        self.rows_by_issue = rows_by_issue
        for i in self.issues.values():
            x = i.x
            x["effort_tokens"] = eff.get(i.id, 0.0) if not i.standing else None
            x["overhead_tokens"] = over.get(i.id, 0.0) if i.standing else None
            # active minutes
            am = 0.0
            per = {}
            for r in rows_by_issue.get(i.id, []):
                per.setdefault(r["sess"], []).append(r["t"])
            for ts in per.values():
                ts.sort()
                for a, b in zip(ts, ts[1:]):
                    if b - a <= 300:
                        am += (b - a) / 60
            x["active_minutes"] = am
            # rework (E6, rule 14)
            rw = 0.0
            x["rework_start"] = None
            if x.get("completed"):
                cands = []
                if x["bounce_times"]:
                    cands.append(x["bounce_times"][0])
                if x["reopens"]:
                    cands.append(x["reopens"][0])
                if cands:
                    s0 = min(cands)
                    x["rework_start"] = s0
                    for r in rows_by_issue.get(i.id, []):
                        if r["t"] >= s0 and self.in_win(r["t"]):
                            rw += r["shares"][i.id]
            x["rework_tokens"] = rw
            x["tool_errors"] = sum(r["terr"] for r in rows_by_issue.get(i.id, []))
            x["tool_uses"] = sum(r["ntools"] for r in rows_by_issue.get(i.id, []))

    # ------------------------------------------------------------ Q6
    def _evidence(self):
        hexre = re.compile(r"\b[0-9a-fA-F]{7,40}\b")
        urlre = re.compile(r"https?://([^\s/?#)>\]\"'`<]+)([^\s)>\]\"'`<]*)", re.I)
        hashes = self.all_hashes

        def is_hash_prefix(h):
            h = h.lower()
            k = bisect.bisect_left(hashes, h)
            return k < len(hashes) and hashes[k].startswith(h)

        def has_ev(body):
            for m in hexre.finditer(body or ""):
                s = m.group(0)
                if any(ch.isdigit() for ch in s) and is_hash_prefix(s):
                    return True
            for m in urlre.finditer(body or ""):
                host = m.group(1).split("@")[-1].split(":")[0].lower().rstrip(".,;")
                if not host:
                    continue
                if host != "linear.app" and not host.endswith(".linear.app"):
                    return True
                path = re.split(r"[?#]", m.group(2) or "", maxsplit=1)[0]
                if "/document/" in path:  # v1.3 M7: tracker documents count
                    return True
            return False

        self.has_ev = has_ev
        for i in self.issues.values():
            x = i.x
            x["evidence_at_done"] = False
            x["evidence_comment"] = None
            x["evidence_alt_2h_inclusive"] = False
            c0 = x.get("completion")
            if c0 is None:
                continue
            # v1.3 M7, rulings 2 and 3: [c - 24 h, c + 2 h), any comment whose author resolves to a lane
            for c in i.comments:
                t = T(c["at"])
                if c0 - 24 * H <= t <= c0 + 2 * H:
                    kind, seat, lane = self.cauth[c["id"]]
                    if kind == "agent" and lane and has_ev(c.get("body")):
                        x["evidence_alt_2h_inclusive"] = True
                        if t < c0 + 2 * H and not x["evidence_at_done"]:
                            x["evidence_at_done"] = True
                            x["evidence_comment"] = c["id"]

    # ------------------------------------------------------------ Q4
    def _followups(self):
        ids_re = self.idre
        for i in self.issues.values():
            i.x["has_follow_up"] = None
            i.x["follow_ups"] = []
        for X in self.mature:
            if not X.x["code_issue"]:
                continue
            X.x["has_follow_up"] = False
            xfiles = set(X.x["files"])
            fam = set(X.children) | ({X.parent} if X.parent else set())
            if X.parent and X.parent in self.issues:
                fam |= set(self.issues[X.parent].children)
            fam.discard(X.id)
            last = X.x["last_commit"]
            first = X.x["first_commit"]
            ys = []
            for Y in self.issues.values():
                if Y.id == X.id or Y.id in fam or not (Y.created > first):
                    continue
                ok_commit = False
                for c in self.by_issue_commits.get(Y.id, []):
                    if last < c["t"] <= last + 72 * H and xfiles & {p for p, _ in c["files"]}:
                        ok_commit = True
                        break
                if not ok_commit:
                    continue
                ref = any(r["other"] == X.id for r in Y.raw.get("relations") or []) or \
                    any(r["other"] == Y.id for r in X.raw.get("relations") or [])
                if not ref:
                    texts = [Y.raw.get("description") or ""] + [c.get("body") or "" for c in Y.comments]
                    ref = any(X.id in ids_re.findall(tx) for tx in texts)
                if ref:
                    ys.append(Y.id)
            X.x["follow_ups"] = sort_ids(ys)
            X.x["has_follow_up"] = bool(ys)

    # ------------------------------------------------------------ Q5
    def _escapes(self):
        cfg = self.cfg
        phrase = re.compile(r"(caused by|regress\w*( of| from)?|broke in|introduced (in|by))\s*:?\s*(" +
                            cfg["id_regex"] + ")", re.I)
        denom = {i.id for i in self.mature if i.x["code_issue"]}
        self.q5_denom = denom
        bugs = {}
        for B in self.ns:
            if not set(B.labels) & set(cfg["bug_labels"]) or not self.in_win(B.created):
                continue
            cands = set()
            for r in B.raw.get("relations") or []:
                if r["type"] in ("related", "similar"):
                    cands.add(r["other"])
            for m in phrase.finditer(B.raw.get("description") or ""):
                cands.add(m.group(4).upper())
            tg = []
            for t in cands:
                if t in denom and t != B.id:
                    de = self.issues[t].x["done_entries"]
                    if any(d < B.created for d in de):
                        tg.append(t)
            if tg:
                bugs[B.id] = sort_ids(tg)
        self.q5_bugs = bugs
        for i in self.issues.values():
            i.x["escaped_defects"] = []
        for b, tg in bugs.items():
            for t in tg:
                self.issues[t].x["escaped_defects"].append(b)

    # ------------------------------------------------------------ F5 / blocked
    def _resolved_set(self, bid):
        if bid not in self.issues:
            return []
        return [(iv[1], iv[2]) for iv in self.issues[bid].intervals if iv[0] in ("done", "canceled")]

    def _blocked(self):
        ws, we = self.ws, self.we
        self.blocked_intervals = []
        for i in self.ns:
            i.x["stale_hours"] = 0.0
            for iv in i.intervals:
                if iv[0] != "blocked":
                    continue
                a, b = max(iv[1], ws), min(iv[2], we)
                if b <= a:
                    continue
                rec = {"issue": i.id, "start": a, "end": b, "stale": 0.0, "no_blocker": not i.blockers,
                       "lane": i.lane}
                if i.blockers:
                    segs = [(a, b)]
                    for bl in i.blockers:
                        rs = self._resolved_set(bl)
                        new = []
                        for (s, e) in segs:
                            for (rs0, re0) in rs:
                                lo, hi = max(s, rs0), min(e, re0)
                                if hi > lo:
                                    new.append((lo, hi))
                        segs = new
                    rec["stale"] = sum(e - s for s, e in segs) / H
                i.x["stale_hours"] += rec["stale"]
                self.blocked_intervals.append(rec)

    def workable(self, lane, t):
        out = []
        for i in self.ns:
            if lane not in i.lanes:
                continue
            s = i.stage_at(t)
            if s == "ready":
                out.append(i.id)
            elif s == "blocked" and i.blockers:
                if all(bl in self.issues and self.issues[bl].stage_at(t) in ("done", "canceled") for bl in i.blockers):
                    out.append(i.id)
        return sort_ids(out)

    # ------------------------------------------------------------ shape (5.6)
    def _shape(self):
        cfg = self.cfg
        crit = re.compile(r"Done when|Acceptance|Definition of done|- \[ \]")
        prio_hi = {1, 2}
        for i in self.ns:
            x = i.x
            d = i.raw.get("description") or ""
            t = next((l for l in cfg["type_labels"] if l in i.labels), "other")
            x["f_type"] = t
            x["f_from_owner"] = cfg["owner_label"] in i.labels
            x["f_criteria"] = bool(crit.search(d))
            n = len(d)
            x["f_desc_len"] = "<300" if n < 300 else ("300-1500" if n <= 1500 else ">1500")
            x["f_priority"] = "urgent_high" if i.raw.get("priority") in prio_hi else "other"
            x["f_family"] = "has_parent" if i.parent else ("has_children" if i.children else "neither")
            x["f_safety"] = bool(set(cfg.get("safety_labels") or ["Safety-critical"]) & set(i.labels))
            if x["code_issue"]:
                nf = len(x["files"])
                x["f_files"] = "1-2" if nf <= 2 else ("3-9" if nf <= 9 else "10+")
            else:
                x["f_files"] = "no_code"
