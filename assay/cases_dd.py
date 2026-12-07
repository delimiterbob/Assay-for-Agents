"""Build the deep-dive review case files (docs/proxy-measures-spec.md sections 1 to 4) in the planted cases' layout.

Real cases come from the review sets dd.py picks with the seed. The planted cases (from the operator's planted folder) are mixed into their
deep-dive's queue in a seeded shuffle, and every case gets a neutral ID by its place in the shuffle.
The planted copies get the same layout changes as real ones: a neutral heading, and diff headers with
the hash only (every snapshot commit has the same git author, so author names carry nothing).

Writes cases/<ID>.md and cases/index.json (the case map; for the evaluator only, never sent to a model).
Usage: python cases_dd.py --root <repo root> --run <run folder> --unit <unit.json> [--planted <folder>]
"""
import argparse
import gzip
import json
import os
import random
import re
import sys
from datetime import datetime, timezone

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import dd  # noqa: E402
from evalcore import T, H, iso, sort_ids, num_key  # noqa: E402

PRIO = {0: "0 (No priority)", 1: "1 (Urgent)", 2: "2 (High)", 3: "3 (Medium)", 4: "4 (Low)"}
DESC_CAP = 4000
COMMENT_CAP = 700
LINE_CHARS = 300
CASE_CHAR_BUDGET = 60000
# trim levels, tried in order until the case fits the budget: (lines per file section, characters per file section)
LEVELS = [(160, 12000), (80, 6000), (40, 3000), (12, 1200)]


TZ = {"label": "local"}   # set from the unit config by Builder: the label printed after local times


def tz_label(cfg):
    """The unit's time_label, else a "UTC-5" style label from utc_offset_hours."""
    if cfg.get("time_label"):
        return cfg["time_label"]
    off = cfg.get("utc_offset_hours", 0)
    return "UTC" if not off else "UTC%+g" % off


def human_role(cfg, user):
    """How a human user is named in a case file: the role given in human_users (for example "owner")."""
    hu = cfg.get("human_users") or {}
    return (hu.get(user) if isinstance(hu, dict) else None) or "owner"


def et(t, off, fmt="%a %b %-d, %Y, %H:%M {TZ}"):
    d = datetime.fromtimestamp(t + off, timezone.utc)
    s = d.strftime(fmt.replace("%-d", "{D}").replace("{TZ}", "{Z}"))
    return s.replace("{D}", str(d.day)).replace("{Z}", TZ["label"])


def short_seat(seat):
    return (seat or "").split(" (")[0]


def cap(text, n):
    text = (text or "").strip()
    if len(text) <= n:
        return text
    return text[:n].rstrip() + f"\n\n[... {len(text) - n} more characters trimmed]"


def split_diff(diff):
    """{path: section text} from a git diff."""
    out, cur, path = {}, [], None
    for line in (diff or "").splitlines():
        if line.startswith("diff --git "):
            if path is not None:
                out[path] = "\n".join(cur)
            cur = [line]
            m = re.match(r"diff --git a/(.*?) b/(.*)$", line)
            path = m.group(2) if m else line
        else:
            cur.append(line)
            if line.startswith("+++ b/") and path is not None:
                pass
    if path is not None:
        out[path] = "\n".join(cur)
    return out


def trim_section(sec, level):
    max_lines, max_chars = LEVELS[level]
    lines = sec.splitlines()
    # drop the 'diff --git' and 'index' lines, keep ---/+++ and hunks
    lines = [l for l in lines if not l.startswith("diff --git ") and not l.startswith("index ")]
    lines = [l if len(l) <= LINE_CHARS else l[:LINE_CHARS] + f" [... {len(l) - LINE_CHARS} more characters]" for l in lines]
    out, used = [], 0
    for k, l in enumerate(lines):
        if k >= max_lines or used + len(l) > max_chars:
            out.append(f"[... {len(lines) - k} more diff lines trimmed]")
            break
        out.append(l)
        used += len(l) + 1
    return "\n".join(out)


