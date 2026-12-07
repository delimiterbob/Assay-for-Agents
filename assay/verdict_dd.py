"""Deep-dive verdict (docs/proxy-measures-spec.md sections 0 to 4): planted-case gate, agreement, confirmed shares, adjusted
rates, 95% ranges and readings for T3', T8' and T4'. Code only; models never set a reading.

Usage: python verdict_dd.py --root <repo root> --run <run folder> [--planted <folder>] [--earlier <earlier run folder>]
Reads metrics_dd.json, review_dd.jsonl, cases_dd/index.json, <planted>/KEY.json and, when --earlier is given, an
earlier run's verdict.json (for its T3, T4 and T8 readings, shown beside the new ones).
Writes verdict_dd.json.
"""
import argparse
import json
import math
import os
import statistics

LINES = {"DD1": 0.15, "DD2": 0.10, "DD3": 0.10}
CONFIRM = {"DD1": "repairs X", "DD2": "should have started", "DD3": "yes"}
SECOND_N = {"DD1": 10, "DD2": 20, "DD3": 20}  # v1.4 D2: DD2 second set of 20
AGREE_NEED = {"DD1": 7, "DD2": 14, "DD3": 14}  # v1.4 D2: 14 of 20
TEST = {"DD1": "T3'", "DD2": "T8'", "DD3": "T4'"}
RUN1 = {"DD1": "T3", "DD2": "T8", "DD3": "T4"}


def r4(x):
    return None if x is None else round(float(x) + 0.0, 4)


def wilson95(k, n):
    if n == 0:
        return (None, None)
    z = 1.959964
    p = k / n
    d = 1 + z * z / n
    c = p + z * z / (2 * n)
    a = z * math.sqrt(max(p * (1 - p) / n + z * z / (4 * n * n), 0.0))
    return ((c - a) / d, (c + a) / d)


def pct50(v):
    s = sorted(v)
    if not s:
        return None
    h = (len(s) - 1) * 0.5
    lo = int(math.floor(h))
    hi = min(lo + 1, len(s) - 1)
    return s[lo] + (h - lo) * (s[hi] - s[lo])


