"""Number check for report.md (METHOD section 8).

Usage: python check_report.py <run_dir>

Rules:
1. Table rows that appear verbatim in report_tables.md are pasted from code and are not re-checked.
2. Ratios are checked strictly. "X% (a/b)" and "(a/b)" must be a numerator/denominator pair that exists in a
   source file, and X must equal a/b at the decimals shown.
3. Every other number is matched, after rounding to the decimals shown, against the values of the metrics the
   paragraph names (`Q4`, `F4w`, S-Q4, T3 and so on: metrics.json, supplementary.json and verdict.json for that
   ID), plus stage3.json, the run facts and the subagent usage file. A paragraph that names no metric is matched
   against every source. issues.csv values count only for issue IDs named on the same line. A percent matches a
   value between 0 and 1 times 100.
4. Exempt: dates, times, issue IDs, metric/test/finding IDs, section and table numbers, versions, hashes, code
   spans, model names, and the method's fixed sizes and thresholds (FIXED).
5. A number that cannot match is listed in report_check_allow.json with the reason; it is then "explained".
Writes report_check.json. Clean means no unmatched, unexplained number.
"""
import bisect
import csv
import json
import os
import re
import sys

FIXED = {"30", "25", "20", "5", "15", "12", "8", "1000", "90", "95", "4", "3", "2", "1", "0", "10", "60", "80",
         "24", "40", "48", "72", "168", "50", "100", "500", "1,500", "2,400,000", "20,000", "6", "7"}  # method sizes, thresholds, targets
NUM_RE = re.compile(r"(?<![\w.\-#:,])(\d{1,3}(?:,\d{3})+|\d+)(\.\d+)?(\s?%|\s?[kM]\b)?")
RATIO_RE = re.compile(r"(?:(\d{1,3}(?:,\d{3})+|\d+)(\.\d+)?%\s*)?\((\d{1,3}(?:,\d{3})+|\d+)/(\d{1,3}(?:,\d{3})+|\d+)(?:[;,)]|\s)")
# Any tracker issue ID such as ABC-123: a team key of 2 to 10 capitals or digits, a hyphen and a number.
ISSUE_ID = r"\b[A-Z][A-Z0-9]{1,9}-\d+\b"
EXEMPT_PATTERNS = [
    ISSUE_ID,   # issue IDs (any team key) and finding IDs (FD-1)
    r"\bS-[A-Z]\d+[a-z]?\b",
    r"\b(?:T|Q|F|E|C|K|S|D|R|O)\d+[a-z]?\b", r"\bF3e\b", r"\bF4w\b", r"\bO-\d+\b",
    r"\b(?:section|sections|Section|Sections|Table|Tables|step|Step|rule|rules|Rule|level)\s+\d+(?:\.\d+)?(?:\s*(?:to|and|,)\s*\d+(?:\.\d+)?)*",
    r"\bv?\d+\.\d+\.\d+\b", r"\bv\d+(?:\.\d+)?\b", r"METHOD(?:\.md)? v?\d+\.\d+",
    r"\b\d{4}-\d{2}-\d{2}(?:T[\d:.]+(?:Z|[+-]\d{2}:\d{2})?)?\b",
    r"\b(?:Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|June?|July?|Aug(?:ust)?|Sep(?:t(?:ember)?)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)\.?\s+\d{1,2}\b(?:\s*(?:to|-|and)\s*(?:(?:Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|June?|July?|Aug(?:ust)?|Sep(?:t(?:ember)?)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)\.?\s+)?\d{1,2}\b)?(?:,\s*\d{4})?",
    r"\b(?:January|February|March|April|June|July|August|September|October|November|December)\s+\d{4}\b",
    r"\b\d{1,2}:\d{2}(?::\d{2})?(?:Z| ?ET| ?UTC)?\b",
    r"\b[0-9a-f]{7,64}\b",
    r"`[^`]*`",
    r"\]\([^)]*\)",
    r"\bseed \d+\b",
    r"\b(?:Opus|Sonnet|Haiku|Fable|Python) \d+(?:\.\d+)?\b",
]
ID_RE = re.compile(r"`(F3e|F4w|[QFECKS]\d+|S)`|\bS-([A-Z]\d+)\b|\b(T[1-9])\b")
TEST_METRIC = {"T1": "Q1", "T2": "Q2", "T3": "Q4", "T4": "Q5", "T5": "Q6", "T6": "E6", "T7": "F4w", "T8": "C1"}


def leaves(x, out):
    if isinstance(x, dict):
        for v in x.values():
            leaves(v, out)
    elif isinstance(x, list):
        for v in x:
            leaves(v, out)
    elif isinstance(x, bool):
        return
    elif isinstance(x, (int, float)):
        out.append(float(x))


