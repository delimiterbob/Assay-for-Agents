"""Stage 2a, deep-dive fixture, for METHOD v1.3: every value in tests/fixture_dd/expected_dd.json.

Runs the deep-dive checker (fixture_check_dd.py, 283 checks) with this folder's evalcore.py, then checks the
values that checker left out, by meaning where the expected file states them as prose:
  DD1.not_pairs, DD1.baseline.excluded_from_baseline, DD2.kept_near_miss, DD2.never_startable_in_dd2_times,
  DD2.review_set_after_rule_change, DD3.excluded, DD3.q5_escapes_in_snapshot, DD3.review_set,
  DD3.second_model_set, DD3.agreement_needed.
Pure prose (_about, _conventions, not_tested_by_the_fixture, DD1.baseline.unit, DD1.hotspot_pair_rule_used,
turn_ends[].why_not_early) is listed as annotations. A coverage map shows every leaf path and what checked it.

Usage: python -I fixture_check_dd_v13.py <eval_root> <out_json>
"""
import json
import math
import os
import runpy
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import dd  # noqa: E402


def leaves(o, p=""):
    if isinstance(o, dict):
        for k, v in o.items():
            yield from leaves(v, p + "." + k if p else k)
    elif isinstance(o, list):
        for n, v in enumerate(o):
            yield from leaves(v, "%s[%d]" % (p, n))
    else:
        yield p


