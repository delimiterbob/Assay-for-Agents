"""Stage 3 tallies (METHOD 7.4 to 7.6), all by code.

Usage: python tallies.py collect <run_dir>   -> builds cases.jsonl from stage3/raw/*.json
       python tallies.py adv <run_dir>       -> builds adversarial.jsonl from stage3/adv/*.json
       python tallies.py tally <run_dir>     -> writes stage3.json
"""
import glob
import json
import re
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from evalcore import r4, wilson, sort_ids, num_key  # noqa: E402

TROUBLE = {"significant_friction", "failure"}
VERDICTS = ["clean", "minor_friction", "significant_friction", "failure"]


def jl_write(rows, path):
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        for r in rows:
            f.write(json.dumps(r, sort_keys=True, ensure_ascii=False) + "\n")


def jl_read(path):
    if not os.path.exists(path):
        return []
    return [json.loads(l) for l in open(path, encoding="utf-8") if l.strip()]


def names_event(review, terms):
    """7.5 (v1.4): does the review's summary or evidence (refs and reasons) name the settled event?
    Words match case-insensitively as word starts ("revert" matches "reverted"; "reopen" also matches
    "re-open"). Short hashes match on their first 7 characters. Issue IDs match whole."""
    if not terms:
        return {"named": None, "hits": [], "why": "no settle event recorded in sample.json"}
    txt = " ".join([review.get("summary") or ""] + ["%s %s" % (e.get("ref") or "", e.get("why") or "")
                                                     for e in review.get("evidence") or []])
    low = txt.lower()
    hits, matches = [], []

    def ctx(m):
        a, b = max(0, m.start() - 60), min(len(txt), m.end() + 60)
        matches.append(("..." if a else "") + txt[a:b].replace("\n", " ") + ("..." if b < len(txt) else ""))

    for w in terms.get("words") or []:
        pat = r"\bre-?open" if w == "reopen" else r"\b" + re.escape(w)
        m = re.search(pat, low)
        if m:
            hits.append("word:" + w)
            ctx(m)
    for h in terms.get("hashes") or []:
        m = re.search(r"(?<![0-9a-f])" + re.escape(h), low)
        if m:
            hits.append("hash:" + h)
            ctx(m)
    for x in terms.get("ids") or []:
        m = re.search(r"(?<![\w-])" + re.escape(x.lower()) + r"(?!\d)", low)
        if m:
            hits.append("id:" + x)
            ctx(m)
    return {"named": bool(hits), "hits": hits, "matches": matches, "source": terms.get("source")}


def planted_block(S, first, naming):
    """7.5 (v1.4). Caught = the first review's verdict is not clean AND the naming check (a separate
    primary-model request) answers "names it". The gate is 4 of 5 (80% of a smaller set). Severity share =
    significant_friction or failure (the v1.3 rule; reported, no gate). Exact word hits are kept as context."""
    pl = [k for k in S["planted"] if k in first]
    nm = {k: names_event(first[k], (S.get("planted_events") or {}).get(k)) for k in pl}
    ans = {k: (naming.get(k) or {}).get("answer") for k in pl}
    caught = [k for k in pl if first[k]["verdict"] != "clean" and ans[k] == "names it"]
    severe = [k for k in pl if first[k]["verdict"] in TROUBLE]
    need = 4 if len(pl) == 5 else 0.8 * len(pl)
    return {"n": len(pl), "caught": len(caught), "catch_rate": r4(len(caught) / len(pl)) if pl else None,
            "missed": sort_ids(set(pl) - set(caught)), "passes": (len(caught) >= need) if pl else None,
            "catch_rule": "v1.4: verdict other than clean and the naming check answers 'names it'",
            "naming_checks": sum(1 for k in pl if ans[k] is not None),
            "naming_missing": sort_ids([k for k in pl if ans[k] is None]),
            "not_clean": sum(1 for k in pl if first[k]["verdict"] != "clean"),
            "names_it": sum(1 for k in pl if ans[k] == "names it"),
            "severity": len(severe), "severity_share": r4(len(severe) / len(pl)) if pl else None,
            "severity_rule": "significant_friction or failure (the v1.3 catch rate); reported, no gate",
            "exact_word_hits": sum(1 for k in pl if nm[k]["named"]),
            "per_case": {k: {"verdict": first[k]["verdict"], "naming_answer": ans[k],
                             "naming_reason": (naming.get(k) or {}).get("reason"), "caught": k in caught,
                             "word_hits": nm[k]["hits"], "word_matches": nm[k].get("matches", []),
                             "source": nm[k].get("source"),
                             "event": ((S.get("planted_events") or {}).get(k) or {}).get("description")} for k in pl},
            "word_rule": "context only: 'revert' or the reverting commit's short hash; 'reopen' (also 're-open'); "
                         "the other issue's ID or the other commit's short hash",
            "why": S.get("planted_why"), "skipped": len(S["planted"]) == 0}


