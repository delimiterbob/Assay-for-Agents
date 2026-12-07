"""Assay for Agents: snapshot extractor (METHOD.md section 3). Run by the platform operator, not the evaluator.

Read only everywhere. Writes the frozen snapshot of one unit into runs/<run-id>/snapshot/ and a manifest of hashes.

  linear    issues.jsonl and states.json from the Linear GraphQL API, with the operator's own read token.
            The token comes from the LINEAR_API_KEY environment variable, or from a helper module that prints the
            request headers as JSON (unit config "linear_headers_module", run with node). It is never printed or saved.
  git       commits.jsonl and branches.json from the unit's repo (git log, read only).
  diffs     diffs.jsonl.gz: capped, redacted diffs of every non-merge commit that names an issue ID. Ignore and secret paths left out.
  sessions  turns.csv.gz from the unit's agent session folders. From each assistant message it keeps only the time,
            model, token counts, tool names, a tool error count, and the issue IDs found in tool inputs.
            Message text, tool inputs and tool outputs are never stored or printed.
  provenance  provenance.jsonl.gz (v1.1): for each non-merge window commit on main, which earlier commits wrote the lines it
            changed or deleted (git diff -w -U0, then git blame -w -M -C on the parent). Counts only, no code text.
  turn_ends turn_ends.csv.gz (v1.1): one row per main-session turn: start, wake source, end, stop reason, IDLE line if any.
            No prompt or reply text, only the IDLE machine line.
  manifest  manifest.json: as_of, row counts, SHA-256 of every file.

Usage: python -E -s extract/snapshot.py --unit <unit.json> --run runs/<run-id> linear|git|diffs|sessions|provenance|turn_ends|manifest [--test]
"""
import argparse, csv, glob, gzip, hashlib, io, json, os, re, subprocess, sys, time, urllib.error, urllib.request
from datetime import datetime, timezone

EXTRACTOR_VERSION = "1.1"


