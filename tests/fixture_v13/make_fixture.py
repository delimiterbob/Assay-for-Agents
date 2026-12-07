"""Writes the known-answer fixture snapshot for METHOD.md v1.3 (see SCENARIOS_V13.md and expected_v13.json).

Copied from tests/fixture/make_fixture.py (v1.2) and extended with the v1.3 scenarios for M5 (Q8), M7 (Q6),
M8 (K4 hand reverts, owner-account split). The base data is unchanged, except: a pre-window seed commit 0b0b
(the lines the base commits delete), new commits on main (so some base parents shift), and provenance.jsonl.gz.
Literal scenario data only. It computes no metric. File formats follow extract/snapshot.py exactly.
Usage: python -I tests/fixture_v13/make_fixture.py   (run from anywhere; writes only tests/fixture_v13/snapshot/)
"""
import csv, glob, gzip, hashlib, io, json, os, re
from datetime import datetime, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
UNIT = json.load(open(os.path.join(HERE, "units", "fixture.json"), encoding="utf-8"))
SNAP = os.path.join(HERE, "snapshot")
os.makedirs(os.path.join(SNAP, "context"), exist_ok=True)
IDRE = re.compile(UNIT["id_regex"])


def T(day, hh, mm=0):
    """UTC instant on January <day>, 2026."""
    return datetime(2026, 1, day, hh, mm, tzinfo=timezone.utc)


def lin(t):  # Linear and session timestamps
    return t.strftime("%Y-%m-%dT%H:%M:%S.000Z")


def gitt(t):  # git timestamps, UTC
    return t.strftime("%Y-%m-%dT%H:%M:%SZ")


def num(s):
    return int(re.sub(r"\D", "", s) or 0)


# ---------------- states ----------------
STATES = [("Triage", "triage", 0), ("Backlog", "backlog", 1), ("Ready", "unstarted", 2), ("In Progress", "started", 3),
          ("In Review", "started", 4), ("Blocked", "started", 5), ("Needs Human", "started", 6), ("Done", "completed", 7),
          ("Canceled", "canceled", 8), ("Duplicate", "canceled", 9)]
STYPE = {n: t for n, t, _ in STATES}
AB = {"TR": "Triage", "BL": "Backlog", "RD": "Ready", "IP": "In Progress", "IR": "In Review", "BK": "Blocked",
      "NH": "Needs Human", "DN": "Done", "CA": "Canceled", "DU": "Duplicate"}


def st(ab):
    n = AB[ab]
    return {"name": n, "type": STYPE[n]}


ADA, BEA, BEN, CY, OLIVE, ZED = "Ada (FIX Build)", "Bea (FIX Build 2)", "Ben (FIX Docs)", "Cy (FIX Ops)", "Olive Owner", "Zed Guest"
SEAT_USER = {"Build": ADA, "Docs": BEN, "Ops": CY}

ISSUES = []


def issue(n, title, labels, created, init, hist, comments=(), desc="", parent=None, rel=(), assignee=None, prio=3, extra_hist=()):
    """hist: (time, actor, from_abbrev, to_abbrev). init: state before the first change if there is none.
    comments: (time, user, body). rel: (type, other, direction). extra_hist: non-state history events."""
    h = [{"at": lin(t), "actor": a, "from_state": st(f), "to_state": st(to), "added_labels": [], "removed_labels": [],
          "from_assignee": None, "to_assignee": None} for t, a, f, to in hist]
    for t, a, fa, ta in extra_hist:
        h.append({"at": lin(t), "actor": a, "from_state": None, "to_state": None, "added_labels": [], "removed_labels": [],
                  "from_assignee": fa, "to_assignee": ta})
    final = hist[-1][3] if hist else init
    started = next((lin(t) for t, a, f, to in hist if STYPE[AB[to]] == "started"), None)
    done_times = [t for t, a, f, to in hist if to == "DN"]
    cancel_times = [t for t, a, f, to in hist if to in ("CA", "DU")]
    cm = [{"id": "cmt-%03d-%02d" % (n, i + 1), "at": lin(t), "user": u, "parent_id": None, "body": b} for i, (t, u, b) in enumerate(comments)]
    ISSUES.append({
        "id": "FIX-%d" % n, "title": title, "description": desc, "created_at": lin(created), "started_at": started,
        "completed_at": lin(done_times[-1]) if final == "DN" else None,
        "canceled_at": lin(cancel_times[-1]) if final in ("CA", "DU") else None,
        "archived_at": None, "due_date": None, "state": st(final), "labels": sorted(labels), "priority": prio, "estimate": None,
        "creator": OLIVE, "assignee": assignee, "parent": parent, "project": "Fixture",
        "relations": sorted(({"type": a, "other": b, "direction": c} for a, b, c in rel), key=lambda r: (r["direction"], r["type"], r["other"])),
        "history": sorted(h, key=lambda x: x["at"]),
        "comments": sorted(cm, key=lambda c: (c["at"], c["id"])),
    })


# ---- standing issues ----
issue(1, "Ops upkeep log", ["Ops"], T(1, 12), "BL", [(T(1, 13), CY, "BL", "IP")], assignee=CY, comments=[
    (T(5, 6), OLIVE, "HEARTBEAT · ok"),
    (T(5, 7), OLIVE, "HEARTBEAT [ops] tick"),
    (T(6, 7), OLIVE, "IDLE · [docs] Ben: queue empty"),
    (T(6, 13), OLIVE, "IDLE · [build] Ada: waiting on FIX-11"),
    (T(6, 16, 30), OLIVE, "IDLE · [build] Ada: queue empty"),
    (T(7, 20), BEN, "IDLE · checked: In Review 0, Blocked 0, Ready 0 · nothing workable"),
    (T(8, 12), OLIVE, "IDLE· [build] Ada: checked: In Review 1, Blocked 0, Ready 2, reviews 0 · nothing workable"),
    (T(7, 8), OLIVE, "[ops] IDLE · queue empty"),          # v1.2: [lane] IDLE form (rule 7)
    (T(8, 13), OLIVE, "IDLE · nothing to do"),             # v1.2: agent_unknown IDLE, left out of C1 and C6 (rule 8)
], desc="Standing log for Ops upkeep, heartbeats and IDLE lines. Never meant to close.")

hb = [(T(5, 6) + (T(5, 7) - T(5, 6)) * k, OLIVE, "HEARTBEAT · [ops] Cy: alive") for k in range(52)]
hb.append((T(8, 10), OLIVE, "IDLE · [ops] Cy: checked: In Review 0, Blocked 0, Ready 1 · waiting on Olive for FIX-30"))
issue(2, "Ops heartbeat log", ["Ops"], T(2, 12), "BL", [(T(2, 13), CY, "BL", "IP")], assignee=CY, comments=hb,
      desc="Heartbeats from the Ops seat.")

# ---- 50 comments, reached done: not standing ----
issue(3, "Style guide discussion", ["Docs", "Research"], T(5, 5, 30), "TR",
      [(T(5, 6), BEN, "TR", "IP"), (T(8, 12), BEN, "IP", "DN")], assignee=BEN,
      comments=[(T(5, 6, 30) + (T(5, 7) - T(5, 6)) * k, OLIVE, "[docs] Ben: style note %d" % (k + 1)) for k in range(50)],
      rel=[("duplicate", "FIX-25", "in")], desc="Agree the house style for docs.")