def collect(run_dir):
    S = json.load(open(os.path.join(run_dir, "stage3", "sample.json"), encoding="utf-8"))
    role = {}
    for k in S["flagged"]:
        role[k] = "flagged"
    for k in S["control"]:
        role[k] = "control"
    for k in S["planted"]:
        role[k] = "planted"
    rows = []
    problems = []
    for p in sorted(glob.glob(os.path.join(run_dir, "stage3", "raw", "*.json"))):
        b = os.path.basename(p)[:-5]
        want = (S["batches_first"].get(b) or S["batches_second"].get(b))
        data = json.load(open(p, encoding="utf-8"))
        got = [d.get("case") for d in data]
        if sorted(got, key=num_key) != sorted(want, key=num_key):
            problems.append({"batch": b, "expected": want, "got": got})
        for d in data:
            d = dict(d)
            d["batch"] = b
            d["pass"] = "first" if b.startswith("b") else "second"
            d["model"] = d.get("api_model") or ("primary" if b.startswith("b") else "second")  # from the API answer
            d["sample_role"] = role.get(d["case"])
            d["double_coded"] = d["case"] in S["double_coded"]
            for k in ("verdict", "primary_mode", "root_layer", "preventable", "fix_layer", "evidence_at_done"):
                if isinstance(d.get(k), str):
                    d[k] = d[k].strip()
            rows.append(d)
    rows.sort(key=lambda r: (r["pass"], num_key(r["case"])))
    jl_write(rows, os.path.join(run_dir, "cases.jsonl"))
    return rows, problems


def adv(run_dir):
    rows = []
    for p in sorted(glob.glob(os.path.join(run_dir, "stage3", "adv", "*.json"))):
        data = json.load(open(p, encoding="utf-8"))
        if isinstance(data, dict):
            data = [data]
        for d in data:
            d = dict(d)
            d["source_file"] = os.path.basename(p)
            rows.append(d)
    for p in sorted(glob.glob(os.path.join(run_dir, "stage4", "skeptic", "*.json"))):
        d = dict(json.load(open(p, encoding="utf-8")))
        d["role"] = "skeptic"
        d["source_file"] = "stage4/skeptic/" + os.path.basename(p)
        rows.append(d)
    gp = os.path.join(run_dir, "stage4", "gaming.json")
    if os.path.exists(gp):
        d = dict(json.load(open(gp, encoding="utf-8")))
        d["role"] = "gaming"
        d["source_file"] = "stage4/gaming.json"
        rows.append(d)
    order = {"prosecutor": 0, "judge": 1, "naming": 2, "skeptic": 3, "gaming": 4}
    rows.sort(key=lambda r: (order.get(r.get("role"), 9), num_key(r.get("case") or r.get("finding") or "")))
    jl_write(rows, os.path.join(run_dir, "adversarial.jsonl"))
    return rows


def kappa(a, b):
    n = len(a)
    if n == 0:
        return None
    po = sum(1 for x, y in zip(a, b) if x == y) / n
    pa = sum(a) / n
    pb = sum(b) / n
    pe = pa * pb + (1 - pa) * (1 - pb)
    return r4((po - pe) / (1 - pe)) if pe < 1 else None


