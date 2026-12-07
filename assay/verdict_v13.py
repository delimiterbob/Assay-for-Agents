"""METHOD section 6: an earlier v1.2-style run's overall verdict with T3, T4 and T8 replaced by T3', T4', T8'.

Usage: python -I assay/verdict_v13.py --run1 runs/<earlier run> --dd runs/<deep-dive run> --out <file>
Reads the earlier run's verdict.json (T1, T2, T5, T6, T7) and the deep-dive's verdict_dd.json (T3', T4', T8').
Maps deep-dive readings per v1.3: Pass -> Supported, Fail -> Not supported, Too close or Inconclusive -> Inconclusive.
Applies the planted gate. Reuses verdict.overall() unchanged. Writes the result. No model is involved.
"""
import argparse, hashlib, json, os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from verdict import overall

MAP = {"Pass": "Supported", "Fail": "Not supported", "Too close": "Inconclusive", "Inconclusive": "Inconclusive"}
REPLACED = {"T3": "T3'", "T4": "T4'", "T8": "T8'"}

def sha(p):
    return hashlib.sha256(open(p, "rb").read()).hexdigest()

def main():
    a = argparse.ArgumentParser()
    a.add_argument("--run1", required=True); a.add_argument("--dd", required=True); a.add_argument("--out", required=True)
    o = a.parse_args()
    v1p = os.path.join(o.run1, "verdict.json"); ddp = os.path.join(o.dd, "verdict_dd.json")
    V1 = json.load(open(v1p, encoding="utf-8")); DD = json.load(open(ddp, encoding="utf-8"))
    gate = DD["planted_gate"]["pass"]
    tests = {}
    for t in ["T1", "T2", "T3", "T4", "T5", "T6", "T7", "T8"]:
        if t in REPLACED:
            d = DD["tests"][REPLACED[t]]
            r = MAP[d["reading"]] if gate else "Inconclusive"
            tests[t] = {"source": "verdict_dd.json " + REPLACED[t], "metric": REPLACED[t], "value": d["adjusted"],
                        "range95": d["range95"], "line": d["line"], "dd_reading": d["reading"], "reading": r,
                        "v12_reading": V1["tests"][t]["reading"]}
        else:
            tests[t] = {"source": "verdict.json " + t, "metric": V1["tests"][t].get("metric"), "reading": V1["tests"][t]["reading"]}
    v, counts = overall([tests[t]["reading"] for t in tests])
    out = {"method": "METHOD.md v1.3", "run1": os.path.basename(os.path.normpath(o.run1)),
           "inputs_sha256": {"verdict.json": sha(v1p), "verdict_dd.json": sha(ddp)},
           "planted_gate_pass": gate, "tests": tests, "counts": counts, "overall": v,
           "v12_overall": V1["overall"], "rule": "verdict.overall() from verdict.py, unchanged"}
    json.dump(out, open(o.out, "w", encoding="utf-8"), indent=1, sort_keys=True)
    print(v, counts)

if __name__ == "__main__":
    main()
