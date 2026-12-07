"""Test the OpenRouter provider offline, against a simulated OpenRouter. No network, no real key, no cost.

The provider's one transport function (assay/providers/openrouter_provider.py, CONFIG["transport"]) is replaced by
a mock that answers like OpenRouter's documented API and records every call in memory. A made-up key string is put
in this process's environment so the Authorization header can be checked; at the end, every output file, the
printed output and every error message is searched for it. See offline_stage3.md.

Part 1 checks the provider piece by piece: the batch body, paged results, errors, the model check, refusals and
cut-offs, a 402 at submit, sync retries, zdr with batch, the price fetch and the key limit.
Part 2 runs stage 3 end to end on the deep-dive fixture (main, adv and judge phases) with the primary judge on
OpenRouter (batch mode, through the mock) and the second judge on the fake provider, including a key-limit stop at
send and a poll resumed without resending.

Usage (from the repository root):
  python -E -s tests/run_offline_openrouter.py --out <new scratch folder>
Exit code 0 means every check passed.
"""
import argparse
import contextlib
import io
import json
import os
import shutil
import subprocess
import sys
import urllib.parse
from collections import OrderedDict
from types import SimpleNamespace

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, "assay"))
sys.path.insert(0, HERE)
import providers as PV  # noqa: E402
import stage3_api as S3  # noqa: E402
from providers import openrouter_provider as ORP  # noqa: E402
from providers.base import chars_estimate, schema_errors  # noqa: E402
from providers.fake_provider import placeholder  # noqa: E402
from run_offline_stage3 import FIXTURE, REFUSED, replay_for  # noqa: E402

FAKE_KEY = "FAKE_TEST_KEY_for_offline_openrouter_tests_never_real"
MODEL = "anthropic/claude-opus-5.5"
MODEL2 = "openai/gpt-6.2-astra"
FAILS = []
ERRORS = []   # the text of every SystemExit or exception caught, searched for the key at the end


def check(ok, what):
    print(("ok    " if ok else "FAIL  ") + what)
    if not ok:
        FAILS.append(what)


def stops(fn, *args, **kw):
    """The message of the SystemExit (or TransportError) fn raises, or None if it returns."""
    try:
        fn(*args, **kw)
    except (SystemExit, ORP.TransportError) as e:
        msg = str(e.code if isinstance(e, SystemExit) else e)
        ERRORS.append(msg)
        return msg
    return None


# ---------------------------------------------------------------- the simulated OpenRouter
def response(model, text='{"answers": []}', status="completed", reason=None, refusal=None, error=None, cost=0.0123):
    """A Responses API body as OpenRouter documents it."""
    content = []
    if text is not None:
        content.append({"type": "output_text", "text": text})
    if refusal is not None:
        content.append({"type": "refusal", "refusal": refusal})
    body = {"id": "resp_1", "object": "response", "model": model, "status": status,
            "output": [{"type": "reasoning", "summary": []}, {"type": "message", "role": "assistant",
                                                                "content": content}],
            "usage": {"input_tokens": 1000, "output_tokens": 400, "total_tokens": 1400,
                      "input_tokens_details": {"cached_tokens": 0},
                      "output_tokens_details": {"reasoning_tokens": 150}, "cost": cost}}
    if reason:
        body["incomplete_details"] = {"reason": reason}
    if error is not None:
        body = {"error": error}
    return body


class Mock:
    """Routes each call to `handler(method, path, query, body)`, which returns (status, headers, JSON object).
    Records (method, path, query, headers, raw body bytes) in memory only."""

    def __init__(self, handler=None):
        self.handler = handler
        self.calls = []

    def __call__(self, method, url, headers, data, timeout):
        assert url.startswith("https://openrouter.ai/api/v1/"), url
        u = urllib.parse.urlsplit(url)
        path = u.path[len("/api/v1"):]
        query = {k: v[0] for k, v in urllib.parse.parse_qs(u.query).items()}
        self.calls.append({"method": method, "path": path, "query": query, "headers": dict(headers), "data": data,
                           "timeout": timeout})
        body = json.loads(data.decode("utf-8")) if data else None
        status, hdrs, obj = self.handler(method, path, query, body)
        return status, hdrs or {}, json.dumps(obj).encode("utf-8") if obj is not None else b""

    def n(self, method, prefix):
        return sum(1 for c in self.calls if c["method"] == method and c["path"].startswith(prefix))