def load_unit(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def out_dir(run):
    d = os.path.join(run, "snapshot")
    os.makedirs(d, exist_ok=True)
    return d


# ---------------- Linear ----------------
ISSUE_FIELDS = """identifier title description createdAt startedAt completedAt canceledAt archivedAt priority estimate dueDate
  state{name type} labels{nodes{name}} creator{name} assignee{name} parent{identifier} project{name}
  relations{nodes{type relatedIssue{identifier}}} inverseRelations{nodes{type issue{identifier}}}
  history(first:100){ pageInfo{hasNextPage endCursor} nodes{ createdAt actor{name} fromState{name type} toState{name type}
    addedLabels{name} removedLabels{name} fromAssignee{name} toAssignee{name} } }
  comments(first:100){ pageInfo{hasNextPage endCursor} nodes{ id createdAt user{name} parent{id} body } }"""

Q_ISSUES = "query($after:String,$team:String!){ issues(first:%d, after:$after, includeArchived:true, filter:{team:{key:{eq:$team}}}, orderBy:createdAt){ nodes{ " + ISSUE_FIELDS + " } pageInfo{hasNextPage endCursor} } }"
Q_STATES = "query($team:String!){ workflowStates(filter:{team:{key:{eq:$team}}}){ nodes{ name type position } } }"
Q_MORE_HIST = """query($id:String!,$after:String){ issue(id:$id){ history(first:100, after:$after){ pageInfo{hasNextPage endCursor} nodes{ createdAt actor{name}
  fromState{name type} toState{name type} addedLabels{name} removedLabels{name} fromAssignee{name} toAssignee{name} } } } }"""
Q_MORE_COMM = "query($id:String!,$after:String){ issue(id:$id){ comments(first:100, after:$after){ pageInfo{hasNextPage endCursor} nodes{ id createdAt user{name} parent{id} body } } } }"


class Linear:
    def __init__(self, unit):
        key = os.environ.get("LINEAR_API_KEY")
        if key:
            self.h = {"Authorization": key}            # holds the token: never print or save it
        else:
            raw = subprocess.run(["node", unit["linear_headers_module"]], capture_output=True, text=True, timeout=30, stdin=subprocess.DEVNULL)
            self.h = json.loads(raw.stdout)            # holds the token: never print or save it
        self.h["Content-Type"] = "application/json"
        self.calls = 0

    def q(self, query, variables):
        body = json.dumps({"query": query, "variables": variables}).encode()
        for attempt in range(4):
            req = urllib.request.Request("https://api.linear.app/graphql", data=body, headers=self.h, method="POST")
            try:
                with urllib.request.urlopen(req, timeout=90) as r:
                    d = json.loads(r.read())
                self.calls += 1
                if d.get("errors"):
                    msg = json.dumps(d["errors"])[:400]
                    if "RATELIMITED" in msg or "complexity" in msg.lower():
                        time.sleep(20 * (attempt + 1)); continue
                    raise RuntimeError(msg)
                return d["data"]
            except urllib.error.HTTPError as e:
                if e.code in (429, 500, 502, 503) and attempt < 3:
                    time.sleep(20 * (attempt + 1)); continue
                raise RuntimeError(f"HTTP {e.code}: {e.read()[:300]!r}")
        raise RuntimeError("gave up after retries")


def name(x):
    return (x or {}).get("name")


def st(x):
    return {"name": x["name"], "type": x["type"]} if x else None


def shape_issue(n, hist, comm):
    rel = [{"type": r["type"], "other": r["relatedIssue"]["identifier"], "direction": "out"} for r in n["relations"]["nodes"] if r.get("relatedIssue")]
    rel += [{"type": r["type"], "other": r["issue"]["identifier"], "direction": "in"} for r in n["inverseRelations"]["nodes"] if r.get("issue")]
    return {
        "id": n["identifier"], "title": n["title"], "description": n.get("description") or "",
        "created_at": n["createdAt"], "started_at": n["startedAt"], "completed_at": n["completedAt"],
        "canceled_at": n["canceledAt"], "archived_at": n["archivedAt"], "due_date": n.get("dueDate"),
        "state": st(n["state"]), "labels": sorted(l["name"] for l in n["labels"]["nodes"]),
        "priority": n["priority"], "estimate": n["estimate"], "creator": name(n["creator"]), "assignee": name(n["assignee"]),
        "parent": (n.get("parent") or {}).get("identifier"), "project": name(n.get("project")),
        "relations": sorted(rel, key=lambda r: (r["direction"], r["type"], r["other"])),
        "history": sorted(({"at": h["createdAt"], "actor": name(h["actor"]), "from_state": st(h["fromState"]), "to_state": st(h["toState"]),
                            "added_labels": sorted(l["name"] for l in (h.get("addedLabels") or [])),
                            "removed_labels": sorted(l["name"] for l in (h.get("removedLabels") or [])),
                            "from_assignee": name(h["fromAssignee"]), "to_assignee": name(h["toAssignee"])} for h in hist), key=lambda h: h["at"]),
        "comments": sorted(({"id": c["id"], "at": c["createdAt"], "user": name(c["user"]), "parent_id": (c.get("parent") or {}).get("id"),
                             "body": c["body"]} for c in comm), key=lambda c: (c["at"], c["id"])),
    }


def do_linear(unit, run, test):
    L = Linear(unit)
    d = out_dir(run)
    team = unit["tracker_team"]
    states = L.q(Q_STATES, {"team": team})["workflowStates"]["nodes"]
    with open(os.path.join(d, "states.json"), "w", encoding="utf-8") as f:
        json.dump(sorted(states, key=lambda s: (s["position"], s["name"])), f, indent=1)
    rows, after, page = [], None, 0
    per = 5 if test else 20
    while True:
        data = L.q(Q_ISSUES % per, {"after": after, "team": team})["issues"]
        for n in data["nodes"]:
            hist, comm = list(n["history"]["nodes"]), list(n["comments"]["nodes"])
            hp, cp = n["history"]["pageInfo"], n["comments"]["pageInfo"]
            while hp["hasNextPage"]:
                x = L.q(Q_MORE_HIST, {"id": n["identifier"], "after": hp["endCursor"]})["issue"]["history"]
                hist += x["nodes"]; hp = x["pageInfo"]
            while cp["hasNextPage"]:
                x = L.q(Q_MORE_COMM, {"id": n["identifier"], "after": cp["endCursor"]})["issue"]["comments"]
                comm += x["nodes"]; cp = x["pageInfo"]
            rows.append(shape_issue(n, hist, comm))
        page += 1
        print(f"page {page}: {len(rows)} issues, {L.calls} calls", flush=True)
        if test or not data["pageInfo"]["hasNextPage"]:
            break
        after = data["pageInfo"]["endCursor"]
    rows.sort(key=lambda r: int(re.sub(r"\D", "", r["id"]) or 0))
    path = os.path.join(d, "issues.test.jsonl" if test else "issues.jsonl")
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False, sort_keys=True) + "\n")
    print(f"wrote {len(rows)} issues, {sum(len(r['history']) for r in rows)} history events, {sum(len(r['comments']) for r in rows)} comments")
    print("states:", [(s["name"], s["type"]) for s in states])