# ---- Q1 ----
issue(4, "Improve retry message", ["Build", "Improvement"], T(5, 5, 10), "TR",
      [(T(5, 6), ADA, "TR", "IP"), (T(5, 8), ADA, "IP", "DN"), (T(5, 14), OLIVE, "DN", "IP"), (T(5, 18), ADA, "IP", "DN")],
      assignee=ADA, comments=[(T(5, 17, 30), ADA, "Verified live: https://example.com/run/4 shows the new message.")],
      desc="Make the retry message say what to do next.")
issue(5, "Docs index", ["Docs"], T(3, 10), "BL",
      [(T(4, 10), BEN, "BL", "DN"), (T(4, 12), BEN, "DN", "CA"), (T(5, 6), BEN, "CA", "IP"), (T(5, 9), BEN, "IP", "DN")],
      assignee=BEN, desc="List every docs page on one index page.")
issue(6, "FAQ refresh", ["Docs"], T(5, 5, 20), "BL",
      [(T(5, 7), BEN, "BL", "IP"), (T(5, 10), BEN, "IP", "DN"), (T(9, 12), OLIVE, "DN", "IP")],
      assignee=BEN, desc="Refresh the FAQ answers.")
issue(7, "Copy fix", ["Build"], T(6, 8), "TR",
      [(T(6, 10), ADA, "TR", "IP"), (T(6, 12), ADA, "IP", "DN"), (T(7, 10), OLIVE, "DN", "IP"), (T(7, 14), ADA, "IP", "DN")],
      assignee=ADA, desc="Fix the checkout button copy.")
issue(8, "Glossary", ["Docs"], T(5, 5, 40), "BL",
      [(T(5, 7, 30), BEN, "BL", "IP"), (T(5, 11), BEN, "IP", "DN"), (T(5, 20), OLIVE, "DN", "IP")],
      assignee=BEN, rel=[("blocks", "FIX-10", "out")], desc="Write a glossary of product terms.")

# ---- Q2 ----
issue(9, "Pricing tiers", ["Build", "Feature"], T(6, 6), "TR",
      [(T(6, 7), ADA, "TR", "IP"), (T(6, 10), ADA, "IP", "IR"), (T(6, 12), CY, "IR", "IP"), (T(6, 16), ADA, "IP", "IR"),
       (T(6, 18), CY, "IR", "RD"), (T(6, 20), ADA, "RD", "IP"), (T(6, 22), ADA, "IP", "IR"), (T(7, 6), CY, "IR", "DN")],
      assignee=ADA, comments=[(T(7, 5, 30), CY, "Reviewed, fine.")], desc="Add pricing tiers to the price table.")
issue(10, "Cache warmup", ["Build"], T(6, 6, 30), "TR",
      [(T(6, 7, 30), BEA, "TR", "IP"), (T(6, 8), BEA, "IP", "IR"), (T(6, 9), BEA, "IR", "BK"), (T(6, 15), BEA, "BK", "IR"),
       (T(6, 17), ADA, "IR", "DN")],
      assignee=BEA, rel=[("blocks", "FIX-8", "in")], comments=[(T(6, 7, 35), OLIVE, "[build-2] Bea: picking this up")],
      desc="Warm the cache on deploy.")
issue(11, "Rotate logs", ["Ops"], T(5, 12, 30), "BL", [(T(6, 14), CY, "BL", "DN")], assignee=CY,
      rel=[("blocks", "FIX-34", "out")], comments=[(T(6, 10), OLIVE, "[ops] Cy: not IDLE, working FIX-11 now")],
      desc="Rotate the server logs daily.")

# ---- Q4 and Q5 ----
issue(13, "Price rounding", ["Build", "Feature"], T(5, 5, 5), "TR",
      [(T(5, 5, 30), ADA, "TR", "IP"), (T(5, 9), ADA, "IP", "IR"), (T(5, 10), CY, "IR", "DN")], assignee=ADA,
      comments=[(T(5, 9, 30), OLIVE, "[build] Ada: Shipped in 13b5e7c0aa, tests pass.")], desc="Round prices to the cent.")
issue(14, "Totals rounding off", ["Build", "Bug"], T(5, 12), "TR",
      [(T(5, 13), ADA, "TR", "IP"), (T(6, 8), ADA, "IP", "DN")], assignee=ADA,
      desc="Caused by FIX-13. Totals are off by one cent.")
issue(15, "Cart totals", ["Build", "Feature"], T(5, 5, 15), "TR",
      [(T(5, 5, 45), BEA, "TR", "IP"), (T(5, 11), BEA, "IP", "DN")], assignee=BEA,
      comments=[(T(5, 10, 30), OLIVE, "[build-2] Bea: Done, see deadbeef.")], desc="Show cart totals.")
issue(16, "Cart edge case", ["Build"], T(5, 12), "TR",
      [(T(5, 12, 30), BEA, "TR", "IP"), (T(6, 2), BEA, "IP", "DN")], assignee=BEA, parent="FIX-15",
      desc="Part of FIX-15: empty cart edge case.")
issue(17, "Auth expiry", ["Build", "Improvement"], T(5, 5, 25), "TR",
      [(T(5, 6, 30), ADA, "TR", "IP"), (T(5, 12), ADA, "IP", "DN")], assignee=ADA,
      comments=[(T(5, 11, 30), OLIVE, "[build] Ada: Done, notes at https://linear.app/fix/issue/FIX-17")],
      desc="Expire sessions after a day.")
issue(18, "Tighten expiry", ["Build"], T(5, 5, 50), "TR",
      [(T(5, 15), BEA, "TR", "IP"), (T(7, 18), BEA, "IP", "DN")], assignee=BEA,
      desc="Follow-up to FIX-17: tighten the expiry window.")
issue(19, "Search ranking", ["Build", "Feature"], T(5, 5, 35), "TR",
      [(T(5, 6, 15), BEA, "TR", "IP"), (T(5, 13), BEA, "IP", "DN")], assignee=BEA,
      comments=[(T(5, 12, 30), OLIVE, "[docs] Ben: verified 19a0000000 on staging")], desc="Rank search results by match.")
issue(20, "Search null crash", ["Build", "Bug"], T(6, 9), "TR",
      [(T(8, 8), BEA, "TR", "IP"), (T(8, 11), BEA, "IP", "DN")], assignee=BEA,
      desc="See FIX-19 for context. A null query crashes search.")
issue(21, "Export CSV", ["Build", "Feature"], T(5, 5, 45), "TR",
      [(T(5, 7, 15), ADA, "TR", "IP"), (T(5, 14), ADA, "IP", "DN")], assignee=ADA, rel=[("related", "FIX-22", "in")],
      comments=[(T(5, 16, 30), OLIVE, "[build] Ada: Shipped 21a0000000")], desc="Export orders as CSV.")
issue(22, "Import large files", ["Build", "Bug"], T(5, 16), "TR",
      [(T(5, 17), BEA, "TR", "IP"), (T(6, 12), BEA, "IP", "DN")], assignee=BEA, rel=[("related", "FIX-21", "out")],
      desc="Import fails on files over 10 MB.")
