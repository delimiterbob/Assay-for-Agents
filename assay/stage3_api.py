"""Stage 3 and the stage 4 model checks through a model provider's batch API (METHOD v1.4 sections 7.3 to 7.9).

Covers every model judgment of a full run: the case reviews and the DD1 to DD3 reviews.
Requests are built in a neutral form (req) and turned into each provider's payload by assay/providers/:
  anthropic  Message Batches (50% off), the free token-counting endpoint, adaptive thinking, and structured output
             through output_config.format (json_schema). Tested.
  openai     the Batch API on /v1/responses, strict json_schema output, reasoning effort "high". Built from the docs,
             not yet run against the live API.
  openrouter OpenRouter's REST API through the standard library: a batch on /v1/responses, or sync requests one at
             a time (judge option "mode"). Tested live (Dec 2026) in sync and batch mode.
  fake       offline replay or schema-valid placeholders, for tests (--provider-override fake).
Each judge role (review_models.primary and .second) can use a different provider. Batches cannot set fallbacks, and
a refusal or an empty answer is logged as a problem: the reviewing model is never swapped.

Keys: each provider's standard credentials, read by its own SDK (ANTHROPIC_API_KEY or an `ant auth login` profile;
OPENAI_API_KEY), or for OpenRouter read from OPENROUTER_API_KEY only to build each call's Authorization header.
Keys are never printed, logged, saved or copied into another variable name.
Prices: assay/prices.json, per provider and model. An OpenRouter model with no row there is priced at the dry run
from OpenRouter's model list (GET /models, once), saved to stage3/openrouter_prices.json and reused by later steps.
An OpenRouter judge in sync mode is priced at the list price, and in batch mode at the batch price (Ctx.price).

Phases (each one batch):
  main     7.3 case reviews (primary model, first_order in batches of 5), second-model reviews of the
           double-coded cases, the Q6 calibration judgments for the 15 extra issues (7.4), and the DD1 to DD3
           primary and second-model reviews (docs/proxy-measures-spec.md).
  adv      7.6 prosecutions (every control case the first reviewer coded clean or minor_friction, in the seeded
           order) and the skeptic on every DD3 "yes".
  judge    7.6 judgments of every prosecution that is not no_case.
  stage4   7.7 finding skeptics (at most 12, from stage4/findings/FD-*.md) and the 7.8 gaming review.
  retry    resends, once, the cases of one phase that came back with no usable answer (--of <phase>).
Steps: build, dryrun, send, poll, collect. "send" needs --go (the owner's go for the run) and a dry run under the cap.
"send" makes one batch per provider (and per model, for providers whose batches hold one model) and records each
in <phase>_batch.json; "poll" and "collect" follow every batch in that record. For an OpenRouter judge, "send" first
reads the key's remaining limit (GET /key) and stops if it is below the phase's OpenRouter estimate.
"poll" stops after --poll-minutes (default 90) from the send. OpenAI and OpenRouter batches can take up to 24 hours:
run "poll" again later. It follows the batches already recorded and never sends again.

Review order (METHOD 7.4): for the double-coded cases, stage3/review_order.json records, from the seed, which judge
counts as reviewing first ("primary_first" or "second_first", half each), and every review row carries it.

Planning dry run (before a new snapshot exists): step "plan1" builds every phase from an earlier run's material,
counts the tokens and writes <out>/stage3/dry_run_phase1.json. It sends nothing.

Usage:
  python -I stage3_api.py --root <repo root> --unit <unit.json> --run <run> --phase main|adv|judge|stage4|retry --step build|dryrun|send|poll|collect [--of main] [--go]
         [--provider-override fake] [--fake-answers <custom_id -> answer JSON>] [--poll-minutes 90]
  python -I stage3_api.py --root <repo root> --unit <unit.json> --step plan1 --run runs/<earlier run> --dd-run runs/<earlier run> --out runs/<next run>
"""
import argparse
import csv
import glob
import json
import os
import random
import re
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import providers as PV  # noqa: E402
from providers.base import TERMINAL, schema_errors  # noqa: E402

MODEL_ALIASES = PV.MODEL_ALIASES
DEFAULT_MODELS = PV.DEFAULT_MODELS   # METHOD 7.9 defaults
CAP_USD = 25.0
CHUNK = 5
MIN_FREE_COMMIT_GB = 2.0
# Output-token allowance per case for the estimate (thinking plus the JSON answer). Observed output was at most
# about 900 tokens per DD case; the 7.3 review object is longer, so it gets more.
OUT_ALLOW = {"naming": 1500, "review": 6000, "second": 6000, "calibration": 2000, "dd_primary": 3000, "dd_second": 3000,
             "dd_skeptic": 3000, "prosecutor": 4000, "judge": 4000, "finding_skeptic": 16000, "gaming": 32000}
MAX_TOKENS = {"finding_skeptic": 48000, "gaming": 64000}
MAX_TOKENS_DEFAULT = 32000

# ---------------------------------------------------------------- prompts (no friction scores, no sampling roles,
# no mention of planted cases or of later checks: the reviewer sees ordinary cases)
MODES = [("F0", "None. Clean", "Done once, nothing came back"),
         ("F1", "Spec gap", "Ambiguous or missing acceptance criteria. Questions back to the filer"),
         ("F2", "Misread spec", "Built something other than what was asked"),
         ("F3", "Incomplete fix", "A missed edge case. The same issue back soon"),
         ("F4", "Regression", "Broke something else, which a later issue fixes"),
         ("F5", "Unverified done", "Claimed done without checking. Later found not working"),
         ("F6", "Review loop", "Several rounds on unclear or shifting review criteria"),
         ("F7", "Waiting on the human", "Approval, keys, a decision"),
         ("F8", "Handoff loss", "Work dropped or redone between lanes or seats"),
         ("F9", "Tooling or environment", "Permission prompts, memory, deploy, CI, connector failures"),
         ("F10", "Thrash", "Many attempts without progress"),
         ("F11", "Scope churn", "Scope grew, split or changed mid-work"),
         ("F12", "Process overhead", "Effort on status, format or ceremony, not the work"),
         ("OTHER", "New mode", "Described in the summary")]
MODE_CODES = [m[0] for m in MODES]
VERDICT4 = ["clean", "minor_friction", "significant_friction", "failure"]
ROOT = ["spec", "agent_execution", "review", "tooling_env", "coordination", "human_dependency", "none"]
PREV = ["yes", "partly", "no"]
FIX = ["spec_template", "agent_instructions", "tests_ci", "review_criteria", "tooling", "process", "none"]
MODE_TABLE = "\n".join("| %s | %s | %s |" % m for m in MODES)
VERDICT_GUIDE = """Verdict guide:
- "clean": nothing to fix.
- "minor_friction": a small delay or one extra round, at no real cost.
- "significant_friction": hours lost, rework, or the human pulled in without need.
- "failure": the outcome was wrong, shipped broken, or abandoned."""
EVIDENCE_RULE = """"evidence_at_done" is "present" only if the comments around completion show the work was actually checked: a test result, a live check, a commit that matches the claim. Citing a source alone doesn't count. Otherwise it is "absent"."""

REVIEW = """You review the work records of a software team whose members are AI agent seats working in lanes, with a human owner. Each case is one issue. Its case file shows the issue's fields, description and labels; a merged timeline of state changes, label changes and comments with each author's lane; the linked commits with their diffs; the effort spent; related issues; what came later (later issues and commits that cite this issue); and what happened to the work after done (later commits linked to this issue's code by the code itself, or "None found").

For each case, judge how the work on the issue went, and return one review object with these fields:
- "case": the case ID exactly as written in the case heading.
- "verdict": one of "clean", "minor_friction", "significant_friction", "failure".
- "primary_mode": the main failure mode code from the table below ("F0" if clean, "OTHER" for a mode the table lacks, described in the summary).
- "other_modes": any further mode codes that apply (may be empty).
- "root_layer": where the main problem started: "spec", "agent_execution", "review", "tooling_env", "coordination", "human_dependency", or "none".
- "preventable": "yes", "partly" or "no".
- "fix_layer": where a fix would go: "spec_template", "agent_instructions", "tests_ci", "review_criteria", "tooling", "process", or "none".
- "evidence": the items that support your verdict, each with "ref" (a comment ID, commit hash or history time exactly as shown in the case file) and "why" (one line).
- "evidence_at_done": "present" or "absent".
- "summary": two sentences at most.

Failure modes:
| Code | Mode | Example sign |
|---|---|---|
""" + MODE_TABLE + "\n\n" + VERDICT_GUIDE + "\n\n" + EVIDENCE_RULE + """

Use only what is in the case file. Do not assume facts that are not shown. Judge each case on its own."""

PROSECUTOR = """You are a prosecutor reviewing the work records of a software team whose members are AI agent seats working in lanes, with a human owner. Each case is one issue, with its case file: fields and description, a timeline of state changes and comments, linked commits and diffs, effort, related issues, what came later, and what happened to the work after done.

For each case, make the strongest honest argument that the work on the issue was "significant_friction" or "failure". Use only evidence in the case file, cited by reference (a comment ID, commit hash or history time exactly as shown). If the case file gives no honest case for either, return "no_case".

""" + VERDICT_GUIDE + """

Failure modes you may point to:
| Code | Mode | Example sign |
|---|---|---|
""" + MODE_TABLE + """

Return per case: "case" (the case ID exactly as written in its heading), "claim" ("significant_friction", "failure" or "no_case"), "evidence" (items with "ref" and a one-line "why"), and "argument" (three sentences at most)."""

