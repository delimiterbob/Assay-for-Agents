"""Test the OpenRouter provider offline, against a simulated OpenRouter. No network, no real key, no cost.

The provider's one transport function (assay/providers/openrouter_provider.py, CONFIG["transport"]) is replaced by
a mock that answers like OpenRouter's documented API and records every call in memory. A made-up key string is put
in this process's environment so the Authorization header can be checked; at the end, every output file, the
printed output and every error message is searched for it. See offline_stage3.md.

Part 1 checks the provider piece by piece: the batch body, paged results, errors, the model check, refusals and
cut-offs, a 402 at submit, sync retries, zdr with batch, the reasoning option, the cost (reasoning tokens not counted
twice), the price fetch with its ":batch" prices, the sharing of a batch's cost, and the key limit.
Part 2 runs stage 3 end to end on the deep-dive fixture (main, adv and judge phases) with the primary judge on
OpenRouter (batch mode, through the mock, which answers in the shapes seen live on 2026-12-07) and the second judge on
the fake provider, including a key-limit stop at send and a poll resumed without resending. It then checks sync
versus batch pricing and the reasoning option at the run level.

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
from providers.base import chars_estimate, result, schema_errors  # noqa: E402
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
def response(model, text='{"answers": []}', status="completed", reason=None, refusal=None, error=None, cost=0.0123,
             usage=(1000, 400, 150)):
    """A Responses API body as OpenRouter documents it. cost=None leaves usage.cost out, as in a batch answer."""
    content = []
    if text is not None:
        content.append({"type": "output_text", "text": text})
    if refusal is not None:
        content.append({"type": "refusal", "refusal": refusal})
    body = {"id": "resp_1", "object": "response", "model": model, "status": status,
            "output": [{"type": "reasoning", "summary": []}, {"type": "message", "role": "assistant",
                                                                "content": content}],
            "usage": {"input_tokens": usage[0], "output_tokens": usage[1], "total_tokens": usage[0] + usage[1],
                      "input_tokens_details": {"cached_tokens": 0},
                      "output_tokens_details": {"reasoning_tokens": usage[2]}, "cost": cost}}
    if cost is None:
        del body["usage"]["cost"]
    if reason:
        body["incomplete_details"] = {"reason": reason}
    if error is not None:
        body = {"error": error}
    return body


def live_entry(cid, body, n=1):
    """One batch result entry in the shape seen live on 2026-12-07: {id, custom_id, response: {status_code,
    request_id, body}, error}."""
    return {"id": "msg_%03d" % n, "custom_id": cid, "response": {"status_code": 200, "request_id": None, "body": body},
            "error": None}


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
    return S3.req(cid, kind, judge, ["EX-%s" % cid], S3.CALIBRATION, S3.answers_schema(kind, ["EX-%s" % cid]),
                  "case text " + cid)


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
    plain = S3.req("x", "calibration", a, ["EX-1"], "s", S3.answers_schema("calibration", ["EX-1"]), "u")
    check("provider_options" not in plain, "a request for an anthropic judge has no provider_options")

    part1_reasoning(P)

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
    ok_ans = placeholder(sch, "v1", ["EX-v1"])
    bad_enum = {"answers": [dict(ok_ans["answers"][0], evidence_at_done="maybe")]}
    extra = {"answers": [dict(ok_ans["answers"][0], note="x")]}
    missing = {"answers": [{k: v for k, v in ok_ans["answers"][0].items() if k != "reason"}]}
    check(P.validates_answers and schema_errors(ok_ans, sch) == [] and schema_errors(bad_enum, sch)
          and schema_errors(extra, sch) and schema_errors(missing, sch) and schema_errors({"answers": "x"}, sch),
          "answer check: a valid answer passes; a wrong enum value, an extra key, a missing key or a wrong type fails")
    part1_case_enum(P, sch, ok_ans)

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
        if method == "GET" and path == "/batches/batch_b1":   # the batch object, here with no usage (no cost)
            return 200, {}, {"id": "batch_b1", "object": "batch", "status": "completed"}
        assert method == "GET" and path == "/batches/batch_b1/results", path
        return 200, {}, pages[query.get("cursor")]
    m = use(Mock(h_results))
    got = {x["custom_id"]: x for x in P.results(client, "batch_b1", model=MODEL)}
    rc = [c for c in m.calls if c["path"].endswith("/results")]
    check(len(rc) == 2 and rc[1]["query"].get("cursor") == "cur2" and rc[0]["query"]["limit"] == "1000"
          and m.n("GET", "/batches/batch_b1") == 3 and m.calls[-1]["path"] == "/batches/batch_b1",
          "results are read in two pages, the second with the cursor, then the batch object once")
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

    check("reported_cost_basis" not in got["ok-1"]["native"],
          "a batch object with no cost: each row keeps its own reported cost (or null), not marked as shared")
    part1_live(P, client)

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
    check("no %s:batch entry" % MODEL in rows[0]["source"] and "batch_input_per_1M" not in rows[0],
          "no :batch entry: batch multiplier 1.0, and the row's source says so")
    ORP._MODELS_CACHE.clear()
    part1_batch_prices(models_list)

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


def part1_reasoning(P):
    """The reasoning option: the default body unchanged, effort and max_tokens bodies, and each stop."""
    d = neutral("rs-1")
    bd = P.request(d)["body"]
    check(d["provider_options"] == {"mode": "batch", "zdr": False, "data_collection": "deny"},
          "reasoning: a judge that does not set it carries no reasoning option (its requests are as before)")
    explicit = P.request(neutral("rs-1", reasoning={"effort": "high"}))["body"]
    check(bd["reasoning"] == {"effort": "high"} and json.dumps(bd) == json.dumps(explicit),
          "reasoning: the default body asks for effort high, byte for byte as with {effort: high} set")

    def rest(b):
        return {k: v for k, v in b.items() if k != "reasoning"}
    for opt in ({"effort": "medium"}, {"effort": "none"}, {"max_tokens": 16000}):
        r = neutral("rs-1", reasoning=opt)
        b = P.request(r)["body"]
        check(b["reasoning"] == opt and rest(b) == rest(bd) and r["provider_options"]["reasoning"] == opt,
              "reasoning %s: in the body and the request's options; nothing else in the body changes" % json.dumps(opt))
    j = PV.judge({"provider": "openrouter", "model": MODEL, "reasoning": {"max_tokens": 16000}}, None)
    dj = PV.judge({"provider": "openrouter", "model": MODEL}, None)
    check(PV.as_recorded(j)["reasoning"] == {"max_tokens": 16000} and PV.as_recorded(dj)["reasoning"] == {"effort": "high"}
          and "reasoning" not in dj, "reasoning: the manifest records the judge's option, or the default effort high")
    bad = [({"effort": "high", "max_tokens": 16000}, "exactly one"), ({}, "exactly one"),
           ({"budget": 5000}, "exactly one"), ("high", "exactly one"), ({"effort": "extreme"}, "is not one of"),
           ({"max_tokens": 1023}, "at least 1024"), ({"max_tokens": "16000"}, "whole number"),
           ({"max_tokens": True}, "whole number"), ({"max_tokens": 16000.0}, "whole number")]
    for v, words in bad:
        msg = stops(PV.judge, {"provider": "openrouter", "model": MODEL, "reasoning": v}, None)
        check(msg is not None and words in msg and "reasoning" in msg, "reasoning %s stops: %s" % (json.dumps(v), msg))
    for n in (32000, 40000):
        msg = stops(P.request, neutral("rs-2", reasoning={"max_tokens": n}))
        check(msg is not None and "below max_output_tokens (32000)" in msg,
              "reasoning max_tokens %d with max_output_tokens 32000 stops: %s" % (n, msg))
    check(P.request(neutral("rs-3", reasoning={"max_tokens": 31999}))["body"]["reasoning"] == {"max_tokens": 31999},
          "reasoning max_tokens just below max_output_tokens is sent")


def part1_live(P, client):
    """The cost without reasoning counted twice, and a batch's cost shared across its answers, in the live shapes."""
    u = {"input_tokens": 983, "output_tokens": 466, "cached_input_tokens": 0, "reasoning_tokens": 161}
    c = P.cost_usd(u, (4.0, 20.0, 1.0))
    check(abs(c - (983 * 4.0 + 466 * 20.0) / 1e6) < 1e-12,
          "cost: output_tokens already holds the reasoning tokens, so they are not added again ($%.6f)" % c)
    c2 = P.cost_usd(dict(u, cached_input_tokens=100), (4.0, 20.0, 0.5))
    check(abs(c2 - 0.5 * ((983 + 100) * 4.0 + 466 * 20.0) / 1e6) < 1e-12,
          "cost: cached tokens are still added (unverified), and the multiplier applies")

    sizes = OrderedDict([("lv-1", (983, 466, 161)), ("lv-2", (5669, 2025, 1052)), ("lv-3", (1743, 456, 196))])
    weights = {k: (a * 4.0 + b * 20.0) / 1e6 for k, (a, b, _) in sizes.items()}
    bc = 0.5 * sum(weights.values())   # a batch costs exactly half the list price of its tokens (seen live)

    def h(cost, status=200):
        def handler(method, path, query, body):
            if path == "/batches/batch_lv/results":
                data = [live_entry(cid, response(MODEL, '{"answers": []}', cost=None, usage=sz), n)
                        for n, (cid, sz) in enumerate(sizes.items(), 1)]
                return 200, {}, {"object": "list", "data": data, "has_more": False, "next_cursor": None}
            assert method == "GET" and path == "/batches/batch_lv", path
            obj = {"id": "batch_lv", "object": "batch", "status": "completed", "model": MODEL + "-20260921",
                   "provider": "Anthropic"}
            if cost is not None:
                obj["usage"] = {"prompt_tokens": sum(x[0] for x in sizes.values()),
                                "completion_tokens": sum(x[1] for x in sizes.values()),
                                "total_tokens": sum(x[0] + x[1] for x in sizes.values()), "cost": cost,
                                "is_byok": False}
            return status, {}, obj
        return handler
    ORP.CONFIG["list_price"] = lambda m: (4.0, 20.0)
    m = use(Mock(h(bc)))
    got = list(P.results(client, "batch_lv", model=MODEL))
    sh = {x["custom_id"]: x["usage"]["reported_cost_usd"] for x in got}
    check(m.n("GET", "/batches/batch_lv/results") == 1 and len(m.calls) == 2 and len(got) == 3
          and all(x["stop"] == "done" and x["model"] == MODEL for x in got),
          "live batch shape: entries {id, custom_id, response: {status_code, request_id, body}, error} read, the "
          "plain slug in the body accepted, and the batch object read once")
    check(abs(sum(sh.values()) - bc) <= 1e-6, "batch cost shared: the shares sum to the batch cost (%.6f of %.6f)"
          % (sum(sh.values()), bc))
    check(all(abs(sh[k] - bc * weights[k] / sum(weights.values())) <= 1e-6 for k in sizes),
          "batch cost shared by each answer's list-price cost: %s" % json.dumps(sh, sort_keys=True))
    check(all(abs(sh[k] - P.cost_usd(x["usage"], (4.0, 20.0, 0.5))) <= 1e-6 for k, x in
              ((x["custom_id"], x) for x in got)),
          "at exactly half the list price, each share equals the answer's computed cost at the batch rate")
    check(all(x["native"]["reported_cost_basis"] == "batch total, shared by tokens"
              and x["native"]["batch_cost_usd"] == bc for x in got), "each row is marked: batch total, shared by tokens")
    for cost, status, what in ((None, 200, "a batch object with no cost"), (bc, 500, "a batch object that fails")):
        use(Mock(h(cost, status)))
        got = list(P.results(client, "batch_lv", model=MODEL))
        check(len(got) == 3 and all(x["usage"]["reported_cost_usd"] is None and "reported_cost_basis" not in x["native"]
                                    for x in got), "%s: the rows' reported cost stays null" % what)
    ORP.CONFIG["list_price"] = None
    rows = [result("e-%d" % i, usage={"input_tokens": 100, "output_tokens": 100}) for i in range(3)]
    P._share_batch_cost(rows, 0.1, MODEL)
    s3 = [x["usage"]["reported_cost_usd"] for x in rows]
    check(abs(sum(s3) - 0.1) <= 1e-6 and all(abs(x - 0.1 / 3) <= 1e-6 for x in s3),
          "rounding: three equal shares of $0.1 sum to $0.1 within 1e-6: %s" % s3)
    rows = [result("z-%d" % i, stop="error", error="x") for i in range(2)]
    P._share_batch_cost(rows, 0.02, MODEL)
    check([x["usage"]["reported_cost_usd"] for x in rows] == [0.01, 0.01],
          "no answer reported tokens: the batch cost is shared equally")


