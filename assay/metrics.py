"""Section 5 metrics and section 6 belief-test inputs, computed from an evalcore.Run (METHOD v1.3).

v1.3 changes here: Q6 (M7), Q8 (M5), K4 hand reverts (M8), C5 and bulk reporting under the owner-account
split (M8). T3, T4 and T8 inputs below are the v1.2 ones (Q4, Q5, C1), kept as context only; the v1.3 tests
T3', T4' and T8' come from dd.py and verdict_dd.py."""
import math
import random
import re

from evalcore import H, T, iso, med, pct, r4, ratio, sort_ids, summary, wilson, num_key

COUNT_NAMES = ["In Review", "Blocked", "Ready", "In Progress", "Needs Human"]


def cuts_for(run, kind):
    """kind 'issue' (completion half), 'q' (quality/flow: plus nobulk)."""
    c = {"all": lambda i: True, "nobulk": lambda i: not i.x["bulk_touched"]}
    for L in run.cfg["lanes"] + ["none"]:
        c["lane:" + L] = (lambda L: (lambda i: (L in i.lanes) if L != "none" else (i.lane == "none")))(L)
    c["half:1"] = lambda i: i.x.get("half") == 1
    c["half:2"] = lambda i: i.x.get("half") == 2
    return c


def with_cuts(run, fn, halves=True):
    out = {}
    for name, keep in cuts_for(run, "q").items():
        if not halves and name.startswith("half"):
            continue
        out[name] = fn(keep)
    return out


# ================================================================ Quality
def m_Q1(run, keep):
    co = [i for i in run.ns if i.x["q1_cohort"] and keep(i)]
    hit = [i for i in co if i.x["q1_reopen"] is not None]
    d = ratio(len(hit), len(co))
    d["reopens"] = [{"issue": i.id, "hours": r4(i.x["q1_reopen_hours"])} for i in hit]
    return d


def m_Q2(run, keep):
    rv = [i for i in run.completed if i.x["entered_review"] and keep(i)]
    b = [i for i in rv if i.x["bounces"] > 0]
    d = ratio(len(b), len(rv))
    d["reviewed"] = [i.id for i in rv]
    d["bounced"] = [i.id for i in b]
    return d


def m_Q3(run, keep):
    rv = [i for i in run.completed if i.x["entered_review"] and keep(i)]
    d = {"0": 0, "1": 0, "2": 0, "3+": 0}
    for i in rv:
        k = i.x["bounces"]
        d["3+" if k >= 3 else str(k)] += 1
    return d


def m_Q4(run, keep):
    den = [i for i in run.mature if i.x["code_issue"] and keep(i)]
    hit = [i for i in den if i.x["has_follow_up"]]
    d = ratio(len(hit), len(den))
    d["with_follow_up"] = {i.id: i.x["follow_ups"] for i in hit}
    return d


def m_Q5(run, keep):
    den = [i for i in run.mature if i.x["code_issue"] and keep(i)]
    dset = {i.id for i in den}
    bugs = {}
    hrs = []
    for b, tg in sorted(run.q5_bugs.items(), key=lambda kv: num_key(kv[0])):
        tgk = [t for t in tg if t in dset]
        if tgk:
            bugs[b] = tgk[0]
            hrs.append((run.issues[b].created - run.issues[tgk[0]].x["completion"]) / H)
    n = len(den)
    return {"count": len(bugs), "denominator": n, "per_100": r4(len(bugs) / n * 100) if n else None,
            "median_hours": r4(med(hrs)), "bugs": bugs}


def m_Q6(run, keep):
    co = [i for i in run.completed if keep(i)]
    hit = [i for i in co if i.x["evidence_at_done"]]
    d = ratio(len(hit), len(co))
    d["with_evidence"] = [i.id for i in hit] if len(hit) <= 200 else None
    alt = [i for i in co if i.x["evidence_alt_2h_inclusive"]]
    d["alt_if_2h_after_is_inclusive"] = ratio(len(alt), len(co))
    d["alt_if_2h_after_is_inclusive"]["adds"] = sort_ids([i.id for i in alt if not i.x["evidence_at_done"]])
    return d


def q6_calibration_counts(run, control=()):
    """Section 7.4 (v1.3 M7, ruling 4): the pool is the completed cohort minus the control cases."""
    ctrl = set(control)
    pool = [i for i in run.completed if i.id not in ctrl]
    w = [i.id for i in pool if i.x["evidence_at_done"]]
    wo = [i.id for i in pool if not i.x["evidence_at_done"]]
    mw = [i.id for i in run.mature if i.x["evidence_at_done"]]
    mwo = [i.id for i in run.mature if not i.x["evidence_at_done"]]
    dwo = min(8, len(wo))
    dw = min(15 - dwo, len(w))
    return {"pool": "completed cohort minus control cases (ruling 4)", "control_excluded": len(ctrl & {i.id for i in run.completed}),
            "completed_marked_with_evidence": len(w), "completed_marked_without_evidence": len(wo),
            "draw_without": dwo, "draw_with": dw,
            "mature_completed_marked_with_evidence": len(mw), "mature_completed_marked_without_evidence": len(mwo),
            "mature_without_list": sort_ids(mwo) if len(mwo) <= 60 else None}


def m_Q7(run, keep):
    can = [i for i in run.ns if i.x["canceled_in_window"] and keep(i)]
    comp = [i for i in run.completed if keep(i)]
    d = ratio(len(can), len(comp) + len(can))
    d["canceled"] = [i.id for i in can]
    d["duplicate"] = sum(1 for i in can if i.x["duplicate"])
    d["not_duplicate"] = len(can) - d["duplicate"]
    return d