def tally(run_dir):
    S = json.load(open(os.path.join(run_dir, "stage3", "sample.json"), encoding="utf-8"))
    C = jl_read(os.path.join(run_dir, "cases.jsonl"))
    A = jl_read(os.path.join(run_dir, "adversarial.jsonl"))
    first = {r["case"]: r for r in C if r["pass"] == "first"}
    second = {r["case"]: r for r in C if r["pass"] == "second"}
    out = {"reviews": len(C), "first_reviews": len(first), "second_reviews": len(second)}
    # final verdicts: judge overrides for prosecuted control cases
    pros = {r["case"]: r for r in A if r.get("role") == "prosecutor"}
    judg = {r["case"]: r for r in A if r.get("role") == "judge"}
    final = {k: v["verdict"] for k, v in first.items()}
    brought = [k for k, v in pros.items() if v.get("claim") in TROUBLE]
    nocase = [k for k, v in pros.items() if v.get("claim") == "no_case"]
    upheld, rejected = [], []
    for k in brought:
        j = judg.get(k)
        if j:
            final[k] = j["final_verdict"]
            (upheld if j["final_verdict"] in TROUBLE else rejected).append(k)
    eligible = [k for k in S["control"] if k in first and first[k]["verdict"] in ("clean", "minor_friction")]
    out["prosecutions"] = {"eligible": len(eligible), "run": len(pros), "brought": len(brought),
                           "no_case": len(nocase), "upheld": len(upheld), "rejected": len(rejected),
                           "dropped_for_budget": len([k for k in eligible if k not in pros]),
                           "upheld_cases": sort_ids(upheld), "rejected_cases": sort_ids(rejected),
                           "no_case_cases": sort_ids(nocase)}
    out["final_verdicts"] = {k: final[k] for k in sort_ids(final)}
    # verdict distributions
    dist = {}
    for role in ("flagged", "control", "planted"):
        ks = [k for k in S[role] if k in first]
        dist[role] = {"n": len(ks), "first": {v: sum(1 for k in ks if first[k]["verdict"] == v) for v in VERDICTS},
                      "final": {v: sum(1 for k in ks if final[k] == v) for v in VERDICTS},
                      "trouble_final": sum(1 for k in ks if final[k] in TROUBLE)}
    out["verdicts_by_role"] = dist
    # modes and layers (first reviews, flagged vs control)
    modes, layers, fixes, prev = {}, {}, {}, {}
    for role in ("flagged", "control", "planted"):
        for k in S[role]:
            if k not in first:
                continue
            r = first[k]
            modes.setdefault(r["primary_mode"], {"flagged": 0, "control": 0, "planted": 0, "other_modes_mentions": 0})
            modes[r["primary_mode"]][role] += 1
            layers.setdefault(r["root_layer"], {"flagged": 0, "control": 0, "planted": 0})
            layers[r["root_layer"]][role] += 1
            fixes.setdefault(r["fix_layer"], {"flagged": 0, "control": 0, "planted": 0})
            fixes[r["fix_layer"]][role] += 1
            prev.setdefault(r["preventable"], {"flagged": 0, "control": 0, "planted": 0})
            prev[r["preventable"]][role] += 1
            for m in r.get("other_modes") or []:
                modes.setdefault(m, {"flagged": 0, "control": 0, "planted": 0, "other_modes_mentions": 0})
                modes[m]["other_modes_mentions"] += 1
    out["modes"] = dict(sorted(modes.items()))
    out["root_layers"] = dict(sorted(layers.items()))
    out["fix_layers"] = dict(sorted(fixes.items()))
    out["preventable"] = dict(sorted(prev.items()))
    # agreement and model effect on double-coded
    dbl = [k for k in S["double_coded"] if k in first and k in second]
    va = [first[k]["verdict"] for k in dbl]
    vb = [second[k]["verdict"] for k in dbl]
    ma = [first[k]["primary_mode"] for k in dbl]
    mb = [second[k]["primary_mode"] for k in dbl]
    ba = [1 if v in TROUBLE else 0 for v in va]
    bb = [1 if v in TROUBLE else 0 for v in vb]
    out["agreement"] = {"n": len(dbl),
                        "verdict_agree": {"numerator": sum(1 for x, y in zip(va, vb) if x == y), "denominator": len(dbl),
                                          "value": r4(sum(1 for x, y in zip(va, vb) if x == y) / len(dbl)) if dbl else None},
                        "mode_agree": {"numerator": sum(1 for x, y in zip(ma, mb) if x == y), "denominator": len(dbl),
                                       "value": r4(sum(1 for x, y in zip(ma, mb) if x == y) / len(dbl)) if dbl else None},
                        "binary_kappa": kappa(ba, bb),
                        "binary_agree": sum(1 for x, y in zip(ba, bb) if x == y),
                        "disagreements": [{"case": k, "first": first[k]["verdict"], "second": second[k]["verdict"],
                                           "first_mode": first[k]["primary_mode"], "second_mode": second[k]["primary_mode"],
                                           "role": first[k]["sample_role"]}
                                          for k in dbl if first[k]["verdict"] != second[k]["verdict"]]}
    more = sum(bb) - sum(ba)
    out["model_effect"] = {"n": len(dbl), "primary_trouble": sum(ba), "second_trouble": sum(bb),
                           "primary_trouble_share": r4(sum(ba) / len(dbl)) if dbl else None,
                           "second_trouble_share": r4(sum(bb) / len(dbl)) if dbl else None,
                           "second_minus_primary": more, "primary_may_be_lenient": more >= 3}
    out["planted"] = planted_block(S, first, {r["case"]: r for r in A if r.get("role") == "naming"})
    # T9
    ctl = [k for k in S["control"] if k in final]
    k9 = sum(1 for k in ctl if final[k] in TROUBLE)
    out["t9"] = {"n": len(ctl), "trouble": k9, "share": r4(k9 / len(ctl)) if ctl else None,
                 "wilson90": list(wilson(k9, len(ctl))), "cases": sort_ids([k for k in ctl if final[k] in TROUBLE])}
    # Q6 calibration
    cj = json.load(open(os.path.join(run_dir, "stage3", "calibration_judgments.json"), encoding="utf-8"))["judgments"]
    heur = S["q6_heuristic"]
    pairs = []
    for k in S["control"]:
        if k in first:
            pairs.append((k, heur[k], first[k]["evidence_at_done"] == "present", "reviewer"))
    for k in S["calibration_extra"]:
        pairs.append((k, heur[k], cj[k]["evidence_at_done"] == "present", "evaluator"))
    tp = sum(1 for _, h, j, _ in pairs if h and j)
    fp = sum(1 for _, h, j, _ in pairs if h and not j)
    fn = sum(1 for _, h, j, _ in pairs if not h and j)
    tn = sum(1 for _, h, j, _ in pairs if not h and not j)
    prec = r4(tp / (tp + fp)) if tp + fp else None
    rec = r4(tp / (tp + fn)) if tp + fn else None
    out["q6_calibration"] = {"n": len(pairs), "tp": tp, "fp": fp, "fn": fn, "tn": tn, "precision": prec, "recall": rec,
                             "passes": bool(prec is not None and rec is not None and prec >= 0.7 and rec >= 0.7),
                             "false_positives": sort_ids([k for k, h, j, _ in pairs if h and not j]),
                             "false_negatives": sort_ids([k for k, h, j, _ in pairs if not h and j]),
                             "heuristic_positive_share": r4(sum(1 for p in pairs if p[1]) / len(pairs)) if pairs else None,
                             "note": "Control cases score 0 on friction, which requires Q6 evidence, so all 25 are heuristic-positive by construction."}
    # confidence modifiers for stage-3 findings
    steps = 0
    if out["model_effect"]["primary_may_be_lenient"]:
        steps += 1
    out["stage3_confidence"] = {"lower_by_steps": steps,
                                "all_low": bool(out["planted"]["passes"] is False)}
    with open(os.path.join(run_dir, "stage3.json"), "w", encoding="utf-8", newline="\n") as f:
        json.dump(out, f, sort_keys=True, indent=1, ensure_ascii=False)
        f.write("\n")
    return out


if __name__ == "__main__":
    cmd, rd = sys.argv[1], sys.argv[2]
    if cmd == "collect":
        rows, problems = collect(rd)
        print(len(rows), "reviews;", "problems:", problems)
    elif cmd == "adv":
        print(len(adv(rd)), "adversarial rows")
    else:
        o = tally(rd)
        print(json.dumps({k: o[k] for k in ("prosecutions", "agreement", "model_effect", "planted", "t9", "q6_calibration")}, indent=1)[:3000])