def part1_batch_prices(models_list):
    """Batch prices from the list's ":batch" entries."""
    listed = [{"id": MODEL, "pricing": {"prompt": "0.000004", "completion": "0.00002"}},
              {"id": MODEL + ":batch", "pricing": {"prompt": "0.000002", "completion": "0.00001"}},
              {"id": MODEL2, "pricing": {"prompt": "0.000008", "completion": "0.00004"}},
              {"id": "x/odd", "pricing": {"prompt": "0.000004", "completion": "0.00002"}},
              {"id": "x/odd:batch", "pricing": {"prompt": "0.000002", "completion": "0.000016"}},
              {"id": "x/bad", "pricing": {"prompt": "0.000004", "completion": "0.00002"}},
              {"id": "x/bad:batch", "pricing": {"prompt": "-1", "completion": "0.00001"}}]
    ORP._MODELS_CACHE.clear()
    use(Mock(models_list(listed)))
    r = {x["model"]: x for x in ORP.fetch_prices([MODEL, MODEL2, "x/odd", "x/bad"])}
    a = r[MODEL]
    check(a["batch_discount"] == 0.5 and abs(a["batch_input_per_1M"] - 2.0) < 1e-9
          and abs(a["batch_output_per_1M"] - 10.0) < 1e-9 and abs(a["input_per_1M"] - 4.0) < 1e-9
          and abs(a["output_per_1M"] - 20.0) < 1e-9 and "%s:batch entry" % MODEL in a["source"],
          ":batch entry: batch prices stored, batch multiplier 0.5 (batch over list), list prices kept")
    check(r[MODEL2]["batch_discount"] == 1.0 and "no %s:batch entry" % MODEL2 in r[MODEL2]["source"],
          "a model with no :batch entry keeps batch multiplier 1.0, and its source says so")
    check(r["x/odd"]["batch_discount"] == 0.8 and "the higher is used" in r["x/odd"]["source"],
          "input and output batch ratios differ (0.5, 0.8): the higher is used, and the source says so")
    check(r["x/bad"]["batch_discount"] == 1.0 and "no usable price" in r["x/bad"]["source"]
          and "batch_input_per_1M" not in r["x/bad"], "an unusable :batch price: multiplier 1.0, and the source says why")
    ORP._MODELS_CACHE.clear()