def m_Q8(run, keep):
    """v1.3 M5 (ruling 1). gap_hours is the latest qualifying commit's gap."""
    den = [i for i in run.completed if i.x["code_issue"] and keep(i)]
    lst = []
    for i in den:
        if i.x["done_before_code"]:
            lst.append({"issue": i.id, "gap_hours": r4(i.x["dbc_gap"])})
    d = ratio(len(lst), len(den))
    d["list"] = lst
    alt = [i for i in den if i.x["dbc_alt_lead"]]
    d["alt_if_id_must_lead_the_subject"] = ratio(len(alt), len(den))
    d["alt_if_id_must_lead_the_subject"]["drops"] = sort_ids([i.id for i in den if i.x["done_before_code"]
                                                              and not i.x["dbc_alt_lead"]])
    v12 = [i for i in den if (i.x["last_commit"] - i.x["completion"]) / H > 2]
    d["v12_rule"] = ratio(len(v12), len(den))
    return d


def m_Q9(run, keep):
    tc = [i for i in run.touched if keep(i)]
    ds = [i for i in tc if i.x["de_start"]]
    ab = [i for i in tc if i.x["abandoned"]]
    a = ratio(len(ds), len(tc)); a["issues"] = [i.id for i in ds]
    b = ratio(len(ab), len(tc)); b["issues"] = [i.id for i in ab]
    return {"de_start": a, "abandoned": b}


# ================================================================ Flow
def m_F1(run, keep):
    return summary([i.x["lead_hours"] for i in run.completed if keep(i)])


def m_F2(run, keep):
    co = [i for i in run.completed if keep(i)]
    v = [i.x["cycle_hours"] for i in co if i.x["cycle_hours"] is not None]
    na = [i.id for i in co if i.x["cycle_hours"] is None]
    s = summary(v)
    d = {"n": s["n"], "median_hours": s["median"], "p75_hours": s["p75"], "p90_hours": s["p90"]}
    d["no_active_share"] = ratio(len(na), len(co))
    d["no_active_share"]["issues"] = na
    return d


def stage_hours(i):
    a, b = i.x["first_active"], i.x["completion"]
    out = {s: 0.0 for s in ["backlog", "ready", "active", "review", "blocked", "human", "done", "canceled", "other"]}
    for iv in i.intervals:
        lo, hi = max(iv[1], a), min(iv[2], b)
        if hi > lo:
            out[iv[0]] = out.get(iv[0], 0) + (hi - lo) / H
    return out


def m_F3(run, keep):
    co = [i for i in run.completed if keep(i) and i.x["cycle_hours"] is not None]
    per = [stage_hours(i) for i in co]
    tot = sum(sum(p.values()) for p in per)
    d = {"n": len(co), "stages": {}}
    for s in ["backlog", "ready", "active", "review", "blocked", "human", "done", "canceled", "other"]:
        v = [p[s] for p in per]
        sh = sum(v)
        if sh == 0 and s in ("done", "canceled", "other"):
            continue
        d["stages"][s] = {"median_hours": r4(med(v)), "share_of_cycle_hours": r4(sh / tot) if tot else None,
                          "total_hours": r4(sh)}
    eff = [p["active"] / i.x["cycle_hours"] for p, i in zip(per, co) if i.x["cycle_hours"] > 0]
    d["F3e_median_flow_efficiency"] = r4(med(eff))
    d["F3e_n"] = len(eff)
    return d


def review_intervals(run, keep=lambda i: True):
    out = []
    for i in run.ns:
        if not keep(i):
            continue
        gate = list(run.cfg.get("owner_review_labels") or ["Approval", "Decision"])
        owner_lab = next((g for g in gate if g in i.labels), None)
        for iv in i.intervals:
            if iv[0] != "review" or not run.in_win(iv[1]):
                continue
            a, b = iv[1], iv[2]
            open_end = b >= run.we
            owner_c = any(a <= T(c["at"]) < min(b, run.we) and run.cauth[c["id"]][0] == "owner" for c in i.comments)
            grp = "owner" if (owner_lab or owner_c) else "agent"
            why = (owner_lab + " label") if owner_lab else ("owner comment inside" if owner_c else None)
            out.append({"issue": i.id, "start": a, "end": b, "open": open_end, "group": grp, "why": why,
                        "hours": (b - a) / H, "lane": i.lane, "lanes": i.lanes})
    return out


def m_F4w(run, keep, half=None):
    iv = [r for r in review_intervals(run, keep) if half is None or run.half(r["start"]) == half]
    d = {}
    for g in ("agent", "owner"):
        c = [r for r in iv if r["group"] == g and not r["open"]]
        hs = sorted(r4(r["hours"]) for r in c)
        d[g + "_review"] = {"n": len(hs), "hours_sorted": hs if len(hs) <= 60 else None,
                            "median_hours": r4(med(hs)), "p90_hours": r4(pct(hs, 0.9))}
        if g == "owner":
            d["owner_review"]["intervals"] = [{"issue": r["issue"], "hours": r4(r["hours"]), "why": r["why"]}
                                              for r in sorted(c, key=lambda r: (num_key(r["issue"]), r["start"]))][:60]
    op = [r for r in iv if r["open"]]
    d["open_at_window_end"] = [{"group": r["group"], "issue": r["issue"], "start": iso(r["start"])}
                               for r in sorted(op, key=lambda r: (num_key(r["issue"]), r["start"]))]
    d["open_at_end_count"] = len(op)
    return d


def m_F5(run, keep):
    bi = [b for b in run.blocked_intervals if keep(run.issues[b["issue"]])]
    st = [b for b in bi if b["stale"] > 0]
    d = {"all_blocked_intervals": len(bi), "count": len(st), "total_hours": r4(sum(b["stale"] for b in bi)),
         "no_blocker_intervals": sum(1 for b in bi if b["no_blocker"])}
    lst = []
    for b in sorted(bi, key=lambda b: (num_key(b["issue"]), b["start"])):
        e = {"issue": b["issue"], "start": iso(b["start"]), "end": iso(b["end"]), "stale_hours": r4(b["stale"])}
        if b["no_blocker"]:
            e["no_blocker"] = True
        lst.append(e)
    d["intervals"] = lst if len(lst) <= 40 else None
    d["worst_10"] = [{"issue": b["issue"], "start": iso(b["start"]), "stale_hours": r4(b["stale"])}
                     for b in sorted(st, key=lambda b: (-b["stale"], num_key(b["issue"])))[:10]]
    return d