def reading(adj, lo, hi, line):
    """Pass when the whole 95% range is at or below the line, Fail when it is wholly above,
    Too close when it crosses the line (docs/proxy-measures-spec.md section 0)."""
    if hi <= line:
        return "Pass"
    if lo > line:
        return "Fail"
    return "Too close"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", required=True)
    ap.add_argument("--run", required=True)
    ap.add_argument("--cases", default="cases_dd", help="case folder inside the run")
    ap.add_argument("--planted", default=None, help="folder with the planted cases' KEY.json (default <root>/planted)")
    ap.add_argument("--earlier", default=None, help="an earlier run folder whose verdict.json is shown for comparison")
    a = ap.parse_args()
    run = a.run
    m = json.load(open(os.path.join(run, "metrics_dd.json"), encoding="utf-8"))
    ix = json.load(open(os.path.join(run, a.cases, "index.json"), encoding="utf-8"))
    kp = os.path.join(a.planted or os.path.join(a.root, "planted"), "KEY.json")
    key = json.load(open(kp, encoding="utf-8")) if os.path.exists(kp) else {}
    rows = [json.loads(l) for l in open(os.path.join(run, "review_dd.jsonl"), encoding="utf-8")]
    v1 = json.load(open(os.path.join(a.earlier, "verdict.json"), encoding="utf-8")) if a.earlier else None
    prim = {r["case"]: r for r in rows if r["role"] == "primary"}
    sec = {r["case"]: r for r in rows if r["role"] == "second"}
    skep = {r["case"]: r for r in rows if r["role"] == "skeptic"}

    # ---- planted gate (primary reviewer's answers)
    pl = []
    for cid, c in sorted(ix["cases"].items()):
        if c["kind"] != "planted":
            continue
        ans = prim[cid]["verdict"]
        after = ans
        if c["deep_dive"] == "DD3" and ans == "yes" and skep.get(cid, {}).get("result") == "refuted":
            after = "unclear"
        pl.append({"case": cid, "planted": c["key"], "deep_dive": c["deep_dive"], "keyed": key[c["key"]]["answer"],
                   "answer": ans, "match": ans == key[c["key"]]["answer"], "answer_after_skeptic": after})
    caught = sum(x["match"] for x in pl)
    # gate: 7 of 9 keyed answers; with a different number of planted cases, the same share (7/9), rounded up.
    # With no planted cases the gate cannot pass.
    need = 7 if len(pl) == 9 else math.ceil(7 / 9 * len(pl) - 1e-9)
    gate = {"cases": pl, "matched": caught, "total": len(pl), "needed": need, "pass": bool(pl) and caught >= need,
            "by_deep_dive": {dd: f"{sum(x['match'] for x in pl if x['deep_dive'] == dd)} of {sum(1 for x in pl if x['deep_dive'] == dd)}"
                             for dd in ("DD1", "DD2", "DD3")}}

    out = {"planted_gate": gate, "tests": {}}
    for dd in ("DD1", "DD2", "DD3"):
        real = [cid for cid in ix["queues"][dd] if ix["cases"][cid]["kind"] == "real"]
        verd = {}
        for cid in real:
            v = prim[cid]["verdict"]
            if dd == "DD3" and v == "yes" and skep.get(cid, {}).get("result") == "refuted":
                v = "unclear"
            verd[cid] = v
        counts = {}
        for v in verd.values():
            counts[v] = counts.get(v, 0) + 1
        conf = sum(1 for v in verd.values() if v == CONFIRM[dd])
        # agreement on the second-model set
        sset = [cid for cid in real if ix["cases"][cid]["second"]]
        agree = sum(1 for cid in sset if sec[cid]["verdict"] == prim[cid]["verdict"])
        n2 = len(sset)
        need = AGREE_NEED[dd] if n2 >= SECOND_N[dd] else math.ceil(0.7 * n2 - 1e-9)
        agreement = {"agree": agree, "n": n2, "needed": need, "ok": (n2 == 0) or agree >= need,
                     "primary_confirm": sum(1 for cid in sset if prim[cid]["verdict"] == CONFIRM[dd]),
                     "second_confirm": sum(1 for cid in sset if sec[cid]["verdict"] == CONFIRM[dd]),
                     "pairs": [{"case": cid, "primary": prim[cid]["verdict"], "second": sec[cid]["verdict"]} for cid in sset]}
        t = {"test": TEST[dd], "line": LINES[dd], "reviewed": len(real), "verdict_counts": dict(sorted(counts.items())),
             "agreement": agreement}
        if dd == "DD1":
            num, den = m["DD1"]["rework"]["numerator"], m["DD1"]["rework"]["denominator"]
            raw = num / den
            share = conf / len(real) if real else None
            lo, hi = wilson95(num, den)
            t.update({"raw": {"numerator": num, "denominator": den, "value": r4(raw)},
                      "raw_range95": [r4(lo), r4(hi)],
                      "confirmed": {"numerator": conf, "denominator": len(real), "value": r4(share)}})
            inc = []
            if m["DD1"]["qualifying_pair_count"] < 30:
                inc.append("fewer than 30 qualifying pairs")
        elif dd == "DD2":
            ar = m["DD2"]["after_rule_change"]
            num, den = ar["early_stops"], ar["decision_ends"]
            raw = num / den if den else 0.0
            share = conf / len(real) if real else None
            lo, hi = wilson95(num, den)
            t.update({"raw": {"numerator": num, "denominator": den, "value": r4(raw)},
                      "raw_range95": [r4(lo), r4(hi)],
                      "confirmed": {"numerator": conf, "denominator": len(real), "value": r4(share)}})
            inc = []
        else:
            d3 = m["DD3"]
            den = d3["denominator"]
            cb = d3["candidate_bug_count"]
            rb = m["review_sets"]["DD3"]["review_bugs"]
            cands = {f"{c['bug']}|{c['x']}": c for c in d3["candidates"]}
            by_bug = {}
            for cid in real:
                k = ix["cases"][cid]["key"]
                by_bug.setdefault(k.split("|")[0], []).append((cid, k))
            conf_bugs = sorted(b for b, cs in by_bug.items() if any(verd[cid] == "yes" for cid, _ in cs))
            sampled = m["review_sets"]["DD3"]["bugs_sampled"]
            est = cb * len(conf_bugs) / len(rb) if sampled else float(len(conf_bugs))
            rate = est / den
            lo, hi = wilson95(est, den)
            conf_pairs = [ix["cases"][cid]["key"] for cid in real if verd[cid] == "yes"]
            hrs = [cands[k]["hours_done_x_to_bug_created"] for k in conf_pairs]
            cre = {"human_users": 0, "agents": 0}
            for b in conf_bugs:
                kk = next(k for k in conf_pairs if k.startswith(b + "|"))
                cre[cands[kk]["creator_kind"]] += 1
            q5 = set(d3["q5_escapes_that_are_candidates"]["list"])
            q5conf = sorted(k.replace("|", "/") for k in conf_pairs if k.replace("|", "/") in q5)
            q5rev = sorted(k.replace("|", "/") for k in (ix["cases"][cid]["key"] for cid in real) if k.replace("|", "/") in q5)
            sk = [skep[cid]["result"] for cid in real if cid in skep]
            t.update({"raw": {"numerator": cb, "denominator": den, "value": r4(cb / den)},
                      "raw_note": "candidate bugs (bugs whose fix changed a done issue's lines) per denominator issue, before review",
                      "sampled_bugs": len(rb), "confirmed_sampled_bugs": len(conf_bugs), "confirmed_bug_list": conf_bugs,
                      "estimated_confirmed_bugs": r4(est),
                      "confirmed": {"numerator": len(conf_bugs), "denominator": len(rb), "value": r4(len(conf_bugs) / len(rb))},
                      "confirmed_candidates": len(conf_pairs),
                      "candidates_reviewed": len(real),
                      "candidates_with_no_yes": sum(1 for cid in real if prim[cid]["verdict"] != "yes"),
                      "primary_yes": sum(1 for cid in real if prim[cid]["verdict"] == "yes"),
                      "skeptic": {"stands": sk.count("stands"), "weakened": sk.count("weakened"), "refuted": sk.count("refuted"),
                                  "n": len(sk)},
                      "median_hours_done_x_to_bug_confirmed": r4(pct50(hrs)),
                      "confirmed_bugs_by_creator": cre,
                      "bulk_flagged_confirmed": sum(1 for k in conf_pairs if cands[k]["bulk_flag"]),
                      "q5_pairs_that_are_candidates": d3["q5_escapes_that_are_candidates"]["numerator"],
                      "q5_pairs_reviewed": len(q5rev),
                      "q5_pairs_confirmed": len(q5conf), "q5_pairs_confirmed_list": q5conf,
                      "q5_pairs_total": d3["q5_escape_pairs"]})
            share = None
            inc = []
            if agreement["n"] < 20 and agreement["n"] > 0 and agreement["agree"] / agreement["n"] < 0.7:
                inc.append("agreement under 70%")
        if not agreement["ok"]:
            inc.append(f"the two models agree on {agreement['agree']} of {agreement['n']}, fewer than {agreement['needed']}")
        if dd == "DD3":
            adj, alo, ahi = rate, lo, hi
        else:
            adj = raw * share if share is not None else None
            alo, ahi = (lo * share, hi * share) if share is not None else (None, None)
        if not gate["pass"]:
            rd = "Not reported: review not trustworthy (planted gate failed); raw rates only"
            t.update({"adjusted": None, "range95": None})
        else:
            t.update({"adjusted": r4(adj), "range95": [r4(alo), r4(ahi)]})
            if dd == "DD2" and num == 0:
                rd = "Pass"
            elif inc:
                rd = "Inconclusive"
            else:
                rd = reading(adj, alo, ahi, LINES[dd])
        t["inconclusive_because"] = inc
        t["reading"] = rd
        # sensitivity (reported, never replaces the reading)
        sens = {}
        if dd in ("DD1", "DD2"):
            sens["if_every_reviewed_case_confirmed"] = {"adjusted": r4(raw), "range95": [r4(lo), r4(hi)],
                                                       "reading": reading(raw, lo, hi, LINES[dd])}
            if n2:
                s2 = agreement["second_confirm"] / n2
                sens["with_second_model_share"] = {"share": r4(s2), "adjusted": r4(raw * s2),
                                                   "range95": [r4(lo * s2), r4(hi * s2)],
                                                   "reading": reading(raw * s2, lo * s2, hi * s2, LINES[dd])}
        else:
            loose = sorted(b for b, cs in by_bug.items() if any(prim[cid]["verdict"] in ("yes", "unclear") for cid, _ in cs))
            e2 = cb * len(loose) / len(rb) if sampled else float(len(loose))
            l2, h2 = wilson95(e2, den)
            sens["yes_or_unclear_no_skeptic"] = {"confirmed_sampled_bugs": len(loose), "estimated_bugs": r4(e2),
                                                 "rate": r4(e2 / den), "range95": [r4(l2), r4(h2)],
                                                 "reading": reading(e2 / den, l2, h2, LINES[dd])}
            nb = sorted(b for b in conf_bugs if not all(cands[k]["bulk_flag"] for k in conf_pairs if k.startswith(b + "|")))
            e3 = cb * len(nb) / len(rb) if sampled else float(len(nb))
            l3, h3 = wilson95(e3, den)
            sens["without_bulk_only_bugs"] = {"confirmed_sampled_bugs": len(nb), "estimated_bugs": r4(e3), "rate": r4(e3 / den),
                                              "range95": [r4(l3), r4(h3)], "reading": reading(e3 / den, l3, h3, LINES[dd])}
            wk = sorted(b for b, cs in by_bug.items() if any(verd[cid] == "yes" and skep.get(cid, {}).get("result") == "stands" for cid, _ in cs))
            e4 = cb * len(wk) / len(rb) if sampled else float(len(wk))
            l4, h4 = wilson95(e4, den)
            sens["skeptic_stands_only"] = {"confirmed_sampled_bugs": len(wk), "estimated_bugs": r4(e4), "rate": r4(e4 / den),
                                           "range95": [r4(l4), r4(h4)], "reading": reading(e4 / den, l4, h4, LINES[dd])}
        t["sensitivity"] = sens
        r1 = (v1 or {}).get("tests", {}).get(RUN1[dd])
        t["earlier_run"] = None if not r1 or "all" not in r1 else {
            "test": RUN1[dd], "metric": r1["metric"], "value": r1["all"]["value"],
            "interval90": [r1["all"]["lo"], r1["all"]["hi"]], "threshold": r1["threshold"], "reading": r1["reading"]}
        out["tests"][TEST[dd]] = t
    # derived figures the report cites (computed here so every number traces to code)
    d2 = m["DD2"]
    ar = d2["after_rule_change"]
    by_seat_rev = {}
    for cid in ix["queues"]["DD2"]:
        c = ix["cases"][cid]
        if c["kind"] != "real":
            continue
        s = c["key"].split("|")[0]
        b = by_seat_rev.setdefault(s, {})
        b[prim[cid]["verdict"]] = b.get(prim[cid]["verdict"], 0) + 1
    # the seat with the most early stops after the rule change (ties: the first seat name in sorted order)
    by_seat = d2["after_rule_change_by_seat"]
    top_seat = min(by_seat, key=lambda s: (-by_seat[s]["early_stops"], s)) if by_seat else None
    qa = by_seat.get(top_seat, {"early_stops": 0, "decision_ends": 0})
    oth_e = ar["early_stops"] - qa["early_stops"]
    oth_d = ar["decision_ends"] - qa["decision_ends"]
    nl = d2["after_rule_change_by_class"].get("no_line", {"early_stops": 0})
    out["derived"] = {
        "dd2_reviewed_by_seat_and_verdict": dict(sorted(by_seat_rev.items())),
        "dd2_top_seat": top_seat,
        "dd2_top_seat_share_of_after_early_stops": {"numerator": qa["early_stops"], "denominator": ar["early_stops"],
                                                    "value": r4(qa["early_stops"] / ar["early_stops"]) if ar["early_stops"] else None},
        "dd2_after_rate_without_top_seat": {"numerator": oth_e, "denominator": oth_d, "value": r4(oth_e / oth_d) if oth_d else None},
        "dd2_no_line_share_of_after_early_stops": {"numerator": nl["early_stops"], "denominator": ar["early_stops"],
                                                   "value": r4(nl["early_stops"] / ar["early_stops"]) if ar["early_stops"] else None},
        "dd2_drop_before_to_after_points": r4((d2["before_rule_change"]["early_stop_rate"] - ar["early_stop_rate"]) * 100),
        "dd3_bugs_without_fix_provenance": m["DD3"]["bugs_in_window_count"] - m["DD3"]["bugs_with_fix_commits_with_provenance"],
        "dd3_candidate_bugs_share_of_bugs": r4(m["DD3"]["candidate_bug_count"] / m["DD3"]["bugs_in_window_count"]),
        "dd1_reviewed_not_repairs": out["tests"]["T3'"]["reviewed"] - out["tests"]["T3'"]["confirmed"]["numerator"],
        "dd1_qualifying_share_of_reactive_pairs": r4(m["DD1"]["qualifying_pair_count"] / m["DD1"]["pair_counts"]["reactive"]),
        "dd3_q5_pairs_not_candidates": m["DD3"]["q5_escape_pairs"] - m["DD3"]["q5_escapes_that_are_candidates"]["numerator"],
    }
    out["earlier_run_overall"] = (v1 or {}).get("overall")
    out["note"] = ("Readings per docs/proxy-measures-spec.md section 0: 95% Wilson range on the raw rate times the confirmed share "
                   "(DD3: Wilson range on the estimated confirmed count). Too close when the range crosses the line.")
    with open(os.path.join(run, "verdict_dd.json"), "w", encoding="utf-8", newline="\n") as f:
        json.dump(out, f, sort_keys=True, indent=1, ensure_ascii=False)
        f.write("\n")
    for k, t in out["tests"].items():
        print(k, t["reading"], "raw", t["raw"]["value"], "adj", t.get("adjusted"), t.get("range95"), "agree",
              f"{t['agreement']['agree']}/{t['agreement']['n']}", "conf", t["confirmed"])
    print("planted", gate["matched"], "of", gate["total"], gate["by_deep_dive"])


if __name__ == "__main__":
    main()
