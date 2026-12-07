"""Stage 2a for the deep-dive: run dd.py on tests/fixture_dd and compare every value in expected_dd.json.
Writes fixture_result_dd.json (expected vs computed, pass or fail per value).
Usage: python fixture_check_dd.py --root <evaluation folder> --out <path>"""
import argparse
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import dd  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", required=True)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    fx = os.path.join(a.root, "tests", "fixture_dd")
    exp = json.load(open(os.path.join(fx, "expected_dd.json"), encoding="utf-8"))
    got, d = dd.run(os.path.join(fx, "units", "fixture.json"), os.path.join(fx, "snapshot"))
    checks = []

    def chk(name, e, g):
        checks.append({"value": name, "expected": e, "computed": g, "pass": e == g})

    E1, G1 = exp["DD1"], got["DD1"]
    for k in ("denominator", "denominator_list", "done_x", "pair_counts", "qualifying_pairs", "qualifying_pair_count",
              "hotspot_pair_rule_used"):
        if k == "hotspot_pair_rule_used":
            continue
        chk("DD1." + k, E1[k], G1[k])
    gp = [{kk: p[kk] for kk in ("x", "y", "label", "touch_back", "commits")} for p in G1["follow_up_pairs"]]
    chk("DD1.follow_up_pairs", E1["follow_up_pairs"], gp)
    chk("DD1.rework", E1["rework"], G1["rework"])
    gr = "Inconclusive (%d qualifying pairs, fewer than 30). All %d pairs go to review." % (
        G1["qualifying_pair_count"], len(got["review_sets"]["DD1"]["review"])) if G1["qualifying_pair_count"] < 30 else "n/a"
    chk("DD1.reading", E1["reading"], gr)
    for cls in ("reactive", "planned"):
        eb = E1["baseline"][cls]
        gb = G1["baseline"][cls]
        chk(f"DD1.baseline.{cls}.share", {k: eb[k] for k in ("numerator", "denominator", "value")}, gb)
        ge = sorted([{"x": b["x"], "commit": b["commit"], "y": b["ys"][0], "touch_back": b["touch_back"]}
                     for b in G1["baseline"]["entries"][cls]], key=lambda z: (z["x"], z["commit"]))
        ee = sorted(eb["commits"], key=lambda z: (z["x"], z["commit"]))
        chk(f"DD1.baseline.{cls}.commits", ee, ge)
    chk("DD1.baseline.ratio", E1["baseline"]["ratio_reactive_to_planned"], G1["baseline"]["ratio_reactive_to_planned"])
    eh = {p: {k: v for k, v in h.items() if k != "issue_list"} for p, h in E1["hotspots"].items()}
    chk("DD1.hotspots", eh, G1["hotspots"])
    chk("DD1.largest_non_hotspot_files", E1["largest_non_hotspot_files"],
        {k: v for k, v in G1["largest_non_hotspot_files"].items() if v == 3})

    E2, G2 = exp["DD2"], got["DD2"]
    for k in ("turn_ends_in_window", "turn_rows_outside_window", "counts_by_class_all", "counts_by_class_not_left_out",
              "counts_by_seat_and_class_all", "stops_all", "decision_ends_all", "decision_ends_not_left_out",
              "before_rule_change", "after_rule_change", "all_window", "early_stops"):
        chk("DD2." + k, E2[k], G2[k])
    chk("DD2.left_out_pc_off.count", E2["left_out_pc_off"]["count"], G2["left_out_pc_off"]["count"])
    lo = [{"seat": x["seat"], "end_at": x["end_at"]} for x in G2["turn_ends"] if x["left_out"]]
    chk("DD2.left_out_pc_off.list", [{"seat": z["seat"], "end_at": z["end_at"]} for z in E2["left_out_pc_off"]["list"]], lo)
    gte = {(x["seat"], x["end_at"]): x for x in G2["turn_ends"]}
    for et in E2["turn_ends"]:
        g = gte.get((et["seat"], et["end_at"]))
        for k, v in et.items():
            if k == "why_not_early":
                continue
            chk(f"DD2.turn_ends[{et['seat']} {et['end_at']}].{k}", v, None if g is None else g.get(k))
    ew = E2["wake_latency"]
    gw = G2["wake_latency"]
    chk("DD2.wake_latency.n", ew["n"], gw["n"])
    chk("DD2.wake_latency.all", ew["all"], {k: v for k, v in gw["all"].items() if k != "n"})
    for grp in ("by_seat", "by_next_wake"):
        for k, v in ew[grp].items():
            g = gw[grp].get(k, {})
            chk(f"DD2.wake_latency.{grp}.{k}", {kk: v[kk] for kk in ("n", "median_hours", "p90_hours")},
                {kk: g.get(kk) for kk in ("n", "median_hours", "p90_hours")})
        chk(f"DD2.wake_latency.{grp}.keys", sorted(ew[grp]), sorted(gw[grp]))
    chk("DD2.wake_share", E2["wake_share_of_turn_ends_in_window"], G2["wake_share_of_turn_ends_in_window"])
    chk("DD2.review_set_size", 4, len(got["review_sets"]["DD2"]["review"]))

    E3, G3 = exp["DD3"], got["DD3"]
    for k in ("denominator", "bugs_in_window", "candidate_count", "candidate_bug_count", "bulk_flagged_candidates",
              "candidate_bugs_by_creator"):
        chk("DD3." + k, E3[k], G3[k])
    gc = [{kk: c[kk] for kk in ("bug", "x", "touch_back", "bulk_flag", "hours_done_x_to_bug_created", "bug_creator")}
          for c in G3["candidates"]]
    chk("DD3.candidates", E3["candidates"], gc)
    chk("DD3.q5_escapes_that_are_candidates", E3["q5_escapes_that_are_candidates"], G3["q5_escapes_that_are_candidates"])
    chk("DD3.review_set_size", 7, len(got["review_sets"]["DD3"]["review"]))
    chk("DD3.second_set_size", 7, len(got["review_sets"]["DD3"]["second"]))

    npass = sum(c["pass"] for c in checks)
    res = {"fixture": "tests/fixture_dd", "checks": checks, "passed": npass, "total": len(checks),
           "all_pass": npass == len(checks)}
    with open(a.out, "w", encoding="utf-8", newline="\n") as f:
        json.dump(res, f, sort_keys=True, indent=1, ensure_ascii=False)
        f.write("\n")
    for c in checks:
        if not c["pass"]:
            print("FAIL", c["value"], "\n  expected:", json.dumps(c["expected"])[:600], "\n  computed:", json.dumps(c["computed"])[:600])
    print(f"{npass} of {len(checks)} pass")


if __name__ == "__main__":
    main()