def hourly(run):
    """Hourly samples on the window: counts in review and active by lane."""
    ts = []
    t = run.ws
    while t < run.we:
        ts.append(t)
        t += H
    return ts


def m_F4_F6(run, nobulk=False):
    lanes = run.cfg["lanes"] + ["none"]
    ts = hourly(run)
    iss = [i for i in run.ns if not (nobulk and i.x["bulk_touched"])]
    rows = []
    for t in ts:
        rv = {L: 0 for L in ["all"] + lanes}
        ac = {L: 0 for L in ["all"] + lanes}
        for i in iss:
            s = i.stage_at(t)
            if s == "review":
                rv["all"] += 1
                for L in (i.lanes or ["none"]):
                    rv[L] += 1
            elif s == "active":
                ac["all"] += 1
                for L in (i.lanes or ["none"]):
                    ac[L] += 1
        rows.append((t, rv, ac))
    # F4 daily
    days = {}
    for t, rv, ac in rows:
        days.setdefault(run.day(t), []).append(rv["all"])
    f4 = {"daily": {}}
    for dname in sorted(days):
        # end of local day instant
        end_t = max(t for t, _, _ in rows if run.day(t) == dname) + H
        end_t = min(end_t, run.we)
        inrev = [i for i in iss if i.stage_at(end_t - 1e-6) == "review"]
        ages = [(end_t - i.interval_at(end_t - 1e-6)[1]) / H for i in inrev]
        arr = sum(1 for i in iss for (t, a, b) in i.transitions if b == "review" and run.day(t) == dname and run.in_win(t))
        ex = sum(1 for i in iss for (t, a, b) in i.transitions if a == "review" and run.day(t) == dname and run.in_win(t))
        f4["daily"][dname] = {"max": max(days[dname]), "end_of_day": len(inrev), "arrivals": arr, "exits": ex,
                              "age_median_hours": r4(med(ages)), "age_max_hours": r4(max(ages)) if ages else None}
    allv = [rv["all"] for _, rv, _ in rows]
    f4["hourly_median"] = r4(med(allv))
    f4["hourly_max"] = max(allv)
    f4["by_lane"] = {L: {"median": r4(med([rv[L] for _, rv, _ in rows])), "max": max(rv[L] for _, rv, _ in rows)}
                     for L in lanes}
    f4["first_day_end"] = f4["daily"][min(f4["daily"])]["end_of_day"]
    f4["last_day_end"] = f4["daily"][max(f4["daily"])]["end_of_day"]
    wl = run.cfg.get("wip_limit")
    f6 = {"by_lane": {}}
    for L in lanes:
        v = [ac[L] for _, _, ac in rows]
        e = {"median": r4(med(v)), "max": max(v)}
        if wl:
            e["share_hours_above_limit"] = r4(sum(1 for x in v if x > wl) / len(v))
        f6["by_lane"][L] = e
    f6["all"] = {"median": r4(med([ac["all"] for _, _, ac in rows])), "max": max(ac["all"] for _, _, ac in rows)}
    return f4, f6, rows


def m_F7(run):
    d = {}
    for i in run.completed:
        day = run.day(i.x["completion"])
        for L in (i.lanes or ["none"]):
            d.setdefault(L, {}).setdefault(day, 0)
            d[L][day] += 1
        d.setdefault("all", {}).setdefault(day, 0)
        d["all"][day] += 1
    return {L: {"per_day": d[L], "mean_per_day": r4(sum(d[L].values()) / ((run.we - run.ws) / 86400))} for L in sorted(d)}


def m_F8(run, keep):
    ages, by_lane = {}, {}
    for i in run.ns:
        if not keep(i):
            continue
        s = i.stage_before(run.we)
        if s in ("active", "review", "blocked", "human"):
            iv = i.interval_at(run.we - 1e-6)
            ages[i.id] = r4((run.we - iv[1]) / H)
            for L in (i.lanes or ["none"]):
                by_lane.setdefault(L, []).append(i.id)
    v = list(ages.values())
    byst = {}
    for k in ages:
        byst.setdefault(run.issues[k].stage_before(run.we), 0)
        byst[run.issues[k].stage_before(run.we)] += 1
    return {"n": len(v), "over_24h": sum(1 for a in v if a > 24), "over_72h": sum(1 for a in v if a > 72),
            "over_168h": sum(1 for a in v if a > 168), "age_hours": ages if len(ages) <= 60 else None,
            "by_lane": {L: sort_ids(x) for L, x in sorted(by_lane.items())} if len(ages) <= 60 else
            {L: len(x) for L, x in sorted(by_lane.items())}, "by_stage": byst,
            "median_age_hours": r4(med(v))}


def m_C4(run, keep):
    tc = [i for i in run.touched if keep(i)]
    ent = [i for i in tc if any(iv[0] == "human" and iv[1] < run.we and iv[2] > run.ws for iv in i.intervals)]
    hrs, open_n = [], 0
    for i in run.ns:
        if not keep(i):
            continue
        for iv in i.intervals:
            if iv[0] == "human" and run.in_win(iv[1]):
                if iv[2] >= run.we:
                    open_n += 1
                else:
                    hrs.append((iv[2] - iv[1]) / H)
    d = ratio(len(ent), len(tc))
    d["interval_hours"] = {"n": len(hrs), "median": r4(med(hrs)), "p90": r4(pct(hrs, 0.9)), "total": r4(sum(hrs))}
    d["open_at_end"] = open_n
    return d


# ================================================================ Effort
def m_E1(run, keep):
    v = [i.x["effort_tokens"] for i in run.completed if keep(i)]
    s = summary(v)
    s["p90_over_median"] = r4(s["p90"] / s["median"]) if s["median"] else None
    return s