issue(23, "Report totals", ["Build", "Feature"], T(5, 5, 55), "TR",
      [(T(5, 8), BEA, "TR", "IP"), (T(5, 15), BEA, "IP", "DN")], assignee=BEA,
      comments=[(T(5, 14, 30), OLIVE, "[build-2] Bea: Live check https://staging.fix.test/report passed.")],
      desc="Show totals on the report page.")
issue(24, "CSV footer", ["Build"], T(5, 18), "TR",
      [(T(5, 19), ADA, "TR", "IP"), (T(6, 9), ADA, "IP", "DN")], assignee=ADA,
      comments=[(T(6, 8, 30), OLIVE, "[Legal] check the license header"), (T(6, 8, 45), ZED, "Nice work.")],
      desc="Add a footer row to the CSV report.")

# ---- Q7 and Q9 ----
issue(25, "Style guide (duplicate)", ["Docs"], T(6, 10), "TR", [(T(6, 11), BEN, "TR", "DU")], assignee=BEN,
      rel=[("duplicate", "FIX-3", "out")], desc="Same as the style guide issue.")
issue(27, "Header tweak", ["Build"], T(6, 9, 30), "TR",
      [(T(6, 10, 30), BEA, "TR", "IP"), (T(6, 18), BEA, "IP", "CA")], assignee=BEA, desc="Tweak the page header.")
issue(28, "Banner copy", ["Build"], T(7, 8), "TR",
      [(T(7, 9), BEA, "TR", "IP"), (T(7, 10), BEA, "IP", "DN")], assignee=BEA, desc="New banner copy.")
issue(30, "Ops script", ["Ops"], T(7, 13), "TR",
      [(T(7, 14), CY, "TR", "IP"), (T(7, 16), CY, "IP", "RD")], assignee=CY,
      extra_hist=[(T(7, 13, 30), CY, None, CY)], desc="Script the nightly ops checks.")

# ---- F4w ----
issue(31, "Deploy config", ["Approval", "Ops"], T(6, 6), "TR",
      [(T(6, 7), CY, "TR", "IP"), (T(6, 8), CY, "IP", "IR"), (T(6, 18), OLIVE, "IR", "DN")], assignee=CY,
      desc="Change the deploy config. Needs the owner's approval.")
issue(32, "User guide", ["Docs"], T(7, 6), "TR",
      [(T(7, 7), BEN, "TR", "IP"), (T(7, 8), BEN, "IP", "IR"), (T(7, 14), BEN, "IR", "DN")], assignee=BEN,
      comments=[(T(7, 7, 5), OLIVE, "CLAIM · [docs] Ben: Plan: write guide. Touches: docs/guide.md"),
                (T(7, 10), OLIVE, "Looks right to me, ship it.")], desc="Write the user guide.")
issue(33, "FAQ entry", ["Docs"], T(7, 5, 30), "TR",
      [(T(7, 6, 45), BEN, "TR", "IP"), (T(7, 9), BEN, "IP", "IR"), (T(7, 13), BEN, "IR", "DN")], assignee=BEN,
      comments=[(T(7, 6, 30), OLIVE, "Please keep this short."), (T(7, 10, 30), OLIVE, "[docs] Ben: self-check done")],
      desc="Add one FAQ entry.")

# ---- F5 ----
issue(34, "Cache layer", ["Build"], T(6, 5, 30), "TR",
      [(T(6, 6), BEA, "TR", "IP"), (T(6, 8), BEA, "IP", "BK"), (T(6, 20), BEA, "BK", "IP"), (T(6, 23), BEA, "IP", "DN")],
      assignee=BEA, rel=[("blocks", "FIX-11", "in"), ("blocks", "FIX-35", "in")], desc="Add a cache layer.")
issue(35, "Old cache flag", ["Ops"], T(5, 12), "BL", [(T(6, 12), CY, "BL", "CA")], assignee=CY,
      rel=[("blocks", "FIX-34", "out")], desc="Remove the old cache flag.")

# ---- F8 and stages ----
issue(37, "Release notes", ["Docs"], T(8, 19), "TR", [(T(8, 20), BEN, "TR", "IP")], assignee=BEN, desc="Write release notes.")
issue(38, "Legacy cleanup", ["Ops"], T(2, 2), "BL", [(T(2, 3), CY, "BL", "IP")], assignee=CY, desc="Remove legacy cron jobs.")
issue(39, "Docs search page", ["Docs"], T(5, 12), "RD",
      [(T(6, 20), BEN, "RD", "IP"), (T(7, 2), BEN, "IP", "DN")], assignee=BEN, desc="Add a search page to the docs.")

# ---- v1.2: blocked with no blocker (rule 9), review open at window end (rule 6) ----
issue(44, "Vendor API wait", ["Build"], T(6, 10, 30), "TR",
      [(T(6, 11), ADA, "TR", "BK"), (T(6, 15), ADA, "BK", "BL")], assignee=ADA, desc="Waiting on the vendor's API keys.")
issue(45, "Changelog page", ["Docs"], T(8, 20, 30), "TR",
      [(T(8, 21), BEN, "TR", "IP"), (T(8, 22), BEN, "IP", "IR")], assignee=BEN, desc="Add a changelog page.")

# ---- bulk event: 10 changes by Olive in 9 minutes, on 5 issues with no lane ----
for k, n in enumerate([12, 26, 29, 36, 40]):
    issue(n, "Triage sweep item %d" % (k + 1), [], T(8, 14), "TR",
          [(T(8, 15, k), OLIVE, "TR", "BL"), (T(8, 15, 5 + k), OLIVE, "BL", "RD")], desc="Swept in the triage pass.")
# ---- near miss: 9 changes by Cy in 8 minutes ----
for k, n in enumerate([41, 42, 43]):
    issue(n, "Ops sort item %d" % (k + 1), [], T(8, 14), "TR",
          [(T(8, 16, k), CY, "TR", "BL"), (T(8, 16, 3 + k), CY, "BL", "RD"), (T(8, 16, 6 + k), CY, "RD", "BL")],
          desc="Sorted by Ops.")

# ======================= v1.3 scenarios (SCENARIOS_V13.md) =======================
# Every new completed issue: Triage -> In Progress -> Done by a seat account (never Olive), done after D6 05:00
# (never mature), never in Ready, Review, Blocked or Needs Human, no turns. Commits are below.

# ---- M5, Q8: late commits (commits in C_NEW) ----
for n, title, who, c in [(46, "Order notes field", ADA, T(6, 12)), (47, "Shipping labels", BEA, T(6, 18)),
                         (48, "Label printer setup", ADA, T(6, 18)), (49, "Packing slip", BEA, T(7, 3)),
                         (50, "Return policy page", ADA, T(7, 9)), (51, "Gift message", BEA, T(7, 15)),
                         (52, "Order export API", ADA, T(8, 20)), (53, "Inventory sync log", BEA, T(8, 3))]:
    a = c - (T(5, 2) - T(5, 0))
    issue(n, title, ["Build", "Feature"], c - (T(5, 3) - T(5, 0)), "TR", [(a, who, "TR", "IP"), (c, who, "IP", "DN")],
          assignee=who, desc="v1.3 Q8 scenario: %s." % title.lower())