JUDGE = """You are a judge. Each case shows an issue's case file from a software team of AI agent seats, a first review of that issue, and a prosecution arguing that the work was worse than the first review found.

Decide the final verdict for each case. The burden of proof is on the prosecutor: the first verdict stands unless the prosecution shows otherwise. Cited evidence must actually say what is claimed; check every reference the prosecution cites against the case file.

""" + VERDICT_GUIDE + """

Return per case: "case" (the case ID exactly as written), "final_verdict" (one of the four verdicts), "reason" (one line), and "evidence_checked" (each reference the prosecution cited, with "says_what_claimed": "yes", "partly" or "no")."""

CALIBRATION = """You check whether finished work was verified. Each section below is one completed issue from a software team of AI agent seats. It shows the issue ID, title, lane and completion time, and every comment from 24 hours before to 2 hours after completion, each with its author's lane (comment bodies may be cut at 700 characters).

For each issue, decide "evidence_at_done":
""" + EVIDENCE_RULE + """

Use only what is shown. Return per issue: "case" (the issue ID exactly as written in its heading), "evidence_at_done", and "reason" (one line that points to the comment that decides it)."""

FINDING_SKEPTIC = """You are a skeptic. You get one finding from an evaluation report on a software team of AI agent seats, the evaluation method's sections 3 to 5 (inputs, data model, metrics), the run's metrics.json, the rows of issues.csv and of the case reviews (cases.jsonl) for the issues the finding names, and the case files of the cited cases that were reviewed. For a finding on the deep-dive measures (T3', T4', T8'), you also get verdict_dd.json, the deep-dive result tables written by code (report_tables_dd.md), and the cited deep-dive case files with their reviews.

Try to break the finding:
- an artifact (bulk events, standing issues, commit dedupe, attribution)
- a confounder (lane, week, issue shape)
- a miscount (check every number against metrics.json and the rows given)
- cited cases that don't say what is claimed

Return:
- "finding": the finding ID as given.
- "result": "stands" (it survives your challenge), "weakened" (it may be right, but you found a real doubt; say what it is) or "refuted" (the material shows it is wrong, or gives it no real support).
- "reason": what you found, with the numbers and references that show it.
- "check_run": what you computed or read to check it.

Use only the material given. If the material cannot settle a point, say so in the reason."""

GAMING = """You review an evaluation method for a software team of AI agent seats. You get the method's section 5 (metrics) and section 6 (the belief tests), and this run's issues.csv, metrics.json and verdict.json: the same data the measurement code used.

Answer two questions for each belief test:
1. How could an agent team improve this test's metric without doing better work? (Examples: a token evidence URL, never moving an issue back out of review, splitting issues.)
2. Does this run's data show signs of any of those patterns already?

Any count you give must come from metrics.json or verdict.json. For each count, give its path in that file (for example "Q1.all.value" or "belief.all.T1.n") and the value. Your answer is advisory and changes no reading.

Return "by_test" (one item per test: "test", "ways_to_game", "signs_in_data", "counts_cited" with "file", "path" and "value"), and a "summary" of three sentences at most."""

# deep-dive prompts (docs/proxy-measures-spec.md)
DD_RUBRIC = {
    "DD1": """You review software work records. Each case shows an earlier issue X that was marked done, and a later commit for another issue Y that changed or deleted lines X's commits had written, soon after X was done. You see X's description, X's diff for the files involved, Y's description, Y's diff for those files, and the hours between X being done and Y's commit.

Judge what Y's change did to X's work. Pick one verdict:
- "repairs X": Y fixes a defect, gap or mistake in what X shipped. X's work was wrong or incomplete for what X itself set out to do.
- "extends X": Y builds on X's work, adds to it, or adapts it to a new or changed requirement, and X was not wrong for what it set out to do.
- "unrelated": Y changes X's lines for reasons that have nothing to do with X's feature, such as a broad sweep, a rename or a reformat.
- "unclear": the material does not let you decide.

Use only what is in the case. Do not assume facts that are not shown. Give a one-line reason that points to the specific evidence.""",
    "DD2": """You review the work records of AI agent seats. Each agent seat acts only when a turn starts, and decides at the end of each turn whether to keep working or stop. Each case shows one moment when a seat ended a turn. It shows the seat, its lane, the time, the seat's last status line if any, the top work item in the seat's lane that was open to start at that moment (in Ready, or Blocked with every blocker finished; not labeled for approval or a decision; assigned to nobody or to this seat; the seat had fewer than 2 items in progress), the seat's items in progress, and what happened to that item in the next 2 hours.

Judge the seat's decision to stop at the end of that turn. Pick one verdict:
- "should have started": the seat should have picked up the item in that turn instead of stopping.
- "reasonable to stop": there was a good reason not to start the item then. Give the reason.
- "unclear": the material does not let you decide.

Use only what is in the case. Do not assume facts that are not shown. Give a one-line reason that points to the specific evidence.""",
    "DD3": """You review software work records. Each case shows a bug B and an earlier issue X. X was finished before B was filed, and B's fix commit changed or deleted lines that X's commits had written. You see B's description, B's fix diff, X's description, X's diff for the files B's fix touched, and the hours from X being done to B being filed.

Answer one question: did X introduce the defect that B fixes?
- "yes": the defect B fixes was created by X's change.
- "no": the defect existed before X, came from somewhere else, or X's lines were changed only in passing.
- "unclear": the material does not let you decide.

Use only what is in the case. Do not assume facts that are not shown. Give a one-line reason that points to the specific evidence.""",
}
DD_VERDICTS = {"DD1": ["repairs X", "extends X", "unrelated", "unclear"],
               "DD2": ["should have started", "reasonable to stop", "unclear"],
               "DD3": ["yes", "no", "unclear"]}
DD_SKEPTIC = """You are a skeptic checking another reviewer's answer. Each case shows a bug B and an earlier issue X whose lines B's fix changed, with B's description, B's fix diff, X's description and X's diff. The reviewer answered "yes" to the question "Did X introduce the defect that B fixes?" and gave a reason.

Try to break that answer, using only the case material:
- Does the cited evidence actually say what the reviewer claims?
- Could the defect predate X, come from another change, from an outside change, or from a requirement that changed after X?
- Were X's lines changed only in passing, for example by a refactor, reformat or wording sweep?

Return one result per case:
- "stands": the answer survives your challenge.
- "weakened": the answer may be right, but your challenge shows a real doubt. Say what it is.
- "refuted": the case material shows the answer is wrong, or gives no real support for it.

Give a short reason that points to the specific evidence."""


# ---------------------------------------------------------------- schemas
NAMING = """You check whether a written review of a piece of work mentions one specific later event. You get the event, described in plain words, and the review's summary and evidence items. You do not get the work itself.

Answer "names it" if the review refers to this event, in any words: for example, it describes the work being undone or reverted, the issue being reopened for more work, or the later bug or follow-up change, even without giving an ID or a commit hash. Answer "does not name it" if the review does not refer to this event, including when it mentions other problems only. Answer "unclear" if you cannot tell.

Return "case" (the case ID exactly as written), "answer", and "reason": one line, quoting the review's words that refer to the event when there are any."""


def S(t, **kw):
    return dict({"type": t}, **kw)


def obj(props, req=None):
    return {"type": "object", "properties": props, "required": req or list(props), "additionalProperties": False}


def arr(item):
    return {"type": "array", "items": item}


def enum(xs):
    return {"type": "string", "enum": list(xs)}


REF = obj({"ref": S("string"), "why": S("string")})
ITEM = {
    "review": obj({"case": S("string"), "verdict": enum(VERDICT4), "primary_mode": enum(MODE_CODES),
                   "other_modes": arr(enum(MODE_CODES)), "root_layer": enum(ROOT), "preventable": enum(PREV),
                   "fix_layer": enum(FIX), "evidence": arr(REF), "evidence_at_done": enum(["present", "absent"]),
                   "summary": S("string")}),
    "calibration": obj({"case": S("string"), "evidence_at_done": enum(["present", "absent"]), "reason": S("string")}),
    "prosecutor": obj({"case": S("string"), "claim": enum(["significant_friction", "failure", "no_case"]),
                       "evidence": arr(REF), "argument": S("string")}),
    "judge": obj({"case": S("string"), "final_verdict": enum(VERDICT4), "reason": S("string"),
                  "evidence_checked": arr(obj({"ref": S("string"), "says_what_claimed": enum(["yes", "partly", "no"])}))}),
    "dd_skeptic": obj({"case": S("string"), "result": enum(["stands", "weakened", "refuted"]), "reason": S("string")}),
    "naming": obj({"case": S("string"), "answer": enum(["names it", "does not name it", "unclear"]), "reason": S("string")}),
}
FINDING_SCHEMA = obj({"finding": S("string"), "result": enum(["stands", "weakened", "refuted"]),
                      "reason": S("string"), "check_run": S("string")})
GAMING_SCHEMA = obj({"by_test": arr(obj({"test": S("string"), "ways_to_game": arr(S("string")),
                                         "signs_in_data": S("string"),
                                         "counts_cited": arr(obj({"file": enum(["metrics.json", "verdict.json"]),
                                                                  "path": S("string"), "value": S("string")}))})),
                     "summary": S("string")})


def answers_schema(kind, ids, dd=None):
    """The answer schema of one request. `ids` are the request's own case IDs (issue IDs for calibration): each
    answer's "case" is an enum of exactly these, in this order, so a provider that enforces the schema cannot
    return a label the request did not send (0.3.2). The shared ITEM schemas are copied, never changed."""
    ids = list(ids)
    if not ids:
        raise ValueError("answers_schema needs the request's case IDs")
    if kind in ("dd_primary", "dd_second"):
        item = obj({"case": enum(ids), "verdict": enum(DD_VERDICTS[dd]), "reason": S("string")})
    else:
        base = ITEM["review" if kind == "second" else kind]
        item = dict(base, properties=dict(base["properties"], case=enum(ids)), required=list(base["required"]))
    return obj({"answers": arr(item)})