def use(mock):
    ORP.CONFIG["transport"] = mock
    return mock


def neutral(cid, kind="calibration", model=MODEL, **opts):
    judge = PV.judge(dict({"provider": "openrouter", "model": model}, **opts), None)
    return S3.req(cid, kind, judge, ["EX-%s" % cid], S3.CALIBRATION, S3.answers_schema(kind), "case text " + cid)


def items_for(*reqs):
    return [(r["custom_id"], ORP.PROVIDER.request(r)) for r in reqs]


# ---------------------------------------------------------------- part 1
def part1(scratch):
    P = ORP.PROVIDER
    client = {"store_dir": os.path.join(scratch, "sync_store")}
    sleeps = []
    ORP.CONFIG["sleep"] = sleeps.append
    ORP.CONFIG["pause_s"] = 0.5

    # judge options and zdr
    j = PV.judge({"provider": "openrouter", "model": MODEL}, None)
    check(j == {"provider": "openrouter", "model": MODEL, "mode": "batch", "zdr": False, "data_collection": "deny"},
          "judge: openrouter defaults are mode batch, zdr false, data_collection deny")
    msg = stops(PV.judge, {"provider": "openrouter", "model": MODEL, "zdr": True}, None)
    check(msg is not None and "30 days" in msg and "zero data retention" in msg,
          "zdr with batch mode stops the run with a clear message")
    msg = stops(PV.judge, {"provider": "openrouter", "model": MODEL, "mode": "batch", "zdr": True}, None)
    check(msg is not None and "sync" in msg, "zdr with an explicit batch mode stops too")
    r = neutral("z1", mode="sync", zdr=True)
    check(P.request(r)["body"]["provider"] == {"require_parameters": True, "data_collection": "deny", "zdr": True},
          "zdr with sync mode: provider block carries zdr true")
    check(stops(PV.judge, {"provider": "openrouter", "model": MODEL, "mode": "stream"}, None) is not None,
          "an unknown mode stops")
    a = PV.judge({"provider": "anthropic", "model": "claude-opus-5-5", "mode": "sync"}, None)
    check(a == {"provider": "anthropic", "model": "claude-opus-5-5"}, "an anthropic judge carries no options")
    plain = S3.req("x", "calibration", a, ["EX-1"], "s", S3.answers_schema("calibration"), "u")
    check("provider_options" not in plain, "a request for an anthropic judge has no provider_options")

    # batch body
    batches = {}

    def h_batch(method, path, query, body):
        if method == "POST" and path == "/batches":
            batches["b1"] = body
            return 202, {}, {"id": "batch_b1", "object": "batch", "status": "validating"}
        raise AssertionError(path)
    m = use(Mock(h_batch))
    r1, r2 = neutral("cal-01"), neutral("cal-02")
    bid = P.submit(client, items_for(r1, r2))
    raw = m.calls[0]["data"]
    order = list(json.loads(raw.decode("utf-8"), object_pairs_hook=OrderedDict).keys())
    check(bid == "batch_b1", "batch submit returns the batch id")
    check(order == ["endpoint", "model", "completion_window", "requests"],
          "batch body key order is endpoint, model, completion_window, requests: %s" % order)
    pos = [raw.index(k) for k in (b'"endpoint"', b'"model"', b'"completion_window"', b'"requests"')]
    check(pos == sorted(pos), "the bytes sent keep that order")
    bb = batches["b1"]
    check(bb["endpoint"] == "/v1/responses" and bb["model"] == MODEL and bb["completion_window"] == "24h",
          "batch endpoint /v1/responses, the model, completion_window 24h")
    check([x["custom_id"] for x in bb["requests"]] == ["cal-01", "cal-02"], "requests carry custom_id in order")
    body0 = bb["requests"][0]["body"]
    check(body0["provider"] == {"require_parameters": True, "data_collection": "deny"},
          "each body has provider {require_parameters: true, data_collection: deny}")
    check("models" not in body0 and "models" not in bb, "no models array anywhere (no fallback model)")
    check(body0["reasoning"] == {"effort": "high"} and body0["max_output_tokens"] == r1["max_tokens"]
          and body0["text"]["format"]["strict"] is True and body0["text"]["format"]["type"] == "json_schema",
          "body asks for effort high, max_output_tokens and strict json_schema")
    check(body0["instructions"] == r1["system"] and body0["input"] == r1["user"], "instructions and input")
    hd = m.calls[0]["headers"]
    check(hd.get("Authorization") == "Bearer " + FAKE_KEY and hd.get("X-OpenRouter-Title") == "Assay for Agents"
          and m.calls[0]["timeout"] == ORP.SUBMIT_TIMEOUT_S,
          "the call carries the Authorization header, X-OpenRouter-Title and a timeout")
    n, how = P.count_input_tokens(client, P.request(r1))
    base = chars_estimate(r1["system"], r1["user"], json.dumps(body0["text"]["format"]["schema"], sort_keys=True))
    check(how == "estimated" and n >= base * 1.15 and n <= base * 1.15 + 1,
          "token count: chars/4 estimate times 1.15, marked estimated (%d)" % n)
    check(stops(P.submit, client, items_for(neutral("a"), neutral("b", model=MODEL2))) is not None,
          "a batch with two models stops")

    # answers are checked against the schema the request sent
    sch = P.answer_schema(neutral("v1"))
    ok_ans = placeholder(sch, "v1", ["EX-1"])
    bad_enum = {"answers": [dict(ok_ans["answers"][0], evidence_at_done="maybe")]}
    extra = {"answers": [dict(ok_ans["answers"][0], note="x")]}
    missing = {"answers": [{k: v for k, v in ok_ans["answers"][0].items() if k != "reason"}]}
    check(P.validates_answers and schema_errors(ok_ans, sch) == [] and schema_errors(bad_enum, sch)
          and schema_errors(extra, sch) and schema_errors(missing, sch) and schema_errors({"answers": "x"}, sch),
          "answer check: a valid answer passes; a wrong enum value, an extra key, a missing key or a wrong type fails")

    # 402 at submit
    use(Mock(lambda *x: (402, {}, {"error": {"code": 402, "message": "Insufficient credits",
                                             "metadata": {"limit_source": "openrouter_credits"}}})))
    msg = stops(P.submit, client, items_for(neutral("c1")))
    check(msg is not None and "402" in msg and "openrouter_credits" in msg,
          "a 402 at submit stops the run with the limit_source: %s" % msg)

    # an error that echoes the header is never repeated
    use(Mock(lambda *x: (401, {}, {"error": {"code": 401, "message": "bad header Bearer " + FAKE_KEY}})))
    msg = stops(P.submit, client, items_for(neutral("c2")))
    check(msg is not None and FAKE_KEY not in msg and "401" in msg, "a 401 that echoes the key: message cleaned")

    # paged results, error on 200, model check, refusal, cut-off
    pages = {
        None: {"data": [
            {"custom_id": "ok-1", "response": response(MODEL, '{"answers": [1]}')},
            {"custom_id": "err200", "response": response(MODEL, error={"code": 502, "message": "upstream failed"})},
            {"custom_id": "mismatch", "response": response("openai/gpt-6.2-sol", '{"answers": [2]}')}],
            "has_more": True, "next_cursor": "cur2"},
        "cur2": {"data": [
            {"custom_id": "dated", "response": response(MODEL + "-20261201", '{"answers": [3]}')},
            {"custom_id": "baddate", "response": response(MODEL + "-2026", '{"answers": [3]}')},
            {"custom_id": "refused", "response": response(MODEL, None, refusal="I can't help with that")},
            {"custom_id": "filtered", "response": response(MODEL, None, status="incomplete",
                                                           reason="content_filter")},
            {"custom_id": "cut", "response": response(MODEL, '{"answ', status="incomplete",
                                                      reason="max_output_tokens")},
            {"custom_id": "failed", "response": response(MODEL, None, status="failed")},
            {"custom_id": "entryerr", "error": {"code": 500, "message": "internal"}}],
            "has_more": False, "next_cursor": None}}

    def h_results(method, path, query, body):
        assert method == "GET" and path == "/batches/batch_b1/results", path
        return 200, {}, pages[query.get("cursor")]
    m = use(Mock(h_results))
    got = {x["custom_id"]: x for x in P.results(client, "batch_b1", model=MODEL)}
    check(len(m.calls) == 2 and m.calls[1]["query"].get("cursor") == "cur2" and m.calls[0]["query"]["limit"] == "1000",
          "results are read in two pages, the second with the cursor")
    check(len(got) == 10, "every entry across both pages is returned (%d)" % len(got))
    check(got["ok-1"]["stop"] == "done" and got["ok-1"]["text"] == '{"answers": [1]}'
          and got["ok-1"]["usage"]["reported_cost_usd"] == 0.0123 and got["ok-1"]["usage"]["reasoning_tokens"] == 150,
          "completed with output_text: done, with usage and the reported cost")
    check(got["err200"]["stop"] == "error" and got["err200"]["native"]["status_code"] == 200,
          "an error object on HTTP 200 is an error")
    check(got["mismatch"]["stop"] == "error" and "model_mismatch" in got["mismatch"]["error"]
          and got["mismatch"]["text"] is None, "another model answering: error model_mismatch, text not used")
    check(got["dated"]["stop"] == "done", "the requested slug with a dated suffix (-YYYYMMDD) is accepted")
    check(got["baddate"]["stop"] == "error" and "model_mismatch" in got["baddate"]["error"],
          "a suffix that is not -YYYYMMDD is a mismatch")
    check(got["refused"]["stop"] == "refused" and got["refused"]["text"] is None, "a refusal content part: refused")
    check(got["filtered"]["stop"] == "refused", "incomplete with reason content_filter: refused")
    check(got["cut"]["stop"] == "cut_off", "incomplete with reason max_output_tokens: cut_off")
    check(got["failed"]["stop"] == "error", "status failed: error")
    check(got["entryerr"]["stop"] == "error", "a result entry with an error: error")

    # poll status mapping
    seq = iter(["validating", "in_progress", "finalizing", "settling", "completed", "failed", "expired", "cancelled"])
    use(Mock(lambda *x: (200, {}, {"id": "b", "status": next(seq), "request_counts": {"total": 2, "completed": 1,
                                                                                      "failed": 0}})))
    sts = [P.poll(client, "b")["status"] for _ in range(8)]
    check(sts == ["in_progress"] * 4 + ["ended", "failed", "expired", "ended"], "poll maps the batch statuses: %s" % sts)

    # sync mode: a 429 then success, a transient 402 then success, and one that runs out of retries
    replies = {"s-1": [(429, {"Retry-After": "3"}, {"error": {"code": 429, "message": "rate limited"}}),
                       (200, {}, response(MODEL, '{"answers": ["a"]}'))],
               "s-2": [(402, {"Retry-After": "1"}, {"error": {"code": 402, "message": "busy",
                                                               "metadata": {"limit_source": "openrouter_in_flight_budget"}}}),
                       (200, {}, response(MODEL, '{"answers": ["b"]}'))],
               "s-3": [(503, {}, {"error": {"code": 503, "message": "no provider"}})] * 5}

    def h_sync(method, path, query, body):
        assert method == "POST" and path == "/responses", path
        cid = body["input"].split()[-1]
        return replies[cid].pop(0)
    m = use(Mock(h_sync))
    sync_items = items_for(*(neutral(c, mode="sync") for c in ("s-1", "s-2", "s-3")))
    del sleeps[:]
    sid = P.submit(client, sync_items)
    check(sid.startswith("orsync_") and len(m.calls) == 9, "sync: every request sent in the foreground (%d calls)"
          % len(m.calls))
    check(all(c["timeout"] == ORP.SYNC_TIMEOUT_S for c in m.calls), "sync calls carry the sync timeout")
    check(3.0 in sleeps and 1.0 in sleeps and sleeps.count(0.5) == 2,
          "sync honours Retry-After and pauses between requests: %s" % sleeps)
    check(P.poll(client, sid)["status"] == "ended", "sync: poll says ended")
    res = {x["custom_id"]: x for x in P.results(client, sid, model=MODEL)}
    check(res["s-1"]["stop"] == "done" and res["s-1"]["native"]["attempts"] == 2, "sync: 429 then success is done")
    check(res["s-2"]["stop"] == "done", "sync: a transient 402 (openrouter_in_flight_budget) is retried")
    check(res["s-3"]["stop"] == "error" and "after 4 retries" in res["s-3"]["error"],
          "sync: 503 after 4 retries is an error row")
    check(os.path.exists(os.path.join(client["store_dir"], sid + ".jsonl")), "sync rows kept in the store folder")

    # sync: a 401 stops further sends; nothing of the echoed key is kept
    def h_401(method, path, query, body):
        return 401, {}, {"error": {"code": 401, "message": "No auth for Bearer " + FAKE_KEY}}
    m = use(Mock(h_401))
    sid = P.submit(client, items_for(*(neutral(c, mode="sync") for c in ("t-1", "t-2"))))
    res = {x["custom_id"]: x for x in P.results(client, sid, model=MODEL)}
    check(len(m.calls) == 1 and res["t-2"]["stop"] == "error" and "not sent" in res["t-2"]["error"],
          "sync: a 401 stops sending; the rest are logged as not sent")

    # prices
    def models_list(rows):
        def h(method, path, query, body):
            assert method == "GET" and path == "/models", path
            return 200, {}, {"data": rows}
        return h
    good = [{"id": MODEL, "pricing": {"prompt": "0.000004", "completion": "0.00002"}},
            {"id": MODEL2, "pricing": {"prompt": "0.000008", "completion": "0.00004"}},
            {"id": "x/router", "pricing": {"prompt": "-1", "completion": "-1"}},
            {"id": "x/zero", "pricing": {"prompt": "0", "completion": "0"}},
            {"id": "x/zero:free", "pricing": {"prompt": "0", "completion": "0"}}]
    ORP._MODELS_CACHE.clear()
    m = use(Mock(models_list(good)))
    rows = ORP.fetch_prices([MODEL, "x/zero:free"])
    check(abs(rows[0]["input_per_1M"] - 4.0) < 1e-9 and abs(rows[0]["output_per_1M"] - 20.0) < 1e-9
          and rows[0]["batch_discount"] == 1.0 and rows[0]["fetched_at"], "price fetch: USD per token times 1e6, "
          "batch multiplier 1.0, fetch time kept")
    check(rows[1]["input_per_1M"] == 0.0, "a 0 price is accepted for a :free model")
    check("Authorization" not in m.calls[0]["headers"], "GET /models is sent without the key")
    check(stops(ORP.fetch_prices, ["x/router"]) is not None, "a \"-1\" price stops")
    check(stops(ORP.fetch_prices, ["x/zero"]) is not None, "a \"0\" price without :free stops")
    msg = stops(ORP.fetch_prices, ["anthropic/not-a-model"])
    check(msg is not None and "not in OpenRouter's model list" in msg, "a model missing from the list stops")
    check(len(m.calls) == 1, "the model list is fetched once per process")
    ORP._MODELS_CACHE.clear()

    # key limit
    def h_key(left):
        return lambda *x: (200, {}, {"data": {"label": "test", "limit": 10, "limit_remaining": left, "usage": 1}})
    dr = {"est_usd": 7.5, "requests_detail": [{"provider": "openrouter", "est_usd": 5.0},
                                              {"provider": "anthropic", "est_usd": 2.5}]}
    groups = [(("openrouter", MODEL), [])]
    clients = S3.Clients()
    use(Mock(h_key(2.25)))
    msg = stops(S3.openrouter_key_check, None, clients, dr, groups)
    check(msg is not None and "2.2500" in msg and "5.0000" in msg,
          "key limit below the phase's OpenRouter estimate stops, with both numbers: %s" % msg)
    use(Mock(h_key(None)))
    rec = S3.openrouter_key_check(None, clients, dr, groups)
    check(rec["limit_remaining"] is None and rec["openrouter_est_usd"] == 5.0 and FAKE_KEY not in json.dumps(rec),
          "no key limit: sends, and records limit_remaining (not the key)")
    check(S3.openrouter_key_check(None, clients, dr, [(("anthropic", None), [])]) is None,
          "no OpenRouter request: no key check")

    # the real transport never says more than the kind of failure (an unknown URL scheme: fails before any network)
    msg = stops(ORP.urllib_transport, "GET", "nosuchscheme://openrouter.invalid/api/v1/key",
                {"Authorization": "Bearer " + FAKE_KEY}, None, 1)
    check(msg is not None and FAKE_KEY not in msg and "network error" in msg, "transport errors name the failure only")