# ---- M7, Q6: evidence comments ----
issue(54, "Pricing page copy", ["Build"], T(6, 5, 30), "TR", [(T(6, 6, 30), ADA, "TR", "IP"), (T(6, 8, 30), ADA, "IP", "DN")],
      assignee=ADA, comments=[(T(6, 8), CY, "Deployed and checked: https://status.fix.test/checks/54")],
      desc="Update the pricing page copy.")
issue(55, "Checkout test plan", ["Build"], T(6, 17), "TR", [(T(6, 18), BEA, "TR", "IP"), (T(6, 20), BEA, "IP", "DN")],
      assignee=BEA, comments=[(T(6, 19, 30), OLIVE, "[build-2] Bea: test results in https://linear.app/fix/document/checkout-test-results")],
      desc="Write and run the checkout test plan.")
issue(56, "Holiday banner text", ["Docs"], T(6, 14), "TR", [(T(6, 15), BEN, "TR", "IP"), (T(7, 16), BEN, "IP", "DN")],
      assignee=BEN, comments=[(T(6, 16), OLIVE, "[docs] Ben: preview checked at https://preview.fix.test/56")],
      desc="Write the holiday banner text.")
issue(57, "Help center links", ["Build"], T(8, 3), "TR", [(T(8, 4), ADA, "TR", "IP"), (T(8, 6), ADA, "IP", "DN")],
      assignee=ADA, comments=[(T(8, 5, 30), OLIVE, "[build] Ada: done, tracked in https://linear.app/fix/issue/FIX-57/help-links"
                                                   " and listed at https://linear.app/fix/documents")],
      desc="Fix the help center links.")
issue(58, "Pricing page review", ["Build"], T(8, 5), "TR", [(T(8, 6), BEA, "TR", "IP"), (T(8, 8), BEA, "IP", "DN")],
      assignee=BEA, comments=[(T(8, 7, 30), OLIVE, "I checked the live page myself: https://www.fix.test/pricing")],
      desc="Review the pricing page.")
issue(59, "Size guide", ["Docs"], T(8, 6), "TR", [(T(8, 7), BEN, "TR", "IP"), (T(8, 9), BEN, "IP", "DN")],
      assignee=BEN, comments=[(T(8, 11), OLIVE, "[docs] Ben: verified https://staging.fix.test/size-guide")],
      desc="Write the size guide.")
issue(60, "Status page", ["Ops"], T(8, 11), "TR", [(T(8, 12), CY, "TR", "IP"), (T(8, 14), CY, "IP", "DN")],
      assignee=CY, comments=[(T(8, 13, 30), OLIVE, "RELEASE · shipped, see https://status.fix.test/r/60")],
      desc="Add a public status page.")

# ---- M8, K4: hand reverts (commits in C_NEW, provenance in PROV) ----
issue(61, "Promo banner", ["Build", "Feature"], T(6, 8), "TR", [(T(6, 9), ADA, "TR", "IP"), (T(6, 11), ADA, "IP", "DN")],
      assignee=ADA, desc="Add a promo banner to the home page.")
issue(62, "Homepage cleanup", ["Build"], T(7, 7, 30), "TR", [(T(7, 8, 30), BEA, "TR", "IP"), (T(7, 10, 30), BEA, "IP", "DN")],
      assignee=BEA, desc="Clean up the home page.")
issue(63, "Coupon stacking", ["Build", "Feature"], T(6, 12), "TR", [(T(6, 13), ADA, "TR", "IP"), (T(6, 15), ADA, "IP", "DN")],
      assignee=ADA, desc="Allow two coupons on one order.")
issue(64, "Legacy exporter", ["Build"], T(1, 12), "TR", [(T(1, 12, 30), ADA, "TR", "IP"), (T(1, 14), ADA, "IP", "DN")],
      assignee=ADA, desc="Keep the legacy exporter for one more week.")
issue(65, "A/B test scaffolding", ["Build"], T(1, 11, 10), "TR", [(T(1, 11, 15), BEA, "TR", "IP"), (T(1, 11, 45), BEA, "IP", "DN")],
      assignee=BEA, desc="Scaffolding for the banner A/B test.")
issue(66, "Gift cards", ["Build", "Feature"], T(6, 18), "TR", [(T(6, 19), BEA, "TR", "IP"), (T(6, 21), BEA, "IP", "DN")],
      assignee=BEA, desc="Sell gift cards.")
issue(67, "Footer link", ["Build"], T(7, 3, 30), "TR", [(T(7, 4, 30), ADA, "TR", "IP"), (T(7, 6, 30), ADA, "IP", "DN")],
      assignee=ADA, desc="Add a careers link to the footer.")
issue(68, "Search filters", ["Build", "Feature"], T(7, 9, 30), "TR", [(T(7, 10, 30), BEA, "TR", "IP"), (T(7, 12, 30), BEA, "IP", "DN")],
      assignee=BEA, desc="Add filters to search.")
issue(69, "Tooltip copy", ["Build"], T(8, 5, 30), "TR", [(T(8, 6, 30), ADA, "TR", "IP"), (T(8, 8, 30), ADA, "IP", "DN")],
      assignee=ADA, desc="New tooltip copy.")

# ---- M8, owner-account split: single events by Olive (no lane, never completed) ----
issue(70, "Ops runbook draft", [], T(6, 9), "TR", [(T(6, 9, 30), OLIVE, "TR", "BL")],
      comments=[(T(6, 9, 40), OLIVE, "[ops] Cy: moved this to backlog until the runbook template lands")],
      desc="Draft the ops runbook.")                                       # +10 min exactly: agent (Ops)
issue(71, "Build cache notes", [], T(6, 10), "TR", [(T(6, 10, 30), OLIVE, "TR", "BL")],
      comments=[(T(6, 10, 20), OLIVE, "[build] Ada: parking this in backlog for now")],
      desc="Notes on the build cache.")                                    # -10 min exactly: agent (Build)
issue(72, "Ops alert thresholds", [], T(6, 11), "TR", [(T(6, 11, 30), OLIVE, "TR", "BL")],
      comments=[(T(6, 11, 41), OLIVE, "[ops] Cy: thresholds need a decision first")],
      desc="Set alert thresholds.")                                        # +11 min: owner
issue(73, "Docs landing tweak", [], T(6, 12), "TR", [(T(6, 12, 30), OLIVE, "TR", "BL")],
      comments=[(T(6, 12, 32), OLIVE, "Parking this for now.")],
      desc="Tweak the docs landing page.")                                 # unprefixed comment: owner
issue(74, "Ops pager rota", [], T(6, 13), "TR", [(T(6, 13, 30), OLIVE, "TR", "BL")],
      desc="Set up the pager rota.")                                       # prefixed comment is on FIX-75: owner
issue(75, "Pager rota notes", [], T(6, 13), "TR", [],
      comments=[(T(6, 13, 31), OLIVE, "[ops] Cy: pager rota moved to backlog")],
      desc="Notes for the pager rota.")                                    # holds FIX-74's misplaced comment; no history
issue(76, "Ops dashboard", [], T(6, 14), "TR", [(T(6, 14, 30), OLIVE, "TR", "BL")],
      comments=[(T(6, 14, 33), CY, "[ops] Cy: moved to backlog")],
      desc="Build the ops dashboard.")                                     # comment by another user: owner