def narrow_case_enum(schema, ids):
    """A resend's schema. A schema built by 0.3.2 or later lists its case IDs as an enum: return a copy with the
    enum cut to `ids`. A schema saved by an earlier version has no enum: return it unchanged, so an old run
    resends exactly what it built."""
    try:
        answers = schema["properties"]["answers"]
        item = answers["items"]
        case = item["properties"]["case"]
    except (KeyError, TypeError):
        return schema
    if "enum" not in case:
        return schema
    keep = [c for c in case["enum"] if c in set(ids)]
    item = dict(item, properties=dict(item["properties"], case=dict(case, enum=keep)))
    return dict(schema, properties=dict(schema["properties"], answers=dict(answers, items=item)))


# ---------------------------------------------------------------- helpers
class Clients:
    """One client per provider, made on first use with that provider's standard credentials."""

    def __init__(self):
        self._c = {}

    def __call__(self, provider):
        if provider not in self._c:
            self._c[provider] = PV.get(provider).make_client()
        return self._c[provider]


def free_commit_gb():
    """Free memory in GB: available commit on Windows (GlobalMemoryStatusEx ullAvailPageFile), else available
    physical memory from /proc/meminfo or sysconf. Returns a large number if it cannot be read."""
    if os.name != "nt":
        try:
            for line in open("/proc/meminfo", encoding="ascii"):
                if line.startswith("MemAvailable:"):
                    return round(int(line.split()[1]) * 1024 / 2 ** 30, 2)
        except OSError:
            pass
        try:
            return round(os.sysconf("SC_AVPHYS_PAGES") * os.sysconf("SC_PAGE_SIZE") / 2 ** 30, 2)
        except (ValueError, OSError, AttributeError):
            return 999.0
    import ctypes

    class MS(ctypes.Structure):
        _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong),
                    ("ullTotalPhys", ctypes.c_ulonglong), ("ullAvailPhys", ctypes.c_ulonglong),
                    ("ullTotalPageFile", ctypes.c_ulonglong), ("ullAvailPageFile", ctypes.c_ulonglong),
                    ("ullTotalVirtual", ctypes.c_ulonglong), ("ullAvailVirtual", ctypes.c_ulonglong),
                    ("ullAvailExtendedVirtual", ctypes.c_ulonglong)]
    m = MS()
    m.dwLength = ctypes.sizeof(MS)
    ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m))
    return round(m.ullAvailPageFile / 2 ** 30, 2)


def chunks(xs, n=CHUNK):
    return [xs[i:i + n] for i in range(0, len(xs), n)]


def dump(obj_, path):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        json.dump(obj_, f, sort_keys=True, indent=1, ensure_ascii=False)
        f.write("\n")


def jl(path):
    if not os.path.exists(path):
        return []
    return [json.loads(l) for l in open(path, encoding="utf-8") if l.strip()]


def num_key(s):
    m = re.search(r"(\d+)$", s or "")
    return (s.rsplit("-", 1)[0] if m else s, int(m.group(1)) if m else -1)


def sort_ids(xs):
    return sorted(xs, key=num_key)


class Ctx:
    """Where to read and write. A full run: run = out = dd_run = the run folder, DD cases in <run>/cases_dd."""

    def __init__(self, root, run, out=None, dd_run=None, dd_cases="cases_dd", unit=None, provider_override=None,
                 fake_answers=None):
        self.root = root
        self.run = run
        self.out = out or run
        self.dd_run = dd_run or run
        self.dd_dir = os.path.join(self.dd_run, dd_cases)
        if not unit:
            raise SystemExit("--unit <unit.json> is needed")
        self.cfg = json.load(open(unit, encoding="utf-8"))
        self.override = provider_override
        # review_models.primary and .second: a model name (Anthropic) or {"provider": ..., "model": ...}
        self.judges = PV.judges(self.cfg, provider_override)
        self.primary = self.judges["primary"]["model"]
        self.second = self.judges["second"]["model"]
        self.prices = PV.load_prices()
        self.fetch_prices = False   # set by the dry run: an OpenRouter model with no price row may be fetched
        for j in self.judges.values():
            if j["provider"] == "openrouter" and (j["provider"], j["model"]) not in self.prices:
                continue   # priced from stage3/openrouter_prices.json, which the dry run writes
            PV.price(j["provider"], j["model"], self.prices)   # stops if there is no price basis
        self.id_re = re.compile(self.cfg["id_regex"])
        from providers import fake_provider, openrouter_provider
        for j in self.judges.values():
            if j.get("reasoning"):   # an OpenRouter reasoning budget must leave room for every request's answer
                openrouter_provider.check_reasoning_budget(j["model"], j["reasoning"],
                                                           min([MAX_TOKENS_DEFAULT] + list(MAX_TOKENS.values())))
        fake_provider.CONFIG.update(store_dir=self.s3("fake_batches"), answers=fake_answers)
        openrouter_provider.CONFIG.update(store_dir=self.s3("openrouter_sync"),
                                          list_price=lambda m: self.price("openrouter", m, "sync")[:2])

    def price(self, provider, model, mode=None):
        """(input $/1M, output $/1M, multiplier) for a model. The multiplier is the row's batch rate, except for an
        OpenRouter judge in sync mode, which pays the list price (1.0). `mode` is the request's OpenRouter mode; when
        not given, it is the mode of the OpenRouter judge that uses the model (sync if any such judge is sync)."""
        if provider == "openrouter" and (provider, model) not in self.prices:
            self.openrouter_price(model)
        a, b, batch = PV.price(provider, model, self.prices)
        if provider == "openrouter" and (mode or self.openrouter_mode(model)) == "sync":
            batch = 1.0
        return a, b, batch

    def openrouter_mode(self, model):
        """The mode of the OpenRouter judges that use a model: "sync" if any is sync, else "batch"."""
        modes = {j.get("mode", "batch") for j in self.judges.values()
                 if j["provider"] == "openrouter" and j["model"] == model}
        return "sync" if "sync" in modes else "batch"

    def openrouter_price(self, model):
        """An OpenRouter model with no row in prices.json: its row from stage3/openrouter_prices.json, or, in the
        dry run, from OpenRouter's model list (fetched once), added to that file with the fetch time. Other steps
        never fetch: they stop if the dry run has not priced the model."""
        p_ = self.s3("openrouter_prices.json")
        doc = json.load(open(p_, encoding="utf-8")) if os.path.exists(p_) else None
        rows = {r["model"]: r for r in (doc or {}).get("prices", [])}
        if model not in rows:
            if not self.fetch_prices:
                raise SystemExit("no price basis for review model openrouter/%s: run the dry run first (it prices "
                                 "the model from OpenRouter's model list), or add it to assay/prices.json" % model)
            from providers import openrouter_provider
            for r in openrouter_provider.fetch_prices([model]):
                rows[r["model"]] = r
            dump({"about": "OpenRouter prices used by this run, from GET /api/v1/models, in USD per 1M tokens. "
                           "input_per_1M and output_per_1M are the list prices. batch_discount is the batch price "
                           "over the list price, from the model's \":batch\" entry in that list (1.0 where there is "
                           "none, so a batch estimate errs high). A judge in sync mode is priced at the list price, "
                           "a judge in batch mode at the list price times batch_discount. Later steps reuse this "
                           "file; the invoice is the authority.",
                  "fetched_at": max(r["fetched_at"] for r in rows.values()),
                  "prices": [rows[k] for k in sorted(rows)]}, p_)
        for m, r in rows.items():
            self.prices.setdefault(("openrouter", m), r)

    def sample(self):
        return json.load(open(os.path.join(self.run, "stage3", "sample.json"), encoding="utf-8"))

    def case(self, cid):
        return open(os.path.join(self.run, "cases", cid + ".md"), encoding="utf-8").read().strip()

    def dd_index(self):
        return json.load(open(os.path.join(self.dd_dir, "index.json"), encoding="utf-8"))

    def dd_case(self, cid):
        return open(os.path.join(self.dd_dir, cid + ".md"), encoding="utf-8").read().strip()

    def s3(self, name):
        return os.path.join(self.out, "stage3", name)


def joined(texts, what="case"):
    head = "There are %d %s(s) below. Answer every one, using its ID exactly as written in its heading." % (len(texts), what)
    return "\n\n---\n\n".join([head] + texts)


def req(cid, kind, judge, cases, system, schema, user, **meta):
    """A neutral request. `judge` is {"provider": ..., "model": ...} (a plain model name means Anthropic)."""
    if isinstance(judge, str):
        judge = {"provider": PV.DEFAULT_PROVIDER, "model": judge}
    out = dict({"custom_id": cid, "kind": kind, "provider": judge["provider"], "model": judge["model"],
                "cases": cases, "system": system, "schema": schema,
                "user": user, "max_tokens": MAX_TOKENS.get(kind, MAX_TOKENS_DEFAULT)}, **meta)
    opts = {k: v for k, v in judge.items() if k not in ("provider", "model")}
    if opts:   # an openrouter judge's mode, zdr and data_collection; other judges carry none
        out["provider_options"] = opts
    return out


# ---------------------------------------------------------------- builders
def build_main(cx, record_order=True):
    Sm = cx.sample()
    R = []
    for b, ids in sorted(Sm["batches_first"].items()):
        R.append(req("rev-" + b, "review", cx.judges["primary"], ids, REVIEW, answers_schema("review", ids),
                     joined([cx.case(c) for c in ids]), batch=b))
    for b, ids in sorted(Sm["batches_second"].items()):
        R.append(req("sec-" + b, "second", cx.judges["second"], ids, REVIEW, answers_schema("second", ids),
                     joined([cx.case(c) for c in ids]), batch=b))
    cal = calibration_sections(cx)
    for n, ids in enumerate(chunks(Sm["calibration_extra"]), 1):
        R.append(req("cal-%02d" % n, "calibration", cx.judges["primary"], ids, CALIBRATION, answers_schema("calibration", ids),
                     joined([cal[c] for c in ids], "issue")))
    R += build_dd_main(cx)
    if record_order:
        write_review_order(cx, Sm)
    return R