class Builder:
    def __init__(self, d, root, run):
        self.d = d
        self.R = d.R
        self.cfg = d.cfg
        self.root = root
        self.run = run
        self.off = d.R.off
        TZ["label"] = tz_label(self.cfg)
        self.diffs = {}
        self.trims = {"descriptions": 0, "diff_files": 0, "comments": 0, "cases_by_level": {}}
        self.level = 0

    def load_diffs(self, hashes):
        need = set(hashes)
        with gzip.open(os.path.join(self.d.snap, "diffs.jsonl.gz"), "rt", encoding="utf-8") as f:
            for line in f:
                if not need:
                    break
                r = json.loads(line)
                if r["hash"] in need:
                    self.diffs[r["hash"]] = r
                    need.discard(r["hash"])

    def desc(self, iid):
        txt = self.R.issues[iid].raw.get("description") or "(no description)"
        if len(txt.strip()) > DESC_CAP:
            self.trims["descriptions"] += 1
        return cap(txt, DESC_CAP)

    def commit_sections(self, h, files):
        r = self.diffs.get(h)
        if r is None:
            return None
        secs = split_diff(r["diff"])
        out = []
        for p in files:
            if p in secs:
                s = trim_section(secs[p], self.level)
                if "more diff lines trimmed" in s:
                    self.trims["diff_files"] += 1
                out.append(s)
        note = " (the snapshot's copy of this diff is truncated)" if r.get("truncated") else ""
        return "\n".join(out), note

    def size_note(self, h):
        rc = self.d.raw[h]
        nf = len([f for f in rc["files"]])
        return f"this commit changed {rc['size']} lines across {nf} files"

    def labels_line(self, iid):
        I = self.R.issues[iid]
        cr = I.raw.get("creator") or "unknown"
        crs = human_role(self.cfg, cr) if cr in self.cfg["human_users"] else short_seat(self.cfg["user_seats"].get(cr, cr))
        return f"Labels: {', '.join(I.labels) or 'none'}. Filed by {crs} on {et(I.created, self.off, '%b %-d, %H:%M {TZ}')}."

    # ---------------------------------------------------------- DD1
    def dd1_case(self, pair):
        x, y = pair["x"], pair["y"]
        files = sorted(pair["files"])
        # X's commits that wrote the touched lines
        origins = {}
        for c in pair["commits"]:
            _, _, byo = self.d.touch(c["hash"], x)
            for o, n in byo.items():
                origins[o] = origins.get(o, 0) + n
        X, Y = self.R.issues[x], self.R.issues[y]
        L = [f"## Earlier issue X: {x} · {X.raw.get('title')}", "", "**Description**", "", self.desc(x), ""]
        for o in sorted(origins, key=lambda h: (self.d.raw[h]["commit_at"], h)):
            secs = self.commit_sections(o, files)
            L.append(f"**X's diff for the touched files** (`{o[:7]}`)")
            L.append("")
            if secs is None:
                L += ["(diff not in the snapshot)", ""]
            else:
                L += ["```diff", secs[0], "```", ""]
        L += [f"## Later issue Y: {y} · {Y.raw.get('title')}", "", "**Description**", "", self.labels_line(y), "", self.desc(y), ""]
        for c in pair["commits"]:
            secs = self.commit_sections(c["hash"], files)
            L.append(f"**Y's diff for those files** (`{c['hash'][:7]}`)")
            L.append("")
            if secs is None:
                L += ["(diff not in the snapshot)", ""]
            else:
                L += ["```diff", secs[0], "```", ""]
        hrs = ", ".join(f"{c['hours_after_done_x']:.1f} (`{c['hash'][:7]}`)" for c in pair["commits"])
        if len(pair["commits"]) == 1:
            hrs = f"{pair['commits'][0]['hours_after_done_x']:.1f}"
        L.append(f"**Hours from done(X) to Y's commit:** {hrs}")
        return "\n".join(L) + "\n"

    def dd1_hashes(self, pair):
        hs = set(c["hash"] for c in pair["commits"])
        for c in pair["commits"]:
            hs.update(self.d.touch(c["hash"], pair["x"])[2].keys())
        return hs

    # ---------------------------------------------------------- DD2
    def dd2_case(self, rec):
        R, cfg = self.R, self.cfg
        t = rec["_t"]
        seat = rec["seat"]
        top = R.issues[rec["top_item"]]
        L = [f"**Seat:** {short_seat(seat)} · **Lane:** {rec['lane']} · **Turn ended:** {et(t, self.off)}", ""]
        L += [f"**IDLE line:** `{rec['idle_line']}`" if rec["idle_line"] else "**IDLE line:** none (the turn ended without an IDLE line)", ""]
        iv = top.interval_at(t)
        since = et(iv[1], self.off, "%b %-d, %H:%M {TZ}")
        a = self.d.assignee_at(top.id, t)
        an = "none" if a is None else (human_role(cfg, a) if a in cfg["human_users"] else short_seat(cfg["user_seats"].get(a, a)))
        L += ["## Top item at that time", "",
              f"- **ID:** {top.id}", f"- **Title:** {top.raw.get('title')}",
              f"- **Priority:** {PRIO.get(top.raw.get('priority'), str(top.raw.get('priority')))}",
              f"- **Stage:** {iv[3]} (since {since})", f"- **Labels:** {', '.join(top.labels) or 'none'}",
              f"- **Assignee:** {an}", "", "**Description**", ""]
        dsc = (top.raw.get("description") or "(no description)").strip()
        if len(dsc) > 1500:
            dsc = dsc[:1500].rstrip() + " [... trimmed at 1,500 characters]"
        L += ["\n".join("> " + l if l else ">" for l in dsc.splitlines()), ""]
        L += [f"## {short_seat(seat)}'s issues in active at that time", ""]
        if rec["cap_owned"]:
            for iid in rec["cap_owned"]:
                L.append(f"- {iid} · {R.issues[iid].raw.get('title')}")
        else:
            L.append("None.")
        L.append("")
        L += [f"## The top item's history and comments, {et(t, self.off, '%H:%M')} to {et(t + 2 * H, self.off, '%H:%M {TZ}')}", ""]
        ev = []
        for h in top.raw.get("history") or []:
            ht = T(h["at"])
            if not (t < ht <= t + 2 * H) or ht > R.as_of:
                continue
            who = h.get("actor") or "unknown"
            who = human_role(cfg, who) if who in cfg["human_users"] else short_seat(cfg["user_seats"].get(who, who))
            if h.get("to_state"):
                fr = h["from_state"]["name"] if h.get("from_state") else "none"
                ev.append((ht, 0, f"state {fr} → {h['to_state']['name']}, by {who}"))
            if h.get("from_assignee") is not None or h.get("to_assignee") is not None:
                def nm(v):
                    if v is None:
                        return "none"
                    return human_role(cfg, v) if v in cfg["human_users"] else short_seat(cfg["user_seats"].get(v, v))
                ev.append((ht, 1, f"assignee {nm(h.get('from_assignee'))} → {nm(h.get('to_assignee'))}"))
            for lab in h.get("added_labels") or []:
                ev.append((ht, 2, f"label {lab} added, by {who}"))
            for lab in h.get("removed_labels") or []:
                ev.append((ht, 2, f"label {lab} removed, by {who}"))
        for c in top.comments:
            ct = T(c["at"])
            if not (t < ct <= t + 2 * H):
                continue
            kind, cs, _ = R.cauth[c["id"]]
            who = short_seat(cs) if cs else ("owner" if kind == "owner" else "unknown")
            body = (c.get("body") or "").strip().replace("\n", " ")
            if len(body) > COMMENT_CAP:
                self.trims["comments"] += 1
                body = body[:COMMENT_CAP].rstrip() + " [...]"
            ev.append((ct, 3, f"comment by {who}: \"{body}\""))
        ev.sort(key=lambda z: (z[0], z[1]))
        if not ev:
            L.append("- No state, label or assignee changes, and no comments.")
        for ht, _, txt in ev:
            L.append(f"- {et(ht, self.off, '%H:%M {TZ}')} · {txt}")
        return "\n".join(L) + "\n"

    # ---------------------------------------------------------- DD3
    def dd3_case(self, cand):
        b, x = cand["bug"], cand["x"]
        B, X = self.R.issues[b], self.R.issues[x]
        files = sorted(cand["files"])
        L = [f"## Bug B: {b} · {B.raw.get('title')}", "", "**Description**", "", self.labels_line(b), "", self.desc(b), ""]
        for h in cand["fix_commits"]:
            rc = self.d.raw[h]
            other = [f["path"] for f in rc["files"] if f["path"] not in files]
            secs = self.commit_sections(h, files)
            L.append(f"**B's fix diff** (`{h[:7]}`)")
            L.append("")
            if secs is None:
                L += ["(diff not in the snapshot)", ""]
            else:
                L += ["```diff", secs[0], "```", ""]
            if other:
                shown = other[:15]
                more = f", and {len(other) - 15} more" if len(other) > 15 else ""
                L += [f"This commit also changed: {', '.join(shown)}{more}.", ""]
        L += [f"## Earlier issue X: {x} · {X.raw.get('title')}", "", "**Description**", "", self.desc(x), ""]
        for o in sorted(cand["origin_commits"], key=lambda h: (self.d.raw[h]["commit_at"], h)):
            secs = self.commit_sections(o, files)
            L.append(f"**X's diff for the files B's fix touched** (`{o[:7]}`; {self.size_note(o)})")
            L.append("")
            if secs is None:
                L += ["(diff not in the snapshot)", ""]
            else:
                L += ["```diff", secs[0], "```", ""]
        L.append(f"**Hours from done(X) to B's creation:** {cand['hours_done_x_to_bug_created']:.1f}")
        return "\n".join(L) + "\n"