# ---------------- git ----------------
def git(repo, *args):
    r = subprocess.run(["git", "-C", repo, *args], capture_output=True, text=True, encoding="utf-8", errors="replace", stdin=subprocess.DEVNULL)
    if r.returncode:
        raise RuntimeError(f"git {args[0]} failed: {r.stderr[:300]}")
    return r.stdout


def do_git(unit, run, test):
    d = out_dir(run)
    repo, idre = unit["repo"], re.compile(unit["id_regex"])
    main = unit.get("main_ref", "main")
    on_main = set(git(repo, "rev-list", main).split())
    SEP, END = "\x1f", "\x1e"
    log = git(repo, "log", "--all", "--no-renames", "--numstat", "--date=iso-strict",
              f"--format={END}%H{SEP}%P{SEP}%aI{SEP}%cI{SEP}%an{SEP}%s{SEP}%b{SEP}")
    rows = []
    for chunk in log.split(END)[1:]:
        parts = chunk.split(SEP)
        h, parents, a_at, c_at, author, subj, body, rest = parts[0], parts[1], parts[2], parts[3], parts[4], parts[5], parts[6], parts[7]
        files = []
        for line in rest.strip().splitlines():
            bits = line.split("\t")
            if len(bits) == 3:
                files.append({"path": bits[2], "added": None if bits[0] == "-" else int(bits[0]), "deleted": None if bits[1] == "-" else int(bits[1])})
        ids = sorted(set(idre.findall(subj + "\n" + body)), key=lambda s: int(re.sub(r"\D", "", s)))
        rows.append({"hash": h, "parents": parents.split(), "author_at": a_at, "commit_at": c_at, "author": author, "subject": subj,
                     "body": body.strip(), "issue_ids": ids, "files": sorted(files, key=lambda f: f["path"]), "on_main": h in on_main})
    rows.sort(key=lambda r: (r["commit_at"], r["hash"]))
    with open(os.path.join(d, "commits.jsonl"), "w", encoding="utf-8", newline="\n") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False, sort_keys=True) + "\n")
    br = []
    for line in git(repo, "for-each-ref", "--format=%(refname:short)\t%(objectname)\t%(committerdate:iso-strict)", "refs/heads", "refs/remotes").splitlines():
        n, h, at = line.split("\t")
        br.append({"name": n, "head": h, "head_at": at})
    with open(os.path.join(d, "branches.json"), "w", encoding="utf-8") as f:
        json.dump(sorted(br, key=lambda b: b["name"]), f, indent=1)
    print(f"wrote {len(rows)} commits ({sum(1 for r in rows if r['issue_ids'])} with an issue ID), {len(br)} branches")


