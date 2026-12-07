"""Assemble report.md from the evaluator's text (stage4/report_src.md) and the code-written tables.

Usage: python build_report.py <run_dir>
A line `<<TABLE n>>` in the source is replaced by the body of "## Table n." in report_tables.md
(its heading line dropped), unchanged. `<<SKEPTICS>>` is replaced by a table of stage4/skeptic/*.json.
"""
import glob
import json
import os
import re
import sys


def table_blocks(path):
    blocks, cur, key = {}, None, None
    for line in open(path, encoding="utf-8").read().splitlines():
        m = re.match(r"^## Table (\d+)\.", line)
        if m:
            if key:
                blocks[key] = cur
            key, cur = m.group(1), []
            continue
        if key is not None:
            cur.append(line)
    if key:
        blocks[key] = cur
    for k in blocks:
        while blocks[k] and not blocks[k][0].strip():
            blocks[k].pop(0)
        while blocks[k] and not blocks[k][-1].strip():
            blocks[k].pop()
    return blocks


def skeptic_table(rd):
    rows = ["| Finding | Result | Skeptic's reason | What the skeptic checked |", "|---|---|---|---|"]
    fs = sorted(glob.glob(os.path.join(rd, "stage4", "skeptic", "FD-*.json")),
                key=lambda p: int(re.search(r"FD-(\d+)", p).group(1)))
    for f in fs:
        d = json.load(open(f, encoding="utf-8"))
        cl = lambda s: " ".join(str(s).split()).replace("|", "/")
        rows.append("| %s | %s | %s | %s |" % (d["finding"], d["result"], cl(d["reason"]), cl(d["check_run"])))
    return rows


def main(rd):
    B = table_blocks(os.path.join(rd, "report_tables.md"))
    ddp = os.path.join(rd, "report_tables_dd.md")  # v1.3: T3', T4', T8' tables from tables_dd.py
    BD = table_blocks(ddp) if os.path.exists(ddp) else {}
    xp = os.path.join(rd, "report_tables_extra.md")  # extra_tables.py, when a run writes it (change since last run, a later-completions cut)
    BX = table_blocks(xp) if os.path.exists(xp) else {}
    out = []
    for line in open(os.path.join(rd, "stage4", "report_src.md"), encoding="utf-8").read().splitlines():
        m = re.match(r"^<<TABLE (\d+)>>$", line.strip())
        md = re.match(r"^<<DDTABLE (\d+)>>$", line.strip())
        mx = re.match(r"^<<XTABLE (\d+)>>$", line.strip())
        if mx:
            out.extend(BX[mx.group(1)])
        elif md:
            out.extend(BD[md.group(1)])
        elif m:
            out.extend(B[m.group(1)])
        elif line.strip() == "<<SKEPTICS>>":
            out.extend(skeptic_table(rd))
        else:
            out.append(line)
    with open(os.path.join(rd, "report.md"), "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(out) + "\n")


if __name__ == "__main__":
    main(sys.argv[1])
    print("ok")