def part1_case_enum(P, sch, ok_ans):
    """0.3.2: each request's answer schema lists that request's case IDs as an enum on "case"."""
    two = neutral("v2")
    two = dict(two, cases=["B001", "B002"], schema=S3.answers_schema("calibration", ["B001", "B002"]))
    want = {"type": "string", "enum": ["B001", "B002"]}
    case_of = lambda s: s["properties"]["answers"]["items"]["properties"]["case"]  # noqa: E731
    check(case_of(two["schema"]) == want and S3.ITEM["calibration"]["properties"]["case"] == {"type": "string"}
          and S3.ITEM["review"]["properties"]["case"] == {"type": "string"},
          "case enum: the request's own case IDs, in order; the shared item schemas are not changed")
    check(_raises(S3.answers_schema, "review", []),
          "case enum: an empty list of case IDs is refused")
    from providers import openai_provider
    oa = openai_provider.PROVIDER.request(dict(two, provider="openai", model="gpt-6.2-astra"))
    check(case_of(P.answer_schema(two)) == want and case_of(P.request(two)["body"]["text"]["format"]["schema"]) == want
          and case_of(oa["text"]["format"]["schema"]) == want,
          "case enum: strict_schema keeps it, in the OpenRouter body, OpenRouter's answer schema and the OpenAI body")
    an = PV.get("anthropic").request(dict(two, provider="anthropic", model="claude-opus-5-5"))
    check(an["output_config"]["format"]["schema"] == two["schema"],
          "case enum: the Anthropic body passes the schema through unchanged")
    labeled = {"answers": [dict(ok_ans["answers"][0], case="Case EX-v1")]}
    errs = schema_errors(labeled, sch)
    check(errs == ["$.answers[0].case is not one of the allowed values"],
          "an answer labeled \"Case EX-v1\" fails the OpenRouter answer check: %s" % errs)
    pa = placeholder(P.answer_schema(two), "v2", ["B001", "B002"])
    pn = placeholder(two["schema"], "v2")
    check([g["case"] for g in pa["answers"]] == ["B001", "B002"] == [g["case"] for g in pn["answers"]]
          and schema_errors(pa, P.answer_schema(two)) == [],
          "fake placeholder: each answer names its case, given the cases or taken from the case enum")
    old = dict(two["schema"])
    old_item = dict(old["properties"]["answers"]["items"])
    old_item["properties"] = dict(old_item["properties"], case={"type": "string"})
    old["properties"] = {"answers": dict(old["properties"]["answers"], items=old_item)}
    check(S3.narrow_case_enum(old, ["B002"]) is old
          and case_of(S3.narrow_case_enum(two["schema"], ["B002"])) == {"type": "string", "enum": ["B002"]}
          and case_of(two["schema"]) == want,
          "resend schema: a 0.3.1 schema (no enum) is kept as saved; a 0.3.2 enum is cut to the cases resent")