# ---------------- diffs ----------------
REDACT = [re.compile(p) for p in (
    r"sk-[A-Za-z0-9_\-]{16,}", r"AKIA[0-9A-Z]{16}", r"gh[pousr]_[A-Za-z0-9]{30,}", r"xox[abp]-[A-Za-z0-9\-]{10,}",
    r"AIza[0-9A-Za-z_\-]{30,}", r"-----BEGIN [A-Z ]*PRIVATE KEY-----[\s\S]*?-----END [A-Z ]*PRIVATE KEY-----")]
SECRET_ASSIGN = re.compile(r"""((?:api[_-]?key|secret|token|password|passwd|bearer)\w*["']?\s*[:=]\s*["'])([^"'\s]{8,})(["'])""", re.I)


def redact(text):
    for r in REDACT:
        text = r.sub("[REDACTED]", text)
    return SECRET_ASSIGN.sub(r"\1[REDACTED]\3", text)


def do_diffs(unit, run, test):
    """Capped, redacted diffs for every non-merge commit that names an issue ID, so the evaluator never needs the live repo."""
    d = out_dir(run)
    repo, cap = unit["repo"], int(unit.get("diff_line_cap", 300))
    excl = [":(exclude)" + (p if p.startswith("*") else "*" + p) for p in unit["ignore_paths"] + unit["secret_paths"]]
    commits = [json.loads(l) for l in open(os.path.join(d, "commits.jsonl"), encoding="utf-8")]
    todo = [c for c in commits if c["issue_ids"] and len(c["parents"]) < 2]
    if test:
        todo = todo[-5:]
    n = 0
    with gzip.GzipFile(os.path.join(d, "diffs.test.jsonl.gz" if test else "diffs.jsonl.gz"), "wb", mtime=0) as g:
        for c in todo:
            out = git(repo, "show", "--format=", "--no-color", "--unified=3", "--no-ext-diff", c["hash"], "--", ".", *excl)
            lines = out.splitlines()
            g.write((json.dumps({"hash": c["hash"], "lines_total": len(lines), "truncated": len(lines) > cap,
                                 "diff": redact("\n".join(lines[:cap]))}, ensure_ascii=False, sort_keys=True) + "\n").encode("utf-8"))
            n += 1
            if n % 250 == 0:
                print(f"{n} of {len(todo)} diffs", flush=True)
    print(f"wrote {n} diffs")


# ---------------- sessions ----------------
def do_sessions(unit, run, test):
    d = out_dir(run)
    idre = re.compile(unit["id_regex"])
    since = datetime.fromisoformat(unit["sessions_since"]).timestamp()
    root = os.path.expanduser(unit["sessions_root"])
    path = os.path.join(d, "turns.test.csv.gz" if test else "turns.csv.gz")
    n = 0
    with gzip.GzipFile(path, "wb", mtime=0) as g:      # mtime=0 keeps the bytes reproducible
        tw = io.TextIOWrapper(g, encoding="utf-8", newline="")
        w = csv.writer(tw, lineterminator="\n")
        w.writerow(["at", "seat", "folder", "session", "kind", "model", "input", "output", "cache_create", "cache_read", "tools", "tool_errors", "issue_ids"])
        for folder, seat in sorted(unit["seats"].items()):     # rows go out per folder and file, sorted, so memory stays small
            fold = os.path.join(root, folder)
            files = sorted(glob.glob(os.path.join(fold, "*.jsonl")) + glob.glob(os.path.join(fold, "*", "subagents", "*.jsonl")))
            if test:
                files = files[-2:]
            for fp in files:
                if os.path.getmtime(fp) < since:
                    continue
                kind = "subagent" if os.sep + "subagents" + os.sep in fp else "main"
                session = os.path.splitext(os.path.basename(fp))[0]
                msgs, tool_owner = {}, {}
                with open(fp, encoding="utf-8", errors="replace") as fh:
                    for line in fh:
                        is_a = '"assistant"' in line
                        is_err = '"is_error":true' in line.replace(" ", "")
                        if not (is_a or is_err):
                            continue
                        try:
                            o = json.loads(line)
                        except ValueError:
                            continue
                        m = o.get("message") or {}
                        if o.get("type") == "assistant":
                            mid, u, ts = m.get("id"), m.get("usage"), o.get("timestamp")
                            if not mid or not isinstance(u, dict) or not ts:
                                continue
                            r = msgs.get(mid)
                            if r is None:
                                r = msgs[mid] = {"at": ts, "model": m.get("model") or "", "u": u, "tools": [], "ids": set(), "err": 0, "seen": set()}
                            else:
                                r["u"] = u
                            for it in m.get("content") or []:
                                if isinstance(it, dict) and it.get("type") == "tool_use" and it.get("id") not in r["seen"]:
                                    r["seen"].add(it.get("id"))
                                    r["tools"].append(str(it.get("name")))
                                    tool_owner[it.get("id")] = mid
                                    r["ids"].update(idre.findall(json.dumps(it.get("input"), ensure_ascii=False)))  # IDs only; input discarded
                        elif o.get("type") == "user" and isinstance(m.get("content"), list):
                            for it in m["content"]:
                                if isinstance(it, dict) and it.get("type") == "tool_result" and it.get("is_error") and it.get("tool_use_id") in tool_owner:
                                    msgs[tool_owner[it["tool_use_id"]]]["err"] += 1
                for mid, r in sorted(msgs.items(), key=lambda kv: (kv[1]["at"], kv[0])):
                    u = r["u"]
                    w.writerow([r["at"], seat, folder, session, kind, r["model"], u.get("input_tokens") or 0, u.get("output_tokens") or 0,
                                u.get("cache_creation_input_tokens") or 0, u.get("cache_read_input_tokens") or 0, ";".join(r["tools"]), r["err"],
                                ";".join(sorted(r["ids"], key=lambda s: int(re.sub(r"\D", "", s))))])
                    n += 1
            print(f"{seat}: {n} messages so far", flush=True)
        tw.flush(); tw.detach()
    print(f"wrote {n} messages")