# ---- M8, bulk split. B1: 10 Olive changes in 9 min, all reassigned to Ops: an agent bulk event ----
for k, n in enumerate([77, 78, 79, 80, 81]):
    issue(n, "Ops intake item %d" % (k + 1), [], T(7, 21), "TR",
          [(T(7, 22, k), OLIVE, "TR", "BL"), (T(7, 22, 5 + k), OLIVE, "BL", "RD")],
          comments=[(T(7, 22, 5), OLIVE, "[ops] Cy: sorting the ops intake queue")], desc="Ops intake, sorted in one pass.")
# ---- B2: 12 Olive changes in 9 min; 4 reassigned to Build, 8 stay owner: no bulk event under v1.3 ----
for k, n in enumerate([82, 83, 84, 85, 86, 87]):
    issue(n, "Backlog grooming item %d" % (k + 1), [], T(8, 1), "TR",
          [(T(8, 2, k), OLIVE, "TR", "BL"), (T(8, 2, 4 + k), OLIVE, "BL", "RD")],
          comments=[(T(8, 2, 5), OLIVE, "[build] Ada: taking these into the build backlog")] if n in (82, 83) else (),
          desc="Groomed in one pass.")

# ---------------- commits ----------------
def H(tag):
    assert re.fullmatch(r"[0-9a-f]+", tag)
    return tag + "0" * (40 - len(tag))


# (hash tag, author time, author, subject, body, files [(path, added, deleted)], on_main, commit time or None)
C = [
    ("0a0a", T(1, 10), "Olive Owner", "Initial commit", "", [("README.md", 10, 0)], True, None),
    ("13a", T(5, 6), "Ada", "FIX-13: price rounding core", "", [("src/pricing.py", 40, 10)], True, None),
    ("13ac", T(5, 6), "Ada", "FIX-13: price rounding core", "", [("src/pricing.py", 40, 10)], False, T(7, 9)),
    ("deadbeef15", T(5, 7), "Bea", "FIX-15: cart totals", "", [("src/cart.py", 20, 5)], True, None),
    ("13b5e7c0aa", T(5, 8), "Ada", "FIX-13: rounding tests", "", [("src/pricing.py", 5, 1), ("tests/test_pricing.py", 30, 0)], True, None),
    ("19a", T(5, 8, 30), "Bea", "FIX-19: search ranking", "", [("src/search.py", 25, 8)], True, None),
    ("17a", T(5, 9, 30), "Ada", "FIX-17: auth expiry", "", [("src/auth.py", 15, 3)], True, None),
    ("21a", T(5, 10), "Ada", "FIX-21: export csv", "", [("src/export.py", 30, 0)], True, None),
    ("23a", T(5, 11), "Bea", "FIX-23: report totals", "", [("src/report.py", 18, 2)], True, None),
    ("18a", T(5, 16), "Bea", "FIX-18: tighten expiry", "", [("src/auth.py", 2, 2)], True, None),
    ("14a", T(5, 20), "Ada", "FIX-14: fix total rounding", "", [("src/pricing.py", 3, 3)], True, None),
    ("16a", T(5, 22), "Bea", "FIX-16: empty cart edge case", "", [("src/cart.py", 4, 1)], True, None),
    ("34a", T(6, 7), "Bea", "FIX-34: cache layer", "", [("src/cache.py", 40, 0)], True, None),
    ("31a", T(6, 7, 30), "Cy", "FIX-31: deploy config", "", [("deploy/config.yml", 6, 2)], True, None),
    ("24a", T(6, 8), "Ada", "FIX-24: csv footer", "", [("src/report.py", 6, 0)], True, None),
    ("09a", T(6, 9), "Ada", "FIX-9: pricing tiers", "", [("package-lock.json", 800, 700), ("src/pricing.py", 22, 6)], True, None),
    ("22a", T(6, 10), "Bea", "FIX-22: stream large imports", "", [("src/import.py", 12, 4)], True, None),
    ("11a", T(6, 10), "Cy", "FIX-11: rotate logs", "", [("scripts/logs.sh", 15, 0)], True, None),
    ("27a", T(6, 11), "Bea", "FIX-27: tweak header", "", [("src/header.py", 5, 2)], True, None),
    ("27b", T(6, 16), "Bea", 'Revert "FIX-27: tweak header"', "This reverts commit " + H("27a") + ".", [("src/header.py", 2, 5)], True, None),
    ("34b", T(6, 21), "Bea", "FIX-34: cache tests", "", [("tests/test_cache.py", 25, 0)], True, None),
    ("09b", T(7, 7), "Ada", "FIX-9: tier labels", "", [("tests/test_pricing.py", 10, 0)], True, None),
    ("33a", T(7, 8), "Ben", "FIX-33: faq entry", "", [("docs/faq.md", 15, 0)], True, None),
    ("32a", T(7, 8, 30), "Ben", "FIX-32: user guide", "", [("docs/guide.md", 60, 0)], True, None),
    ("28a", T(7, 9, 30), "Bea", "FIX-28: banner", "", [("src/banner.py", 30, 0)], True, None),
    ("28b", T(7, 14), "Bea", "FIX-28: banner copy fix", "", [("src/banner.py", 8, 2)], True, None),
    ("30a", T(7, 15), "Cy", "FIX-30: wip ops script", "", [("scripts/ops.sh", 9, 0)], False, None),
    ("c0ffee12", T(7, 19), "Olive Owner", "Tidy imports", "", [("src/util.py", 3, 3)], True, None),
    ("e1e1", T(7, 20), "Olive Owner", "Merge branch 'tidy' into main", "", [], True, None),
    ("20a", T(8, 9), "Bea", "FIX-20: null query guard", "", [("src/search.py", 3, 1)], True, None),
    ("03a", T(8, 11), "Ben", "FIX-3: style guide", "", [("docs/style.md", 120, 0)], True, None),
    ("ab12", T(8, 18), "Olive Owner", "Bump version", "", [("version.txt", 1, 1)], True, None),
]
# ---- v1.3 commits (same tuple shape). All on main, commit time = author time. ----
C_NEW = [
    # pre-window seed: writes the lines the base commits delete (as in tests/fixture_dd). No issue, no provenance row.
    ("0b0b", T(1, 11), "Olive Owner", "Import shop app skeleton", "",
     [("deploy/config.yml", 12, 0), ("src/auth.py", 40, 0), ("src/cart.py", 60, 0), ("src/header.py", 20, 0), ("src/import.py", 50, 0),
      ("src/pricing.py", 80, 0), ("src/report.py", 40, 0), ("src/search.py", 60, 0), ("src/util.py", 30, 0), ("version.txt", 1, 0)], True, None),
    # M5, Q8 (all add-only, so no provenance rows)
    ("46a", T(6, 11), "Ada", "FIX-46: order notes field", "", [("src/notes.py", 12, 0)], True, None),
    ("46b", T(6, 15), "Ada", "FIX-46: trim order notes", "", [("src/notes.py", 3, 0)], True, None),             # +3 h, led by FIX-46
    ("47a", T(6, 17), "Bea", "FIX-47: shipping labels", "", [("src/labels.py", 20, 0)], True, None),
    ("48a", T(6, 17, 15), "Ada", "FIX-48: label printer config", "", [("src/printer.py", 8, 0)], True, None),
    ("47b", T(6, 22), "Bea", "FIX-47, FIX-48: label printer margins", "", [("src/labels.py", 4, 0)], True, None),  # +4 h: FIX-47 yes, FIX-48 no
    ("49a", T(7, 2), "Bea", "FIX-49: packing slip", "", [("src/slip.py", 15, 0)], True, None),
    ("49b", T(7, 8), "Bea", "Tidy packing slip spacing", "Follow-up to FIX-49.", [("src/slip.py", 2, 0)], True, None),  # body only
    ("50a", T(7, 8, 15), "Ada", "FIX-50: return policy page", "", [("src/returns.py", 10, 0)], True, None),
    ("50b", T(7, 11), "Ada", "FIX-50: return policy link", "", [("src/returns.py", 2, 0)], True, None),        # exactly +2 h
    ("51a", T(7, 14), "Bea", "FIX-51: gift message", "", [("src/giftmsg.py", 9, 0)], True, None),
    ("51b", T(7, 17, 1), "Bea", "FIX-51: gift message length check", "", [("src/giftmsg.py", 3, 0)], True, None),  # +2 h 1 min
    ("52a", T(8, 19), "Ada", "FIX-52: order export api", "", [("src/export_api.py", 25, 0)], True, None),
    ("52b", T(9, 8), "Ada", "FIX-52: export api pagination", "", [("src/export_api.py", 6, 0)], True, None),    # +12 h, after window end
    ("53a", T(8, 2), "Bea", "FIX-53: inventory sync log", "", [("src/invsync.py", 14, 0)], True, None),
    ("53b", T(8, 7), "Bea", "Tidy inventory sync logging, see FIX-53", "", [("src/invsync.py", 2, 0)], True, None),  # +4 h, ID not leading
    # M8, K4
    ("61a", T(6, 10), "Ada", "FIX-61: promo banner", "", [("src/promo.py", 20, 0)], True, None),                # P1
    ("62a", T(7, 10), "Bea", "FIX-62: remove promo banner from home", "", [("src/promo.py", 0, 20)], True, None),  # R1 hand revert of 61a
    ("63a", T(6, 14), "Ada", "FIX-63: coupon stacking", "", [("src/coupons.py", 10, 0)], True, None),           # P2
    ("63b", T(6, 14, 30), "Ada", "FIX-63: coupon stacking limits", "", [("src/coupons.py", 5, 0)], True, None),
    ("a2a2", T(7, 16), "Bea", "Back out coupon stacking", "", [("src/coupons.py", 0, 10)], True, None),         # R2: 9 of 10 from 63a
    ("65a", T(1, 11, 30), "Bea", "FIX-65: a/b test scaffolding", "", [("src/abtest.py", 8, 0)], True, None),    # P4 (pre-window)
    ("64a", T(1, 13), "Ada", "FIX-64: legacy exporter", "", [("src/legacy_export.py", 12, 0)], True, None),     # P3 (pre-window)
    ("a4a4", T(8, 12, 30), "Ada", "Remove a/b test scaffolding", "", [("src/abtest.py", 0, 8)], True, None),    # R4: P4 169 h earlier
    ("a3a3", T(8, 13), "Ada", "Drop legacy exporter", "", [("src/legacy_export.py", 0, 12)], True, None),       # R3: P3 exactly 168 h earlier
    ("66a", T(6, 20), "Bea", "FIX-66: gift cards", "", [("src/giftcard.py", 89, 0)], True, None),              # P5
    ("66b", T(6, 20, 30), "Bea", "FIX-66: gift card limits", "", [("src/giftcard.py", 11, 0)], True, None),
    ("a5a5", T(7, 21), "Bea", "Remove gift card module", "", [("src/giftcard.py", 0, 100)], True, None),       # R5: 89 of 100 from 66a
    ("67a", T(7, 5, 30), "Ada", "FIX-67: footer link", "", [("src/footer.py", 4, 0)], True, None),             # P6: 4 lines
    ("a6a6", T(7, 18, 30), "Ada", "Remove footer link", "", [("src/footer.py", 0, 4)], True, None),             # R6
    ("68a", T(7, 11), "Bea", "FIX-68: search filters", "", [("src/filters.py", 18, 0)], True, None),           # P7: 18 lines
    ("68b", T(7, 11, 30), "Bea", "FIX-68: filter labels", "", [("src/filters.py", 2, 0)], True, None),
    ("a7a7", T(8, 6), "Bea", "Trim search filters", "", [("src/filters.py", 0, 10)], True, None),              # R7: 9 of 10 from 68a, half of 68a
    ("69a", T(8, 7), "Ada", "FIX-69: tooltip copy", "", [("src/tooltip.py", 3, 0)], True, None),               # P8: 3 lines
    ("69b", T(8, 9, 30), "Ada", 'Revert "FIX-69: tooltip copy"', "This reverts commit " + H("69a") + ".",
     [("src/tooltip.py", 0, 3)], True, None),                                                                    # R8: ordinary revert
]
# Base and new commits in author order (stable: base first on equal times).
C = sorted(C + C_NEW, key=lambda c: c[1])
# parents: main is linear in author order, except "tidy" (c0ffee12) branches from the main tip and is merged by e1e1.
# The rebase copy 13ac and the ops branch commit 30a hang off main and are not on it.
parents, main_tip = {}, None
for tag, at, *_r in C:
    on_main = _r[4]
    if tag == "c0ffee12":
        parents[tag] = [H(main_tip)]
    elif tag == "e1e1":
        parents[tag] = [H(main_tip), H("c0ffee12")]
        main_tip = tag
    elif on_main:
        parents[tag] = [H(main_tip)] if main_tip else []
        main_tip = tag
    else:
        parents[tag] = [H(main_tip)]