def m_E2(run, keep):
    return summary([i.x["active_minutes"] for i in run.completed if keep(i)])


def m_E4(run):
    seat = {}
    runs3 = 0
    cur = None
    streak = 0
    for r in run.turns:
        if not run.in_win(r["t"]):
            continue
        s = seat.setdefault(r["seat"], [0, 0])
        s[0] += r["terr"]
        s[1] += r["ntools"]
    # consecutive errors per session
    last_sess = None
    for r in run.turns:
        if not run.in_win(r["t"]):
            continue
        if r["sess"] != last_sess:
            if streak >= 3:
                runs3 += 1
            streak = 0
            last_sess = r["sess"]
        if r["terr"] > 0:
            streak += 1
        else:
            if streak >= 3:
                runs3 += 1
            streak = 0
    if streak >= 3:
        runs3 += 1
    lane = {}
    for k, (e, u) in seat.items():
        L = run.cfg["seat_lanes"].get(k, "unknown")
        lane.setdefault(L, [0, 0])
        lane[L][0] += e
        lane[L][1] += u
    te = sum(e for e, u in seat.values())
    tu = sum(u for e, u in seat.values())
    worst = sorted([i for i in run.ns if i.x["tool_errors"] > 0], key=lambda i: (-i.x["tool_errors"], num_key(i.id)))[:10]
    return {"all": ratio(te, tu),
            "by_seat": {k: ratio(e, u) for k, (e, u) in sorted(seat.items())},
            "by_lane": {k: ratio(e, u) for k, (e, u) in sorted(lane.items())},
            "worst_10_issues": [{"issue": i.id, "tool_errors": i.x["tool_errors"], "tool_uses": i.x["tool_uses"]}
                                for i in worst],
            "runs_of_3plus_error_messages": runs3}


def m_E5(run):
    tot = run.eff_tot
    T_ = sum(tot.values())
    d = {k: ratio(r4(v), r4(T_)) for k, v in tot.items()}
    for k in d:
        d[k]["value"] = r4(tot[k] / T_) if T_ else None
    d["total_effort_tokens"] = r4(T_)
    d["by_seat"] = {}
    for s, st in sorted(run.eff_seat.items()):
        ts = sum(st.values())
        d["by_seat"][s] = {k: r4(v / ts) if ts else None for k, v in st.items()}
        d["by_seat"][s]["total"] = r4(ts)
    cr = sum(r["cr"] for r in run.turns if run.in_win(r["t"]))
    d["cache_read_tokens_in_window"] = r4(cr)
    return d


def win_attr(run, i):
    return sum(r["shares"][i.id] for r in run.rows_by_issue.get(i.id, []) if run.in_win(r["t"]))


def m_E6(run, keep):
    den = sum(win_attr(run, i) for i in run.ns if keep(i))
    num = sum(i.x["rework_tokens"] for i in run.completed if keep(i))
    d = ratio(r4(num), r4(den))
    d["value"] = r4(num / den) if den else None
    d["by_issue"] = {i.id: r4(i.x["rework_tokens"]) for i in run.completed if keep(i) and i.x["rework_tokens"] > 0}
    if len(d["by_issue"]) > 40:
        top = sorted(d["by_issue"].items(), key=lambda kv: -kv[1])[:20]
        d["by_issue"] = None
        d["top_20"] = dict(top)
    d["issues_with_rework"] = sum(1 for i in run.completed if keep(i) and i.x["rework_tokens"] > 0)
    return d


def m_E7(run):
    v = sorted([(win_attr(run, i), i.id) for i in run.ns], key=lambda t: (-t[0], num_key(t[1])))
    v = [t for t in v if t[0] > 0]
    tot = sum(a for a, _ in v)
    k = max(1, math.ceil(0.1 * len(v)))
    return {"issues_with_tokens": len(v), "top_10pct_count": k,
            "top_10pct_share": r4(sum(a for a, _ in v[:k]) / tot) if tot else None,
            "top_10": [{"issue": x, "tokens": r4(a)} for a, x in v[:10]]}


def m_E8(run):
    seat_all, seat_day = {}, {}
    for r in run.turns:
        if not run.in_win(r["t"]):
            continue
        seat_all.setdefault(r["seat"], []).append(r["cr"])
        seat_day.setdefault((r["seat"], run.day(r["t"])), []).append(r["cr"])
    d = {"seat_median": {s: r4(med(v)) for s, v in sorted(seat_all.items())}, "flagged_seat_days": []}
    for (s, day), v in sorted(seat_day.items()):
        m = med(v)
        if m > 2 * med(seat_all[s]):
            d["flagged_seat_days"].append({"seat": s, "day": day, "median_cache_read": r4(m)})
    d["flagged_count"] = len(d["flagged_seat_days"])
    d["seat_days"] = len(seat_day)
    return d


# ================================================================ Coordination
def idle_lines(run):
    lines, excluded = [], []
    for i in sorted(run.issues.values(), key=lambda i: num_key(i.id)):
        for c in i.comments:
            t = T(c["at"])
            if not run.in_win(t) or run.machine_kw(c.get("body")) != "IDLE":
                continue
            kind, seat, lane = run.cauth[c["id"]]
            if kind != "agent" or not lane:
                excluded.append(c["id"])
                continue
            lines.append({"comment": c["id"], "at": t, "lane": lane, "issue": i.id, "body": c.get("body") or ""})
    lines.sort(key=lambda l: (l["at"], l["comment"]))
    return lines, excluded


