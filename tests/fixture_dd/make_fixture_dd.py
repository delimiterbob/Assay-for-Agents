"""Writes the deep-dive known-answer fixture: the base fixture (tests/fixture, METHOD.md v1.2) plus the scenarios for
SPEC.md DD1 to DD3 (docs/proxy-measures-spec.md). See SCENARIOS_DD.md and expected_dd.json.

Literal scenario data only. It computes no metric. File formats follow extract/snapshot.py v1.1 exactly, including
provenance.jsonl.gz and turn_ends.csv.gz. The base data is copied from tests/fixture/make_fixture.py unchanged, except that
this script also writes a pre-window seed commit, the deep-dive issues, commits, provenance and turns.
Usage: python -I tests/fixture_dd/make_fixture_dd.py   (run from anywhere; writes only tests/fixture_dd/snapshot/)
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


def issue(n, title, labels, created, init, hist, comments=(), desc="", parent=None, rel=(), assignee=None, prio=3, extra_hist=(),
          due=None, creator=None):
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
        "archived_at": None, "due_date": due, "state": st(final), "labels": sorted(labels), "priority": prio, "estimate": None,
        "creator": creator or OLIVE, "assignee": assignee, "parent": parent, "project": "Fixture",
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


# ======================================================================================================
# Deep-dive additions (SPEC.md DD1 to DD3). See SCENARIOS_DD.md. Literal data only.
# ======================================================================================================

# ---- DD1 and DD3: code issues in the Build lane. X issues are done before D6 05:00 (mature). ----
issue(50, "Coupon codes at checkout", ["Build", "Feature"], T(5, 5, 30), "TR",
      [(T(5, 6, 30), ADA, "TR", "IP"), (T(5, 10, 30), ADA, "IP", "DN")], assignee=ADA,
      desc="Let shoppers enter a coupon code at checkout. Done when percent and fixed-amount codes apply to the order total.")
issue(51, "Coupon total wrong for percent codes", ["Build", "Bug"], T(5, 14), "TR",
      [(T(5, 17, 30), BEA, "TR", "IP"), (T(6, 7, 30), BEA, "IP", "DN")], assignee=BEA, creator=BEA,
      desc="A 15% code takes 15% off each line and then 15% off the total again. Expected: the discount applies once.")
issue(52, "Shipping estimate on product page", ["Build", "Feature"], T(5, 5, 40), "TR",
      [(T(5, 7), BEA, "TR", "IP"), (T(5, 11, 30), BEA, "IP", "DN")], assignee=BEA,
      desc="Show an estimated delivery date on each product page.")
issue(53, "Shipping estimate missing for PO boxes", ["Build", "Bug"], T(5, 15), "TR",
      [(T(6, 8, 30), BEA, "TR", "IP"), (T(6, 9, 30), BEA, "IP", "DN")], assignee=BEA,
      desc="Product pages show no estimate when the saved address is a PO box.")
issue(54, "Gift wrap option", ["Build", "Feature"], T(5, 5, 50), "TR",
      [(T(5, 7, 30), ADA, "TR", "IP"), (T(5, 12, 30), ADA, "IP", "DN")], assignee=ADA,
      desc="Offer gift wrap at checkout for a flat fee.")
issue(55, "Gift wrap fails on multi-item orders", ["Build", "Bug"], T(5, 9), "TR",
      [(T(5, 19, 30), ADA, "TR", "IP"), (T(5, 20, 30), ADA, "IP", "DN")], assignee=ADA,
      desc="Found while testing FIX-54: the fee is charged once per item.")
issue(56, "Order history page", ["Build", "Feature"], T(5, 6), "TR",
      [(T(5, 8), BEA, "TR", "IP"), (T(5, 13, 30), BEA, "IP", "DN")], assignee=BEA,
      desc="A page listing the shopper's past orders, newest first.")
issue(57, "Order history shows incorrect dates", ["Build", "Improvement"], T(5, 16), "TR",
      [(T(6, 10, 30), BEA, "TR", "IP"), (T(6, 11, 30), BEA, "IP", "DN")], assignee=BEA,
      desc="Dates on the order history page show in UTC. Show them in the store's time zone.")
issue(58, "Prefix filter on order history", ["Build", "Feature"], T(5, 17), "TR",
      [(T(6, 13, 30), BEA, "TR", "IP"), (T(6, 14, 30), BEA, "IP", "DN")], assignee=BEA,
      desc="Let shoppers filter their order history by order-number prefix.")
issue(59, "Address autocomplete", ["Build", "Feature"], T(5, 6, 10), "TR",
      [(T(5, 8, 30), ADA, "TR", "IP"), (T(5, 14, 30), ADA, "IP", "DN")], assignee=ADA,
      desc="Suggest full addresses as the shopper types.")
issue(60, "Address autocomplete drops apartment numbers", ["Build", "Bug"], T(5, 18), "TR",
      [(T(6, 7, 30), ADA, "TR", "IP"), (T(6, 8, 30), ADA, "IP", "DN")], assignee=ADA,
      desc="Picking a suggestion clears the apartment field.")
issue(61, "Saved carts", ["Build", "Feature"], T(5, 6, 20), "TR",
      [(T(5, 9), BEA, "TR", "IP"), (T(5, 15), BEA, "IP", "DN")], assignee=BEA,
      desc="Keep a shopper's cart for 30 days.")
issue(62, "Saved carts lost after login", ["Build", "Bug"], T(6, 10), "TR",
      [(T(8, 15, 30), ADA, "TR", "IP"), (T(8, 16, 30), ADA, "IP", "DN")], assignee=ADA, creator=ADA,
      desc="A guest cart is emptied when the shopper logs in.")
issue(63, "Wishlist sharing", ["Build", "Feature"], T(5, 5, 20), "TR",
      [(T(5, 6), ADA, "TR", "IP"), (T(5, 16), ADA, "IP", "DN")], assignee=ADA,
      desc="Share a wishlist by link.")
issue(64, "Wishlist share link broken", ["Build", "Bug"], T(5, 8), "TR",
      [(T(5, 11, 30), BEA, "TR", "IP"), (T(5, 12, 30), BEA, "IP", "DN")], assignee=BEA,
      desc="Share links with a plus sign in the token return 404.")
issue(65, "Coupon admin list", ["Build", "Feature"], T(5, 20), "TR",
      [(T(6, 12, 30), ADA, "TR", "IP"), (T(6, 14), ADA, "IP", "DN")], assignee=ADA,
      desc="List all coupon codes on the admin page with their status.")
issue(66, "Coupon expiry check broken", ["Build", "Bug"], T(6, 6), "TR",
      [(T(6, 14, 30), BEA, "TR", "IP"), (T(6, 15, 30), BEA, "IP", "DN")], assignee=BEA,
      desc="Codes stop working at 19:00 the day before they expire. The expiry check uses UTC.")
issue(67, "Coupon usage report", ["Build", "Feature"], T(6, 7), "TR",
      [(T(6, 15, 30), ADA, "TR", "IP"), (T(6, 17), ADA, "IP", "DN")], assignee=ADA,
      desc="Show how often each coupon code is used.")
issue(68, "Promo banner rotation", ["Build", "Feature"], T(5, 6, 30), "TR",
      [(T(5, 9, 30), ADA, "TR", "IP"), (T(5, 17), ADA, "IP", "DN")], assignee=ADA,
      desc="Rotate up to three promo banners on the home page.")
issue(69, "Promo banner stuck on first slide", ["Build", "Bug"], T(6, 12), "TR",
      [(T(6, 14, 30), ADA, "TR", "IP"), (T(6, 15, 30), ADA, "IP", "DN")], assignee=ADA, parent="FIX-68",
      desc="Sub-issue of FIX-68: the rotation timer never starts.")
issue(70, "Store pickup slots", ["Build", "Feature"], T(5, 12), "TR",
      [(T(6, 7), BEA, "TR", "IP"), (T(6, 10), BEA, "IP", "DN")], assignee=BEA,
      desc="Let shoppers pick a store pickup slot.")
issue(71, "Pickup slots show wrong day", ["Build", "Bug"], T(6, 18), "TR",
      [(T(7, 9, 30), BEA, "TR", "IP"), (T(7, 11), BEA, "IP", "DN")], assignee=BEA,
      desc="Evening slots show under the next day.")
issue(72, "Reformat checkout module", ["Build", "Improvement"], T(5, 6, 40), "TR",
      [(T(5, 10, 30), BEA, "TR", "IP"), (T(5, 19), BEA, "IP", "DN")], assignee=BEA,
      desc="Run the formatter over src/checkout.py and split out the tax helper. No behavior change.")
issue(73, "Checkout tax rounding wrong", ["Build", "Bug"], T(6, 16), "TR",
      [(T(7, 8, 30), ADA, "TR", "IP"), (T(7, 9, 30), ADA, "IP", "DN")], assignee=ADA,
      desc="Tax is rounded on the order total, not per line, so totals differ by a cent.")
issue(74, "Checkout total wrong with gift cards", ["Build", "Bug"], T(6, 20), "TR",
      [(T(7, 13, 30), BEA, "TR", "IP"), (T(7, 14, 30), BEA, "IP", "DN")], assignee=BEA,
      desc="A gift card is applied before tax, so tax is charged on less than the order total.")

# ---- DD2: Build lane pool for D8 17:00 to D9 05:00 ----
issue(80, "Order export to Google Sheets", ["Build", "Feature"], T(7, 14), "RD", [],
      extra_hist=[(T(9, 2, 45), BEA, None, BEA)], assignee=BEA, prio=3,
      desc="Export the day's orders to a shared sheet.")
issue(81, "Refund webhook retries", ["Build", "Feature"], T(7, 15), "RD", [(T(9, 1, 30), BEA, "RD", "IP")],
      extra_hist=[(T(7, 15, 5), OLIVE, None, BEA)], assignee=BEA, prio=2,
      comments=[(T(9, 1, 10), OLIVE, "CLAIM · [build-2] Bea: Plan: retry failed refund webhooks with backoff. Touches: src/refunds.py")],
      desc="Retry refund webhooks that fail, up to five times.")
issue(82, "Inventory sync job", ["Build", "Feature"], T(7, 16), "BK",
      [(T(8, 18, 40), ADA, "BK", "IP"), (T(9, 1, 30), OLIVE, "IP", "DN")],
      extra_hist=[(T(8, 18, 40), ADA, None, ADA)], assignee=ADA, prio=2, rel=[("blocks", "FIX-83", "in")],
      desc="Sync stock counts from the inventory API every 15 minutes. Blocked until the API client (FIX-83) is done.")
issue(83, "Inventory API client", ["Build", "Feature"], T(7, 12, 30), "TR",
      [(T(7, 18), ADA, "TR", "IP"), (T(7, 20), ADA, "IP", "DN")], assignee=ADA, rel=[("blocks", "FIX-82", "out")],
      desc="A small client for the inventory API.")
issue(84, "Tax table update for January", ["Build", "Improvement"], T(7, 16, 30), "RD", [], prio=1, due="2026-01-09",
      desc="Load the new tax table. It takes effect on January 9.")
issue(85, "Pick payout provider", ["Build", "Decision"], T(7, 17), "RD", [], prio=1,
      desc="Choose between the two payout providers. Owner decision.")
issue(86, "Turn on live payments", ["Approval", "Build"], T(7, 17, 30), "RD", [], prio=1,
      desc="Switch the payment keys from test to live. Needs the owner's approval.")
issue(87, "Order notes field", ["Build", "Feature"], T(7, 18), "RD", [(T(9, 0, 0), ADA, "RD", "IP")],
      extra_hist=[(T(7, 18, 5), OLIVE, None, ADA)], assignee=ADA, prio=2,
      desc="Let shoppers add a note to an order.")
issue(88, "Supplier price import", ["Build", "Feature"], T(7, 18, 30), "BK", [], prio=1, rel=[("blocks", "FIX-89", "in")],
      desc="Import supplier prices nightly. Blocked on feed access (FIX-89).")
issue(89, "Supplier feed access", ["Build"], T(7, 18, 20), "BL", [], rel=[("blocks", "FIX-88", "out")],
      desc="Get read access to the supplier feed.")
issue(90, "Vendor tax API", ["Build", "Feature"], T(7, 19), "BK", [], prio=1,
      desc="Call the vendor's tax API. Waiting on the vendor, with no blocking issue in the tracker.")
issue(91, "Clean up old feature flags", ["Build", "Improvement"], T(7, 10), "RD", [], prio=0,
      desc="Remove flags that have been on for a month.")
issue(92, "Rename internal order states", ["Build", "Improvement"], T(7, 21), "RD", [], prio=4,
      desc="Rename the internal order states to match the docs.")
issue(93, "Holiday banner dates", ["Build", "Feature"], T(7, 22), "RD", [(T(9, 2, 40), BEA, "RD", "IP")],
      extra_hist=[(T(9, 2, 40), BEA, None, BEA)], assignee=BEA, prio=2, due="2026-01-08",
      desc="Set the holiday banner's start and end dates.")
issue(100, "Checkout button states", ["Build", "Feature"], T(8, 15), "TR",
      [(T(8, 17, 10), BEA, "TR", "IP"), (T(9, 0, 35), BEA, "IP", "IR")],
      extra_hist=[(T(8, 16), OLIVE, None, ADA)], assignee=ADA,
      comments=[(T(8, 17, 5), OLIVE, "CLAIM · [build-2] Bea: Plan: disabled and loading states for the pay button. Touches: src/orders.py")],
      desc="Show disabled and loading states on the pay button.")
issue(101, "Order status emails", ["Build", "Feature"], T(8, 15, 10), "TR",
      [(T(8, 17, 20), BEA, "TR", "IP"), (T(9, 0, 45), BEA, "IP", "DN")],
      comments=[(T(8, 17, 15), OLIVE, "CLAIM · [build-2] Bea: Plan: send an email on each status change. Touches: src/orders.py")],
      desc="Email the shopper when an order changes status.")
issue(102, "Admin audit log", ["Build", "Feature"], T(8, 15, 20), "TR", [(T(8, 16), OLIVE, "TR", "IP")],
      desc="Log every admin action.")
issue(105, "Address book import", ["Build", "Feature"], T(8, 15, 30), "TR",
      [(T(8, 16, 30), ADA, "TR", "IP"), (T(8, 19, 30), ADA, "IP", "DN")],
      extra_hist=[(T(8, 16, 20), OLIVE, None, ADA)], assignee=ADA,
      desc="Import saved addresses from a CSV file.")

# ---- DD2: Docs lane (single seat, Ben) on D8 ----
issue(95, "Returns policy page", ["Docs"], T(8, 11), "RD", [(T(8, 16, 30), BEN, "RD", "IP")],
      desc="Write the returns policy page.")
issue(96, "FAQ: shipping times", ["Docs"], T(8, 10), "RD", [(T(8, 14), BEN, "RD", "IP"), (T(8, 16), BEN, "IP", "DN")], prio=2,
      comments=[(T(8, 12, 40), OLIVE, "CLAIM · [docs] Ben: Plan: add a shipping times answer. Touches: docs/faq.md")],
      desc="Add an FAQ answer on shipping times.")
issue(97, "Glossary: pickup window", ["Docs"], T(8, 12), "RD", [],
      desc="Add 'pickup window' to the glossary.")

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
# ---- deep-dive commits (same tuple shape as C). 0b0b is a pre-window seed that wrote the files the base commits edit. ----
C_DD = [
    ("0b0b", T(1, 11), "Olive Owner", "Import shop app skeleton", "",
     [("deploy/config.yml", 12, 0), ("src/auth.py", 40, 0), ("src/cart.py", 60, 0), ("src/checkout.py", 260, 0), ("src/header.py", 20, 0),
      ("src/import.py", 50, 0), ("src/orders.py", 120, 0), ("src/pricing.py", 80, 0), ("src/report.py", 40, 0), ("src/search.py", 60, 0),
      ("src/util.py", 30, 0), ("version.txt", 1, 0)], True, None),
    # DD1 and DD3
    ("63a", T(5, 6, 30), "Ada", "FIX-63: share wishlist by link", "", [("src/wishlist.py", 25, 0)], True, None),
    ("50a", T(5, 7), "Ada", "FIX-50: apply coupon codes to orders", "", [("src/orders.py", 30, 2)], True, None),
    ("52a", T(5, 7, 30), "Bea", "FIX-52: shipping estimate on product page", "", [("src/shipping.py", 25, 0)], True, None),
    ("54a", T(5, 8), "Ada", "FIX-54: gift wrap option", "", [("src/giftwrap.py", 20, 0)], True, None),
    ("56a", T(5, 8, 30), "Bea", "FIX-56: order history page", "", [("src/history.py", 40, 0)], True, None),
    ("59a", T(5, 9), "Ada", "FIX-59: address autocomplete", "", [("src/address.py", 30, 0)], True, None),
    ("61a", T(5, 9, 30), "Bea", "FIX-61: saved carts", "", [("src/saved.py", 30, 0)], True, None),
    ("68a", T(5, 10), "Ada", "FIX-68: rotate promo banners", "", [("src/promo.py", 20, 0)], True, None),
    ("72a", T(5, 11), "Bea", "FIX-72: reformat checkout module", "", [("src/checkout.py", 300, 260)], True, None),
    ("64a", T(5, 12), "Bea", "FIX-64: encode wishlist share token", "", [("src/wishlist.py", 5, 5)], True, None),
    ("72b", T(5, 14), "Bea", "FIX-72: split tax helper", "", [("src/checkout.py", 10, 2)], True, None),
    ("51a", T(5, 18), "Bea", "FIX-51: apply percent discounts once", "", [("src/orders.py", 4, 4)], True, None),
    ("55a", T(5, 20), "Ada", "FIX-55: charge gift wrap per order", "", [("src/giftwrap.py", 7, 7)], True, None),
    ("51b", T(6, 7), "Bea", "FIX-51: cap discount at order subtotal", "", [("src/orders.py", 3, 2)], True, None),
    ("60a", T(6, 8), "Ada", "FIX-60: keep apartment numbers (follow-up to FIX-59)", "", [("src/address.py", 8, 8)], True, None),
    ("70a", T(6, 8), "Bea", "FIX-70: store pickup slots", "", [("src/pickup.py", 25, 0)], True, None),
    ("53a", T(6, 9), "Bea", "FIX-53: estimate shipping for PO boxes", "", [("src/shipping.py", 4, 4)], True, None),
    ("57a", T(6, 11), "Bea", "FIX-57: show order dates in store time", "", [("src/history.py", 5, 5)], True, None),
    ("65a", T(6, 13), "Ada", "FIX-65: list coupons in admin", "", [("src/orders.py", 3, 3)], True, None),
    ("58a", T(6, 14), "Bea", "FIX-58: filter history by order prefix", "", [("src/history.py", 6, 6)], True, None),
    ("66a", T(6, 15), "Bea", "FIX-66: compare coupon expiry in store time", "", [("src/orders.py", 2, 2)], True, None),
    ("69a", T(6, 15), "Ada", "FIX-69: advance promo slides", "", [("src/promo.py", 3, 3)], True, None),
    ("67a", T(6, 16), "Ada", "FIX-67: coupon usage counts", "", [("src/orders.py", 4, 2)], True, None),
    ("73a", T(7, 9), "Ada", "FIX-73: round tax per line", "", [("src/checkout.py", 4, 4)], True, None),
    ("71a", T(7, 10), "Bea", "FIX-71: pickup days in store time", "", [("src/pickup.py", 4, 4)], True, None),
    ("74a", T(7, 14), "Bea", "FIX-74: apply gift cards after tax", "", [("src/checkout.py", 4, 4)], True, None),
    ("62a", T(8, 16), "Ada", "FIX-62: restore saved cart after login", "", [("src/saved.py", 6, 6)], True, None),
    # DD2 issues that also add lines to the hotspot src/orders.py (additions only, so no provenance rows)
    ("105a", T(8, 17), "Ada", "FIX-105: import address book entries", "", [("src/orders.py", 1, 0)], True, None),
    ("82a", T(9, 0, 10), "Ada", "FIX-82: sync stock counts on order", "", [("src/orders.py", 3, 0)], True, None),
    ("100a", T(9, 0, 32), "Bea", "FIX-100: checkout button states", "", [("src/orders.py", 2, 0)], True, None),
    ("101a", T(9, 0, 40), "Bea", "FIX-101: order status emails", "", [("src/orders.py", 5, 0)], True, None),
    ("87a", T(9, 3, 40), "Ada", "FIX-87: order notes field", "", [("src/orders.py", 4, 0)], True, None),
]
C = sorted(C + C_DD, key=lambda c: c[1])   # stable: base order kept; main stays linear in author-time order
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

branches = [{"name": "main", "head": H("87a"), "head_at": gitt(T(9, 3, 40))},
            {"name": "origin/main", "head": H("87a"), "head_at": gitt(T(9, 3, 40))},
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

# ---------------- provenance (v1.1 format, as snapshot.py do_provenance) ----------------
# Literal blame results: for each commit and file, the earlier commits that wrote the lines it changed or deleted.
PROV = {
    # base commits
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
    "27b": {"src/header.py": [("27a", 5)]},
    "28b": {"src/banner.py": [("28a", 2)]},
    "c0ffee12": {"src/util.py": [("0b0b", 3)]},
    "20a": {"src/search.py": [("19a", 1)]},
    "ab12": {"version.txt": [("0b0b", 1)]},
    # deep-dive commits
    "50a": {"src/orders.py": [("0b0b", 2)]},
    "64a": {"src/wishlist.py": [("63a", 5)]},
    "72a": {"src/checkout.py": [("0b0b", 260)]},
    "72b": {"src/checkout.py": [("72a", 2)]},
    "51a": {"src/orders.py": [("50a", 4)]},
    "55a": {"src/giftwrap.py": [("54a", 7)]},
    "51b": {"src/orders.py": [("50a", 2)]},
    "60a": {"src/address.py": [("59a", 8)]},
    "53a": {"src/shipping.py": [("52a", 4)]},
    "57a": {"src/history.py": [("56a", 5)]},
    "65a": {"src/orders.py": [("0b0b", 2), ("50a", 1)]},
    "58a": {"src/history.py": [("56a", 6)]},
    "66a": {"src/orders.py": [("0b0b", 2)]},
    "69a": {"src/promo.py": [("68a", 3)]},
    "67a": {"src/orders.py": [("0b0b", 2)]},
    "73a": {"src/checkout.py": [("72a", 4)]},
    "71a": {"src/pickup.py": [("70a", 4)]},
    "74a": {"src/checkout.py": [("72a", 2), ("72b", 2)]},
    "62a": {"src/saved.py": [("61a", 6)]},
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

# ---- DD2 turns. Each turn: (seat, session, start, wake, message times, stop_reason, api_error, idle_line). end_at = last message. ----
def m3(start, end):
    """Three assistant messages: 2 min after the prompt, 5 min before the end, and the end."""
    return [start + (T(5, 0, 2) - T(5, 0)), end - (T(5, 0, 5) - T(5, 0)), end]


DD_TURNS = [
    # Ada (Build), session ada-dd1
    (A, "ada-dd1", T(8, 16, 25), "peer", [T(8, 16, 28), T(8, 16, 30), T(8, 17), T(8, 17, 20), T(8, 17, 40)], "end_turn", 0,
     "IDLE · [build] Ada: checked: In Review 0, Blocked 3, Ready 7, reviews 0 · nothing workable"),
    (A, "ada-dd1", T(8, 18, 18), "peer", m3(T(8, 18, 18), T(8, 18, 30)), "end_turn", 0, "IDLE · [build] Ada: queue empty"),
    (A, "ada-dd1", T(8, 18, 35), "peer", [T(8, 18, 37), T(8, 18, 40), T(8, 19), T(8, 19, 30), T(8, 20)], "end_turn", 0,
     "IDLE · [build] Ada: waiting on Bea for FIX-100 review"),
    (A, "ada-dd1", T(8, 20, 48), "scheduled", m3(T(8, 20, 48), T(8, 21)), "end_turn", 0, "IDLE · [build] Ada: rest"),
    (A, "ada-dd1", T(8, 22, 48), "human", m3(T(8, 22, 48), T(8, 23)), "end_turn", 0, "IDLE · [build] Ada: queue empty"),
    (A, "ada-dd1", T(8, 23, 50), "human", [T(8, 23, 52), T(9, 0, 0), T(9, 0, 10), T(9, 0, 30)], "end_turn", 0, ""),
    (A, "ada-dd1", T(9, 1, 48), "task_notification", m3(T(9, 1, 48), T(9, 2)), "end_turn", 0,
     "IDLE · [build] Ada: handed FIX-87 notes to Bea"),
    (A, "ada-dd1", T(9, 3, 33), "peer", [T(9, 3, 35), T(9, 3, 40), T(9, 4)], "end_turn", 0, ""),
    (A, "ada-dd1", T(9, 6, 10), "scheduled", [T(9, 6, 12), T(9, 6, 20), T(9, 6, 25)], "end_turn", 0, ""),   # after window end
    # Bea (Build 2), session bea-dd1
    (B, "bea-dd1", T(8, 16, 58), "human", [T(8, 17), T(8, 17, 5), T(8, 17, 10), T(8, 17, 15), T(8, 17, 20), T(8, 17, 25)], "end_turn", 0, ""),
    (B, "bea-dd1", T(8, 17, 38), "peer", m3(T(8, 17, 38), T(8, 17, 50)), "end_turn", 0, "[build-2] IDLE · queue empty"),
    (B, "bea-dd1", T(8, 18, 48), "peer", m3(T(8, 18, 48), T(8, 19)), "max_tokens", 0, "IDLE · [build-2] Bea: queue empty"),
    (B, "bea-dd1", T(8, 20, 18), "human", m3(T(8, 20, 18), T(8, 20, 30)), "end_turn", 0, "IDLE · [build-2] Bea: paused, usage limit"),
    (B, "bea-dd1", T(9, 0, 28), "peer", [T(9, 0, 30), T(9, 0, 32), T(9, 0, 35), T(9, 0, 40), T(9, 0, 45), T(9, 1)], "end_turn", 0,
     "IDLE · [build-2] Bea: checked: In Review 1, Blocked 2, Ready 6, reviews 0 · waiting on Olive for FIX-81 scope"),
    (B, "bea-dd1", T(9, 1, 5), "peer", [T(9, 1, 8), T(9, 1, 10), T(9, 1, 30), T(9, 2), T(9, 2, 40), T(9, 2, 45), T(9, 3)], "end_turn", 1, ""),
    # Ben (Docs), sessions ben-dd1 and ben-dd2
    (N, "ben-dd1", T(5, 13, 48), "scheduled", m3(T(5, 13, 48), T(5, 14)), "end_turn", 0, "IDLE · [docs] Ben: queue empty"),
    (N, "ben-dd1", T(6, 9, 48), "peer", m3(T(6, 9, 48), T(6, 10)), "end_turn", 0, "IDLE · [docs] Ben: queue empty"),
    (N, "ben-dd2", T(8, 12, 18), "scheduled", m3(T(8, 12, 18), T(8, 12, 30)), "end_turn", 0,
     "IDLE · [docs] Ben: checked: In Review 0, Blocked 0, Ready 3, reviews 0 · nothing workable"),
    (N, "ben-dd2", T(8, 12, 35), "peer", [T(8, 12, 37), T(8, 12, 40), T(8, 12, 50), T(8, 13, 5)], "end_turn", 0, ""),
    (N, "ben-dd2", T(8, 13, 55), "scheduled", [T(8, 13, 57), T(8, 14), T(8, 14, 10)], "end_turn", 0,
     "IDLE · [docs] Ben: waiting on Olive for FIX-96 sign-off"),
    (N, "ben-dd2", T(8, 15, 50), "peer", [T(8, 15, 52), T(8, 16), T(8, 16, 30), T(8, 17), T(8, 17, 30)], "end_turn", 0,
     "IDLE · [docs] Ben: queue empty"),
    # Cy (Ops), session cy-dd1
    (Y, "cy-dd1", T(6, 13, 38), "scheduled", m3(T(6, 13, 38), T(6, 13, 50)), "end_turn", 0, "IDLE · [ops] Cy: queue empty"),
    (Y, "cy-dd1", T(6, 14, 18), "host_synthetic", m3(T(6, 14, 18), T(6, 14, 30)), "end_turn", 0, "IDLE · [ops] Cy: meeting"),
    (Y, "cy-dd1", T(6, 15, 18), "peer", m3(T(6, 15, 18), T(6, 15, 30)), "end_turn", 0, "IDLE · [ops] Cy: rest until the meeting"),
    (Y, "cy-dd1", T(7, 9, 48), "", m3(T(7, 9, 48), T(7, 10)), "end_turn", 0, "IDLE · [ops] Cy: waiting on Olive for FIX-31 sign-off"),
    (Y, "cy-dd1", T(7, 12, 58), "scheduled", m3(T(7, 12, 58), T(7, 13, 10)), "end_turn", 0, "IDLE · [ops] Cy: queue empty"),
    (Y, "cy-dd1", T(7, 14, 48), "system", m3(T(7, 14, 48), T(7, 15)), "end_turn", 0, "IDLE · [ops] Cy: handed log rotation notes to Ben"),
]
for seat, session, start, wake, msgs, sr, err, idle in DD_TURNS:
    for at in msgs:
        one(seat, session, at, "")

# Background: a monitor subagent of Cy's writes a row every 10 minutes (at :05, :15, ...) through these spans, so no 30-minute
# all-seat silence touches a DD2 turn end, except the two planned gaps on D8: (21:00, 21:25) and (23:00, 23:45).
BG_SPANS = [(T(5, 13, 5), T(5, 15, 25)), (T(6, 9, 5), T(6, 16, 55)), (T(7, 9, 5), T(7, 16, 25)), (T(8, 10, 5), T(9, 4, 55))]
BG_SKIP = {T(8, 21, 5), T(8, 21, 15), T(8, 23, 5), T(8, 23, 15), T(8, 23, 25), T(8, 23, 35)}
for lo, hi in BG_SPANS:
    k = 0
    while lo + (T(5, 0, 10) - T(5, 0)) * k <= hi:
        at = lo + (T(5, 0, 10) - T(5, 0)) * k
        if at not in BG_SKIP:
            one(Y, "agent-ddwatch", at, "", kind="subagent", tools="Read")
        k += 1

with gzip.GzipFile(os.path.join(SNAP, "turns.csv.gz"), "wb", mtime=0) as g:
    tw = io.TextIOWrapper(g, encoding="utf-8", newline="")
    w = csv.writer(tw, lineterminator="\n")
    w.writerow(["at", "seat", "folder", "session", "kind", "model", "input", "output", "cache_create", "cache_read", "tools", "tool_errors", "issue_ids"])
    order = sorted(TURNS, key=lambda r: (FOLDER[r[0]], r[2] != "main", r[1], r[3]))
    for seat, session, kind, at, ids, (i, o, cc, cr), tools, err in order:
        w.writerow([lin(at), seat, FOLDER[seat], session, kind, "fixture-model", i, o, cc, cr, tools, err,
                    ";".join(sorted([x for x in ids.split(";") if x], key=num))])
    tw.flush(); tw.detach()


# ---------------- turn ends (v1.1 format, as snapshot.py do_turn_ends) ----------------
# Rows go out per folder (sorted), then session file (sorted), then turn number, as the extractor writes them.
# Only the DD2 sessions have turn rows. The base sessions' turns are not listed (see SCENARIOS_DD.md).
with gzip.GzipFile(os.path.join(SNAP, "turn_ends.csv.gz"), "wb", mtime=0) as g:
    tw = io.TextIOWrapper(g, encoding="utf-8", newline="")
    w = csv.writer(tw, lineterminator="\n")
    w.writerow(["seat", "folder", "session", "turn", "start_at", "wake", "end_at", "stop_reason", "api_error", "messages", "idle_line"])
    by_file = {}
    for t in DD_TURNS:
        by_file.setdefault((FOLDER[t[0]], t[1]), []).append(t)
    for (folder, session), turns in sorted(by_file.items()):
        for k, (seat, _s, start, wake, msgs, sr, err, idle) in enumerate(turns, 1):
            w.writerow([seat, folder, session, k, lin(start), wake, lin(msgs[-1]), sr, err, len(msgs), idle])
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
    f.write("# Unit profile: FIX (fixture, deep-dive variant)\n\n"
            "A fake unit for known-answer tests of METHOD.md v1.2 and the deep-dive SPEC.md (DD1 to DD3). Nothing here is real.\n\n"
            "- Lanes: Build (seats Ada and Bea), Docs (seat Ben), Ops (seat Cy).\n"
            "- Owner: Olive Owner. Agents usually post through the owner's account with a `[lane]` prefix.\n"
            "- Window: 2026-01-05 05:00Z to 2026-01-09 05:00Z. Snapshot as_of 2026-01-10 17:00Z. ET is UTC-5.\n"
            "- Rule change for C1 at 2026-01-07 12:00Z: IDLE lines must list counts and seats pull workable items first.\n"
            "- Standing issue: FIX-1 (listed). FIX-2 is a probable standing issue (53 comments, never done).\n"
            "- Deep-dive issues FIX-50 to FIX-105. Extractor 1.1 files: provenance.jsonl.gz and turn_ends.csv.gz.\n")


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