def _raises(fn, *args):
    try:
        fn(*args)
    except ValueError:
        return True
    return False


# ---------------------------------------------------------------- part 2: stage 3 end to end
class Server:
    """A simulated OpenRouter for a whole run: model list (with ":batch" entries at half price), key, batches
    (answered with replayed or schema-valid placeholder answers, paged 3 to a page). It answers in the shapes seen
    live on 2026-12-07: result entries {id, custom_id, response: {status_code, request_id, body}, error}, a body with
    the plain slug and no usage.cost, and the batch's cost only on the batch object, at exactly half the list price."""
    PRICES = {MODEL: (4.0, 20.0), MODEL2: (8.0, 40.0)}

    def __init__(self):
        self.cases, self.answers, self.batches, self.costs = {}, {}, {}, {}
        self.limit_remaining = None
        self.status_seq = []   # statuses to give on the next polls before "completed"
        self.page = 3

    def __call__(self, method, path, query, body):
        if method == "GET" and path == "/models":
            return 200, {}, {"data": [{"id": MODEL, "pricing": {"prompt": "0.000004", "completion": "0.00002"}},
                                      {"id": MODEL + ":batch", "pricing": {"prompt": "0.000002",
                                                                           "completion": "0.00001"}},
                                      {"id": MODEL2, "pricing": {"prompt": "0.000008", "completion": "0.00004"}},
                                      {"id": MODEL2 + ":batch", "pricing": {"prompt": "0.000004",
                                                                            "completion": "0.00002"}}]}
        if method == "GET" and path == "/key":
            return 200, {}, {"data": {"limit": 100, "limit_remaining": self.limit_remaining, "usage": 0}}
        if method == "POST" and path == "/batches":
            bid = "batch_%03d" % (len(self.batches) + 1)
            self.batches[bid] = body
            return 202, {}, {"id": bid, "object": "batch", "status": "validating"}
        parts = path.strip("/").split("/")
        if method == "GET" and parts[0] == "batches" and len(parts) == 2:
            st = self.status_seq.pop(0) if self.status_seq else "completed"
            b = self.batches[parts[1]]
            n = len(b["requests"])
            a, o = self.PRICES[b["model"]]
            obj = {"id": parts[1], "object": "batch", "status": st, "model": b["model"] + "-20260921",
                   "request_counts": {"total": n, "completed": n, "failed": 0}}
            if st == "completed":   # every answer has 1000 input and 400 output tokens (response() below)
                obj["usage"] = {"prompt_tokens": 1000 * n, "completion_tokens": 400 * n, "total_tokens": 1400 * n,
                                "cost": round(0.5 * (1000 * n * a + 400 * n * o) / 1e6, 6), "is_byok": False}
                self.costs[parts[1]] = obj["usage"]["cost"]
            return 200, {}, obj
        if method == "GET" and parts[0] == "batches" and parts[2] == "results":
            b = self.batches[parts[1]]
            entries = [live_entry(x["custom_id"], self.answer(b["model"], x["custom_id"], x["body"]), n)
                       for n, x in enumerate(b["requests"], 1)]
            start = int(query.get("cursor") or 0)
            more = start + self.page < len(entries)
            return 200, {}, {"object": "list", "data": entries[start:start + self.page], "has_more": more,
                             "next_cursor": str(start + self.page) if more else None}
        raise AssertionError("unexpected call %s %s" % (method, path))

    def answer(self, model, cid, body):
        """The Responses body of one answer: the plain slug, service tier batch, and no usage.cost."""
        if cid in self.answers and self.answers[cid] is None:
            return dict(response(model, None, refusal="no", cost=None), service_tier="batch")
        ans = self.answers.get(cid)
        if ans is None:
            ans = placeholder(body["text"]["format"]["schema"], cid, self.cases[cid])
        return dict(response(model, json.dumps(ans), cost=None), service_tier="batch")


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
        check(all(r["schema"]["properties"]["answers"]["items"]["properties"]["case"]
                  == {"type": "string", "enum": r["cases"]} for r in reqs),
              "%s: every request's answer schema lists its own case IDs as the case enum" % phase)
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
                                                               "batch_discount": 0.5, "mode": "batch"},
              "%s: the dry run prices the batch judge from the list at the :batch rate, 0.5" % phase)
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
    check(oru and all(u["reported_cost_usd"] is not None and u["cost_usd"] > 0 for u in oru),
          "api_usage.jsonl: OpenRouter rows keep the reported cost (their share of the batch cost) and the computed "
          "cost")
    check(abs(sum(u["reported_cost_usd"] for u in oru) - sum(srv.costs.values())) <= 1e-6 * len(srv.costs),
          "api_usage.jsonl: the OpenRouter rows' reported costs sum to the batch objects' costs ($%.6f)"
          % sum(srv.costs.values()))
    check(all(abs(u["cost_usd"] - 0.5 * (u["input_tokens"] * 4.0 + u["output_tokens"] * 20.0) / 1e6) < 1e-9
              for u in oru), "api_usage.jsonl: the computed cost of a batch row is at the :batch rate, without "
                             "reasoning tokens counted twice")
    ct = PV.cost_totals(usage)
    check(ct["cost_basis"].startswith("computed") and ct["reported_cost_usd"] == round(sum(srv.costs.values()), 4),
          "cost totals: computed (the fake rows have no reported cost), reported sum kept beside it")
    ct2 = PV.cost_totals(oru)
    check(ct2["cost_basis"].startswith("reported") and ct2["total_cost_usd"] == ct2["reported_cost_usd"],
          "cost totals: reported when every row has one")
    rows = [x for k in os.listdir(s3("raw")) for x in json.load(open(s3("raw", k), encoding="utf-8"))]
    check(any(x.get("api_provider") == "openrouter" for x in rows) and
          all(x["api_model"] == MODEL for x in rows if x.get("api_provider") == "openrouter"),
          "review rows record provider openrouter and the answering model")
    raw_main = S3.jl(s3("main_raw_results.jsonl"))
    check(all(x.get("reported_cost_basis") == "batch total, shared by tokens" for x in raw_main
              if x.get("provider") == "openrouter"), "raw results mark each OpenRouter row: batch total, shared by tokens")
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
    part2_labels(out, run, unit_path, srv, a)
    part2_modes(out, run, unit, answers_path)