def m_C1(run, lines, excluded):
    rc = run.cfg.get("rule_changes", {}).get("C1")
    rat = T(rc["at"]) if rc else None
    out = []
    for l in lines:
        w = run.workable(l["lane"], l["at"])
        l["workable"] = w
        out.append({"at": iso(l["at"]), "comment": l["comment"], "lane": l["lane"], "workable": w})
    hit = [l for l in lines if l["workable"]]
    d = ratio(len(hit), len(lines))
    d["excluded"] = excluded if len(excluded) <= 40 else None
    d["excluded_no_lane_idle_lines"] = len(excluded)
    if rat:
        b = [l for l in lines if l["at"] < rat]
        a = [l for l in lines if l["at"] >= rat]
        d["before_rule_change"] = ratio(sum(1 for l in b if l["workable"]), len(b))
        d["after_rule_change"] = ratio(sum(1 for l in a if l["workable"]), len(a))
    d["by_lane"] = {}
    for L in sorted({l["lane"] for l in lines}):
        ll = [l for l in lines if l["lane"] == L]
        d["by_lane"][L] = ratio(sum(1 for l in ll if l["workable"]), len(ll))
        if rat:
            b = [l for l in ll if l["at"] < rat]
            a = [l for l in ll if l["at"] >= rat]
            d["by_lane"][L]["before"] = ratio(sum(1 for l in b if l["workable"]), len(b))
            d["by_lane"][L]["after"] = ratio(sum(1 for l in a if l["workable"]), len(a))
    for h in (1, 2):
        hl = [l for l in lines if run.half(l["at"]) == h]
        d["half:%d" % h] = ratio(sum(1 for l in hl if l["workable"]), len(hl))
    d["lines"] = out if len(out) <= 40 else None
    return d


def parse_counts(body):
    """Rule 12: stage-named counts in the 'checked:' segment (up to the next middle dot)."""
    k = body.find("checked:")
    if k < 0:
        return {}, []
    seg = body[k + len("checked:"):]
    j = seg.find("·")
    if j >= 0:
        seg = seg[:j]
    out = {}
    for name in COUNT_NAMES:
        # a count sits at a list position: start of the segment or after a comma or semicolon
        m = re.search(r"(?:^|[,;])\s*" + name + r"\s+(\d+)\b", seg)
        if m:
            out[name] = int(m.group(1))
    other = [m.group(0) for m in re.finditer(r"(?<![A-Za-z])([a-z][A-Za-z ]*?)\s+(\d+)", seg)
             if not any(m.group(0).endswith(n + " " + m.group(2)) for n in COUNT_NAMES)]
    return out, other


def m_C6(run, lines):
    smap = run.cfg["stage_map"]
    recs = []
    not_scored = []
    for l in lines:
        st, other = parse_counts(l["body"])
        for o in other:
            o = o.strip()
            if o.split()[0] in ("reviews", "Triage", "triage"):
                not_scored.append("%s in %s" % (o, l["comment"]))
        if not st:
            continue
        comp = {}
        for name in st:
            stage = smap[name]
            comp[name] = sum(1 for i in run.ns if l["lane"] in i.lanes and i.stage_at(l["at"]) == stage)
        recs.append({"comment": l["comment"], "lane": l["lane"], "stated": st, "computed": comp, "at": l["at"]})
    d = {}
    for name in COUNT_NAMES:
        r = [x for x in recs if name in x["stated"]]
        if not r:
            continue
        ex = sum(1 for x in r if x["stated"][name] == x["computed"][name])
        d[name] = {"exact_match": ratio(ex, len(r)),
                   "mae": r4(sum(abs(x["stated"][name] - x["computed"][name]) for x in r) / len(r)),
                   "mean_stated": r4(sum(x["stated"][name] for x in r) / len(r)),
                   "mean_computed": r4(sum(x["computed"][name] for x in r) / len(r))}
    allr = sum(1 for x in recs if all(x["stated"][k] == x["computed"][k] for k in x["stated"]))
    d["lines_all_right"] = ratio(allr, len(recs))
    d["lines"] = [{k: v for k, v in x.items() if k != "at"} for x in recs] if len(recs) <= 40 else None
    d["not_scored"] = not_scored if len(not_scored) <= 40 else None
    d["n_lines_with_counts"] = len(recs)
    rc = run.cfg.get("rule_changes", {}).get("C1")
    if rc:
        rat = T(rc["at"])
        for nm, sel in (("before_rule_change", lambda x: x["at"] < rat), ("after_rule_change", lambda x: x["at"] >= rat)):
            rr = [x for x in recs if sel(x)]
            d[nm] = ratio(sum(1 for x in rr if all(x["stated"][k] == x["computed"][k] for k in x["stated"])), len(rr))
    return d


def m_C2(run, keep):
    lanes = set(run.cfg["lanes"])
    co = [i for i in run.completed if keep(i)]
    cnt = {}
    for i in co:
        n = 0
        for h in i.raw.get("history") or []:
            if T(h["at"]) >= run.we:
                continue
            if set(h.get("removed_labels") or []) & lanes and set(h.get("added_labels") or []) & lanes:
                n += 1
        cnt[i.id] = n
    a = ratio(sum(1 for v in cnt.values() if v >= 1), len(co))
    b = ratio(sum(1 for v in cnt.values() if v >= 3), len(co))
    return {"share_1_or_more": a, "share_3_or_more": b}


def m_C3(run, keep):
    co = [i for i in run.completed if keep(i)]
    cm, q = [], {"QUESTION": [], "OBJECTION": [], "HOLD": []}
    for i in co:
        cs = [c for c in i.comments if T(c["at"]) < run.we]
        cm.append(len(cs))
        kws = [run.machine_kw(c.get("body")) for c in cs]
        for k in q:
            q[k].append(sum(1 for z in kws if z == k))
    d = {"comments": summary(cm)}
    for k, v in q.items():
        d[k] = {"median": r4(med(v)), "p90": r4(pct(v, 0.9)), "total": sum(v), "issues_with_any": sum(1 for z in v if z)}
    return d