# ---------------------------------------------------------------- part 2: stage 3 end to end
class Server:
    """A simulated OpenRouter for a whole run: model list, key, batches (answered with replayed or schema-valid
    placeholder answers, paged 3 to a page)."""

    def __init__(self):
        self.cases, self.answers, self.batches = {}, {}, {}
        self.limit_remaining = None
        self.status_seq = []   # statuses to give on the next polls before "completed"
        self.page = 3

    def __call__(self, method, path, query, body):
        if method == "GET" and path == "/models":
            return 200, {}, {"data": [{"id": MODEL, "pricing": {"prompt": "0.000004", "completion": "0.00002"}},
                                      {"id": MODEL2, "pricing": {"prompt": "0.000008", "completion": "0.00004"}}]}
        if method == "GET" and path == "/key":
            return 200, {}, {"data": {"limit": 100, "limit_remaining": self.limit_remaining, "usage": 0}}
        if method == "POST" and path == "/batches":
            bid = "batch_%03d" % (len(self.batches) + 1)
            self.batches[bid] = body
            return 202, {}, {"id": bid, "object": "batch", "status": "validating"}
        parts = path.strip("/").split("/")
        if method == "GET" and parts[0] == "batches" and len(parts) == 2:
            st = self.status_seq.pop(0) if self.status_seq else "completed"
            n = len(self.batches[parts[1]]["requests"])
            return 200, {}, {"id": parts[1], "status": st, "request_counts": {"total": n, "completed": n, "failed": 0}}
        if method == "GET" and parts[0] == "batches" and parts[2] == "results":
            b = self.batches[parts[1]]
            entries = [self.answer(b["model"], x["custom_id"], x["body"]) for x in b["requests"]]
            start = int(query.get("cursor") or 0)
            more = start + self.page < len(entries)
            return 200, {}, {"data": entries[start:start + self.page], "has_more": more,
                             "next_cursor": str(start + self.page) if more else None}
        raise AssertionError("unexpected call %s %s" % (method, path))

    def answer(self, model, cid, body):
        if cid in self.answers and self.answers[cid] is None:
            return {"custom_id": cid, "response": response(model + "-20261201", None, refusal="no")}
        ans = self.answers.get(cid)
        if ans is None:
            ans = placeholder(body["text"]["format"]["schema"], cid, self.cases[cid])
        return {"custom_id": cid, "response": response(model + "-20261201", json.dumps(ans))}