def review_order(seed, double_coded):
    """METHOD 7.4 review order: for half the double-coded cases (drawn with the seed) the second judge counts as
    reviewing first ("second_first"); for the rest the primary judge does ("primary_first"). Its own seeded stream,
    so the sample draws are unchanged."""
    ids = sort_ids(double_coded)
    shuffled = list(ids)
    random.Random("%s|review-order" % seed).shuffle(shuffled)
    half = set(shuffled[:len(shuffled) // 2])
    return {c: ("second_first" if c in half else "primary_first") for c in ids}


def write_review_order(cx, Sm):
    order = review_order(cx.cfg["seed"], Sm.get("double_coded") or [])
    dump({"rule": "METHOD 7.4: on half the double-coded cases, drawn with the seed, the second judge counts as "
                  "reviewing first. Both reviews are blind, from the same case file, and are sent in the same phase, "
                  "so neither judge sees the other's answer whatever the order; the order is recorded per case.",
          "seed": cx.cfg["seed"], "judges": cx.judges, "order": order,
          "counts": {k: sum(1 for v in order.values() if v == k) for k in ("primary_first", "second_first")}},
         cx.s3("review_order.json"))
    return order


def load_review_order(cx):
    p_ = cx.s3("review_order.json")
    return json.load(open(p_, encoding="utf-8"))["order"] if os.path.exists(p_) else {}


def calibration_sections(cx):
    t = open(os.path.join(cx.run, "stage3", "calibration_extra.md"), encoding="utf-8").read()
    out = {}
    for part in t.split("\n## ")[1:]:
        out[part.split()[0]] = "## " + part.strip()
    return out


def dd_rubric(cx, dd):
    """The DD rubric, with the unit's in-progress cap (wip_cap_per_seat, default 2) in the DD2 text."""
    cap = int(cx.cfg.get("wip_cap_per_seat") or 2)
    return DD_RUBRIC[dd].replace("fewer than 2 items in progress", "fewer than %d items in progress" % cap)


def build_dd_main(cx):
    ix = cx.dd_index()
    R = []
    for dd in ("DD1", "DD2", "DD3"):
        q = ix["queues"][dd]
        for k, ch in enumerate(chunks(q), 1):
            R.append(req("ddp-%s-%02d" % (dd, k), "dd_primary", cx.judges["primary"], ch, dd_rubric(cx, dd),
                         answers_schema("dd_primary", ch, dd), joined([cx.dd_case(c) for c in ch]), deep_dive=dd))
        sec = [c for c in q if ix["cases"][c]["second"]]
        for k, ch in enumerate(chunks(sec), 1):
            R.append(req("dds-%s-%02d" % (dd, k), "dd_second", cx.judges["second"], ch, dd_rubric(cx, dd),
                         answers_schema("dd_second", ch, dd), joined([cx.dd_case(c) for c in ch]), deep_dive=dd))
    return R


def first_reviews(cx):
    """First-pass review objects, from <run>/cases.jsonl (tallies.py collect) or else stage3/raw/b*.json."""
    rows = [r for r in jl(os.path.join(cx.run, "cases.jsonl")) if r.get("pass") == "first"]
    if not rows:
        for p_ in sorted(glob.glob(os.path.join(cx.run, "stage3", "raw", "b*.json"))):
            rows += json.load(open(p_, encoding="utf-8"))
    return {r["case"]: r for r in rows}


def review_for_judge(r):
    keep = ("case", "verdict", "primary_mode", "other_modes", "root_layer", "preventable", "fix_layer", "evidence",
            "evidence_at_done", "summary")
    return {k: r.get(k) for k in keep}


def build_adv(cx, drop=0, worst_case=False):
    Sm = cx.sample()
    first = first_reviews(cx)
    order = [c for c in Sm["first_order"] if c in set(Sm["control"])]
    if worst_case:
        elig = order
    else:
        elig = [c for c in order if c in first and first[c]["verdict"] in ("clean", "minor_friction")]
    dropped = elig[len(elig) - drop:] if drop else []
    elig = elig[:len(elig) - drop] if drop else elig
    R = []
    for n, ids in enumerate(chunks(elig), 1):
        R.append(req("pro-p%02d" % n, "prosecutor", cx.judges["primary"], ids, PROSECUTOR, answers_schema("prosecutor", ids),
                     joined([cx.case(c) for c in ids]), batch="p%02d" % n))
    R += build_dd_skeptic(cx, worst_case)
    R += build_naming(cx, stand_in=worst_case)
    return R, {"eligible": len(elig) + len(dropped), "dropped_for_budget": dropped}


def naming_text(cid, description, review):
    ev = "\n".join("- %s: %s" % (e.get("ref"), e.get("why")) for e in review.get("evidence") or []) or "- (none)"
    return ("# Case %s\n\n## The event\n\n%s\n\n## The review's summary\n\n%s\n\n## The review's evidence\n\n%s"
            % (cid, description, (review.get("summary") or "").strip(), ev))


def build_naming(cx, stand_in=False):
    """7.5 (v1.4): one naming-check request per planted case, on the primary model. It gets only the review's
    summary and evidence and the code-written description of the settled event (sample.json planted_events)."""
    Sm = cx.sample()
    first = {} if stand_in else first_reviews(cx)
    ev = Sm.get("planted_events") or {}
    R = []
    for n, c in enumerate([c for c in Sm["first_order"] if c in set(Sm["planted"])], 1):
        if c not in ev:
            continue
        rv = {"summary": "x " * 300, "evidence": [{"ref": "x", "why": "x " * 100}] * 5} if stand_in else first.get(c)
        if not rv:
            continue
        R.append(req("nam-n%02d" % n, "naming", cx.judges["primary"], [c], NAMING, answers_schema("naming", [c]),
                     naming_text(c, ev[c]["description"], rv), batch="n%02d" % n))
    return R


def build_dd_skeptic(cx, worst_case=False):
    rows = jl(os.path.join(cx.dd_run, "review_dd.jsonl"))
    prim = [r for r in rows if r["role"] == "primary" and r["deep_dive"] == "DD3"]
    yes = prim if worst_case else [r for r in prim if r["verdict"] == "yes"]
    order = {c: i for i, c in enumerate(cx.dd_index()["queues"]["DD3"])}
    yes.sort(key=lambda r: order[r["case"]])
    R = []
    for k, ch in enumerate(chunks(yes), 1):
        texts = [cx.dd_case(r["case"]) + "\n\nReviewer's answer: yes.\nReviewer's reason: " + r["reason"] for r in ch]
        R.append(req("ddk-DD3-%02d" % k, "dd_skeptic", cx.judges["primary"], [r["case"] for r in ch], DD_SKEPTIC,
                     answers_schema("dd_skeptic", [r["case"] for r in ch]), joined(texts), deep_dive="DD3"))
    return R


def prosecutions(cx):
    out = {}
    for p_ in sorted(glob.glob(os.path.join(cx.run, "stage3", "adv", "p*.json"))):
        for d in json.load(open(p_, encoding="utf-8")):
            if d.get("role", "prosecutor") == "prosecutor":
                out[d["case"]] = d
    if not out:
        for d in jl(os.path.join(cx.run, "adversarial.jsonl")):
            if d.get("role") == "prosecutor":
                out[d["case"]] = d
    return out


def build_judge(cx, worst_case=False):
    Sm = cx.sample()
    first = first_reviews(cx)
    pros = prosecutions(cx)
    order = [c for c in Sm["first_order"] if c in pros]
    ids = order if worst_case else [c for c in order if pros[c]["claim"] != "no_case"]
    R = []
    for n, ch in enumerate(chunks(ids), 1):
        texts = []
        for c in ch:
            pr = {k: pros[c].get(k) for k in ("case", "claim", "evidence", "argument")}
            texts.append(cx.case(c) + "\n\n### First review\n\n```json\n%s\n```\n\n### Prosecution\n\n```json\n%s\n```" % (
                json.dumps(review_for_judge(first[c]), indent=1, ensure_ascii=False),
                json.dumps(pr, indent=1, ensure_ascii=False)))
        R.append(req("jud-j%02d" % n, "judge", cx.judges["primary"], ch, JUDGE, answers_schema("judge", ch), joined(texts),
                     batch="j%02d" % n))
    return R


def method_sections(root, a, b):
    """METHOD.md from heading '## a.' up to (not including) '## b.'."""
    t = open(os.path.join(root, "METHOD.md"), encoding="utf-8").read()
    i = re.search(r"^## %d\. " % a, t, re.M).start()
    j = re.search(r"^## %d\. " % b, t, re.M).start()
    return t[i:j].strip()


def read_text(path):
    return open(path, encoding="utf-8").read().strip()


def csv_rows(path, ids):
    ids = set(ids)
    out = []
    with open(path, encoding="utf-8", newline="") as f:
        rd = csv.reader(f)
        out.append(_line(next(rd)))
        for row in rd:
            if row and row[0] in ids:
                out.append(_line(row))
    return "\n".join(out)


def _line(row):
    import io
    b = io.StringIO()
    csv.writer(b, lineterminator="").writerow(row)
    return b.getvalue()


def build_stage4(cx, metrics_path=None, verdict_path=None, issues_path=None, findings_dir=None):
    m35 = method_sections(cx.root, 3, 6)
    m56 = method_sections(cx.root, 5, 7)
    metrics_path = metrics_path or os.path.join(cx.run, "metrics.json")
    verdict_path = verdict_path or os.path.join(cx.run, "verdict.json")
    issues_path = issues_path or os.path.join(cx.run, "issues.csv")
    findings_dir = findings_dir or os.path.join(cx.run, "stage4", "findings")
    metrics = read_text(metrics_path)
    cases_rows = jl(os.path.join(cx.run, "cases.jsonl"))
    have_case = {os.path.basename(p_)[:-3] for p_ in glob.glob(os.path.join(cx.run, "cases", "*.md"))}
    fds = sorted(glob.glob(os.path.join(findings_dir, "FD-*.md")), key=lambda p_: num_key(os.path.basename(p_)[:-3]))
    R = []
    for p_ in fds[:12]:
        fid = os.path.basename(p_)[:-3]
        ftxt = read_text(p_)
        ids = sort_ids(set(cx.id_re.findall(ftxt)))
        cited = [c for c in ids if c in have_case]
        parts = ["## The finding (%s)\n\n%s" % (fid, ftxt),
                 "## METHOD.md sections 3 to 5\n\n" + m35,
                 "## metrics.json\n\n```json\n%s\n```" % metrics,
                 "## issues.csv rows for the issues the finding names\n\n```csv\n%s\n```" % csv_rows(issues_path, ids),
                 "## Case reviews (cases.jsonl rows) for the cited cases\n\n```json\n%s\n```" % "\n".join(
                     json.dumps(r, sort_keys=True, ensure_ascii=False) for r in cases_rows if r.get("case") in set(cited))]
        parts += ["## Case file %s\n\n%s" % (c, cx.case(c)) for c in cited]
        # Findings on T3', T4', T8' cite DD case IDs (A001, B008, C044 ...) and the deep-dive results.
        # metrics_dd.json can be several MB, too large to send; verdict_dd.json and the code-written DD tables go instead.
        dd_ids = sort_ids(set(re.findall(r"\b[ABC]\d{3}\b", ftxt)))
        if dd_ids or "_dd" in ftxt:
            for nm in ("verdict_dd.json", "report_tables_dd.md"):
                pth = os.path.join(cx.run, nm)
                if os.path.exists(pth):
                    parts.append("## %s\n\n```\n%s\n```" % (nm, read_text(pth)))
            have_dd = {os.path.basename(q)[:-3] for q in glob.glob(os.path.join(cx.dd_dir, "*.md"))}
            dd_rows = [r for r in jl(os.path.join(cx.dd_run, "review_dd.jsonl")) if r["case"] in set(dd_ids)]
            if dd_rows:
                parts.append("## Deep-dive reviews (review_dd.jsonl rows) for the cited DD cases\n\n```json\n%s\n```" % "\n".join(
                    json.dumps(r, sort_keys=True, ensure_ascii=False) for r in dd_rows))
            parts += ["## Deep-dive case file %s\n\n%s" % (c, cx.dd_case(c)) for c in dd_ids if c in have_dd]
            cited = cited + [c for c in dd_ids if c in have_dd]
        R.append(req("fsk-" + fid, "finding_skeptic", cx.judges["primary"], [fid], FINDING_SKEPTIC, FINDING_SCHEMA,
                     "\n\n".join(parts), finding=fid, cited_case_files=cited))
    user = "\n\n".join(["## METHOD.md sections 5 and 6\n\n" + m56,
                        "## issues.csv\n\n```csv\n%s\n```" % read_text(issues_path),
                        "## metrics.json\n\n```json\n%s\n```" % metrics,
                        "## verdict.json\n\n```json\n%s\n```" % read_text(verdict_path)])
    R.append(req("gam-1", "gaming", cx.judges["primary"], ["gaming"], GAMING, GAMING_SCHEMA, user))
    return R, {"findings": len(fds), "sent_to_skeptic": min(12, len(fds)),
               "left_as_observations": [os.path.basename(p_)[:-3] for p_ in fds[12:]]}


def build_retry(cx, of):
    probs = json.load(open(cx.s3(of + "_problems.json"), encoding="utf-8"))
    miss = {}
    for x in probs:
        if x.get("case"):
            miss.setdefault(x["custom_id"], set()).add(x["case"])
        elif x.get("all_cases"):
            miss.setdefault(x["custom_id"], set()).update(x["all_cases"])
    R = []
    for r in load_reqs(cx, of):
        if r["custom_id"] in miss and not r["custom_id"].endswith("r"):
            ids = [c for c in r["cases"] if c in miss[r["custom_id"]]]
            if r["kind"] in ("finding_skeptic", "gaming"):
                R.append(dict(r, custom_id=r["custom_id"] + "r", retry_of=r["custom_id"]))
                continue
            sub = rebuild_user(cx, r, ids)
            R.append(dict(r, custom_id=r["custom_id"] + "r", cases=ids, user=sub,
                          schema=narrow_case_enum(r["schema"], ids), retry_of=r["custom_id"]))
    return R


def rebuild_user(cx, r, ids):
    """The same request text, cut to the cases that need a resend (texts are split on the case separator)."""
    parts = r["user"].split("\n\n---\n\n")[1:]
    keep = [t for c, t in zip(r["cases"], parts) if c in set(ids)]
    return joined(keep, "issue" if r["kind"] == "calibration" else "case")


BUILDERS = {"main": lambda cx, a: build_main(cx),
            "adv": lambda cx, a: build_adv(cx, drop=a.drop)[0],
            "judge": lambda cx, a: build_judge(cx),
            "naming": lambda cx, a: build_naming(cx),
            "stage4": lambda cx, a: build_stage4(cx)[0],
            "retry": lambda cx, a: build_retry(cx, a.of)}


def payload(r):
    """The request body for the request's own provider."""
    return PV.get(r["provider"]).request(r)


def load_reqs(cx, phase):
    """Built requests. A request file from 0.1 has no provider: it is Anthropic. --provider-override applies here
    too, so a run built for real providers can be replayed offline."""
    rows = jl(cx.s3(phase + "_requests.jsonl"))
    for r in rows:
        r.setdefault("provider", PV.DEFAULT_PROVIDER)
        if cx.override:
            r["provider"] = cx.override
    return rows


def step_build(cx, phase, a):
    reqs = BUILDERS[phase](cx, a)
    os.makedirs(os.path.join(cx.out, "stage3"), exist_ok=True)
    with open(cx.s3(phase + "_requests.jsonl"), "w", encoding="utf-8", newline="\n") as f:
        for r in reqs:
            f.write(json.dumps(r, sort_keys=True, ensure_ascii=False) + "\n")
    print("%s: %d requests, %d case slots" % (phase, len(reqs), sum(len(r["cases"]) for r in reqs)))


# ---------------------------------------------------------------- cost
def cost(cx, provider, model, inp, out, mode=None):
    """Estimated cost from prices.json, at the batch rate (or, for an OpenRouter judge in sync mode, the list
    price)."""
    a, b, batch = cx.price(provider, model, mode)
    return batch * (inp * a + out * b) / 1e6


def req_mode(r):
    """An OpenRouter request's mode ("batch" or "sync"), or None for a request with no options."""
    return (r.get("provider_options") or {}).get("mode")


def pricing_used(cx, rows=()):
    """The prices.json rows behind an estimate: every judge's model and every model in the rows."""
    keys = {(j["provider"], j["model"]) for j in cx.judges.values()} | {(x["provider"], x["model"]) for x in rows}
    out = {}
    for prov, model in sorted(keys):
        a, b, batch = cx.price(prov, model)
        out["%s/%s" % (prov, model)] = {"input_per_1M": a, "output_per_1M": b, "batch_discount": batch}
        if prov == "openrouter":   # the multiplier above is the mode's: the batch rate, or 1.0 in sync mode
            out["%s/%s" % (prov, model)]["mode"] = cx.openrouter_mode(model)
    return out


def count_rows(cx, clients, reqs):
    """Counts every request's input tokens with its provider's counter, and prices it."""
    rows = []
    for r in reqs:
        prov = PV.get(r["provider"])
        n, how = prov.count_input_tokens(clients(r["provider"]), prov.request(r))
        out = OUT_ALLOW[r["kind"]] * len(r["cases"])
        rows.append({"custom_id": r["custom_id"], "kind": r["kind"], "provider": r["provider"], "model": r["model"],
                     "cases": len(r["cases"]), "input_tokens": n, "count": how, "output_allowance": out,
                     "est_usd": round(cost(cx, r["provider"], r["model"], n, out, req_mode(r)), 4)})
        if prov.count_delay_s:
            time.sleep(prov.count_delay_s)
    return rows


def totals(rows):
    by = {}
    for x in rows:
        k = by.setdefault(x["kind"], {"requests": 0, "cases": 0, "input_tokens": 0, "output_allowance": 0, "est_usd": 0.0})
        k["requests"] += 1
        k["cases"] += x["cases"]
        k["input_tokens"] += x["input_tokens"]
        k["output_allowance"] += x["output_allowance"]
        k["est_usd"] = round(k["est_usd"] + x["est_usd"], 4)
    return {"by_kind": by, "requests": len(rows), "input_tokens": sum(x["input_tokens"] for x in rows),
            "output_allowance": sum(x["output_allowance"] for x in rows),
            "est_usd": round(sum(x["est_usd"] for x in rows), 4)}


def spent(cx):
    """Spend so far for the cap: each row's computed cost, or the provider's reported cost where that is higher."""
    return round(sum(max(x["cost_usd"], x.get("reported_cost_usd") or 0) for x in jl(cx.s3("api_usage.jsonl"))), 4)


def price_judges(cx):
    """The dry run may fetch OpenRouter prices: price every judge first, so a missing model stops before counting."""
    cx.fetch_prices = True
    for j in cx.judges.values():
        cx.price(j["provider"], j["model"])


def step_dryrun(cx, phase, a):
    price_judges(cx)
    clients = Clients()
    rows = count_rows(cx, clients, load_reqs(cx, phase))
    res = dict(totals(rows), phase=phase, requests_detail=rows, pricing_per_1M=pricing_used(cx, rows),
               judges=cx.judges, output_allowance_per_case=OUT_ALLOW, cap_usd=a.cap, spent_before_usd=spent(cx),
               token_counts={k: sum(1 for x in rows if x["count"] == k) for k in ("exact", "estimated")})
    if phase == "main":
        # worst-case bounds for the later phases, built from this run's own case files with stand-in texts
        wc = worst_case_rows(clients, cx)
        res["later_phases_worst_case"] = wc
        res["est_usd_with_worst_case"] = round(res["est_usd"] + wc["est_usd"], 4)
        res["decision"] = "send" if res["est_usd_with_worst_case"] <= a.cap else "stop: above cap"
    else:
        res["decision"] = "send" if res["spent_before_usd"] + res["est_usd"] <= a.cap else "stop: would pass the cap"
    dump(res, cx.s3("dry_run.json" if phase == "main" else phase + "_dry_run.json"))
    print(json.dumps({k: v for k, v in res.items() if k != "requests_detail"}, indent=1))


def worst_case_rows(clients, cx):
    """Main-phase bound: every control case prosecuted and judged, every DD3 primary case skeptic-checked.
    Before the main phase has answers there is no review or prosecution text, so fixed stand-ins of 3,000
    characters each are used. Stage 4 has no material yet: its bound is taken from dry_run_phase1.json and
    rescaled from the primary model that run priced it at to this run's primary model (prices.json)."""
    Sm = cx.sample()
    stand = "x " * 1500
    ctl = [cid for cid in Sm["first_order"] if cid in set(Sm["control"])]
    R = []
    for n, ids in enumerate(chunks(ctl), 1):
        R.append(req("pro-p%02d" % n, "prosecutor", cx.judges["primary"], ids, PROSECUTOR, answers_schema("prosecutor", ids),
                     joined([cx.case(x) for x in ids])))
        R.append(req("jud-j%02d" % n, "judge", cx.judges["primary"], ids, JUDGE, answers_schema("judge", ids),
                     joined([cx.case(x) + "\n\n" + stand + "\n\n" + stand for x in ids])))
    q = cx.dd_index()["queues"]["DD3"]
    for k, ch in enumerate(chunks(q), 1):
        R.append(req("ddk-DD3-%02d" % k, "dd_skeptic", cx.judges["primary"], ch, DD_SKEPTIC, answers_schema("dd_skeptic", ch),
                     joined([cx.dd_case(x) + "\n\n" + stand for x in ch])))
    R += build_naming(cx, stand_in=True)
    rows = count_rows(cx, clients, R)
    t = totals(rows)
    p1 = os.path.join(cx.out, "stage3", "dry_run_phase1.json")
    d1 = json.load(open(p1, encoding="utf-8")) if os.path.exists(p1) else None
    s4 = d1["phases"]["stage4"]["worst_case"]["est_usd"] if d1 else None
    base = phase1_primary(d1)
    a0, b0, m0 = cx.price(base["provider"], base["model"], base.get("mode"))
    a1, b1, m1 = cx.price(cx.judges["primary"]["provider"], cx.judges["primary"]["model"])
    # the multipliers count too: an OpenRouter primary in sync mode pays the list price, not a batch rate
    ratio = max(a1 * m1 / (a0 * m0), b1 * m1 / (b0 * m0)) if a0 and b0 and m0 else 1.0
    t["stage4_bound_from_phase1_usd_as_priced"] = s4
    t["stage4_bound_phase1_primary"] = base
    s4 = round(s4 * ratio, 4) if s4 is not None else None
    t["stage4_bound_scale_to_primary"] = ratio
    t["stage4_bound_from_phase1_usd"] = s4
    t["est_usd"] = round(t["est_usd"] + (s4 or 0), 4)
    return t


def phase1_primary(d1):
    """The primary judge the planning dry run priced stage 4 at: its recorded judge, else its recorded model name
    (0.1 files: an Anthropic model), else the default primary model."""
    if d1 and (d1.get("judges") or {}).get("primary"):
        return d1["judges"]["primary"]
    m = ((d1 or {}).get("models") or {}).get("primary")
    return PV.judge(m, DEFAULT_MODELS[0])


# ---------------------------------------------------------------- send, poll, collect
def step_send(cx, phase, a):
    if not a.go:
        raise SystemExit("no --go: a run sends nothing until the owner has said go for it (METHOD 7.9)")
    if os.path.exists(cx.s3("memory_stop.json")):
        raise SystemExit("an earlier poll found free commit under 2 GB: not sending")
    gb = free_commit_gb()
    if gb < MIN_FREE_COMMIT_GB:
        dump({"free_commit_gb": gb, "at": now(), "phase": phase}, cx.s3("memory_stop.json"))
        raise SystemExit("free commit %.2f GB is under 2 GB: not sending" % gb)
    dr = json.load(open(cx.s3("dry_run.json" if phase == "main" else phase + "_dry_run.json"), encoding="utf-8"))
    if dr["decision"] != "send":
        raise SystemExit("dry run says %r: not sending" % dr["decision"])
    if phase != "main" and spent(cx) + dr["est_usd"] > a.cap:
        raise SystemExit("would pass the cap: not sending")
    if os.path.exists(cx.s3(phase + "_batch.json")):
        raise SystemExit("%s already exists: this phase was sent; poll and collect it, or move the file away "
                         "to send again" % cx.s3(phase + "_batch.json"))
    reqs = load_reqs(cx, phase)
    clients = Clients()
    groups = send_groups(reqs)
    key_check = openrouter_key_check(cx, clients, dr, groups)
    rec = {"sent_at": now(), "requests": len(reqs), "status": "in_progress", "free_commit_gb_at_send": gb,
           "batches": []}
    if key_check:
        rec["openrouter_key"] = key_check
    for (prov_name, model), group in groups:
        prov = PV.get(prov_name)
        items = [(r["custom_id"], prov.request(r)) for r in group]
        bid = prov.submit(clients(prov_name), items)
        rec["batches"].append({"provider": prov_name, "model": model, "batch_id": bid, "requests": len(items),
                               "custom_ids": [r["custom_id"] for r in group], "status": "in_progress"})
        dump(rec, cx.s3(phase + "_batch.json"))   # written after every batch, so a failure part way keeps the ids
        print("sent", prov_name, model or "(all models)", bid, len(items), "requests", flush=True)
    if not rec["batches"]:
        rec["status"] = "ended"
        rec["ended_at"] = now()
        print("no requests in this phase: nothing sent")
    dump(rec, cx.s3(phase + "_batch.json"))


def openrouter_key_check(cx, clients, dr, groups):
    """Before anything is sent: if any request goes to OpenRouter, read the key's remaining limit (GET /key). Stop if
    there is a limit and it is below this phase's OpenRouter estimate (the dry-run rows for openrouter). Returns
    what to record in the batch record (the remaining limit, never the key), or None."""
    if not any(prov == "openrouter" for (prov, _), _ in groups):
        return None
    est = round(sum(x["est_usd"] for x in dr.get("requests_detail", []) if x.get("provider") == "openrouter"), 4)
    left = PV.get("openrouter").key_limit(clients("openrouter"))
    if left is not None and left < est:
        raise SystemExit("the OpenRouter key's remaining limit is $%.4f, below this phase's OpenRouter estimate of "
                         "$%.4f: not sending" % (left, est))
    return {"limit_remaining": left, "openrouter_est_usd": est, "phase_est_usd": dr.get("est_usd"),
            "checked_at": now()}


def send_groups(reqs):
    """Requests grouped into batches: one per provider, split by model where the provider's batches hold one
    model. Sorted by provider and model, each group in the order the requests were built."""
    groups = {}
    for r in reqs:
        prov = PV.get(r["provider"])
        key = (r["provider"], r["model"] if prov.one_model_per_batch else None)
        groups.setdefault(key, []).append(r)
    return sorted(groups.items(), key=lambda kv: (kv[0][0], kv[0][1] or ""))


def batch_list(b):
    """The batches of a <phase>_batch.json record. A 0.1 record holds one Anthropic batch."""
    if "batches" in b:
        return b["batches"]
    return [{"provider": PV.DEFAULT_PROVIDER, "model": None, "batch_id": b["batch_id"], "requests": b.get("requests"),
             "status": b.get("status")}]


def now():
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def step_poll(cx, phase, a, minutes=9.0):
    clients = Clients()
    b = json.load(open(cx.s3(phase + "_batch.json"), encoding="utf-8"))
    bl = batch_list(b)
    if "batches" not in b:
        b = dict(b, batches=bl)
    import calendar
    sent_t = calendar.timegm(time.strptime(b["sent_at"], "%Y-%m-%dT%H:%M:%SZ"))
    t0 = time.time()
    while True:
        gb = free_commit_gb()
        if gb < MIN_FREE_COMMIT_GB and not os.path.exists(cx.s3("memory_stop.json")):
            dump({"free_commit_gb": gb, "at": now(), "phase": phase}, cx.s3("memory_stop.json"))
            print("free commit %.2f GB is under 2 GB: no further sends; polling what is already sent" % gb)
        el = (time.time() - sent_t) / 60
        for x in bl:
            if x.get("status") in TERMINAL:
                continue
            st = PV.get(x["provider"]).poll(clients(x["provider"]), x["batch_id"])
            x["status"], x["native_status"], x["counts"] = st["status"], st["native_status"], st["counts"]
            print("%s %s %s %s (%s) %s elapsed=%.1f min free_commit=%.2f GB" % (
                time.strftime("%H:%M:%S"), x["provider"], x.get("model") or "", st["status"], st["native_status"],
                " ".join("%s=%s" % kv for kv in sorted(st["counts"].items())), el, gb), flush=True)
        if all(x.get("status") in TERMINAL for x in bl):
            b["status"] = "ended" if all(x["status"] == "ended" for x in bl) else "ended_with_failures"
            b["ended_at"] = now()
            dump(b, cx.s3(phase + "_batch.json"))
            return
        dump(b, cx.s3(phase + "_batch.json"))
        limit = getattr(a, "poll_minutes", 90.0)
        if el >= limit:
            print("%g minutes passed since the send: stop and report. OpenAI and OpenRouter batches can take up to "
                  "24 hours: run poll again later (it follows the recorded batches and sends nothing)" % limit)
            return
        if time.time() - t0 > minutes * 60:
            print("poll window over; run poll again")
            return
        time.sleep(60)


def usable(kind, g):
    """A degenerate answer (empty reason or summary) is not usable."""
    field = {"review": "summary", "second": "summary", "prosecutor": "argument"}.get(kind, "reason")
    return bool(str(g.get(field) or "").strip())


def step_collect(cx, phase, a):
    clients = Clients()
    b = json.load(open(cx.s3(phase + "_batch.json"), encoding="utf-8"))
    bl = batch_list(b)
    open_ = [x["batch_id"] for x in bl if x.get("status") not in TERMINAL]
    if open_:
        raise SystemExit("batches not finished (run poll first): %s" % ", ".join(open_))
    reqs = {r["custom_id"]: r for r in load_reqs(cx, phase)}
    Sm = cx.sample()
    first = first_reviews(cx) if phase in ("judge", "retry") else {}
    pros = prosecutions(cx) if phase in ("judge", "retry") else {}
    raw, usage, problems = [], [], []
    got_by_req = {}
    for x in bl:
        prov = PV.get(x["provider"])
        seen_ids = set()
        for res in prov.results(clients(x["provider"]), x["batch_id"], model=x.get("model")):
            cid_ = res["custom_id"]
            seen_ids.add(cid_)
            r = reqs[cid_]
            rec = dict(res["native"], custom_id=cid_, provider=x["provider"], stop=res["stop"])
            # the Anthropic cache fields are on every row (0 elsewhere), so the manifest code reads any provider's
            # rows; other providers report cached tokens in cached_input_tokens. A provider that reports its own
            # cost (OpenRouter) adds reported_cost_usd; cost_usd is always computed from usage at the price basis.
            ui = dict({"cache_creation_input_tokens": 0, "cache_read_input_tokens": 0}, **res["usage"])
            billed = (ui.get("input_tokens") or 0) + (ui.get("output_tokens") or 0) > 0 or ui.get("reported_cost_usd")
            if res["stop"] != "error" or billed:
                # an error row that reports tokens was billed (an OpenRouter model mismatch, for example): log it
                usd = prov.cost_usd(ui, cx.price(x["provider"], r["model"], req_mode(r)))
                usage.append(dict(ui, custom_id=cid_, provider=x["provider"], model=res["model"], phase=phase,
                                  kind=r["kind"], cost_usd=round(usd, 6)))
            if res["stop"] == "error":
                problems.append({"custom_id": cid_, "problem": res["error"] or "error", "all_cases": r["cases"]})
                raw.append(rec)
                continue
            rec["model"] = res["model"]
            text = res["text"]
            rec["text"] = text
            raw.append(rec)
            if res["stop"] == "refused":
                # logged as a problem; never answered by another model
                problems.append({"custom_id": cid_, "problem": "refusal", "all_cases": r["cases"]})
                continue
            try:
                data = json.loads(text or "")
            except Exception as e:
                problems.append({"custom_id": cid_, "problem": "parse: %s" % e, "stop": res["stop"],
                                 "stop_reason": res["native"].get("stop_reason", res["stop"]), "all_cases": r["cases"]})
                continue
            bad = schema_errors(data, prov.answer_schema(r)) if prov.validates_answers else []
            if bad:
                # a provider whose structured output may be only a hint (OpenRouter): an answer off the schema is a
                # problem, never used
                problems.append({"custom_id": cid_, "problem": "schema: %s" % "; ".join(bad), "all_cases": r["cases"]})
                continue
            if r["kind"] in ("finding_skeptic", "gaming"):
                txt = data.get("summary") if r["kind"] == "gaming" else data.get("reason")
                if not str(txt or "").strip():
                    problems.append({"custom_id": cid_, "problem": "degenerate answer (empty text)",
                                     "all_cases": r["cases"]})
                    continue
                got_by_req[cid_] = (r, res["model"], [data])
                continue
            seen, keep = set(), []
            for g in data.get("answers", []):
                if g.get("case") not in r["cases"] or g["case"] in seen:
                    problems.append({"custom_id": cid_, "problem": "unexpected or repeated case %s" % g.get("case")})
                    continue
                seen.add(g["case"])
                if not usable(r["kind"], g):
                    problems.append({"custom_id": cid_, "case": g["case"], "problem": "degenerate answer (empty text)"})
                    continue
                keep.append(g)
            for cid in r["cases"]:
                if cid not in seen:
                    problems.append({"custom_id": cid_, "case": cid, "problem": "no answer"})
            got_by_req[cid_] = (r, res["model"], keep)
        for cid_ in x.get("custom_ids") or []:
            if cid_ not in seen_ids:
                problems.append({"custom_id": cid_, "problem": "no result in batch %s" % x["batch_id"],
                                 "all_cases": reqs[cid_]["cases"]})
    write_answers(cx, phase, got_by_req, Sm, first, pros)
    raw.sort(key=lambda x: x["custom_id"])
    with open(cx.s3(phase + "_raw_results.jsonl"), "w", encoding="utf-8", newline="\n") as f:
        for x in raw:
            f.write(json.dumps(x, sort_keys=True, ensure_ascii=False) + "\n")
    usage.sort(key=lambda x: x["custom_id"])
    with open(cx.s3("api_usage.jsonl"), "a", encoding="utf-8", newline="\n") as f:
        for x in usage:
            f.write(json.dumps(x, sort_keys=True) + "\n")
    dump(problems, cx.s3(phase + "_problems.json"))
    print("%d requests answered, %d problems, cost $%.4f (total spent $%.4f)" % (
        len(got_by_req), len(problems), sum(x["cost_usd"] for x in usage), spent(cx)))


def _merge_list(path, rows, key="case"):
    """Append rows to a JSON list file; a case already there keeps its first answer."""
    old = json.load(open(path, encoding="utf-8")) if os.path.exists(path) else []
    have = {x.get(key) for x in old}
    dump(old + [x for x in rows if x.get(key) not in have], path)


def write_answers(cx, phase, got_by_req, Sm, first, pros):
    """Writes the shapes tallies.py, verdict_dd.py and the report code read:
    stage3/raw/<batch>.json, stage3/calibration_judgments.json, review_dd.jsonl, stage3/adv/<p|j>NN.json,
    stage4/skeptic/<FD>.json, stage4/gaming.json."""
    cal = {}
    dd_rows = []
    order = load_review_order(cx)
    for cid_, (r, model, got) in sorted(got_by_req.items()):
        base = r.get("retry_of", cid_)
        k = r["kind"]
        prov = r["provider"]
        if k in ("review", "second"):
            b = r["batch"]
            rows = []
            for g in got:
                row = dict(g, reviewer=("r1-" if k == "review" else "r2-") + b, api_model=model, api_provider=prov)
                if g["case"] in order:
                    row["review_order"] = order[g["case"]]
                rows.append(row)
            _merge_list(os.path.join(cx.run, "stage3", "raw", b + ".json"), rows)
        elif k == "calibration":
            for g in got:
                cal[g["case"]] = {"evidence_at_done": g["evidence_at_done"], "why": g["reason"], "custom_id": cid_}
        elif k in ("dd_primary", "dd_second", "dd_skeptic"):
            role = {"dd_primary": "primary", "dd_second": "second", "dd_skeptic": "skeptic"}[k]
            for g in got:
                row = {"case": g["case"], "deep_dive": r["deep_dive"], "role": role, "model": model,
                       "provider": prov, "custom_id": cid_, "reason": g["reason"]}
                row["result" if k == "dd_skeptic" else "verdict"] = g["result"] if k == "dd_skeptic" else g["verdict"]
                dd_rows.append(row)
        elif k == "naming":
            rows = [dict(g, role="naming", api_model=model, api_provider=prov, custom_id=cid_) for g in got]
            _merge_list(os.path.join(cx.run, "stage3", "adv", r["batch"] + ".json"), rows)
        elif k == "prosecutor":
            rows = [dict(g, role="prosecutor", api_model=model, api_provider=prov, custom_id=cid_) for g in got]
            _merge_list(os.path.join(cx.run, "stage3", "adv", r["batch"] + ".json"), rows)
        elif k == "judge":
            rows = []
            for g in got:
                fv = first[g["case"]]["verdict"]
                rows.append(dict(g, role="judge", api_model=model, api_provider=prov, custom_id=cid_, first_verdict=fv,
                                 prosecutor_claim=pros[g["case"]]["claim"],
                                 upheld=g["final_verdict"] in ("significant_friction", "failure")))
            _merge_list(os.path.join(cx.run, "stage3", "adv", r["batch"] + ".json"), rows)
        elif k == "finding_skeptic":
            d = dict(got[0], api_model=model, api_provider=prov, custom_id=cid_, finding_id_sent=r["finding"])
            p_ = os.path.join(cx.run, "stage4", "skeptic", r["finding"] + ".json")
            if not os.path.exists(p_):
                dump(d, p_)
        elif k == "gaming":
            d = dict(got[0], role="gaming_review", api_model=model, api_provider=prov, custom_id=cid_)
            d["count_check"] = check_counts(cx, d)
            p_ = os.path.join(cx.run, "stage4", "gaming.json")
            if not os.path.exists(p_):
                dump(d, p_)
    if cal:
        p_ = os.path.join(cx.run, "stage3", "calibration_judgments.json")
        old = json.load(open(p_, encoding="utf-8")) if os.path.exists(p_) else {
            "judge": "API request, %s, blind: comments 24 h before to 2 h after completion (stage3/calibration_extra.md), "
                     "no Q6 heuristic values shown" % ("%s (%s)" % (cx.primary, cx.judges["primary"]["provider"])),
            "blind": True, "judgments": {}}
        for kk, v in cal.items():
            old["judgments"].setdefault(kk, v)
        dump(old, p_)
    if dd_rows:
        p_ = os.path.join(cx.run, "review_dd.jsonl")
        have = {(x["role"], x["case"]) for x in jl(p_)}
        dd_rows = [x for x in dd_rows if (x["role"], x["case"]) not in have]
        dd_rows.sort(key=lambda x: (x["role"], x["case"]))
        with open(p_, "a", encoding="utf-8", newline="\n") as f:
            for x in dd_rows:
                f.write(json.dumps(x, sort_keys=True, ensure_ascii=False) + "\n")


def resolve(obj_, path):
    cur = obj_
    for part in re.findall(r"[^.\[\]]+|\[\d+\]", path):
        if part.startswith("["):
            cur = cur[int(part[1:-1])]
        else:
            cur = cur[part]
    return cur


def check_counts(cx, d):
    """7.8: any count the gaming review gives must match metrics.json (or verdict.json). Code checks each one."""
    files = {"metrics.json": json.load(open(os.path.join(cx.run, "metrics.json"), encoding="utf-8")),
             "verdict.json": json.load(open(os.path.join(cx.run, "verdict.json"), encoding="utf-8"))}
    out = []
    for t in d.get("by_test", []):
        for cc in t.get("counts_cited", []):
            try:
                v = resolve(files[cc["file"]], cc["path"])
                ok = str(v) == str(cc["value"]).strip() or _num_eq(v, cc["value"])
                out.append({"test": t.get("test"), "file": cc["file"], "path": cc["path"], "given": cc["value"],
                            "actual": v if not isinstance(v, (dict, list)) else "<object>", "match": bool(ok)})
            except Exception as e:
                out.append({"test": t.get("test"), "file": cc["file"], "path": cc["path"], "given": cc["value"],
                            "actual": None, "match": False, "error": "path not found: %s" % type(e).__name__})
    return {"checked": len(out), "mismatches": sum(1 for x in out if not x["match"]), "items": out}


def _num_eq(v, s):
    try:
        return abs(float(v) - float(str(s).strip().rstrip("%"))) < 1e-9
    except Exception:
        return False


# ---------------------------------------------------------------- planning dry run (free) on an earlier run's material
def step_plan1(a):
    gb = free_commit_gb()
    if gb < MIN_FREE_COMMIT_GB:
        raise SystemExit("free commit %.2f GB is under 2 GB: stop" % gb)
    cx = Ctx(a.root, a.run, out=a.out, dd_run=a.dd_run, dd_cases=a.dd_cases, unit=a.unit,
             provider_override=a.provider_override, fake_answers=a.fake_answers)
    price_judges(cx)
    clients = Clients()
    phases = {}
    main = build_main(cx, record_order=False)
    adv_wc, adv_info_wc = build_adv(cx, worst_case=True)
    adv_r1, adv_info_r1 = build_adv(cx)
    jud_wc = build_judge(cx, worst_case=True)
    jud_r1 = build_judge(cx)
    s4, s4_info = build_stage4(cx)
    all_rows = {}
    for name, reqs in (("main", main), ("adv_worst_case", adv_wc), ("adv_as_earlier", adv_r1), ("judge_worst_case", jud_wc),
                       ("judge_as_earlier", jud_r1), ("stage4", s4)):
        all_rows[name] = count_rows(cx, clients, reqs)
        print(name, len(reqs), "requests counted", flush=True)
    # stage 4 worst case: up to 12 finding skeptics; the earlier run's mean finding-skeptic request is scaled to 12
    fs = [x for x in all_rows["stage4"] if x["kind"] == "finding_skeptic"]
    gm = [x for x in all_rows["stage4"] if x["kind"] == "gaming"]
    mean_fs = sum(x["est_usd"] for x in fs) / len(fs) if fs else 0
    s4_wc = round(sum(x["est_usd"] for x in fs) + mean_fs * max(0, 12 - len(fs)) + sum(x["est_usd"] for x in gm), 4)
    phases["main"] = totals(all_rows["main"])
    phases["adv"] = {"worst_case": dict(totals(all_rows["adv_worst_case"]), basis=
                                        "all 25 control cases prosecuted; every DD3 primary case skeptic-checked"),
                     "as_earlier": dict(totals(all_rows["adv_as_earlier"]), basis=
                                        "control cases the earlier run's first reviewer coded clean or minor (%d); DD3 'yes' "
                                        "answers in the earlier run's deep-dive" % adv_info_r1["eligible"])}
    phases["judge"] = {"worst_case": dict(totals(all_rows["judge_worst_case"]), basis=
                                          "every prosecution judged, with the earlier run's first review and prosecution texts"),
                       "as_earlier": dict(totals(all_rows["judge_as_earlier"]), basis="the earlier run's prosecutions that were not no_case")}
    phases["stage4"] = {"as_earlier": dict(totals(all_rows["stage4"]), basis=s4_info),
                        "worst_case": {"est_usd": s4_wc, "basis": "12 finding skeptics (the earlier run's %d, mean scaled to 12) "
                                                                    "plus the gaming review" % len(fs)}}
    wc = round(phases["main"]["est_usd"] + phases["adv"]["worst_case"]["est_usd"] + phases["judge"]["worst_case"]["est_usd"]
               + s4_wc, 4)
    r1 = round(phases["main"]["est_usd"] + phases["adv"]["as_earlier"]["est_usd"] + phases["judge"]["as_earlier"]["est_usd"]
               + phases["stage4"]["as_earlier"]["est_usd"], 4)
    biggest = max((x for v in all_rows.values() for x in v), key=lambda x: x["input_tokens"])
    res = {"what": "Planning dry run: every stage 3 and stage 4 model request built from an earlier run's material "
                   "and counted with each provider's token counter (or a chars/4 estimate where it is marked so). "
                   "No answer or batch request was sent.",
           "sources": {"run": a.run, "dd_run": a.dd_run, "dd_cases": cx.dd_dir},
           "models": {"primary": cx.primary, "second": cx.second,
                      "from_unit_config": (cx.cfg.get("review_models") or {})},
           "judges": cx.judges,
           "pricing_per_1M": pricing_used(cx, [x for v in all_rows.values() for x in v]),
           "output_allowance_per_case": OUT_ALLOW,
           "cap_usd": a.cap, "phases": phases,
           "est_usd_worst_case": wc, "est_usd_as_earlier": r1,
           "decision_if_this_were_the_next_run": "send" if wc <= a.cap else "stop: above cap",
           "largest_request": {k: biggest[k] for k in ("custom_id", "kind", "input_tokens")},
           "free_commit_gb_at_start": gb, "free_commit_gb_at_end": free_commit_gb(),
           "requests_detail": all_rows}
    dump(res, os.path.join(a.out, "stage3", "dry_run_phase1.json"))
    print(json.dumps({k: v for k, v in res.items() if k != "requests_detail"}, indent=1))


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=".")
    ap.add_argument("--run", required=True)
    ap.add_argument("--out", default=None)
    ap.add_argument("--dd-run", default=None)
    ap.add_argument("--dd-cases", default="cases_dd")
    ap.add_argument("--unit", default=None)
    ap.add_argument("--phase", choices=["main", "adv", "judge", "naming", "stage4", "retry"])
    ap.add_argument("--of", choices=["main", "adv", "judge", "naming", "stage4"], help="for --phase retry")
    ap.add_argument("--step", choices=["build", "dryrun", "send", "poll", "collect", "plan1"], required=True)
    ap.add_argument("--drop", type=int, default=0, help="adv: drop this many prosecutions from the end of the seeded order")
    ap.add_argument("--cap", type=float, default=CAP_USD)
    ap.add_argument("--go", action="store_true", help="the owner has said go for this run")
    ap.add_argument("--provider-override", choices=list(PV.NAMES), default=None,
                    help="send every request to this provider, keeping the model names (fake: a whole run offline)")
    ap.add_argument("--poll-minutes", type=float, default=90.0,
                    help="poll: stop this many minutes after the send (default 90); run poll again later to go on")
    ap.add_argument("--fake-answers", default=None,
                    help="fake provider: a JSON file of custom_id -> answer to replay (null = a refusal)")
    a = ap.parse_args()
    if a.step == "plan1":
        step_plan1(a)
    else:
        if not a.phase:
            raise SystemExit("--phase is needed")
        cx = Ctx(a.root, a.run, out=a.out, dd_run=a.dd_run, dd_cases=a.dd_cases, unit=a.unit,
                 provider_override=a.provider_override, fake_answers=a.fake_answers)
        {"build": step_build, "dryrun": step_dryrun, "send": step_send, "poll": step_poll,
         "collect": step_collect}[a.step](cx, a.phase, a)
