"""Write report_tables_dd.md: every table report_dd.md shows, by code, from metrics_dd.json, verdict_dd.json,
stage3/api_usage.jsonl and run_manifest.json.
Usage: python tables_dd.py --run <run folder>"""
import argparse
import json
import os


def pc(x, d=1):
    return "n/a" if x is None else f"{x * 100:.{d}f}%"


def rng(r, d=1):
    return "n/a" if not r or r[0] is None else f"{r[0] * 100:.{d}f}% to {r[1] * 100:.{d}f}%"


def hrs(x):
    return "n/a" if x is None else f"{x:.2f} h"


def mins(x):
    return "n/a" if x is None else f"{x * 60:.1f} min"


def table(head, rows):
    out = ["| " + " | ".join(head) + " |", "|" + "|".join("---" for _ in head) + "|"]
    for r in rows:
        out.append("| " + " | ".join(str(c) for c in r) + " |")
    return "\n".join(out)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--run", required=True)
    a = ap.parse_args()
    run = a.run
    m = json.load(open(os.path.join(run, "metrics_dd.json"), encoding="utf-8"))
    v = json.load(open(os.path.join(run, "verdict_dd.json"), encoding="utf-8"))
    use = [json.loads(l) for l in open(os.path.join(run, "stage3", "api_usage.jsonl"), encoding="utf-8")]
    T = v["tests"]
    S = []
    _rv = [json.loads(l) for l in open(os.path.join(run, "review_dd.jsonl"), encoding="utf-8") if l.strip()]
    PM = next((r["model"] for r in _rv if r.get("role") == "primary"), "primary")
    SM = next((r["model"] for r in _rv if r.get("role") == "second"), "second")

    # 1. results
    rows = []
    c1 = m.get("c1_rule_change", "the rule change")
    for k, name, r1unit in (("T3'", "T3′ rework (DD1)", "pct"), ("T8'", "T8′ early stops after the rule change (DD2)", "pct"),
                            ("T4'", "T4′ confirmed escapes (DD3)", "per100")):
        t = T[k]
        r1 = t.get("earlier_run")
        if not r1:
            r1s = "-"
        elif r1unit == "pct":
            r1s = f"{r1['test']} ({r1['metric']}): {pc(r1['value'])}, 90% interval {rng(r1['interval90'])}, {r1['reading']}"
        else:
            r1s = f"{r1['test']} ({r1['metric']}): {r1['value']:.2f} per 100, 90% interval {r1['interval90'][0]:.2f} to {r1['interval90'][1]:.2f}, {r1['reading']}"
        conf = t["confirmed"]
        rows.append([name, r1s, f"{pc(t['raw']['value'])} ({t['raw']['numerator']} of {t['raw']['denominator']})",
                     f"{pc(conf['value'])} ({conf['numerator']} of {conf['denominator']})",
                     pc(t["adjusted"], 2), rng(t["range95"], 2), f"at or below {pc(t['line'], 0)}",
                     f"{t['agreement']['agree']} of {t['agreement']['n']} (need {t['agreement']['needed']})", f"**{t['reading']}**"])
    S.append("## Table 1. Results\n\n" + table(
        ["Test", "Earlier run's reading", "Raw rate", "Confirmed by review", "Adjusted rate", "95% range", "Pass line", "Model agreement", "Reading"], rows)
        + "\n\nT4′ raw rate is candidate bugs per denominator issue. Its confirmed share is confirmed bugs of the " + str(T["T4'"]["sampled_bugs"]) + " sampled candidate bugs; "
          f"the adjusted rate is {T[chr(84) + '4' + chr(39)]['estimated_confirmed_bugs']} estimated confirmed bugs per {T[chr(84) + '4' + chr(39)]['raw']['denominator']} denominator issues.")

    # 2. planted gate
    g = v["planted_gate"]
    rows = [[p["case"], p["deep_dive"], p["keyed"], p["answer"], "yes" if p["match"] else "no"] for p in g["cases"]]
    S.append(f"## Table 2. Planted cases (gate: at least {g['needed']} of {g['total']})\n\n" + table(
        ["Case", "Deep-dive", "Keyed answer", "Reviewer's answer", "Match"], rows)
        + f"\n\nMatched: {g['matched']} of {g['total']}. Gate {'passed' if g['pass'] else 'failed'}.")

    # 3. sensitivity
    rows = []
    for k in ("T3'", "T8'"):
        s = T[k]["sensitivity"]
        a1 = s["if_every_reviewed_case_confirmed"]
        rows.append([k.replace("'", "′"), "every reviewed case confirmed (share 100%)", pc(a1["adjusted"], 2), rng(a1["range95"], 2), a1["reading"]])
        a2 = s["with_second_model_share"]
        rows.append([k.replace("'", "′"), f"second model's share on its cases ({pc(a2['share'], 0)})", pc(a2["adjusted"], 2), rng(a2["range95"], 2), a2["reading"]])
    s = T["T4'"]["sensitivity"]
    for key, label in (("yes_or_unclear_no_skeptic", "every primary yes or unclear counts, no skeptic"),
                       ("without_bulk_only_bugs", "bugs confirmed only through bulk-flagged pairs left out"),
                       ("skeptic_stands_only", "only yes answers the skeptic let stand")):
        x = s[key]
        rows.append(["T4′", f"{label} ({x['confirmed_sampled_bugs']} of {T[chr(84) + '4' + chr(39)]['sampled_bugs']} bugs)", pc(x["rate"], 2), rng(x["range95"], 2), x["reading"]])
    S.append("## Table 3. Sensitivity (reported only; the readings in Table 1 stand)\n\n" + table(
        ["Test", "Variant", "Rate", "95% range", "Reading"], rows))

    # 4. DD1
    d1 = m["DD1"]
    t1 = T["T3'"]
    vc = t1["verdict_counts"]
    rows = [["Denominator: mature completed code issues", d1["denominator"]],
            ["Follow-up pairs (touch-back 1 line or more within 72 h)", d1["pair_counts"]["all"]],
            ["  of them reactive", d1["pair_counts"]["reactive"]],
            ["  of them planned", d1["pair_counts"]["planned"]],
            ["Qualifying pairs (reactive, 5 lines or more)", d1["qualifying_pair_count"]],
            ["Issues X with a qualifying pair", d1["rework"]["numerator"]],
            ["Rework rate (raw)", pc(d1["rework"]["value"], 2)],
            ["Rework rate, 14-day second view", f"{pc(m['DD1_14day_view']['rework']['value'], 2)} ({m['DD1_14day_view']['rework']['numerator']} of {m['DD1_14day_view']['rework']['denominator']})"],
            ["Reviewed pairs", t1["reviewed"]]]
    for k2 in ("repairs X", "extends X", "unrelated", "unclear"):
        rows.append([f"  reviewer: {k2}", vc.get(k2, 0)])
    b = d1["baseline"]
    rows += [["Baseline: reactive commits with touch-back on X", f"{b['reactive']['numerator']} of {b['reactive']['denominator']} ({pc(b['reactive']['value'], 2)})"],
             ["Baseline: planned commits with touch-back on X", f"{b['planned']['numerator']} of {b['planned']['denominator']} ({pc(b['planned']['value'], 2)})"],
             ["Baseline ratio, reactive to planned", f"{b['ratio_reactive_to_planned']:.2f}"],
             ["Hotspot files (10 or more issues)", d1["hotspot_count"]]]
    S.append("## Table 4. DD1 detail\n\n" + table(["Item", "Value"], rows))
    hs = sorted(d1["hotspots"].items(), key=lambda kv: (-kv[1]["issues"], kv[0]))[:12]
    S.append("## Table 5. DD1 hotspots, top 12 by issue count (architecture information, no reading)\n\n" + table(
        ["File", "Issues", "Planned pairs", "Reactive pairs"], [[f"`{p}`", h["issues"], h["planned_pairs"], h["reactive_pairs"]] for p, h in hs]))

    # 6. DD2
    d2 = m["DD2"]
    cl = ["error_stop", "stop", "meeting", "waiting", "queue_empty", "other_line", "no_line"]
    rows = [[c.replace("_", " "), d2["counts_by_class_all"][c], d2["counts_by_class_not_left_out"][c]] for c in cl]
    rows.append(["**all**", d2["turn_ends_in_window"], d2["turn_ends_in_window"] - d2["left_out_pc_off"]["count"]])
    S.append("## Table 6. DD2 turn ends by class\n\n" + table(["Class", "All turn ends in window", "Not left out (PC on)"], rows)
             + f"\n\nLeft out as PC off: {d2['left_out_pc_off']['count']}. Silences of 30 minutes or more: {d2['pc_off_gaps']}.")
    rows = []
    for per, lab in (("before_rule_change", f"Before {c1}"), ("after_rule_change", "After (pass line)"), ("all_window", "Whole window")):
        x = d2[per]
        rows.append([lab, x["decision_ends"], x["early_stops"], pc(x["early_stop_rate"], 2)])
    S.append("## Table 7. DD2 early stops\n\n" + table(["Period", "Decision ends", "Early stops", "Early-stop rate"], rows))
    rows = [[s, x["decision_ends"], x["early_stops"], pc(x["early_stop_rate"], 2)] for s, x in d2["after_rule_change_by_seat"].items()]
    S.append("## Table 8. DD2 early stops after the rule change, by seat\n\n" + table(["Seat", "Decision ends", "Early stops", "Rate"], rows))
    rows = [[c.replace("_", " "), x["decision_ends"], x["early_stops"]] for c, x in d2["after_rule_change_by_class"].items()]
    S.append("## Table 9. DD2 early stops after the rule change, by class\n\n" + table(["Class", "Decision ends", "Early stops"], rows))
    wl = d2["wake_latency"]
    rows = [["all", wl["all"]["n"], mins(wl["all"]["median_hours"]), mins(wl["all"]["p90_hours"]), pc(wl["all"]["share_over_2h"]["value"], 2)],
            ["after the rule change", wl["after_rule_change"]["n"], mins(wl["after_rule_change"]["median_hours"]),
             mins(wl["after_rule_change"]["p90_hours"]), pc(wl["after_rule_change"]["share_over_2h"]["value"], 2)]]
    rows += [[f"seat: {s}", x["n"], mins(x["median_hours"]), mins(x["p90_hours"]), pc(x["share_over_2h"]["value"], 2)] for s, x in wl["by_seat"].items()]
    rows += [[f"woken by: {s}", x["n"], mins(x["median_hours"]), mins(x["p90_hours"]), pc(x["share_over_2h"]["value"], 2)] for s, x in wl["by_next_wake"].items()]
    S.append("## Table 10. DD2 wake latency: turn end with startable work to the seat's next turn (orchestration, no reading)\n\n" + table(
        ["Group", "n", "Median", "p90", "Over 2 h"], rows) + f"\n\nEnds with no next turn: {wl['no_next_turn']}.")
    ws = d2["wake_share_of_turn_ends_in_window"]
    rows = [[k, x["numerator"], pc(x["value"], 2)] for k, x in ws.items() if k != "denominator"]
    S.append(f"## Table 11. What woke each turn (all {ws['denominator']} turn ends in the window)\n\n" + table(["Wake source", "Turns", "Share"], rows))

    # 12. DD3
    d3 = m["DD3"]
    t3 = T["T4'"]
    rows = [["Denominator: mature completed code issues", d3["denominator"]],
            ["Bugs created in the window", d3["bugs_in_window_count"]],
            ["  with fix commits on main that have provenance", d3["bugs_with_fix_commits_with_provenance"]],
            ["Candidates (B, X)", d3["candidate_count"]],
            ["Candidate bugs", d3["candidate_bug_count"]],
            ["Bulk-flagged candidates", d3["bulk_flagged_candidates"]],
            ["Sampled bugs (seeded) and their candidates", f"{t3['sampled_bugs']} bugs, {t3['candidates_reviewed']} candidates"],
            ["Primary reviewer yes", t3["primary_yes"]],
            ["Skeptic: stands, weakened, refuted", f"{t3['skeptic']['stands']}, {t3['skeptic']['weakened']}, {t3['skeptic']['refuted']}"],
            ["Confirmed candidates (yes after the skeptic)", t3["confirmed_candidates"]],
            ["  of them bulk-flagged", t3["bulk_flagged_confirmed"]],
            ["Candidates with no reviewer yes", t3["candidates_with_no_yes"]],
            ["Confirmed bugs among the sampled bugs", t3["confirmed_sampled_bugs"]],
            ["Estimated confirmed bugs among all candidate bugs", t3["estimated_confirmed_bugs"]],
            ["Median hours from done(X) to B created, confirmed pairs", hrs(t3["median_hours_done_x_to_bug_confirmed"])],
            ["Confirmed bugs filed by the owner (human users)", t3["confirmed_bugs_by_creator"]["human_users"]],
            ["Confirmed bugs filed by agents", t3["confirmed_bugs_by_creator"]["agents"]],
            ["Q5 escape pairs", t3["q5_pairs_total"]],
            ["  that are DD3 candidates", t3["q5_pairs_that_are_candidates"]],
            ["  reviewed in the sample", t3["q5_pairs_reviewed"]],
            ["  confirmed", t3["q5_pairs_confirmed"]]]
    S.append("## Table 12. DD3 detail\n\n" + table(["Item", "Value"], rows))

    # 13. agreement
    rows = []
    for k in ("T3'", "T8'", "T4'"):
        ag = T[k]["agreement"]
        rows.append([k.replace("'", "′"), ag["n"], ag["agree"], ag["needed"], ag["primary_confirm"], ag["second_confirm"]])
    S.append("## Table 13. Second-model agreement (%s primary, %s second)\n\n" % (PM, SM) + table(
        ["Test", "Cases", "Same verdict", "Needed", "Primary confirms", "Second confirms"], rows))

    # 14. API usage
    tot = {}
    for u in use:
        k = (u["phase"], u["model"])
        x = tot.setdefault(k, {"requests": 0, "input": 0, "output": 0, "usd": 0.0})
        x["requests"] += 1
        x["input"] += u["input_tokens"]
        x["output"] += u["output_tokens"]
        x["usd"] += u["cost_usd"]
    rows = [[ph, mo, x["requests"], x["input"], x["output"], f"${x['usd']:.2f}"] for (ph, mo), x in sorted(tot.items())]
    rows.append(["**total**", "", sum(x["requests"] for x in tot.values()), sum(x["input"] for x in tot.values()),
                 sum(x["output"] for x in tot.values()), f"${sum(x['usd'] for x in tot.values()):.2f}"])
    S.append("## Table 14. API usage (Message Batches, 50% batch price)\n\n" + table(
        ["Phase", "Model", "Requests", "Input tokens", "Output tokens", "Cost"], rows))

    with open(os.path.join(run, "report_tables_dd.md"), "w", encoding="utf-8", newline="\n") as f:
        f.write("# Report tables (written by code/tables_dd.py)\n\n" + "\n\n".join(S) + "\n")
    print("wrote report_tables_dd.md")


if __name__ == "__main__":
    main()