def py(env, *args):
    p = subprocess.run([sys.executable, "-E", "-s"] + list(args), cwd=ROOT, capture_output=True, text=True,
                       encoding="utf-8", env=env)
    if p.returncode != 0:
        print(p.stdout[-3000:])
        print(p.stderr[-3000:])
        raise SystemExit("step failed: %s" % " ".join(os.path.basename(a) for a in args))
    return p.stdout


def part2(out):
    env = {k: v for k, v in os.environ.items() if k != ORP.KEY_ENV}
    run = os.path.join(out, "run")
    os.makedirs(run)
    shutil.copytree(os.path.join(FIXTURE, "snapshot"), os.path.join(run, "snapshot"))
    unit = json.load(open(os.path.join(FIXTURE, "units", "fixture.json"), encoding="utf-8"))
    unit["review_models"] = {"primary": {"provider": "openrouter", "model": MODEL},
                             "second": {"provider": "fake", "model": "fake-second"}}
    unit_path = os.path.join(out, "unit.json")
    json.dump(unit, open(unit_path, "w", encoding="utf-8"), indent=1)
    answers_path = os.path.join(out, "fake_answers.json")
    py(env, "assay/cases.py", unit_path, run)
    py(env, "assay/cases_dd.py", "--root", out, "--run", run, "--unit", unit_path)
    s3 = lambda *p: os.path.join(run, "stage3", *p)  # noqa: E731
    srv = Server()
    mock = use(Mock(srv))
    ORP.CONFIG["sleep"] = lambda s: None
    a = SimpleNamespace(cap=1000.0, go=True, poll_minutes=90.0, drop=0, of=None)

    def ctx():
        return S3.Ctx(ROOT, run, unit=unit_path, fake_answers=answers_path)

    for phase in ("main", "adv", "judge"):
        ORP._MODELS_CACHE.clear()   # as if each step were a new process
        cx = ctx()
        S3.step_build(cx, phase, a)
        reqs = S3.jl(s3(phase + "_requests.jsonl"))
        for r in reqs:
            srv.cases[r["custom_id"]] = r["cases"]
        replay_for(phase, reqs, srv.answers)
        json.dump(srv.answers, open(answers_path, "w", encoding="utf-8"), indent=1)
        orq = [r for r in reqs if r["provider"] == "openrouter"]
        check(all(r["provider_options"] == {"mode": "batch", "zdr": False, "data_collection": "deny"} for r in orq)
              and all("provider_options" not in r for r in reqs if r["provider"] == "fake"),
              "%s: openrouter requests carry the judge's options; fake requests none" % phase)
        if phase == "main":
            check(stops(ctx().price, "openrouter", MODEL) is not None and mock.n("GET", "/models") == 0,
                  "main: before the dry run, a step that needs the OpenRouter price stops and fetches nothing")
        S3.step_dryrun(ctx(), phase, a)
        dr = json.load(open(s3("dry_run.json" if phase == "main" else phase + "_dry_run.json"), encoding="utf-8"))
        prices = json.load(open(s3("openrouter_prices.json"), encoding="utf-8"))
        check(mock.n("GET", "/models") == 1, "%s: GET /models fetched once in the whole run, then reused from "
                                            "stage3/openrouter_prices.json" % phase)
        check(prices["prices"][0]["model"] == MODEL and prices["fetched_at"] and
              dr["pricing_per_1M"]["openrouter/" + MODEL] == {"input_per_1M": 4.0, "output_per_1M": 20.0,
                                                               "batch_discount": 1.0},
              "%s: the dry run prices the model from the list at batch multiplier 1.0" % phase)
        check(dr["est_usd"] > 0 and dr["decision"] == "send" and dr["token_counts"]["exact"] == 0,
              "%s: dry run estimate $%.4f, every count estimated, says send" % (phase, dr["est_usd"]))
        if phase == "main":
            srv.limit_remaining = 0.01
            posts = mock.n("POST", "/batches")
            msg = stops(S3.step_send, ctx(), phase, a)
            check(msg is not None and "remaining limit" in msg and not os.path.exists(s3("main_batch.json"))
                  and mock.n("POST", "/batches") == posts and not os.path.exists(s3("fake_batches")),
                  "main: a key limit below the estimate stops send before anything is sent")
            srv.limit_remaining = 500.0
        S3.step_send(ctx(), phase, a)
        b = json.load(open(s3(phase + "_batch.json"), encoding="utf-8"))
        check(b["openrouter_key"]["limit_remaining"] == 500.0 and b["openrouter_key"]["openrouter_est_usd"] > 0,
              "%s: the batch record keeps limit_remaining and the OpenRouter estimate" % phase)
        if phase == "main":
            posts = mock.n("POST", "/batches")
            srv.status_seq = ["in_progress"]
            S3.step_poll(ctx(), phase, SimpleNamespace(**dict(vars(a), poll_minutes=0.0)))
            mid = json.load(open(s3(phase + "_batch.json"), encoding="utf-8"))
            check(mid["status"] == "in_progress", "main: poll stops at --poll-minutes with the batch still running")
            S3.step_poll(ctx(), phase, a)
            check(mock.n("POST", "/batches") == posts, "main: poll run again resumes the recorded batches, no resend")
        else:
            S3.step_poll(ctx(), phase, a)
        S3.step_collect(ctx(), phase, a)
        b = json.load(open(s3(phase + "_batch.json"), encoding="utf-8"))
        groups = sorted({(r["provider"], r["model"]) for r in reqs})
        check(b["status"] == "ended", "%s: every batch ended" % phase)
        check(sorted((x["provider"], x["model"]) for x in b["batches"]) == groups,
              "%s: one batch per provider and model (%s)" % (phase, ", ".join("%s/%s" % g for g in groups)))
        check(sum(x["requests"] for x in b["batches"]) == len(reqs), "%s: every request sent once" % phase)
        probs = json.load(open(s3(phase + "_problems.json"), encoding="utf-8"))
        if phase == "main":
            check([p["custom_id"] for p in probs] == [REFUSED] and probs[0]["problem"] == "refusal",
                  "main: the refused OpenRouter request is the only problem")
        else:
            check(probs == [], "%s: no problems" % phase)
    usage = S3.jl(s3("api_usage.jsonl"))
    oru = [u for u in usage if u["provider"] == "openrouter"]
    check(oru and all(u["reported_cost_usd"] == 0.0123 and u["cost_usd"] > 0 for u in oru),
          "api_usage.jsonl: OpenRouter rows keep the reported cost and the computed cost")
    ct = PV.cost_totals(usage)
    check(ct["cost_basis"].startswith("computed") and ct["reported_cost_usd"] == round(0.0123 * len(oru), 4),
          "cost totals: computed (the fake rows have no reported cost), reported sum kept beside it")
    ct2 = PV.cost_totals(oru)
    check(ct2["cost_basis"].startswith("reported") and ct2["total_cost_usd"] == ct2["reported_cost_usd"],
          "cost totals: reported when every row has one")
    rows = [x for k in os.listdir(s3("raw")) for x in json.load(open(s3("raw", k), encoding="utf-8"))]
    check(any(x.get("api_provider") == "openrouter" for x in rows) and
          all(x["api_model"] == MODEL + "-20261201" for x in rows if x.get("api_provider") == "openrouter"),
          "review rows record provider openrouter and the answering model")
    ro = json.load(open(s3("review_order.json"), encoding="utf-8"))
    check(ro["judges"]["primary"] == {"provider": "openrouter", "model": MODEL, "mode": "batch", "zdr": False,
                                      "data_collection": "deny"}, "review_order.json records the judge's options")
    o = py(env, "assay/tallies.py", "collect", run)
    check("problems: []" in o, "tallies.py collect reads the OpenRouter reviews without problems")
    o = py(env, "assay/tallies.py", "adv", run)
    check("adversarial rows" in o, "tallies.py adv reads the prosecutions and judgments")
    auth = [c for c in mock.calls if c["path"] != "/models"]
    check(auth and all(c["headers"].get("Authorization") == "Bearer " + FAKE_KEY for c in auth),
          "every authenticated call used the key from the environment")