rows = []
for tag, at, author, subj, body, files, on_main, cat in C:
    ids = sorted(set(IDRE.findall(subj + "\n" + body)), key=num)
    rows.append({"hash": H(tag), "parents": parents[tag], "author_at": gitt(at), "commit_at": gitt(cat or at), "author": author,
                 "subject": subj, "body": body.strip(), "issue_ids": ids,
                 "files": sorted(({"path": p, "added": a, "deleted": d} for p, a, d in files), key=lambda f: f["path"]), "on_main": on_main})
rows.sort(key=lambda r: (r["commit_at"], r["hash"]))
with open(os.path.join(SNAP, "commits.jsonl"), "w", encoding="utf-8", newline="\n") as f:
    for r in rows:
        f.write(json.dumps(r, ensure_ascii=False, sort_keys=True) + "\n")

assert main_tip == "52b"
branches = [{"name": "main", "head": H("52b"), "head_at": gitt(T(9, 8))},
            {"name": "origin/main", "head": H("52b"), "head_at": gitt(T(9, 8))},
            {"name": "backup-2026-01-07", "head": H("13ac"), "head_at": gitt(T(7, 9))},
            {"name": "fix-30-ops", "head": H("30a"), "head_at": gitt(T(7, 15))}]
with open(os.path.join(SNAP, "branches.json"), "w", encoding="utf-8") as f:
    json.dump(sorted(branches, key=lambda b: b["name"]), f, indent=1)

