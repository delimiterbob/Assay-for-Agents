"""Run stage 3 offline on the deep-dive fixture with the fake provider, and check its outputs.

Builds case files from tests/fixture_dd/, then runs build, dryrun, send, poll and collect for the main, adv and
judge phases with assay/stage3_api.py and the fake provider. No network, no key, no cost. See offline_stage3.md.

Usage (from the repository root):
  python -E -s tests/run_offline_stage3.py --out <new scratch folder>            the example config's providers
                                                                                 (anthropic + openai), all sent
                                                                                 to fake with --provider-override
  python -E -s tests/run_offline_stage3.py --out <new scratch folder> --mixed    fake as primary and fake as second
                                                                                 (two models), no override

A few answers are replayed from a file so every path runs: the first reviews code every case "clean" (so control
cases go to the prosecutor), the DD3 primary reviews answer "yes" (so the skeptic runs), every prosecution claims
"failure" (so the judge runs), and one calibration request is a refusal (it must be logged as a problem and never
answered by another model). Everything else gets schema-valid placeholder answers.
Exit code 0 means every expected output file exists and every check passed.
"""
import argparse
import json
import os
import shutil
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, "assay"))
from providers.base import schema_errors  # noqa: E402
from providers.fake_provider import placeholder  # noqa: E402
from stage3_api import free_commit_gb, MIN_FREE_COMMIT_GB  # noqa: E402

FIXTURE = os.path.join(ROOT, "tests", "fixture_dd")
REFUSED = "cal-02"   # the request the replay file refuses
FAILS = []


def check(ok, what):
    print(("ok    " if ok else "FAIL  ") + what)
    if not ok:
        FAILS.append(what)


def py(*args):
    cmd = [sys.executable, "-E", "-s"] + list(args)
    p = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True, encoding="utf-8")
    if p.returncode != 0:
        print(p.stdout[-3000:])
        print(p.stderr[-3000:])
        raise SystemExit("step failed: %s" % " ".join(os.path.basename(a) if os.sep in a else a for a in args))
    return p.stdout


def jl(path):
    return [json.loads(x) for x in open(path, encoding="utf-8") if x.strip()] if os.path.exists(path) else []


def case_enum_misses(reqs):
    """0.3.2: the custom_ids of requests with an answers list whose "case" property is not an enum equal to the
    request's own cases, in order."""
    bad = []
    for r in reqs:
        props = r["schema"].get("properties") or {}
        if "answers" in props and props["answers"]["items"]["properties"]["case"] != {"type": "string",
                                                                                      "enum": r["cases"]}:
            bad.append(r["custom_id"])
    return bad


def placeholder_misses(reqs):
    """The custom_ids whose fake placeholder answer (given the cases, or not) does not name exactly the request's
    cases in order, or breaks the request's schema."""
    bad = []
    for r in reqs:
        if "answers" not in (r["schema"].get("properties") or {}):
            continue
        for ans in (placeholder(r["schema"], r["custom_id"], r["cases"]), placeholder(r["schema"], r["custom_id"])):
            if [g["case"] for g in ans["answers"]] != r["cases"] or schema_errors(ans, r["schema"]):
                bad.append(r["custom_id"])
                break
    return bad