def key_leaks(out, printed):
    hits = []
    for base, _, names in os.walk(out):
        for n in names:
            p = os.path.join(base, n)
            with open(p, "rb") as f:
                if FAKE_KEY.encode("utf-8") in f.read():
                    hits.append(os.path.relpath(p, out))
    if FAKE_KEY in printed:
        hits.append("<printed output>")
    hits += ["<error message>" for e in ERRORS if FAKE_KEY in e]
    return hits


class Tee(io.StringIO):
    def __init__(self, real):
        super().__init__()
        self.real = real

    def write(self, s):
        self.real.write(s)
        return super().write(s)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True, help="a new scratch folder (outside the repository)")
    a = ap.parse_args()
    gb = S3.free_commit_gb()
    if gb < S3.MIN_FREE_COMMIT_GB:
        raise SystemExit("free memory %.2f GB is under 2 GB: stop" % gb)
    out = os.path.abspath(a.out)
    if os.path.exists(out) and os.listdir(out):
        raise SystemExit("%s is not empty: give a new folder" % out)
    os.makedirs(out, exist_ok=True)
    os.environ[ORP.KEY_ENV] = FAKE_KEY   # made up for this test process only
    tee = Tee(sys.stdout)
    with contextlib.redirect_stdout(tee):
        print("-- part 1: the provider against a simulated OpenRouter")
        part1(os.path.join(out, "part1"))
        print("-- part 2: stage 3 end to end, primary judge on OpenRouter (batch, mocked)")
        part2(os.path.join(out, "part2"))
        leaks = key_leaks(out, tee.getvalue())
        check(not leaks, "the injected key appears in no output file, printed line or error message%s"
              % (": " + ", ".join(leaks) if leaks else ""))
    print("\n%d checks failed" % len(FAILS) if FAILS else "\nall checks passed")
    sys.exit(1 if FAILS else 0)


if __name__ == "__main__":
    main()