# ---------------- diffs (non-merge commits that name an issue ID; ignore and secret paths left out) ----------------
def skip(path):
    pats = UNIT["ignore_paths"] + UNIT["secret_paths"]
    import fnmatch
    return any(fnmatch.fnmatch(path, p if p.startswith("*") else "*" + p) for p in pats)


with gzip.GzipFile(os.path.join(SNAP, "diffs.jsonl.gz"), "wb", mtime=0) as g:
    for r in rows:
        if not r["issue_ids"] or len(r["parents"]) >= 2:
            continue
        lines = []
        for fl in r["files"]:
            if skip(fl["path"]):
                continue
            p = fl["path"]
            lines += ["diff --git a/%s b/%s" % (p, p), "--- a/%s" % p, "+++ b/%s" % p, "@@ -1,%d +1,%d @@" % (fl["deleted"], fl["added"])]
            lines += ["-old line %d" % (i + 1) for i in range(fl["deleted"])]
            lines += ["+new line %d" % (i + 1) for i in range(fl["added"])]
        cap = UNIT["diff_line_cap"]
        g.write((json.dumps({"hash": r["hash"], "lines_total": len(lines), "truncated": len(lines) > cap,
                             "diff": "\n".join(lines[:cap])}, ensure_ascii=False, sort_keys=True) + "\n").encode("utf-8"))

# ---------------- provenance (extractor 1.1 format, as snapshot.py do_provenance) ----------------
# Literal blame results: for each commit and file, the earlier commits that wrote the lines it deleted.
PROV = {
    # base commits (origins as in tests/fixture_dd)
    "13a": {"src/pricing.py": [("0b0b", 10)]},
    "deadbeef15": {"src/cart.py": [("0b0b", 5)]},
    "13b5e7c0aa": {"src/pricing.py": [("13a", 1)]},
    "19a": {"src/search.py": [("0b0b", 8)]},
    "17a": {"src/auth.py": [("0b0b", 3)]},
    "23a": {"src/report.py": [("0b0b", 2)]},
    "18a": {"src/auth.py": [("17a", 2)]},
    "14a": {"src/pricing.py": [("13a", 3)]},
    "16a": {"src/cart.py": [("0b0b", 1)]},
    "31a": {"deploy/config.yml": [("0b0b", 2)]},
    "09a": {"src/pricing.py": [("0b0b", 6)]},          # package-lock.json is an ignore path: no row
    "22a": {"src/import.py": [("0b0b", 4)]},
    "27a": {"src/header.py": [("0b0b", 2)]},
    "27b": {"src/header.py": [("27a", 5)]},            # the base Revert: also meets the hand-revert test
    "28b": {"src/banner.py": [("28a", 2)]},
    "c0ffee12": {"src/util.py": [("0b0b", 3)]},
    "20a": {"src/search.py": [("19a", 1)]},
    "ab12": {"version.txt": [("0b0b", 1)]},
    # v1.3 K4 scenarios
    "62a": {"src/promo.py": [("61a", 20)]},
    "a2a2": {"src/coupons.py": [("63a", 9), ("63b", 1)]},
    "a3a3": {"src/legacy_export.py": [("64a", 12)]},
    "a4a4": {"src/abtest.py": [("65a", 8)]},
    "a5a5": {"src/giftcard.py": [("66a", 89), ("66b", 11)]},
    "a6a6": {"src/footer.py": [("67a", 4)]},
    "a7a7": {"src/filters.py": [("68a", 9), ("68b", 1)]},
    "69b": {"src/tooltip.py": [("69a", 3)]},
}


def ts_(x):
    return datetime.fromisoformat(x.replace("Z", "+00:00")).timestamp()


# Consistency with snapshot.py: exactly the non-merge window commits on main with a deleted line in a non-ignored file get rows,
# and each row's old_lines equals that file's deleted count.
need = {r["hash"]: r for r in rows if r["on_main"] and len(r["parents"]) == 1
        and ts_(UNIT["window_start"]) <= ts_(r["commit_at"]) <= ts_(UNIT["as_of"])
        and any((f["deleted"] or 0) > 0 and not skip(f["path"]) for f in r["files"])}
assert set(need) == {H(t) for t in PROV}, sorted(set(need) ^ {H(t) for t in PROV})
prov_rows = []
for tag, per_file in PROV.items():
    files_of = {f["path"]: f for f in need[H(tag)]["files"]}
    assert set(per_file) == {p for p, f in files_of.items() if f["deleted"] and not skip(p)}, tag
    for path, origins in per_file.items():
        assert sum(n for _, n in origins) == files_of[path]["deleted"], (tag, path)
        prov_rows.append({"hash": H(tag), "path": path, "old_lines": files_of[path]["deleted"],
                          "origins": [{"commit": H(o), "lines": n} for o, n in sorted(origins, key=lambda x: (-x[1], H(x[0])))],
                          "error": None})
prov_rows.sort(key=lambda r: (r["hash"], r["path"]))
with gzip.GzipFile(os.path.join(SNAP, "provenance.jsonl.gz"), "wb", mtime=0) as g:
    for r in prov_rows:
        g.write((json.dumps(r, ensure_ascii=False, sort_keys=True) + "\n").encode("utf-8"))

# ---------------- turns ----------------
STD = (100, 50, 50, 1000)      # input, output, cache_create, cache_read: effort 300
BIG = (1000, 300, 200, 5000)   # effort 2000
MULTI = (200, 100, 100, 2000)  # effort 600
FOLDER = {"Ada (Build)": "C--fix-build", "Bea (Build 2)": "C--fix-build-2", "Ben (Docs)": "C--fix-docs", "Cy (Ops)": "C--fix-ops"}
TURNS = []  # (seat, session, kind, time, ids, tokens, tools, errors)


def block(seat, session, start, count, ids, tok=STD, kind="main", step=10):
    for k in range(count):
        TURNS.append((seat, session, kind, start + (T(5, 0, step) - T(5, 0)) * k, ids, tok, "Read;Edit", 0))


def one(seat, session, at, ids, tok=STD, kind="main", tools="Bash", errors=0):
    TURNS.append((seat, session, kind, at, ids, tok, tools, errors))