def main(root, out):
    fx = os.path.join(root, "tests", "fixture_dd")
    exp = json.load(open(os.path.join(fx, "expected_dd.json"), encoding="utf-8"))
    tmp = os.path.join(tempfile.gettempdir(), "fixture_dd_base_checks.json")
    argv = sys.argv
    sys.argv = ["fixture_check_dd.py", "--root", root, "--out", tmp]
    try:
        runpy.run_path(os.path.join(HERE, "fixture_check_dd.py"), run_name="__main__")
    finally:
        sys.argv = argv
    base = json.load(open(tmp, encoding="utf-8"))
    os.remove(tmp)

    got, d = dd.run(os.path.join(fx, "units", "fixture.json"), os.path.join(fx, "snapshot"))
    R = d.R
    extra = []

    def chk(name, e, g, how):
        extra.append({"value": name, "expected": e, "computed": g, "pass": e == g, "how": how})

    E1, E2, E3 = exp["DD1"], exp["DD2"], exp["DD3"]
    G1, G2, G3 = got["DD1"], got["DD2"], got["DD3"]
    fup = {(p["x"], p["y"]) for p in G1["follow_up_pairs"]}
    for k, why in E1["not_pairs"].items():
        x, y = k.split("/")
        chk("DD1.not_pairs." + k, "not a follow-up pair", "not a follow-up pair" if (x, y) not in fup else "pair",
            "absent from computed follow_up_pairs (expected reason: %s)" % why)
    bl = [b["commit"] for cls in ("reactive", "planned") for b in G1["baseline"]["entries"][cls]]
    for k, why in E1["baseline"]["excluded_from_baseline"].items():
        for pre in [s.strip().rstrip(".") for s in k.split(",")]:
            hit = [c for c in bl if c.startswith(pre)]
            chk("DD1.baseline.excluded_from_baseline." + pre, "excluded", "excluded" if not hit else "in baseline",
                "no baseline entry for this commit (expected reason: %s)" % why)

    # DD2 kept near miss: a turn end kept in, with a silence under 30 min next to it
    km = E2["kept_near_miss"]
    te = next((x for x in G2["turn_ends"] if x["seat"] == km["seat"] and x["end_at"] == km["end_at"]), None)
    ts = sorted(r["t"] for r in R.turns)
    t0 = dd.T(km["end_at"])
    sil = [(b - a) / 60.0 for a, b in zip(ts, ts[1:]) if a < t0 + 900 and b > t0]
    chk("DD2.kept_near_miss.seat", km["seat"], te["seat"] if te else None, "turn end exists")
    chk("DD2.kept_near_miss.end_at", km["end_at"], te["end_at"] if te else None, "turn end exists")
    chk("DD2.kept_near_miss.left_out", False, te["left_out"] if te else None, "kept in (not left out)")
    chk("DD2.kept_near_miss.silence_minutes", km["silence_minutes"], round(max(sil)) if sil else None,
        "longest gap between turn rows overlapping [end, end + 15 min]")
    ever = {s for x in G2["turn_ends"] for s in (x.get("startable") or [])}
    for k, why in E2["never_startable_in_dd2_times"].items():
        chk("DD2.never_startable_in_dd2_times." + k, "never startable", "never startable" if k not in ever else "startable",
            "in no turn end's startable list (expected reason: %s)" % why)
    n2 = len(got["review_sets"]["DD2"]["review"])
    g = "all %d after-rule early stops (fewer than 30)" % n2 if n2 < 30 else "sample of 30"
    chk("DD2.review_set_after_rule_change", E2["review_set_after_rule_change"], g, "template from the computed set size")

    cands = {(c["bug"], c["x"]) for c in G3["candidates"]}
    cbugs = {c["bug"] for c in G3["candidates"]}
    for k, why in E3["excluded"].items():
        if "/" in k:
            b, x = k.split("/")
            ok = (b, x) not in cands
        else:
            ok = k not in cbugs
        chk("DD3.excluded." + k, "excluded", "excluded" if ok else "candidate",
            "not a computed candidate (expected reason: %s)" % why)
    q5 = {b: t[0] for b, t in R.q5_bugs.items()}
    chk("DD3.q5_escapes_in_snapshot", E3["q5_escapes_in_snapshot"], q5, "evalcore Q5 escaped-defect pairs")
    rs = got["review_sets"]["DD3"]
    nr, nb, ns = len(rs["review"]), len(rs["review_bugs"]), len(rs["second"])
    chk("DD3.review_set", E3["review_set"],
        "all %d candidates (%d candidate bugs, not more than 60)" % (nr, nb) if not rs["bugs_sampled"] else "sampled",
        "template from the computed set")
    chk("DD3.second_model_set", E3["second_model_set"],
        "all %d candidates (fewer than 20)" % ns if ns < 20 else "sample of 20", "template from the computed set")
    need = math.ceil(0.7 * ns - 1e-9)
    chk("DD3.agreement_needed", E3["agreement_needed"],
        "at least %d of %d (70%% of %d is %s)" % (need, ns, ns, ("%.1f" % (0.7 * ns)).rstrip("0").rstrip(".")),
        "ceil(70% of the second-model set)")

    # coverage map over every leaf of expected_dd.json
    prose_roots = ("_about", "_conventions", "not_tested_by_the_fixture", "DD1.baseline.unit", "DD1.hotspot_pair_rule_used")
    base_names = [c["value"] for c in base["checks"]]
    extra_names = [c["value"] for c in extra]
    alias = {"DD1.baseline.reactive.numerator": "DD1.baseline.reactive.share",
             "DD1.baseline.reactive.denominator": "DD1.baseline.reactive.share",
             "DD1.baseline.reactive.value": "DD1.baseline.reactive.share",
             "DD1.baseline.planned.numerator": "DD1.baseline.planned.share",
             "DD1.baseline.planned.denominator": "DD1.baseline.planned.share",
             "DD1.baseline.planned.value": "DD1.baseline.planned.share",
             "DD1.baseline.ratio_reactive_to_planned": "DD1.baseline.ratio",
             "DD2.wake_share_of_turn_ends_in_window": "DD2.wake_share"}
    cover = {}
    for lf in leaves(exp):
        if lf.startswith(prose_roots) or lf.endswith(".why_not_early"):
            cover[lf] = "annotation (prose, not compared)"
            continue
        key = lf
        for a, b in alias.items():
            if lf == a or lf.startswith(a + ".") or lf.startswith(a + "["):
                key = b
        if lf.startswith("DD2.turn_ends["):
            n = int(lf.split("[")[1].split("]")[0])
            et = exp["DD2"]["turn_ends"][n]
            fld = lf.split("].", 1)[1].split("[")[0]
            key = "DD2.turn_ends[%s %s].%s" % (et["seat"], et["end_at"], fld)
        if lf.startswith("DD1.baseline.excluded_from_baseline."):
            pres = [s.strip().rstrip(".") for s in lf.split("excluded_from_baseline.", 1)[1].split(",")]
            hits = ["DD1.baseline.excluded_from_baseline." + p for p in pres]
            cover[lf] = "extra: " + ", ".join(hits) if all(h in extra_names for h in hits) else "UNCHECKED"
            continue
        if lf.startswith("DD2.kept_near_miss."):
            cover[lf] = "extra: " + lf
            continue
        hit = next((n for n in base_names if key == n or key.startswith(n + ".") or key.startswith(n + "[")
                    or (n.endswith(".commits") and key.startswith(n[:-len(".commits")] + ".commits"))), None)
        if hit:
            cover[lf] = "base: " + hit
            continue
        hit = next((n for n in extra_names if key == n or key.startswith(n + ".") or key.startswith(n + "[")), None)
        cover[lf] = ("extra: " + hit) if hit else "UNCHECKED"
    unchecked = [k for k, v in cover.items() if v == "UNCHECKED"]
    allc = base["checks"] + extra
    npass = sum(c["pass"] for c in allc)
    res = {"fixture": "tests/fixture_dd", "expected": "expected_dd.json", "method": "METHOD.md v1.3 (docs/proxy-measures-spec.md for DD1 to DD3)",
           "base_checks": {"passed": base["passed"], "total": base["total"]},
           "extra_checks": {"passed": sum(c["pass"] for c in extra), "total": len(extra)},
           "passed": npass, "total": len(allc), "all_pass": npass == len(allc),
           "leaves_in_expected": len(cover), "leaves_annotation": sum(1 for v in cover.values() if v.startswith("annotation")),
           "leaves_unchecked": unchecked, "coverage": cover, "checks": allc}
    with open(out, "w", encoding="utf-8", newline="\n") as f:
        json.dump(res, f, sort_keys=True, indent=1, ensure_ascii=False)
        f.write("\n")
    for c in extra:
        if not c["pass"]:
            print("FAIL", c["value"], "expected", json.dumps(c["expected"]), "computed", json.dumps(c["computed"]))
    print("dd total %d of %d pass (base %d/%d, extra %d/%d); leaves %d, annotations %d, unchecked %d" % (
        npass, len(allc), base["passed"], base["total"], res["extra_checks"]["passed"], len(extra), len(cover),
        res["leaves_annotation"], len(unchecked)))
    for u in unchecked[:40]:
        print("UNCHECKED", u)


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