def m_C5(run, keep):
    co = [i for i in run.completed if keep(i)]
    oc = {}
    for i in co:
        n = sum(1 for c in i.comments if T(c["at"]) < run.we and run.cauth[c["id"]][0] == "owner")
        if n:
            oc[i.id] = n
    d = ratio(len(oc), len(co))
    # ruling 12: C5 counts owner comments only. The alternative also counts owner actions in the window.
    acts = {e["issue"] for e in run.owner_events if e["class"] == "owner" and e["in_window"]}
    alt = sort_ids([i.id for i in co if i.id in oc or i.id in acts])
    d["alt_if_owner_actions_count_as_touches"] = ratio(len(alt), len(co))
    d["alt_if_owner_actions_count_as_touches"]["issues"] = alt if len(alt) <= 60 else None
    d["owner_comments"] = oc if len(oc) <= 40 else None
    d["owner_comments_total"] = sum(oc.values())
    d["owner_comments_per_issue_mean"] = r4(sum(oc.values()) / len(co)) if co else None
    return d


def m_C7(run):
    by = {}
    tot = mach = 0
    for i in run.issues.values():
        for c in i.comments:
            if not run.in_win(T(c["at"])):
                continue
            kind, seat, lane = run.cauth[c["id"]]
            key = lane if kind == "agent" else kind
            m = run.machine_kw(c.get("body")) is not None
            e = by.setdefault(key, [0, 0])
            e[1] += 1
            tot += 1
            if m:
                e[0] += 1
                mach += 1
    d = ratio(mach, tot)
    d["by_author_lane"] = {k: ratio(a, b) for k, (a, b) in sorted(by.items(), key=lambda kv: str(kv[0]))}
    T_ = sum(run.eff_tot.values())
    d["process_overhead_token_share"] = ratio(r4(run.eff_tot["process_overhead"]), r4(T_))
    d["process_overhead_token_share"]["value"] = r4(run.eff_tot["process_overhead"] / T_) if T_ else None
    return d


# ================================================================ Code
def m_K(run):
    w = [c for c in run.commits if run.in_win(c["t"])]
    K1 = ratio(sum(1 for c in w if c["ids"]), len(w))
    on = [c for c in w if c["on_main"]]
    off = [c for c in w if not c["on_main"]]
    K1["on_main"] = ratio(sum(1 for c in on if c["ids"]), len(on))
    K1["not_on_main"] = ratio(sum(1 for c in off if c["ids"]), len(off))
    for h in (1, 2):
        hh = [c for c in w if run.half(c["t"]) == h]
        K1["half:%d" % h] = ratio(sum(1 for c in hh if c["ids"]), len(hh))
    # K2
    files = {}
    for c in w:
        for p, _ in c["files"]:
            files.setdefault(p, []).append(c)
    K2 = {}
    tot_pairs = 0
    for p, cs in files.items():
        iss = sorted({x for c in cs for x in c["linked"]}, key=num_key)
        pairs = set()
        ev = [(c["t"], x) for c in cs for x in c["linked"]]
        for a in range(len(ev)):
            for b in range(len(ev)):
                if ev[a][1] < ev[b][1] and abs(ev[a][0] - ev[b][0]) <= 72 * H:
                    pairs.add((ev[a][1], ev[b][1]))
        K2[p] = {"commits": len(cs), "issues": len(iss), "retouch_pairs": len(pairs)}
        tot_pairs += len(pairs)
    # K3
    sizes = [c["size"] for c in w]
    K3 = {"n": len(sizes), "median_lines": r4(med(sizes)), "p90_lines": r4(pct(sizes, 0.9)),
          "share_above_500": ratio(sum(1 for s in sizes if s > 500), len(sizes))}
    per = {x: sum(c["size"] for c in cs) for x, cs in run.by_issue_commits.items()}
    K3["per_code_issue"] = per if len(per) <= 40 else None
    K3["per_code_issue_summary"] = summary(list(per.values()))
    for h in (1, 2):
        hs = [c["size"] for c in w if run.half(c["t"]) == h]
        K3["half:%d" % h] = {"n": len(hs), "median_lines": r4(med(hs)), "p90_lines": r4(pct(hs, 0.9))}
    # K4
    lst = []
    byhash = {c["hash"]: c for c in run.commits}
    for c in w:
        if c["subject"].startswith("Revert") or "This reverts commit" in c["body"]:
            m = re.search(r"This reverts commit ([0-9a-fA-F]{7,40})", c["body"])
            target = None
            if m:
                h = m.group(1).lower()
                target = next((k for k in byhash if k.lower().startswith(h)), None)
            iss = None
            if target and byhash[target]["linked"]:
                iss = byhash[target]["linked"][0]
            elif c["linked"]:
                iss = c["linked"][0]
            lst.append({"hash": c["hash"], "issue": iss, "reverts": target, "at": iso(c["t"]),
                        "subject": c["subject"][:100]})
    K4 = hand_reverts(run, w, lst, byhash)
    for h in (1, 2):
        K4["half:%d" % h] = sum(1 for c in K4["list"] if run.half(T(c["at"])) == h)
    return K1, {"files": K2, "total_retouch_pairs": tot_pairs}, K3, K4


def hand_test(run, c):
    """K4 hand-revert test (v1.3 M8, rulings 5, 6 and 8) for one window commit on main. Returns None when
    the commit has no provenance row."""
    rows = run.provenance.get(c["hash"])
    if not rows:
        return None
    deleted = sum(int(r.get("old_lines") or 0) for r in rows)
    by = {}
    for r in rows:
        for o in r.get("origins") or []:
            by[o["commit"]] = by.get(o["commit"], 0) + int(o.get("lines") or 0)
    if not by or deleted <= 0:
        return {"deleted": deleted, "met": False, "why": "no origins"}

    def pkey(h):
        rc = run.raw_commit.get(h)
        return (-by[h], rc["t"] if rc else float("inf"), h)
    P = sorted(by, key=pkey)[0]
    rc = run.raw_commit.get(P)
    fromP = by[P]
    d = {"P": P, "deleted": deleted, "from_P": fromP}
    if rc is None:
        d.update({"met": False, "why": "P not in the snapshot's commits"})
        return d
    hours = (c["t"] - rc["t"]) / H
    d.update({"P_added": rc["added"], "hours": r4(hours), "P_issue": rc["linked"][0] if rc["linked"] else None})
    why = []
    if not (fromP * 10 >= 9 * deleted):
        why.append("under 90% of deleted lines from one commit")
    if not (rc["added"] > 0 and fromP * 10 >= 9 * rc["added"]):
        why.append("under 90% of P's added lines")
    if fromP < 5:
        why.append("under 5 lines")
    if not (0 < hours <= 168):
        why.append("P not within the previous 7 days")
    d["met"] = not why
    if why:
        d["why"] = "; ".join(why)
    return d