A, B, N, Y = "Ada (Build)", "Bea (Build 2)", "Ben (Docs)", "Cy (Ops)"
# Ada
block(A, "ada-s1", T(5, 5, 30), 10, "FIX-13")
block(A, "ada-s1", T(5, 7, 10), 5, "FIX-4")
block(A, "ada-s1", T(5, 14, 10), 6, "FIX-4")            # after FIX-4's reopen at 14:00: rework
block(A, "ada-s2", T(5, 9), 5, "FIX-21")
block(A, "ada-s2", T(5, 10), 5, "FIX-17")
block(A, "ada-s3", T(6, 7), 10, "FIX-9")                 # before FIX-9's first bounce (12:00)
one(A, "ada-s3", T(6, 8, 40), "FIX-9;FIX-13")            # split in 2
block(A, "ada-s3", T(6, 13), 2, "FIX-9")                 # v1.2: between review exit (12:00) and re-entry (16:00): rework (rule 14)
block(A, "ada-s3", T(6, 16, 10), 6, "FIX-9")             # after FIX-9 re-entered review (16:00): rework
one(A, "ada-s3", T(6, 17, 10), "FIX-9;FIX-13;FIX-14")    # split in 3
one(A, "ada-s3", T(6, 17, 20), "FIX-4;FIX-9;FIX-13;FIX-14", MULTI, errors=1)  # multi
block(A, "ada-s3", T(6, 20), 4, "FIX-9")
# Bea
block(B, "bea-s1", T(5, 6), 5, "FIX-15")
block(B, "bea-s1", T(5, 6, 50), 5, "FIX-19")
block(B, "bea-s1", T(5, 8, 10), 5, "FIX-23")
block(B, "bea-s2", T(6, 6, 10), 5, "FIX-34")
block(B, "bea-s2", T(6, 7, 40), 3, "FIX-10")
block(B, "bea-s2", T(6, 9, 10), 5, "FIX-22")
one(B, "bea-s3", T(6, 10, 30), "")                         # first message of the session, no IDs: unattributed
block(B, "bea-s3", T(6, 10, 40), 5, "FIX-27")
block(B, "bea-s3", T(7, 9, 10), 3, "FIX-28")
# Ben
block(N, "ben-s1", T(5, 6, 10), 5, "FIX-5")
block(N, "ben-s1", T(5, 7, 40), 5, "FIX-8")
block(N, "ben-s1", T(5, 8, 30), 5, "FIX-6")
block(N, "ben-s1", T(5, 21), 2, "FIX-8")                 # v1.2: after FIX-8's reopen, but FIX-8 is not completed: not rework (rule 14)
one(N, "ben-s2", T(7, 9), "FIX-33")
one(N, "ben-s2", T(7, 9, 29), "")                          # 29 minutes later: inherits FIX-33
one(N, "ben-s2", T(7, 9, 45), "")                          # v1.2: 45 min after the last message that named IDs: unattributed (rule 15)
one(N, "ben-s3", T(7, 11), "FIX-32")
one(N, "ben-s3", T(7, 11, 31), "")                         # 31 minutes later: unattributed
block(N, "ben-s4", T(5, 6, 30), 5, "FIX-3")
block(N, "ben-s4", T(6, 20, 10), 5, "FIX-39")
one(N, "ben-s4", T(7, 8), "FIX-32", BIG, tools="Read;Read;Edit")
block(N, "ben-s4", T(8, 20, 10), 3, "FIX-37")
# Cy
block(Y, "cy-s1", T(5, 6), 5, "FIX-1")                   # standing: process overhead
block(Y, "cy-s1", T(6, 6), 3, "FIX-2")                   # detected standing: process overhead
one(Y, "cy-s1", T(6, 6, 25), "")                           # inherits FIX-2: process overhead
block(Y, "cy-s2", T(6, 7, 10), 5, "FIX-31")
block(Y, "cy-s2", T(6, 9, 10), 5, "FIX-11")
one(Y, "cy-s2", T(6, 10), "FIX-2;FIX-11")                 # v1.2: standing + non-standing: 150 overhead, 150 to FIX-11 (rule 15)
block(Y, "cy-s2", T(7, 14, 10), 5, "FIX-30")
block(Y, "agent-cyreview", T(6, 11), 3, "FIX-9", kind="subagent")

with gzip.GzipFile(os.path.join(SNAP, "turns.csv.gz"), "wb", mtime=0) as g:
    tw = io.TextIOWrapper(g, encoding="utf-8", newline="")
    w = csv.writer(tw, lineterminator="\n")
    w.writerow(["at", "seat", "folder", "session", "kind", "model", "input", "output", "cache_create", "cache_read", "tools", "tool_errors", "issue_ids"])
    order = sorted(TURNS, key=lambda r: (FOLDER[r[0]], r[2] != "main", r[1], r[3]))
    for seat, session, kind, at, ids, (i, o, cc, cr), tools, err in order:
        w.writerow([lin(at), seat, FOLDER[seat], session, kind, "fixture-model", i, o, cc, cr, tools, err,
                    ";".join(sorted([x for x in ids.split(";") if x], key=num))])
    tw.flush(); tw.detach()

# ---------------- issues and states ----------------
with open(os.path.join(SNAP, "states.json"), "w", encoding="utf-8") as f:
    json.dump(sorted(({"name": n, "type": t, "position": p} for n, t, p in STATES), key=lambda s: (s["position"], s["name"])), f, indent=1)
ISSUES.sort(key=lambda r: num(r["id"]))
with open(os.path.join(SNAP, "issues.jsonl"), "w", encoding="utf-8", newline="\n") as f:
    for r in ISSUES:
        f.write(json.dumps(r, ensure_ascii=False, sort_keys=True) + "\n")

# ---------------- context ----------------
with open(os.path.join(SNAP, "context", "unit-profile.md"), "w", encoding="utf-8", newline="\n") as f:
    f.write("# Unit profile: FIX (fixture)\n\n"
            "A fake unit for known-answer tests of METHOD.md v1.3 (M5, M7, M8). Nothing here is real.\n\n"
            "- Lanes: Build (seats Ada and Bea), Docs (seat Ben), Ops (seat Cy).\n"
            "- Owner: Olive Owner. Agents usually post through the owner's account with a `[lane]` prefix.\n"
            "- Window: 2026-01-05 05:00Z to 2026-01-09 05:00Z. Snapshot as_of 2026-01-10 17:00Z.\n"
            "- Rule change for C1 at 2026-01-07 12:00Z: IDLE lines must list counts.\n"
            "- Standing issue: FIX-1 (listed). FIX-2 is a probable standing issue (53 comments, never done).\n"
            "- v1.3 issues FIX-46 to FIX-87: Q8 late commits, Q6 evidence comments, K4 hand reverts, owner-account split.\n"
            "  Extractor 1.1 file: provenance.jsonl.gz.\n")

# ---------------- manifest (as snapshot.py do_manifest) ----------------
def sha(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for b in iter(lambda: fh.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def rows_in(path):
    if path.endswith(".jsonl"):
        with open(path, encoding="utf-8") as fh:
            return sum(1 for _ in fh)
    if path.endswith(".jsonl.gz"):
        with gzip.open(path, "rt", encoding="utf-8") as fh:
            return sum(1 for _ in fh)
    if path.endswith(".csv.gz"):
        with gzip.open(path, "rt", encoding="utf-8") as fh:
            return sum(1 for _ in fh) - 1
    if path.endswith(".json"):
        with open(path, encoding="utf-8") as fh:
            x = json.load(fh)
        return len(x) if isinstance(x, list) else None
    return None


files = {}
for p in sorted(glob.glob(os.path.join(SNAP, "**", "*"), recursive=True)):
    if os.path.isfile(p) and os.path.basename(p) != "manifest.json" and ".test." not in p:
        rel = os.path.relpath(p, SNAP).replace(os.sep, "/")
        files[rel] = {"sha256": sha(p), "bytes": os.path.getsize(p), "rows": rows_in(p)}
m = {"unit": UNIT["unit"], "run": os.path.basename(os.path.normpath(HERE)), "as_of": UNIT["as_of"], "extractor_version": "1.1", "files": files}
with open(os.path.join(SNAP, "manifest.json"), "w", encoding="utf-8") as f:
    json.dump(m, f, indent=1)
print(json.dumps({k: (v["rows"], v["bytes"]) for k, v in files.items()}))
