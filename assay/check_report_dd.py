"""Number check for report_dd.md (METHOD section 8, adapted from check_report.py).

Usage: python check_report_dd.py --run <run folder>

Rules:
1. Lines that appear verbatim in report_tables_dd.md are pasted from code and are not re-checked.
2. "X% (a of b)" and "X% (a/b)": X must equal a/b at the decimals shown. a and b are then checked as numbers.
3. Every other number is matched, after rounding to the decimals shown, against any numeric value in
   metrics_dd.json, verdict_dd.json, run_manifest.json, fixture_result_dd.json and stage3/dry_run.json
   (an earlier run's readings, when given, are in verdict_dd.json). A percent matches a value between 0 and 1 times 100, or a value
   already in points. Minutes match a value in minutes, or hours times 60.
4. Exempt: dates, times, issue IDs, case IDs (A001, B014, C039), planted IDs (P1), test, metric and deep-dive IDs
   (T3, Q5, C1, DD2), section, table and rule numbers, list markers, versions, hashes, code spans, model names,
   and the deep-dive's fixed sizes and thresholds (FIXED, from docs/proxy-measures-spec.md).
5. A number that cannot match is listed in report_check_allow_dd.json with the reason; it is then "explained".
Writes report_check_dd.json. Clean means no unmatched, unexplained number.
"""
import argparse
import bisect
import json
import os
import re

# Spec constants: pass lines 15% and 10%, 72 h window, 5-line minimum, 500-line bulk flag, 14-day view,
# 30-minute silence, 15-minute start window, 2-hour wait, cap of 2, review sizes (30, 60, 10, 20, 1 to 5 cases),
# planted cases (9, gate 7), agreement bars (7, 14), 95% range, the earlier run's 90% interval, case-file limits
# (60,000 / 4,000 / 700 / 300 characters), $25 cap, 50% batch rate, rulings 1 to 13.
FIXED = {"15", "10", "72", "5", "500", "14", "30", "2", "60", "20", "1", "9", "7", "95", "90", "60,000",
         "4,000", "700", "300", "25", "50", "13", "0", "100", "3"}
NUM_RE = re.compile(r"(?<![\w.\-#:,$])(\$)?(\d{1,3}(?:,\d{3})+|\d+)(\.\d+)?(\s?%|\s?min\b|\s?hours?\b)?")
PCT_PAIR_RE = re.compile(r"(\d+)(\.\d+)?%\s*\((\d{1,3}(?:,\d{3})+|\d+)(?: of |/)(\d{1,3}(?:,\d{3})+|\d+)\)")
MONTHS = r"(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\.?"
EXEMPT_PATTERNS = [
    r"`[^`]*`",
    r"\]\([^)]*\)",
    r"\b[A-Z][A-Z0-9]{1,9}-\d+\b",   # issue IDs (any team key) and finding IDs (FD-1)
    r"\b[ABC]\d{3}\b", r"\bP\d\b",
    r"\b(?:T|Q|C|F|E|K)\d+[a-z]?\b", r"\bDD\d\b",
    r"\b(?:section|sections|Section|Table|Tables|Rulings|rulings|rule|step|steps)\s+\d+(?:\.\d+)?(?:\s*(?:to|and|,)\s*\d+(?:\.\d+)?)*",
    r"\bMETHOD(?:\.md)?\s+(?:v)?\d+(?:\.\d+)?(?:\s+and\s+\d+\.\d+)?",
    r"\bv\d+(?:\.\d+)+\b", r"\bextractor \d+\.\d+\b",
    r"\b\d{4}-\d{2}-\d{2}(?:[T ][\d:.]+Z?)?\b",
    MONTHS + r"\s+\d{1,2}\b(?:\s*(?:to|-|and)\s*(?:" + MONTHS + r"\s+)?\d{1,2}\b)?(?:,\s*\d{4})?",
    r"\b\d{1,2}:\d{2}(?::\d{2})?(?:\s?UTC|\s?ET|Z)?\b",
    r"\b[0-9a-f]{7,64}\b",
    r"\b(?:Opus|Sonnet|Haiku|Fable) \d+(?:\.\d+)?\b",
    r"\b\d+-day\b",
    r"^\s*\d+\.\s",
]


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


def load(path):
    return json.load(open(path, encoding="utf-8")) if os.path.exists(path) else {}


def num(s):
    return float(s.replace(",", ""))


def has(vals, x, dec):
    tol = 0.5 * 10 ** (-dec) + 1e-9
    i = bisect.bisect_left(vals, x - tol)
    return i < len(vals) and vals[i] <= x + tol


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--run", required=True)
    rd = ap.parse_args().run
    srcs = ["metrics_dd.json", "verdict_dd.json", "run_manifest.json", "fixture_result_dd.json",
            os.path.join("stage3", "dry_run.json")]
    base = []
    for s in srcs:
        leaves(load(os.path.join(rd, s)), base)
    plain = sorted(set(base))
    pct = sorted(set([v * 100 for v in base] + base))
    mins = sorted(set(base + [v * 60 for v in base]))
    rep = open(os.path.join(rd, "report_dd.md"), encoding="utf-8").read().splitlines()
    tables = set(l.rstrip() for l in open(os.path.join(rd, "report_tables_dd.md"), encoding="utf-8").read().splitlines())
    allow = load(os.path.join(rd, "report_check_allow_dd.json")) or []
    checked, matched, pasted, explained, failed = 0, 0, 0, [], []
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
        if re.match(r"^\|[\s\-|:]+\|$", s.strip()):
            continue
        if s in tables and s.strip():
            pasted += 1
            continue
        masked = s
        for pat in EXEMPT_PATTERNS:
            masked = re.sub(pat, lambda m: " " * len(m.group(0)), masked)
        for m in PCT_PAIR_RE.finditer(masked):
            checked += 1
            x = num(m.group(1) + (m.group(2) or ""))
            dec = len(m.group(2)) - 1 if m.group(2) else 0
            a, b = num(m.group(3)), num(m.group(4))
            if b and abs(round(a / b * 100, dec) - x) <= 0.5 * 10 ** (-dec) + 1e-9:
                matched += 1
            else:
                fail_or_explain(ln, m.group(0), s, m.group(0), "percent is not a/b")
        for m in NUM_RE.finditer(masked):
            dollar, whole, frac_, suf = m.group(1), m.group(2), m.group(3) or "", (m.group(4) or "").strip()
            raw = (dollar or "") + whole + frac_ + (suf if suf == "%" else "")
            if not frac_ and not dollar and whole in FIXED:
                continue
            checked += 1
            x = num(whole + frac_)
            dec = len(frac_) - 1 if frac_ else 0
            vals = pct if suf == "%" else mins if suf == "min" else plain
            if has(vals, x, dec):
                matched += 1
            else:
                fail_or_explain(ln, raw, s, s[max(0, m.start() - 60): m.end() + 40], "no match in any source")
    out = {"numbers_checked": checked, "matched": matched, "pasted_table_lines_skipped": pasted,
           "explained": explained, "unmatched": failed, "clean": not failed, "sources": srcs,
           "rules": __doc__.strip()}
    with open(os.path.join(rd, "report_check_dd.json"), "w", encoding="utf-8", newline="\n") as f:
        json.dump(out, f, indent=1, sort_keys=True, ensure_ascii=False)
        f.write("\n")
    print("checked %d matched %d explained %d unmatched %d pasted lines %d" %
          (checked, matched, len(explained), len(failed), pasted))
    for x in failed:
        print(x["line"], x["number"], "|", x["why"], "|", x["context"])


if __name__ == "__main__":
    main()
