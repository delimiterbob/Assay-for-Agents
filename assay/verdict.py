"""Section 6: the belief test and the overall verdict, as code.

Usage: python verdict.py <run_dir>
Reads metrics.json and, when present, stage3.json (stage-3 tallies). Writes verdict.json.
"""
import json
import os
import sys

TESTS = [
    ("T1", "Work stays done", "Q1", "le", 0.05, "Reopen rate <= 5%"),
    ("T2", "Review passes first time", "Q2", "le", 0.15, "Bounce rate <= 15%"),
    ("T3", "Fixes hold", "Q4", "le", 0.10, "Follow-up rate <= 10%"),
    ("T4", "Few escapes", "Q5", "le", 5.0, "<= 5 escaped defects per 100 mature completed code issues"),
    ("T5", "Done means shown", "Q6", "ge", 0.80, "Evidence at done >= 80%, and the calibration passes"),
    ("T6", "Little redone", "E6", "le", 0.15, "Rework tokens <= 15% of attributed tokens"),
    ("T7", "Agent reviews don't pile up", "F4w", "le", 8.0, "Median agent-review wait <= 8 h"),
    ("T8", "No idling with work waiting", "C1", "le", 0.10, "<= 10% of IDLE lines had workable issues"),
]


def reading(r, direction, thr):
    if r["value"] is None or r["lo"] is None:
        return "Inconclusive", "no data"
    if r["n"] < 20:
        return "Inconclusive", "n<20"
    if direction == "le":
        if r["hi"] <= thr:
            return "Supported", "interval wholly at or below the threshold"
        if r["lo"] > thr:
            return "Not supported", "interval wholly above the threshold"
    else:
        if r["lo"] >= thr:
            return "Supported", "interval wholly at or above the threshold"
        if r["hi"] < thr:
            return "Not supported", "interval wholly below the threshold"
    return "Inconclusive", "interval straddles the threshold"


def overall(readings):
    s = sum(1 for x in readings if x == "Supported")
    ns = sum(1 for x in readings if x == "Not supported")
    inc = sum(1 for x in readings if x == "Inconclusive")
    if ns >= 3:
        v = "Not supported"
    elif s >= 5 and ns == 0:
        v = "Supported"
    elif inc >= 3:
        v = "Inconclusive"
    elif 1 <= ns <= 2:
        v = "Partly supported"
    else:
        v = "Inconclusive"
    return v, {"supported": s, "not_supported": ns, "inconclusive": inc}


def main(run_dir):
    M = json.load(open(os.path.join(run_dir, "metrics.json"), encoding="utf-8"))
    s3p = os.path.join(run_dir, "stage3.json")
    S3 = json.load(open(s3p, encoding="utf-8")) if os.path.exists(s3p) else None
    cal = (S3 or {}).get("q6_calibration")
    out = {"tests": {}, "precedence_note": "Overall rules applied in this order: Not supported (3+ NS), Supported "
           "(5+ S and no NS), Inconclusive (3+ Inc and at most 2 NS), Partly supported (1-2 NS). See Method deviations."}
    final = []
    for tid, name, metric, d, thr, text in TESTS:
        rec = {"name": name, "metric": metric, "threshold": thr, "direction": d, "rule": text}
        for cut in ("all", "nobulk"):
            r = M["belief"][cut][tid]
            rd, why = reading(r, d, thr)
            notes = []
            if tid == "T2" and rd == "Supported":
                rd, why = "Inconclusive", "known gap: Q2 is a lower bound (change requests without a status move are invisible), so it could flip a Supported reading"
            if tid == "T5" and rd == "Supported":
                if not cal:
                    rd, why = "Inconclusive", "calibration not yet run (stage 3)"
                elif not cal.get("passes"):
                    rd, why = "Inconclusive", "calibration failed (precision or recall below 0.7)"
            if tid == "T5" and cal:
                notes.append("calibration precision %s, recall %s, passes %s" % (cal.get("precision"), cal.get("recall"), cal.get("passes")))
            rec[cut] = dict(r, reading=rd, why=why, notes=notes)
        differ = rec["all"]["reading"] != rec["nobulk"]["reading"]
        rec["readings_differ_with_bulk"] = differ
        rec["used_cut"] = "nobulk" if differ else "all"
        rec["reading"] = rec[rec["used_cut"]]["reading"]
        final.append(rec["reading"])
        out["tests"][tid] = rec
    v, counts = overall(final)
    out["overall"] = v
    out["counts"] = counts
    if S3 and S3.get("t9"):
        t9 = S3["t9"]
        lo, hi = t9["wilson90"]
        t9r = "above 20%" if lo is not None and lo > 0.2 else ("below 20%" if hi is not None and hi < 0.2 else "straddles 20%")
        out["T9"] = dict(t9, reading=t9r)
    else:
        out["T9"] = {"reading": "pending stage 3"}
    out["stage3_included"] = S3 is not None
    with open(os.path.join(run_dir, "verdict.json"), "w", encoding="utf-8", newline="\n") as f:
        json.dump(out, f, sort_keys=True, indent=1, ensure_ascii=False)
        f.write("\n")
    return out


if __name__ == "__main__":
    o = main(sys.argv[1])
    print(o["overall"], o["counts"])