# ---------------- provenance (v1.1, for the proxy measures) ----------------
HUNK = re.compile(r"^@@ -(\d+)(?:,(\d+))? \+\d+(?:,\d+)? @@")
PORCELAIN = re.compile(r"^([0-9a-f]{40}) \d+ \d+")


def ignored(path, unit):
    import fnmatch
    return any(fnmatch.fnmatch(path, p) or fnmatch.fnmatch(os.path.basename(path), p) for p in unit["ignore_paths"] + unit["secret_paths"])


def old_ranges(diff_text):
    """Per file in a -U0 diff: the (start, count) ranges of parent lines the commit changed or deleted."""
    out, path = {}, None
    for line in diff_text.splitlines():
        if line.startswith("--- "):
            p = line[4:]
            path = None if p == "/dev/null" else (p[2:] if p.startswith("a/") else p)
            if path is not None:
                out.setdefault(path, [])
        elif line.startswith("@@") and path is not None:
            m = HUNK.match(line)
            if m:
                start, count = int(m.group(1)), int(m.group(2) if m.group(2) is not None else 1)
                if count > 0:
                    out[path].append((start, count))
    return {p: r for p, r in out.items() if r}


def do_provenance(unit, run, test):
    """For each non-merge window commit on main: which earlier commits wrote the lines it changed or deleted.
    git diff -w -U0 against the first parent (whitespace-only edits don't count), then git blame -w -M -C on the parent
    for exactly those lines. Read only. Writes provenance.jsonl.gz, one row per (commit, file). No code text is stored."""
    d = out_dir(run)
    repo = unit["repo"]
    lo, hi = unit["window_start"], unit["as_of"]
    def ts(x):
        return datetime.fromisoformat(x.replace("Z", "+00:00")).timestamp()
    commits = [json.loads(l) for l in open(os.path.join(d, "commits.jsonl"), encoding="utf-8")]
    todo = [c for c in commits if c["on_main"] and len(c["parents"]) == 1 and ts(lo) <= ts(c["commit_at"]) <= ts(hi)
            and any((f.get("deleted") or 0) > 0 and not ignored(f["path"], unit) for f in c["files"])]
    if test:
        todo = todo[-5:]
    rows, blames, t0 = [], 0, time.time()
    for i, c in enumerate(todo, 1):
        parent = c["parents"][0]
        diff = git(repo, "-c", "core.quotePath=false", "diff", "-w", "-U0", "--no-renames", "--no-color", "--no-ext-diff", parent, c["hash"])
        for path, ranges in sorted(old_ranges(diff).items()):
            if ignored(path, unit):
                continue
            args = ["-c", "core.quotePath=false", "blame", "-w", "-M", "-C", "--line-porcelain"]
            for s, n in ranges:
                args += ["-L", f"{s},+{n}"]
            row = {"hash": c["hash"], "path": path, "old_lines": sum(n for _, n in ranges), "origins": [], "error": None}
            try:
                out = git(repo, *args, parent, "--", path)
                blames += 1
                cnt = {}
                for line in out.splitlines():
                    m = PORCELAIN.match(line)
                    if m:
                        cnt[m.group(1)] = cnt.get(m.group(1), 0) + 1
                row["origins"] = [{"commit": h, "lines": n} for h, n in sorted(cnt.items(), key=lambda kv: (-kv[1], kv[0]))]
            except RuntimeError as e:
                row["error"] = str(e)[:200]
            rows.append(row)
        if i % 100 == 0:
            print(f"{i} of {len(todo)} commits, {blames} blames, {time.time() - t0:.0f} s", flush=True)
    rows.sort(key=lambda r: (r["hash"], r["path"]))
    with gzip.GzipFile(os.path.join(d, "provenance.test.jsonl.gz" if test else "provenance.jsonl.gz"), "wb", mtime=0) as g:
        for r in rows:
            g.write((json.dumps(r, ensure_ascii=False, sort_keys=True) + "\n").encode("utf-8"))
    print(f"wrote {len(rows)} rows for {len(todo)} commits, {blames} blames, {sum(1 for r in rows if r['error'])} errors, {time.time() - t0:.0f} s")