def part2_labels(out, run, unit_path, srv, a):
    """0.3.2: answers labeled "Case <id>" (seen live from a Gemini judge) are still refused by collect, never
    repaired, on a copy of the main phase. The OpenRouter answer fails the schema check; the fake (second) judge,
    which does not check the schema, is caught by the unexpected-case and no-answer checks. Then a resend of a run
    saved by 0.3.1 (no case enum) is built from the saved schemas, unchanged."""
    lab = os.path.join(out, "run_labels")
    shutil.copytree(run, lab)
    shutil.rmtree(os.path.join(lab, "stage3", "raw"))   # so the review rows below come from this collect only
    s3 = lambda *p: os.path.join(lab, "stage3", *p)  # noqa: E731
    reqs = S3.jl(s3("main_requests.jsonl"))
    o_r = next(r for r in reqs if r["provider"] == "openrouter" and r["kind"] == "review")
    f_r = next(r for r in reqs if r["provider"] == "fake" and r["kind"] == "second")

    def labeled(r):
        ans = placeholder(r["schema"], r["custom_id"], r["cases"])
        for g in ans["answers"]:
            g["case"] = "Case " + g["case"]
        return ans
    saved = dict(srv.answers)
    srv.answers[o_r["custom_id"]] = labeled(o_r)
    fake_path = os.path.join(out, "fake_answers_labels.json")
    json.dump({f_r["custom_id"]: labeled(f_r)}, open(fake_path, "w", encoding="utf-8"), indent=1)
    try:
        S3.step_collect(S3.Ctx(ROOT, lab, unit=unit_path, fake_answers=fake_path), "main", a)
    finally:
        srv.answers.clear()
        srv.answers.update(saved)
    probs = json.load(open(s3("main_problems.json"), encoding="utf-8"))
    po = [p for p in probs if p["custom_id"] == o_r["custom_id"]]
    pf = [p for p in probs if p["custom_id"] == f_r["custom_id"]]
    check(len(po) == 1 and po[0]["problem"].startswith("schema: ") and "case is not one of the allowed values"
          in po[0]["problem"] and po[0]["all_cases"] == o_r["cases"],
          "labels: the OpenRouter answer labeled \"Case <id>\" is one schema problem for all its cases")
    check(sorted(p["problem"] for p in pf) == sorted(["unexpected or repeated case Case " + c for c in f_r["cases"]]
                                                     + ["no answer"] * len(f_r["cases"])),
          "labels: the fake answer labeled \"Case <id>\" logs unexpected case and no answer for each case")
    rows = [x for k in os.listdir(s3("raw")) for x in json.load(open(s3("raw", k), encoding="utf-8"))]
    labeled_from = {"r1-" + o_r["batch"], "r2-" + f_r["batch"]}
    check(rows and not any(x["case"].startswith("Case ") or x["reviewer"] in labeled_from for x in rows),
          "labels: no labeled answer was repaired into a review row (%d rows from the other requests)" % len(rows))
    retry = S3.build_retry(S3.Ctx(ROOT, lab, unit=unit_path), "main")
    rr = {r["retry_of"]: r for r in retry}
    check(o_r["custom_id"] in rr and all(r["schema"]["properties"]["answers"]["items"]["properties"]["case"]
                                         == {"type": "string", "enum": r["cases"]} for r in retry
                                         if "answers" in r["schema"]["properties"]),
          "resend: each retry request's case enum is cut to the cases it resends")
    # a run saved by 0.3.1: the same requests with a plain string case
    old = []
    for r in reqs:
        s = json.loads(json.dumps(r["schema"]))
        if "answers" in s["properties"]:
            s["properties"]["answers"]["items"]["properties"]["case"] = {"type": "string"}
        old.append(dict(r, schema=s))
    with open(s3("main_requests.jsonl"), "w", encoding="utf-8", newline="\n") as f:
        for r in old:
            f.write(json.dumps(r, sort_keys=True, ensure_ascii=False) + "\n")
    old_by = {r["custom_id"]: r for r in old}
    retry_old = S3.build_retry(S3.Ctx(ROOT, lab, unit=unit_path), "main")
    check([r["retry_of"] for r in retry_old] == [r["retry_of"] for r in retry] and
          all(r["schema"] == old_by[r["retry_of"]]["schema"] for r in retry_old),
          "resend of a 0.3.1 run: the saved schemas are used unchanged (no case enum added)")