def hand_reverts(run, w, msg_list, byhash):
    """K4 list: message reverts (v1.2) plus hand reverts (M8). A commit meeting both carries both marks and
    counts once (ruling 7). Ordered by commit time."""
    msg = {e["hash"]: e for e in msg_list}
    tests = {}
    for c in w:
        if not c["on_main"]:
            continue
        ht = hand_test(run, c)
        if ht is not None:
            tests[c["hash"]] = ht
    out = []
    for c in w:
        m = msg.get(c["hash"])
        ht = tests.get(c["hash"])
        hand = bool(ht and ht["met"])
        if not m and not hand:
            continue
        if m:
            e = dict(m)
            if e["reverts"] is None and hand:
                e["reverts"] = ht["P"]
            if e["issue"] is None and hand:
                e["issue"] = ht.get("P_issue")
        else:
            e = {"hash": c["hash"], "issue": ht.get("P_issue"), "reverts": ht["P"], "at": iso(c["t"]),
                 "subject": c["subject"][:100]}
        e["by_message"] = bool(m)
        e["hand_revert"] = hand
        out.append(e)
    met = [h for h, t in tests.items() if t["met"]]
    return {"count": len(out), "list": out, "order": "commit time",
            "by_message": sum(1 for e in out if e["by_message"]),
            "hand_revert_test_met": len(met),
            "hand_only": sum(1 for e in out if e["hand_revert"] and not e["by_message"]),
            "alt_if_message_reverts_are_not_also_marked_hand": {
                "hand_revert_marked": sum(1 for e in out if e["hand_revert"] and not e["by_message"]),
                "unmarked": [e["hash"] for e in out if e["hand_revert"] and e["by_message"]]},
            "provenance_present": run.provenance_present, "provenance_error_rows": run.provenance_errors,
            "hand_test": tests if len(tests) <= 400 else {h: t for h, t in tests.items() if t["met"]},
            "reverted_issues": sort_ids([e["issue"] for e in out if e["issue"]])}


# ================================================================ belief tests (section 6)
def boot(units, stat, seed, B=1000):
    rng = random.Random(seed)
    n = len(units)
    if n == 0:
        return None, None
    vals = []
    for _ in range(B):
        s = [units[rng.randrange(n)] for _ in range(n)]
        v = stat(s)
        if v is not None:
            vals.append(v)
    if not vals:
        return None, None
    return r4(pct(vals, 0.05)), r4(pct(vals, 0.95))


def belief_inputs(run, lines):
    seed = run.cfg["seed"]
    out = {}
    for cut, keep in (("all", lambda i: True), ("nobulk", lambda i: not i.x["bulk_touched"])):
        t = {}
        # T1
        u = [1 if i.x["q1_reopen"] is not None else 0 for i in run.ns if i.x["q1_cohort"] and keep(i)]
        t["T1"] = (u, lambda s: sum(s) / len(s))
        u = [1 if i.x["bounces"] else 0 for i in run.completed if i.x["entered_review"] and keep(i)]
        t["T2"] = (u, lambda s: sum(s) / len(s))
        u = [1 if i.x["has_follow_up"] else 0 for i in run.mature if i.x["code_issue"] and keep(i)]
        t["T3"] = (u, lambda s: sum(s) / len(s))
        q5 = m_Q5(run, keep)
        cnt = {}
        for b, tg in q5["bugs"].items():
            cnt[tg] = cnt.get(tg, 0) + 1
        u = [cnt.get(i.id, 0) for i in run.mature if i.x["code_issue"] and keep(i)]
        t["T4"] = (u, lambda s: sum(s) / len(s) * 100)
        u = [1 if i.x["evidence_at_done"] else 0 for i in run.completed if keep(i)]
        t["T5"] = (u, lambda s: sum(s) / len(s))
        u = [(i.x["rework_tokens"] if i.x["completed"] else 0.0, win_attr(run, i)) for i in run.ns if keep(i)]
        u = [x for x in u if x[1] > 0]
        t["T6"] = (u, lambda s: (sum(a for a, b in s) / sum(b for a, b in s)) if sum(b for a, b in s) else None)
        ri = [r for r in review_intervals(run, keep) if r["group"] == "agent" and not r["open"]]
        g = {}
        for r in ri:
            g.setdefault(r["issue"], []).append(r["hours"])
        u = [g[k] for k in sorted(g, key=num_key)]
        t["T7"] = (u, lambda s: med([h for x in s for h in x]))
        u = [1 if l["workable"] else 0 for l in lines]
        t["T8"] = (u, lambda s: sum(s) / len(s))
        res = {}
        for k, (u, f) in sorted(t.items()):
            v = f(u) if u else None
            lo, hi = boot(u, f, seed)
            nn = len(u) if k != "T7" else len(ri)
            res[k] = {"value": r4(v), "lo": lo, "hi": hi, "n": nn, "n_units": len(u)}
        out[cut] = res
    return out