# ---------------- turn ends (v1.1, for the proxy measures) ----------------
IDLE_LINE = re.compile(r"(?:\[[\w\-]+\]\s*)?IDLE\s*·[^\n]{0,200}")


def strings_in(x):
    if isinstance(x, str):
        yield x
    elif isinstance(x, dict):
        for v in x.values():
            yield from strings_in(v)
    elif isinstance(x, list):
        for v in x:
            yield from strings_in(v)


def do_turn_ends(unit, run, test):
    """One row per turn of each main (non-subagent) session: when it started and what woke it (the prompt's turnOrigin:
    human, peer, scheduled, task_notification, host_synthetic, system or blank), when it ended and how (stop_reason,
    API error flag), and any IDLE machine line the turn wrote (in a tool input or its last text). Prompt and reply
    text is never stored, only the IDLE line itself, which is a machine line also posted to Linear."""
    d = out_dir(run)
    root = os.path.expanduser(unit["sessions_root"])
    since = datetime.fromisoformat(unit["sessions_since"]).timestamp()
    as_of = unit["as_of"]
    path = os.path.join(d, "turn_ends.test.csv.gz" if test else "turn_ends.csv.gz")
    n = 0
    with gzip.GzipFile(path, "wb", mtime=0) as g:
        tw = io.TextIOWrapper(g, encoding="utf-8", newline="")
        w = csv.writer(tw, lineterminator="\n")
        w.writerow(["seat", "folder", "session", "turn", "start_at", "wake", "end_at", "stop_reason", "api_error", "messages", "idle_line"])
        for folder, seat in sorted(unit["seats"].items()):
            files = sorted(glob.glob(os.path.join(root, folder, "*.jsonl")))
            if test:
                files = files[-2:]
            for fp in files:
                if os.path.getmtime(fp) < since:
                    continue
                session = os.path.splitext(os.path.basename(fp))[0]
                turns, cur = [], None
                with open(fp, encoding="utf-8", errors="replace") as fh:
                    for line in fh:
                        if '"user"' not in line and '"assistant"' not in line:
                            continue
                        try:
                            o = json.loads(line)
                        except ValueError:
                            continue
                        if o.get("isSidechain"):
                            continue
                        t, ts, m = o.get("type"), o.get("timestamp"), o.get("message") or {}
                        if not ts:
                            continue
                        if t == "user":
                            cont = m.get("content")
                            if isinstance(cont, list) and any(isinstance(i, dict) and i.get("type") == "tool_result" for i in cont):
                                continue
                            if cur is None or cur["ended"]:
                                to = o.get("turnOrigin")
                                wake = (to.get("kind") if isinstance(to, dict) else to) or ""
                                cur = {"start": ts, "wake": wake, "end": None, "stop": "", "err": False, "ids": set(), "idle": "", "ended": False}
                                turns.append(cur)
                        elif t == "assistant" and cur is not None:
                            mid = m.get("id")
                            if mid:
                                cur["ids"].add(mid)
                            cur["end"] = ts
                            for it in m.get("content") or []:
                                if not isinstance(it, dict):
                                    continue
                                src = it.get("input") if it.get("type") == "tool_use" else it.get("text") if it.get("type") == "text" else None
                                for s in strings_in(src):
                                    hit = IDLE_LINE.search(s)
                                    if hit:
                                        cur["idle"] = hit.group(0).strip()
                            sr = m.get("stop_reason")
                            if sr and sr != "tool_use":
                                cur["stop"], cur["err"], cur["ended"] = sr, bool(o.get("isApiErrorMessage")), True
                for k, tr in enumerate(turns, 1):
                    if tr["start"] > as_of:
                        break
                    w.writerow([seat, folder, session, k, tr["start"], tr["wake"], tr["end"] or "", tr["stop"], int(tr["err"]), len(tr["ids"]), tr["idle"]])
                    n += 1
            print(f"{seat}: {n} turns so far", flush=True)
        tw.flush(); tw.detach()
    print(f"wrote {n} turns")