def pairs(x, out):
    if isinstance(x, dict):
        if isinstance(x.get("numerator"), (int, float)) and isinstance(x.get("denominator"), (int, float)):
            out.add((int(round(x["numerator"])), int(round(x["denominator"]))))
        if isinstance(x.get("count"), (int, float)) and isinstance(x.get("denominator"), (int, float)):
            out.add((int(x["count"]), int(x["denominator"])))
        for v in x.values():
            pairs(v, out)
    elif isinstance(x, list):
        for v in x:
            pairs(v, out)


def load(rd, name):
    p = os.path.join(rd, name)
    return json.load(open(p, encoding="utf-8")) if os.path.exists(p) else {}


def num(s):
    return float(s.replace(",", ""))


def has(vals, x, dec, pct):
    tol = 0.5 * 10 ** (-dec) + 1e-9
    cands = [(x / 100.0, tol / 100.0)] if pct else [(x, tol)]
    for c, t in cands:
        for cc in (c, -c):
            i = bisect.bisect_left(vals, cc - t)
            if i < len(vals) and vals[i] <= cc + t:
                return True
    return False


def main(rd):
    M, V, S3 = load(rd, "metrics.json"), load(rd, "verdict.json"), load(rd, "stage3.json")
    SP, U, FX = load(rd, "supplementary.json"), load(rd, "stage4/subagent_usage.json"), load(rd, "fixture_result.json")
    seed = load(rd, "run_manifest.json").get("seed")   # the unit's seed is exempt wherever it appears
    SEED_PAT = [r"\b%d\b" % seed] if isinstance(seed, int) else []
    A = [json.loads(l) for l in open(os.path.join(rd, "adversarial.jsonl"), encoding="utf-8") if l.strip()] \
        if os.path.exists(os.path.join(rd, "adversarial.jsonl")) else []
    rows = {r["id"]: r for r in csv.DictReader(open(os.path.join(rd, "issues.csv"), encoding="utf-8"))}
    P = set()
    for src in (M, V, S3, SP, U):
        pairs(src, P)
    base = []
    for src in (S3, U, FX, SP.get("facts", {}), V.get("counts", {}), V.get("T9", {}), M.get("data", {})):
        leaves(src, base)
    # v1.3: the deep-dive verdict, the v1.2 comparison, the dry run, API usage and the run manifest are
    # sources too; numbers from them are matched in every paragraph.
    usage = [json.loads(l) for l in open(os.path.join(rd, "stage3", "api_usage.jsonl"), encoding="utf-8")]         if os.path.exists(os.path.join(rd, "stage3", "api_usage.jsonl")) else []
    EX = [load(rd, "verdict_dd.json"), load(rd, "v12/verdict.json"), load(rd, "stage3/dry_run.json"),
          load(rd, "run_manifest.json"),
          {"usage_total_usd": round(sum(x["cost_usd"] for x in usage), 2),
           "usage_input": sum(x["input_tokens"] for x in usage), "usage_output": sum(x["output_tokens"] for x in usage),
           "usage_requests": len(usage)}]
    for src in EX:
        leaves(src, base)
        pairs(src, P)
    full = list(base)
    for src in (M, V, SP, A):
        leaves(src, full)
    full = sorted(set(full))

    def scope_vals(ids):
        v = list(base)
        for i in ids:
            if i.startswith("S-"):
                leaves(SP.get(i, {}), v)
                leaves(M.get(i[2:], {}), v)
            elif i in TEST_METRIC:
                leaves(V.get("tests", {}).get(i, {}), v)
                leaves(M.get(TEST_METRIC[i], {}), v)
            else:
                key = "F3" if i == "F3e" else i
                leaves(M.get(key, {}), v)
                for t, m in TEST_METRIC.items():
                    if m == i:
                        leaves(V.get("tests", {}).get(t, {}), v)
        return sorted(set(v))

    rep = open(os.path.join(rd, "report.md"), encoding="utf-8").read().splitlines()
    tables = set(l.rstrip() for l in open(os.path.join(rd, "report_tables.md"), encoding="utf-8").read().splitlines())
    if os.path.exists(os.path.join(rd, "report_tables_dd.md")):
        tables |= set(l.rstrip() for l in open(os.path.join(rd, "report_tables_dd.md"), encoding="utf-8").read().splitlines())
    if os.path.exists(os.path.join(rd, "report_tables_extra.md")):  # extra_tables.py, when a run writes it
        tables |= set(l.rstrip() for l in open(os.path.join(rd, "report_tables_extra.md"), encoding="utf-8").read().splitlines())
    allow = load(rd, "report_check_allow.json") or []
    # blocks: maximal runs of non-blank lines; a block's scope is every metric ID named in it
    block_of, blocks, cur = {}, [], []
    for ln, line in enumerate(rep, 1):
        if not line.strip() or line.startswith("#"):
            if cur:
                blocks.append(cur)
            cur = []
            continue
        cur.append(ln)
    if cur:
        blocks.append(cur)
    scope = {}
    for b in blocks:
        ids = set()
        for ln in b:
            for m in ID_RE.finditer(rep[ln - 1]):
                g = m.group(1) or ("S-" + m.group(2) if m.group(2) else m.group(3))
                ids.add(g)
        for ln in b:
            scope[ln] = ids
    cache = {}
    checked, matched, explained, failed = 0, 0, [], []
    in_code = False

    def fail_or_explain(ln, raw, s, ctx, why):
        for a in allow:
            if a["number"] == raw and a.get("context", "") in s:
                explained.append({"line": ln, "number": raw, "reason": a["reason"]})
                return
        failed.append({"line": ln, "number": raw, "context": ctx, "why": why})

    for ln, line in enumerate(rep, 1):
        s = line.rstrip()
        if s.startswith("```"):
            in_code = not in_code
            continue
        if in_code or not s.strip() or s.startswith("#"):
            continue
        if s in tables or (s.lstrip().startswith("|") and re.match(r"^\|[\s\-|:]+\|$", s)):
            continue  # pasted verbatim from report_tables.md (code-written)
        masked = s
        for pat in EXEMPT_PATTERNS + SEED_PAT:
            masked = re.sub(pat, lambda m: " " * len(m.group(0)), masked)
        # ratios first
        for m in RATIO_RE.finditer(masked):
            a, b = int(num(m.group(3))), int(num(m.group(4)))
            checked += 1
            raw = m.group(0).strip()
            ok = (a, b) in P
            why = "" if ok else "pair %d/%d not found in any source" % (a, b)
            if ok and m.group(1):
                x = num(m.group(1) + (m.group(2) or ""))
                dec = len(m.group(2)) - 1 if m.group(2) else 0
                if abs(round(a / b * 100, dec) - x) > 0.5 * 10 ** (-dec) + 1e-9:
                    ok, why = False, "%s%% is not %d/%d" % (m.group(1) + (m.group(2) or ""), a, b)
            if ok:
                matched += 1
            else:
                fail_or_explain(ln, raw, s, s[max(0, m.start() - 50): m.end() + 30], why)
            masked = masked[:m.start()] + " " * (m.end() - m.start()) + masked[m.end():]
        ids = frozenset(scope.get(ln, set()))
        if ids not in cache:
            cache[ids] = scope_vals(ids) if ids else full
        vals = cache[ids]
        line_ids = re.findall(ISSUE_ID, s)
        iss_vals = []
        for i in line_ids:
            for k, v in rows.get(i, {}).items():
                try:
                    iss_vals.append(float(v))
                except (TypeError, ValueError):
                    pass
        iss_vals = sorted(set(iss_vals))
        for m in NUM_RE.finditer(masked):
            whole, frac_, suf = m.group(1), m.group(2) or "", (m.group(3) or "").strip()
            raw = whole + frac_ + suf
            if not frac_ and suf in ("", "%") and whole in FIXED:
                continue
            checked += 1
            x = num(whole + frac_)
            dec = len(frac_) - 1 if frac_ else 0
            if suf == "M":
                x, dec = x * 1e6, dec - 6
            elif suf == "k":
                x, dec = x * 1e3, dec - 3
            pct = suf == "%"
            if has(vals, x, dec, pct) or has(iss_vals, x, dec, pct):
                matched += 1
            else:
                fail_or_explain(ln, raw, s, s[max(0, m.start() - 60): m.end() + 60],
                                "no match in scope %s" % (",".join(sorted(ids)) or "all"))
    out = {"numbers_checked": checked, "matched": matched, "explained": explained, "unmatched": failed,
           "clean": not failed,
           "rules": __doc__.strip()}
    with open(os.path.join(rd, "report_check.json"), "w", encoding="utf-8", newline="\n") as f:
        json.dump(out, f, indent=1, sort_keys=True, ensure_ascii=False)
    print("checked %d matched %d explained %d unmatched %d" % (checked, matched, len(explained), len(failed)))
    for x in failed[:80]:
        print(x["line"], x["number"], "|", x["why"], "|", x["context"])


if __name__ == "__main__":
    main(sys.argv[1])