def fit(b, fn, arg):
    """Build a case at the loosest trim level that fits CASE_CHAR_BUDGET (diffs are trimmed first, METHOD 7.2)."""
    for lv in range(len(LEVELS)):
        b.level = lv
        saved = dict(b.trims)
        text = fn(arg)
        if len(text) <= CASE_CHAR_BUDGET or lv == len(LEVELS) - 1:
            b.trims["cases_by_level"][str(lv)] = b.trims["cases_by_level"].get(str(lv), 0) + 1
            b.level = 0
            return text
        cbl = b.trims["cases_by_level"]
        b.trims.clear(); b.trims.update(saved); b.trims["cases_by_level"] = cbl


PLANT_HDR = re.compile(r"\(`([0-9a-f]{7,40})`, [A-Z][A-Za-z]*(; |\))")


def planted_text(path, case_id):
    txt = open(path, encoding="utf-8").read()
    lines = txt.splitlines()
    assert lines[0].startswith("# Case P")
    body = "\n".join(lines[1:]).lstrip("\n")
    body = PLANT_HDR.sub(lambda m: f"(`{m.group(1)}`" + (m.group(2) if m.group(2) == "; " else ")"), body)
    return f"# Case {case_id}\n\n" + body.rstrip() + "\n"


def load_planted(planted):
    """The operator's planted DD cases (docs/proxy-measures-spec.md section 4): <planted>/KEY.json maps each
    planted ID (P1, P2 ...) to {"deep_dive": "DD1|DD2|DD3", "answer": <keyed verdict>}, and <planted>/<ID>.md is the
    case text, starting with "# Case <ID>". Returns {} when the folder or its key is missing."""
    if not planted:
        return {}
    kp = os.path.join(planted, "KEY.json")
    if not os.path.exists(kp):
        return {}
    return json.load(open(kp, encoding="utf-8"))