# ---------------- manifest ----------------
def sha(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def rows_in(path):
    if path.endswith(".jsonl"):
        with open(path, encoding="utf-8") as f:
            return sum(1 for _ in f)
    if path.endswith(".jsonl.gz"):
        with gzip.open(path, "rt", encoding="utf-8") as f:
            return sum(1 for _ in f)
    if path.endswith(".csv.gz"):
        with gzip.open(path, "rt", encoding="utf-8") as f:
            return sum(1 for _ in f) - 1
    if path.endswith(".json"):
        with open(path, encoding="utf-8") as f:
            x = json.load(f)
        return len(x) if isinstance(x, list) else None
    return None


def do_manifest(unit, run, test):
    d = out_dir(run)
    files = {}
    for p in sorted(glob.glob(os.path.join(d, "**", "*"), recursive=True)):
        if os.path.isfile(p) and os.path.basename(p) != "manifest.json" and ".test." not in p:
            rel = os.path.relpath(p, d).replace(os.sep, "/")
            files[rel] = {"sha256": sha(p), "bytes": os.path.getsize(p), "rows": rows_in(p)}
    m = {"unit": unit["unit"], "run": os.path.basename(os.path.normpath(run)), "as_of": unit.get("as_of") or datetime.now(timezone.utc).isoformat(timespec="seconds"),
         "extractor_version": EXTRACTOR_VERSION, "files": files}
    with open(os.path.join(d, "manifest.json"), "w", encoding="utf-8") as f:
        json.dump(m, f, indent=1)
    print(json.dumps({k: (v["rows"], v["bytes"]) for k, v in files.items()}))


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--unit", required=True)
    ap.add_argument("--run", required=True)
    ap.add_argument("step", choices=["linear", "git", "diffs", "sessions", "provenance", "turn_ends", "manifest"])
    ap.add_argument("--test", action="store_true")
    a = ap.parse_args()
    {"linear": do_linear, "git": do_git, "diffs": do_diffs, "sessions": do_sessions, "provenance": do_provenance, "turn_ends": do_turn_ends, "manifest": do_manifest}[a.step](load_unit(a.unit), a.run, a.test)