# ================================================================ shape (5.6)
def shape_table(run):
    feats = [("type", None), ("from_owner", True), ("criteria", True), ("desc_len", None), ("priority", "urgent_high"),
             ("family", None), ("safety", True), ("files", None)]
    co = run.completed
    metrics_ = {
        "Q2": (lambda i: i.x["entered_review"], lambda s: sum(1 for i in s if i.x["bounces"]) / len(s)),
        "Q4": (lambda i: i.x["mature"] and i.x["code_issue"], lambda s: sum(1 for i in s if i.x["has_follow_up"]) / len(s)),
        "E1": (lambda i: True, lambda s: med([i.x["effort_tokens"] for i in s])),
        "F2": (lambda i: i.x["cycle_hours"] is not None, lambda s: med([i.x["cycle_hours"] for i in s])),
    }
    rows = []
    k = 0
    for f, only in feats:
        vals = sorted({str(i.x["f_" + f]) for i in co})
        if only is not None:
            vals = [str(only)] if str(only) in vals else []
        for b in vals:
            for mid, (elig, stat) in metrics_.items():
                k += 1
                el = [i for i in co if elig(i)]
                A = [i for i in el if str(i.x["f_" + f]) == b]
                Bs = [i for i in el if str(i.x["f_" + f]) != b]
                row = {"feature": f, "bucket": b, "metric": mid, "n_bucket": len(A), "n_rest": len(Bs)}
                if A and Bs:
                    va, vb = stat(A), stat(Bs)
                    row["bucket_value"], row["rest_value"], row["diff"] = r4(va), r4(vb), r4(va - vb)
                    rng = random.Random(run.cfg["seed"] * 1000 + k)
                    ds = []
                    for _ in range(1000):
                        sa = [A[rng.randrange(len(A))] for _ in A]
                        sb = [Bs[rng.randrange(len(Bs))] for _ in Bs]
                        ds.append(stat(sa) - stat(sb))
                    ds.sort()
                    row["_boot"] = ds
                    row["ci95"] = [r4(pct(ds, 0.025)), r4(pct(ds, 0.975))]
                    le = sum(1 for d in ds if d <= 0) / len(ds)
                    ge = sum(1 for d in ds if d >= 0) / len(ds)
                    row["p"] = r4(min(1.0, 2 * min(le, ge)))
                rows.append(row)
    # Holm step-down over comparisons with a p-value
    tested = sorted([r for r in rows if "p" in r], key=lambda r: (r["p"], r["feature"], r["bucket"], r["metric"]))
    m = len(tested)
    still = True
    for idx, r in enumerate(tested):
        a = 0.05 / (m - idx)
        ds = r["_boot"]
        r["holm_alpha"] = r4(a)
        r["holm_ci"] = [r4(pct(ds, a / 2)), r4(pct(ds, 1 - a / 2))]
        excl = r["holm_ci"][0] > 0 or r["holm_ci"][1] < 0
        if not (still and r["p"] <= a):
            still = False
        r["holm_reject"] = bool(still and excl)
        r["finding"] = bool(r["holm_reject"] and r["n_bucket"] >= 20 and r["n_rest"] >= 20)
    for r in rows:
        r.pop("_boot", None)
        r.setdefault("finding", False)
    return rows


# ================================================================ all
def compute(run):
    M = {}
    M["Q1"] = with_cuts(run, lambda k: m_Q1(run, k))
    M["Q2"] = with_cuts(run, lambda k: m_Q2(run, k))
    M["Q3"] = with_cuts(run, lambda k: m_Q3(run, k))
    M["Q4"] = with_cuts(run, lambda k: m_Q4(run, k))
    M["Q5"] = with_cuts(run, lambda k: m_Q5(run, k))
    M["Q6"] = with_cuts(run, lambda k: m_Q6(run, k))
    M["Q7"] = with_cuts(run, lambda k: m_Q7(run, k), halves=False)
    M["Q8"] = with_cuts(run, lambda k: m_Q8(run, k))
    M["Q9"] = with_cuts(run, lambda k: m_Q9(run, k), halves=False)
    M["F1"] = with_cuts(run, lambda k: m_F1(run, k))
    M["F2"] = with_cuts(run, lambda k: m_F2(run, k))
    M["F3"] = with_cuts(run, lambda k: m_F3(run, k))
    M["F4w"] = with_cuts(run, lambda k: m_F4w(run, k), halves=False)
    M["F4w"]["half:1"] = m_F4w(run, lambda i: True, half=1)
    M["F4w"]["half:2"] = m_F4w(run, lambda i: True, half=2)
    M["F5"] = with_cuts(run, lambda k: m_F5(run, k), halves=False)
    f4, f6, rows = m_F4_F6(run)
    f4nb, f6nb, _ = m_F4_F6(run, nobulk=True)
    M["F4"] = {"all": f4, "nobulk": f4nb}
    M["F6"] = {"all": f6, "nobulk": f6nb}
    M["F7"] = {"all": m_F7(run)}
    M["F8"] = with_cuts(run, lambda k: m_F8(run, k), halves=False)
    M["C4"] = with_cuts(run, lambda k: m_C4(run, k), halves=False)
    M["E1"] = with_cuts(run, lambda k: m_E1(run, k))
    M["E2"] = with_cuts(run, lambda k: m_E2(run, k))
    M["E4"] = {"all": m_E4(run)}
    M["E5"] = {"all": m_E5(run)}
    M["E6"] = with_cuts(run, lambda k: m_E6(run, k))
    M["E7"] = {"all": m_E7(run)}
    M["E8"] = {"all": m_E8(run)}
    lines, excl = idle_lines(run)
    M["C1"] = {"all": m_C1(run, lines, excl)}
    M["C2"] = with_cuts(run, lambda k: m_C2(run, k))
    M["C3"] = with_cuts(run, lambda k: m_C3(run, k))
    M["C5"] = with_cuts(run, lambda k: m_C5(run, k))
    M["C6"] = {"all": m_C6(run, lines)}
    M["C7"] = {"all": m_C7(run)}
    K1, K2, K3, K4 = m_K(run)
    M["K1"], M["K2"], M["K3"], M["K4"] = {"all": K1}, {"all": K2}, {"all": K3}, {"all": K4}
    M["belief"] = belief_inputs(run, lines)
    M["S"] = {"all": shape_table(run)}
    return M, rows, lines
