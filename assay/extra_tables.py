"""Extra report tables for a later run on the same unit (METHOD 8 item 6 and section 10 rule 6).
Writes <run>/report_tables_extra.md.

Table X1. Change since last run: Table 2's whole-window value for each metric, the previous run beside this run,
          matched on (metric ID, what). Values are copied from each run's code-written report_tables.md; nothing is
          recomputed.
Table X2. A later-completions cut: completed issues whose completion falls in [cut_start, window end), from this
          run's issues.csv (for example, the completions since the previous run's window ended). Context only, no
          reading.
Usage: python -I extra_tables.py <run> <previous run> <cut_start ISO UTC> <window_end ISO UTC>
"""
import csv, os, re, statistics, sys


def scorecard(path):
    rows, on = {}, False
    for line in open(path, encoding="utf-8").read().splitlines():
        if line.startswith("## Table 2."):
            on = True
            continue
        if on and line.startswith("## "):
            break
        if on and line.startswith("| ") and not line.startswith("| Metric") and not line.startswith("|---"):
            c = [x.strip() for x in line.strip("|").split("|")]
            if len(c) >= 3:
                rows[(c[0], c[1])] = c[2]
    return rows


def med(xs):
    return statistics.median(xs) if xs else None


def name(run):
    return os.path.basename(os.path.normpath(run))


def main(run, prev, cut0, wend):
    a, b = scorecard(os.path.join(prev, "report_tables.md")), scorecard(os.path.join(run, "report_tables.md"))
    out = ["# Extra report tables (written by code/extra_tables.py; do not edit by hand)", "",
           "## Table 1. Change since last run (Table 2 whole-window values, previous run beside this run)", "",
           "| Metric | What | Previous run (%s) | This run (%s) | Same value |" % (name(prev), name(run)), "|---|---|---|---|---|"]
    same = 0
    for k in b:
        s = "yes" if a.get(k) == b[k] else "no"
        same += s == "yes"
        out.append("| %s | %s | %s | %s | %s |" % (k[0], k[1], a.get(k, "-"), b[k], s))
    out += ["", "Metrics with the same whole-window value in both runs: %d of %d." % (same, len(b)), ""]
    rows = list(csv.DictReader(open(os.path.join(run, "issues.csv"), encoding="utf-8")))
    cut = [r for r in rows if r["completed"] == "True" and r["completion"] and cut0 <= r["completion"] < wend]
    allc = [r for r in rows if r["completed"] == "True" and r["completion"] and r["completion"] < wend]
    def f(xs, key):
        v = [float(r[key]) for r in xs if r[key] not in ("", None)]
        return v
    ev = [r for r in cut if r["evidence_at_done"] in ("True", "False")]
    out += ["## Table 2. Later-completions cut (completions %s to %s; context only, no reading)" % (cut0, wend), "",
            "| Item | Cut | Whole window |", "|---|---|---|",
            "| Completed issues | %d | %d |" % (len(cut), len(allc)),
            "| of them code issues | %d | %d |" % (sum(r["code_issue"] == "True" for r in cut), sum(r["code_issue"] == "True" for r in allc)),
            "| of them mature | %d | %d |" % (sum(r["mature"] == "True" for r in cut), sum(r["mature"] == "True" for r in allc)),
            "| Evidence at done (Q6 basis) | %d of %d | %d of %d |" % (
                sum(r["evidence_at_done"] == "True" for r in ev), len(ev),
                sum(r["evidence_at_done"] == "True" for r in allc), sum(r["evidence_at_done"] in ("True", "False") for r in allc)),
            "| Cycle time, median h | %.1f | %.1f |" % (med(f(cut, "cycle_hours")) or 0, med(f(allc, "cycle_hours")) or 0),
            "| Effort, median tokens | %s | %s |" % ("{:,.0f}".format(med(f(cut, "effort_tokens")) or 0), "{:,.0f}".format(med(f(allc, "effort_tokens")) or 0)),
            "| Last completion in the cut | %s | |" % (max(r["completion"] for r in cut) if cut else "-"), ""]
    days = {}
    for r in cut:
        days[r["completion"][:10]] = days.get(r["completion"][:10], 0) + 1
    out += ["Completions in the cut by UTC day: " + ", ".join("%s %d" % (d, n) for d, n in sorted(days.items())) + ".", ""]
    with open(os.path.join(run, "report_tables_extra.md"), "w", encoding="utf-8", newline="\n") as fh:
        fh.write("\n".join(out))
    print("\n".join(out[-16:]))


if __name__ == "__main__":
    main(*sys.argv[1:5])