def build(root, run, unit, sub="cases_dd", planted=None):
    """The unit file is a parameter, and the case files go to <run>/<sub> so they never mix with the main case
    review's cases/. Planted cases come from the folder given with --planted (default <root>/planted)."""
    cfg_path = unit
    out, d = dd.run(cfg_path, os.path.join(run, "snapshot"))
    rs = out["review_sets"]
    b = Builder(d, root, run)
    pairs = {f"{p['x']}|{p['y']}": p for p in d._dd1_pairs}
    recs = {f"{x['seat']}|{x['end_at']}": x for x in d._dd2_recs}
    cands = {f"{c['bug']}|{c['x']}": c for c in d._dd3_cands}
    hs = set()
    for k in rs["DD1"]["review"]:
        hs |= b.dd1_hashes(pairs[k])
    for k in rs["DD3"]["review"]:
        c = cands[k]
        hs |= set(c["fix_commits"]) | set(c["origin_commits"])
    b.load_diffs(hs)
    planted = planted if planted is not None else os.path.join(root, "planted")
    key = load_planted(planted)
    if not key:
        print("no planted cases found in %s: the planted-case gate cannot pass (docs/proxy-measures-spec.md section 4)" % planted)
    seed = d.seed
    index = {"cases": {}, "queues": {}, "trims": None}
    os.makedirs(os.path.join(run, sub), exist_ok=True)
    n = 0
    for ddn, prefix in (("DD1", "A"), ("DD2", "B"), ("DD3", "C")):
        items = [("real", k) for k in rs[ddn]["review"]]
        items += [("planted", p) for p in sorted(k for k, v in key.items() if not k.startswith("_") and v["deep_dive"] == ddn)]
        random.Random(f"{seed}|{ddn}-queue").shuffle(items)
        q = []
        for i, (kind, k) in enumerate(items, 1):
            cid = f"{prefix}{i:03d}"
            if kind == "planted":
                text = planted_text(os.path.join(planted, k + ".md"), cid)
            elif ddn == "DD1":
                text = f"# Case {cid}\n\n" + fit(b, b.dd1_case, pairs[k])
            elif ddn == "DD2":
                text = f"# Case {cid}\n\n" + b.dd2_case(recs[k])
            else:
                text = f"# Case {cid}\n\n" + fit(b, b.dd3_case, cands[k])
            with open(os.path.join(run, sub, cid + ".md"), "w", encoding="utf-8", newline="\n") as f:
                f.write(text)
            index["cases"][cid] = {"deep_dive": ddn, "kind": kind, "key": k,
                                   "second": kind == "real" and k in rs[ddn]["second"]}
            q.append(cid)
            n += 1
        index["queues"][ddn] = q
    index["trims"] = b.trims
    with open(os.path.join(run, sub, "index.json"), "w", encoding="utf-8", newline="\n") as f:
        json.dump(index, f, sort_keys=True, indent=1)
        f.write("\n")
    print(f"wrote {n} case files; trims {b.trims}")
    return out, d, index


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", required=True)
    ap.add_argument("--run", required=True)
    ap.add_argument("--unit", required=True)
    ap.add_argument("--sub", default="cases_dd")
    ap.add_argument("--planted", default=None, help="folder with KEY.json and the planted case files (default <root>/planted)")
    a = ap.parse_args()
    build(a.root, a.run, a.unit, a.sub, a.planted)
