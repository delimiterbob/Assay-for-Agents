"""METHOD v1.3 section 6 for a full run: the eight belief tests and the overall verdict, as code.

Usage: python -I verdict_run2.py <run_dir>
Reads <run_dir>/metrics.json (T1, T2, T5, T6, T7 inputs), <run_dir>/stage3.json when present (T5 calibration,
T9), and <run_dir>/verdict_dd.json when present (T3', T4', T8' from verdict_dd.py). Writes <run_dir>/verdict.json.

- T1, T2, T5, T6, T7: verdict.py's rules unchanged (90% bootstrap interval, n >= 20, with and without bulk).
- T3, T4, T8: the deep-dive readings mapped per METHOD v1.3 section 6: Pass -> Supported, Fail -> Not supported,
  Too close or Inconclusive -> Inconclusive. If the planted gate fails (fewer than 7 of 9), all three read
  Inconclusive. Before stage 3 (no verdict_dd.json) they read "pending stage 3" and count as Inconclusive.
- The v1.2 tests on Q4, Q5 and C1 are kept as context (no pass line), with their v1.2 readings.
- Overall: verdict.overall() from verdict.py, whose order matches METHOD section 6.
"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from verdict import TESTS, reading, overall  # noqa: E402

MAP = {"Pass": "Supported", "Fail": "Not supported", "Too close": "Inconclusive", "Inconclusive": "Inconclusive"}
DD_TESTS = {"T3": ("T3'", "DD1", "Fixes hold", "Adjusted rework rate <= 15%"),
            "T4": ("T4'", "DD3", "Few escapes", "Confirmed escape rate <= 10% of mature completed code issues"),
            "T8": ("T8'", "DD2", "No idling with work waiting",
                   "Adjusted early-stop rate after the C1 rule change <= 10%")}


def main(run_dir):
    M = json.load(open(os.path.join(run_dir, "metrics.json"), encoding="utf-8"))
    s3p = os.path.join(run_dir, "stage3.json")
    S3 = json.load(open(s3p, encoding="utf-8")) if os.path.exists(s3p) else None
    ddp = os.path.join(run_dir, "verdict_dd.json")
    DD = json.load(open(ddp, encoding="utf-8")) if os.path.exists(ddp) else None
    cal = (S3 or {}).get("q6_calibration")
    out = {"method": "METHOD.md v1.3", "tests": {}, "context_v12_tests": {},
           "precedence_note": "Overall rules in this order (v1.3 M6): Not supported (3+ NS), Supported (5+ S and no NS), "
                              "Inconclusive (3+ Inc and at most 2 NS), Partly supported (1-2 NS); none fits -> Inconclusive."}
    final = []
    for tid, name, metric, d, thr, text in TESTS:
        rec = {"name": name, "metric": metric, "threshold": thr, "direction": d, "rule": text}
        for cut in ("all", "nobulk"):
            r = M["belief"][cut][tid]
            rd, why = reading(r, d, thr)
            notes = []
            if tid == "T2" and rd == "Supported":
                rd, why = "Inconclusive", ("known gap: Q2 is a lower bound (change requests without a status move are "
                                           "invisible), so it could flip a Supported reading")
            if tid == "T5" and rd == "Supported":
                if not cal:
                    rd, why = "Inconclusive", "calibration not yet run (stage 3)"
                elif not cal.get("passes"):
                    rd, why = "Inconclusive", "calibration failed (precision or recall below 0.7)"
            if tid == "T5" and cal:
                notes.append("calibration precision %s, recall %s, passes %s" % (cal.get("precision"), cal.get("recall"),
                                                                                 cal.get("passes")))
            rec[cut] = dict(r, reading=rd, why=why, notes=notes)
        rec["readings_differ_with_bulk"] = rec["all"]["reading"] != rec["nobulk"]["reading"]
        rec["used_cut"] = "nobulk" if rec["readings_differ_with_bulk"] else "all"
        rec["reading"] = rec[rec["used_cut"]]["reading"]
        if tid in DD_TESTS:
            out["context_v12_tests"][tid] = rec
            dt, ddk, nm, rule = DD_TESTS[tid]
            t = {"name": nm, "metric": dt, "measure": ddk, "rule": rule, "line": None, "used_cut": "all",
                 "bulk_note": "The proxy measures have no bulk cut; the with/without-bulk rule does not apply"}
            if DD is None:
                t.update({"reading": "Inconclusive", "why": "pending stage 3 (no verdict_dd.json yet)"})
            else:
                x = DD["tests"][dt]
                gate = DD["planted_gate"]["pass"]
                t.update({"value": x.get("adjusted"), "range95": x.get("range95"), "line": x.get("line"),
                          "raw": x.get("raw"), "dd_reading": x.get("reading"), "planted_gate_pass": gate})
                if not gate:
                    t.update({"reading": "Inconclusive", "why": "planted gate failed: fewer than 7 of 9 keyed answers"})
                else:
                    t.update({"reading": MAP.get(x.get("reading"), "Inconclusive"),
                              "why": "verdict_dd.json %s reading %s" % (dt, x.get("reading"))})
            out["tests"][tid] = t
            final.append(t["reading"])
        else:
            out["tests"][tid] = rec
            final.append(rec["reading"])
    v, counts = overall(final)
    out["overall"] = v
    out["counts"] = counts
    out["stage3_included"] = S3 is not None
    out["dd_included"] = DD is not None
    if S3 and S3.get("t9"):
        t9 = S3["t9"]
        lo, hi = t9["wilson90"]
        out["T9"] = dict(t9, reading="above 20%" if lo is not None and lo > 0.2 else
                         ("below 20%" if hi is not None and hi < 0.2 else "straddles 20%"))
    else:
        out["T9"] = {"reading": "pending stage 3"}
    with open(os.path.join(run_dir, "verdict.json"), "w", encoding="utf-8", newline="\n") as f:
        json.dump(out, f, sort_keys=True, indent=1, ensure_ascii=False)
        f.write("\n")
    return out


if __name__ == "__main__":
    o = main(sys.argv[1])
    print(o["overall"], o["counts"])