def part2_modes(out, run, unit, answers_path):
    """Sync versus batch pricing, and the reasoning option, on the run part 2 priced."""
    def unit_with(name, primary):
        u = dict(unit, review_models={"primary": dict({"provider": "openrouter", "model": MODEL}, **primary),
                                      "second": {"provider": "fake", "model": "fake-second"}})
        path = os.path.join(out, name + ".json")
        json.dump(u, open(path, "w", encoding="utf-8"), indent=1)
        return path

    def ctx(path, out_dir=None):
        return S3.Ctx(ROOT, run, out=out_dir, unit=path, fake_answers=answers_path)
    cb = ctx(unit_with("unit_batch", {}))
    cs = ctx(unit_with("unit_sync", {"mode": "sync"}))
    o = "openrouter"
    check(cb.price(o, MODEL)[2] == 0.5 and cs.price(o, MODEL)[2] == 1.0,
          "pricing: a batch judge at the :batch rate (0.5), a sync judge at the list price (1.0)")
    check(cb.price(o, MODEL, "sync")[2] == 1.0 and cs.price(o, MODEL, "batch")[2] == 0.5,
          "pricing: a request's own mode decides when given")
    eb, es = S3.cost(cb, o, MODEL, 10000, 4000), S3.cost(cs, o, MODEL, 10000, 4000)
    check(abs(es - 2 * eb) < 1e-12 and abs(es - (10000 * 4.0 + 4000 * 20.0) / 1e6) < 1e-12,
          "pricing: a sync estimate is the list price, twice the batch estimate ($%.4f, $%.4f)" % (es, eb))
    check(S3.pricing_used(cs)["openrouter/" + MODEL] == {"input_per_1M": 4.0, "output_per_1M": 20.0,
                                                         "batch_discount": 1.0, "mode": "sync"},
          "pricing: the dry run's price record says sync and multiplier 1.0 for a sync judge")
    check(S3.cost(cb, "fake", "fake-second", 10000, 4000) == 0.0, "pricing: the fake provider still costs nothing")
    msg = stops(ctx, unit_with("unit_r40k", {"reasoning": {"max_tokens": 40000}}))
    check(msg is not None and "below max_output_tokens (32000)" in msg,
          "reasoning: a max_tokens that leaves no room for the smallest answer stops when the run is opened")
    alt = os.path.join(out, "run_r16k")
    cr = ctx(unit_with("unit_r16k", {"reasoning": {"max_tokens": 16000}}), alt)
    S3.step_build(cr, "main", SimpleNamespace())
    old = S3.jl(os.path.join(run, "stage3", "main_requests.jsonl"))
    new = S3.jl(os.path.join(alt, "stage3", "main_requests.jsonl"))
    P = ORP.PROVIDER
    same_rest, bodies_ok = len(old) == len(new), True
    for x, y in zip(old, new):
        if x["provider"] == o:
            xo = dict(x["provider_options"])
            same_rest &= y["provider_options"] == dict(xo, reasoning={"max_tokens": 16000})
            same_rest &= {k: v for k, v in x.items() if k != "provider_options"} == \
                {k: v for k, v in y.items() if k != "provider_options"}
            bx, by = P.request(x)["body"], P.request(y)["body"]
            bodies_ok &= by["reasoning"] == {"max_tokens": 16000} and dict(by, reasoning=bx["reasoning"]) == bx
        else:
            same_rest &= x == y
    check(same_rest and bodies_ok and any(x["provider"] == o for x in old),
          "reasoning {max_tokens: 16000}: only that judge's requests change, and in its bodies only reasoning")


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