def replay_for(phase, reqs, answers):
    """Add this phase's replayed answers to `answers` (custom_id -> answer)."""
    for r in reqs:
        cid, kind = r["custom_id"], r["kind"]
        if phase == "main" and cid == REFUSED:
            answers[cid] = None
            continue
        ans = placeholder(r["schema"], cid, r["cases"])
        if kind == "review":
            for g in ans["answers"]:
                g.update(verdict="clean", primary_mode="F0")
        elif kind == "dd_primary" and r.get("deep_dive") == "DD3":
            for g in ans["answers"]:
                g["verdict"] = "yes"
        elif kind == "prosecutor":
            for g in ans["answers"]:
                g["claim"] = "failure"
        else:
            continue
        answers[cid] = ans


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True, help="a new scratch folder (outside the repository)")
    ap.add_argument("--mixed", action="store_true", help="fake as primary and fake as second, two models, no override")
    a = ap.parse_args()
    gb = free_commit_gb()
    if gb < MIN_FREE_COMMIT_GB:
        raise SystemExit("free memory %.2f GB is under 2 GB: stop" % gb)
    out = os.path.abspath(a.out)
    if os.path.exists(out) and os.listdir(out):
        raise SystemExit("%s is not empty: give a new folder" % out)
    run = os.path.join(out, "run")
    os.makedirs(run)
    shutil.copytree(os.path.join(FIXTURE, "snapshot"), os.path.join(run, "snapshot"))
    unit = json.load(open(os.path.join(FIXTURE, "units", "fixture.json"), encoding="utf-8"))
    if a.mixed:
        unit["review_models"] = {"primary": {"provider": "fake", "model": "fake-primary"},
                                 "second": {"provider": "fake", "model": "fake-second"}}
        extra = []
    else:
        unit["review_models"] = {"primary": {"provider": "anthropic", "model": "claude-opus-5-5"},
                                 "second": {"provider": "openai", "model": "gpt-6.2-astra"}}
        extra = ["--provider-override", "fake"]
    unit_path = os.path.join(out, "unit.json")
    json.dump(unit, open(unit_path, "w", encoding="utf-8"), indent=1)
    answers_path = os.path.join(out, "fake_answers.json")
    answers = {}

    py("assay/cases.py", unit_path, run)
    py("assay/cases_dd.py", "--root", out, "--run", run, "--unit", unit_path)
    S = json.load(open(os.path.join(run, "stage3", "sample.json"), encoding="utf-8"))
    s3 = lambda *p: os.path.join(run, "stage3", *p)  # noqa: E731
    base = ["assay/stage3_api.py", "--root", ROOT, "--unit", unit_path, "--run", run] + extra

    for phase in ("main", "adv", "judge"):
        py(*(base + ["--phase", phase, "--step", "build"]))
        reqs = jl(s3(phase + "_requests.jsonl"))
        miss = case_enum_misses(reqs)
        check(not miss and any("answers" in r["schema"]["properties"] for r in reqs),
              "%s: every request's answer schema lists its own case IDs as the case enum%s"
              % (phase, (": " + ", ".join(miss)) if miss else ""))
        miss = placeholder_misses(reqs)
        check(not miss, "%s: the fake provider's placeholder answers name each request's cases, in order%s"
              % (phase, (": " + ", ".join(miss)) if miss else ""))
        replay_for(phase, reqs, answers)
        json.dump(answers, open(answers_path, "w", encoding="utf-8"), indent=1)
        fa = ["--fake-answers", answers_path]
        py(*(base + fa + ["--phase", phase, "--step", "dryrun"]))
        py(*(base + fa + ["--phase", phase, "--step", "send", "--go"]))
        print(py(*(base + fa + ["--phase", phase, "--step", "poll"])).strip())
        print(py(*(base + fa + ["--phase", phase, "--step", "collect"])).strip())
        b = json.load(open(s3(phase + "_batch.json"), encoding="utf-8"))
        groups = sorted({(r["provider"], r["model"]) for r in jl(s3(phase + "_requests.jsonl"))})
        check(b["status"] == "ended", "%s: every batch ended" % phase)
        check(len(b["batches"]) == len(groups) and all(x["provider"] == "fake" for x in b["batches"]),
              "%s: one fake batch per model (%d batches for %s)" % (phase, len(b["batches"]),
                                                                    ", ".join(m for _, m in groups)))
        check(sum(x["requests"] for x in b["batches"]) == len(reqs), "%s: every request sent once" % phase)
        probs = json.load(open(s3(phase + "_problems.json"), encoding="utf-8"))
        if phase == "main":
            check([p["custom_id"] for p in probs] == [REFUSED] and probs[0]["problem"] == "refusal",
                  "main: the refused request is logged as a problem, and it is the only problem")
            cal = json.load(open(s3("calibration_judgments.json"), encoding="utf-8"))["judgments"]
            refused_cases = [c for r in reqs if r["custom_id"] == REFUSED for c in r["cases"]]
            check(not any(c in cal for c in refused_cases), "main: no other model answered the refused cases")
        else:
            check(probs == [], "%s: no problems" % phase)
        dr = json.load(open(s3("dry_run.json" if phase == "main" else phase + "_dry_run.json"), encoding="utf-8"))
        check(dr["est_usd"] == 0 and dr["decision"] == "send", "%s: dry run priced at $0 and says send" % phase)

    # expected stage 3 outputs
    want = ["main_requests.jsonl", "dry_run.json", "main_batch.json", "main_raw_results.jsonl", "main_problems.json",
            "api_usage.jsonl", "review_order.json", "calibration_judgments.json",
            "adv_requests.jsonl", "adv_dry_run.json", "adv_batch.json", "adv_raw_results.jsonl", "adv_problems.json",
            "judge_requests.jsonl", "judge_dry_run.json", "judge_batch.json", "judge_raw_results.jsonl",
            "judge_problems.json"]
    want += ["raw/%s.json" % k for k in list(S["batches_first"]) + list(S["batches_second"])]
    want += ["adv/%s.json" % r["batch"] for ph in ("adv", "judge") for r in jl(s3(ph + "_requests.jsonl"))
             if r.get("batch")]
    for w in want:
        check(os.path.exists(s3(*w.split("/"))), "exists: stage3/" + w)
    check(os.path.exists(os.path.join(run, "review_dd.jsonl")), "exists: review_dd.jsonl")
    roles = {x["role"] for x in jl(os.path.join(run, "review_dd.jsonl"))}
    check(roles == {"primary", "second", "skeptic"}, "review_dd.jsonl has primary, second and skeptic rows")
    check(len(jl(s3("adv_requests.jsonl"))) > 0 and len(jl(s3("judge_requests.jsonl"))) > 0,
          "adv and judge phases had requests")

    # review order (METHOD 7.4)
    ro = json.load(open(s3("review_order.json"), encoding="utf-8"))
    dbl = S["double_coded"]
    check(sorted(ro["order"]) == sorted(dbl) and ro["counts"]["second_first"] == len(dbl) // 2,
          "review_order.json: every double-coded case, %d of %d second_first" % (ro["counts"]["second_first"], len(dbl)))
    rows = [x for k in list(S["batches_first"]) + list(S["batches_second"])
            for x in json.load(open(s3("raw", k + ".json"), encoding="utf-8"))]
    check(all(x.get("review_order") == ro["order"][x["case"]] for x in rows if x["case"] in ro["order"]),
          "every review row of a double-coded case records its review order")
    check(all(x.get("api_provider") == "fake" for x in rows), "every review row records its provider")

    # the tally code reads the answers
    o = py("assay/tallies.py", "collect", run)
    check("problems: []" in o, "tallies.py collect reads the raw reviews without problems")
    o = py("assay/tallies.py", "adv", run)
    check("adversarial rows" in o, "tallies.py adv reads the prosecutions and judgments: " + o.strip())

    print("\n%d checks failed" % len(FAILS) if FAILS else "\nall checks passed")
    sys.exit(1 if FAILS else 0)


if __name__ == "__main__":
    main()
