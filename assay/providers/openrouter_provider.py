"""OpenRouter: its documented REST API on /api/v1, through Python's standard library (urllib.request).

Built from OpenRouter's API docs (read 2026-12-07). NOT YET RUN AGAINST THE LIVE API. Every detail the docs did not
state, or stated two ways, is marked "unverified" in a comment, and the code takes the cautious path.

Why not an SDK: the OpenAI SDK cannot send OpenRouter's batch body (JSON with the requests inline, not an uploaded
JSONL file), and no other SDK is assumed installed. All HTTP goes through one small transport function
(CONFIG["transport"]), so tests replace it and never touch the network.

- Requests: a Responses API body built as in openai_provider.py: instructions, input, text.format json_schema strict
  (the same strict_schema conversion, imported), reasoning effort "high", max_output_tokens, and a provider object
  {require_parameters: true, data_collection: "deny"} (plus zdr: true when the judge config asks for it). No
  `models` array, so OpenRouter never falls back to another model.
- Judge options (unit config, per judge): mode "batch" (default) or "sync", zdr (default false), data_collection
  (default "deny"). zdr with batch stops the run: OpenRouter batches cannot use zero data retention.
- Batch: POST /batches with {endpoint, model, completion_window, requests}, in that key order. One model per batch.
  Poll GET /batches/{id}; results GET /batches/{id}/results, paged with the cursor until has_more is false.
- Sync: each request is sent to POST /responses in the foreground, one at a time, with retries on 429, 502, 503 and
  a transient 402. The answers are kept in <run>/stage3/openrouter_sync/<id>.jsonl, so poll and collect work as
  for a batch.
- Token count: no endpoint, so a chars/4 estimate times 1.15, marked "estimated".
- Prices: assay/prices.json if it has the model, else OpenRouter's model list (fetch_prices), saved by the dry run.

Credentials: OPENROUTER_API_KEY, read from the environment only to build the Authorization header of each call.
The key and the header are never printed, logged, saved or put in an error message.
"""
import hashlib
import json
import math
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request

from .base import Provider, chars_estimate, result
from .openai_provider import strict_schema

BASE_URL = "https://openrouter.ai/api/v1"
# unverified: the docs use OPENROUTER_API_KEY in every example but never call it the standard name
KEY_ENV = "OPENROUTER_API_KEY"
TITLE = "Assay for Agents"
# unverified: the stability label of OpenRouter's Responses API (beta or not) is not stated
ENDPOINT = "/v1/responses"
TIMEOUT_S = 60            # GET calls
SUBMIT_TIMEOUT_S = 300    # a batch submit carries every request; a submit that times out may still have been taken
SYNC_TIMEOUT_S = 600      # one sync answer at effort "high" can take minutes (our choice, not from the docs)
SYNC_PAUSE_S = 1.0        # pause between sync requests
MAX_RETRIES = 4           # sync: retries after the first try
RETRY_STATUSES = (429, 502, 503)
TRANSIENT_402 = "openrouter_in_flight_budget"
MAX_RETRY_AFTER_S = 600   # a longer Retry-After is cut to this
RESULTS_PAGE = 1000       # the documented maximum page size
TOKEN_MARGIN = 1.15       # safety margin on the chars/4 token estimate
BATCH_MULTIPLIER = 1.0    # the batch price is not in the model list, so no discount is assumed (errs high)
SYNC_PREFIX = "orsync_"
MODES = ("batch", "sync")
DATA_COLLECTION = ("deny", "allow")
OPTION_DEFAULTS = {"mode": "batch", "zdr": False, "data_collection": "deny"}
ZDR_BATCH_STOP = ("OpenRouter batches cannot use zero data retention and keep prompts for 30 days: set "
                  "\"mode\": \"sync\" to use \"zdr\": true, or drop zdr")

# Batch status -> normalized status
STATUS = {"validating": "in_progress", "in_progress": "in_progress", "finalizing": "in_progress",
          "settling": "in_progress", "completed": "ended", "cancelled": "ended", "failed": "failed",
          "expired": "expired"}


class TransportError(Exception):
    """A network failure. Its text names only the kind of failure, never a URL's headers or the key."""


def urllib_transport(method, url, headers, data, timeout):
    """One HTTP call. Returns (status, headers with lower-case names, body bytes). An HTTP error status is returned,
    not raised. Anything else (DNS, refused connection, timeout) raises TransportError with the failure's type only."""
    rq = urllib.request.Request(url, data=data, method=method, headers=headers)
    try:
        with urllib.request.urlopen(rq, timeout=timeout) as resp:
            return resp.status, {k.lower(): v for k, v in resp.headers.items()}, resp.read()
    except urllib.error.HTTPError as e:
        hdrs = {k.lower(): v for k, v in (e.headers.items() if e.headers else [])}
        try:
            body = e.read()
        except Exception:
            body = b""
        return e.code, hdrs, body
    except Exception as e:   # URLError, timeout, OSError: the message could carry request details, so drop it
        raise TransportError("network error (%s) calling %s %s" % (type(e).__name__, method, _path_of(url)))


def _sleep(s):
    time.sleep(s)


# stage3_api.py sets store_dir; tests replace transport and sleep
CONFIG = {"transport": urllib_transport, "sleep": _sleep, "store_dir": None, "pause_s": SYNC_PAUSE_S,
          "base_url": BASE_URL}


def _path_of(url):
    return urllib.parse.urlsplit(url).path


_SECRETISH = re.compile(r"(?i)bearer\s+\S+|\bsk-[A-Za-z0-9_\-]{6,}")


def safe(text, n=300):
    """Server text for a message or a log: any bearer token or key-shaped string removed, cut to n characters."""
    s = _SECRETISH.sub("[redacted]", str(text if text is not None else ""))
    return s if len(s) <= n else s[:n] + "..."


def options(model, value):
    """The OpenRouter judge options from a review_models entry, with defaults. Stops on a bad value, and on zdr with
    batch mode."""
    value = value if isinstance(value, dict) else {}
    out = {}
    mode = value.get("mode", OPTION_DEFAULTS["mode"])
    if mode not in MODES:
        raise SystemExit("review model openrouter/%s: mode %r is not \"batch\" or \"sync\"" % (model, mode))
    zdr = value.get("zdr", OPTION_DEFAULTS["zdr"])
    if not isinstance(zdr, bool):
        raise SystemExit("review model openrouter/%s: zdr must be true or false" % model)
    dc = value.get("data_collection", OPTION_DEFAULTS["data_collection"])
    if dc not in DATA_COLLECTION:
        raise SystemExit("review model openrouter/%s: data_collection %r is not \"deny\" or \"allow\"" % (model, dc))
    if zdr and mode == "batch":
        raise SystemExit("review model openrouter/%s: %s" % (model, ZDR_BATCH_STOP))
    out.update(mode=mode, zdr=zdr, data_collection=dc)
    return out


def model_ok(asked, got):
    """The answering model is the one asked for: the same slug, or the slug with a dated suffix (-YYYYMMDD)."""
    # unverified: the form of the answering model's ID in a response. The docs say `model` is the model actually
    # used; a dated suffix is accepted as the same model, any other difference is a mismatch.
    if not asked or not got:
        return False
    return got == asked or re.fullmatch(re.escape(asked) + r"-\d{8}", got) is not None


def _headers(auth, has_body):
    h = {"Accept": "application/json", "X-OpenRouter-Title": TITLE}
    if has_body:
        h["Content-Type"] = "application/json"
    if auth:
        key = os.environ.get(KEY_ENV)
        if not key:
            raise SystemExit("%s is not set: stop (METHOD 7.9)" % KEY_ENV)
        h["Authorization"] = "Bearer " + key
    return h


def call(method, path, body=None, auth=True, timeout=TIMEOUT_S, query=None):
    """One call to the OpenRouter API through CONFIG["transport"]. Returns (status, headers, parsed JSON or None).
    `body` is bytes or a JSON-able object (dumped without sorting, so its key order is kept)."""
    url = CONFIG["base_url"] + path
    if query:
        url += "?" + urllib.parse.urlencode(query)
    data = None
    if body is not None:
        data = body if isinstance(body, bytes) else json.dumps(body, ensure_ascii=False).encode("utf-8")
    status, hdrs, raw = CONFIG["transport"](method, url, _headers(auth, data is not None), data, timeout)
    try:
        parsed = json.loads(raw.decode("utf-8")) if raw else None
    except (ValueError, UnicodeDecodeError):
        parsed = None
    return status, {k.lower(): v for k, v in (hdrs or {}).items()}, parsed


def error_of(parsed):
    """(code, message, limit_source) from an error body {"error": {"code", "message", "metadata"}}."""
    err = (parsed or {}).get("error") if isinstance(parsed, dict) else None
    if not isinstance(err, dict):
        return None, None, None
    meta = err.get("metadata") if isinstance(err.get("metadata"), dict) else {}
    # unverified: where limit_source sits in a 402 body. The docs list its values; error.metadata is assumed,
    # with a top-level error.limit_source as a fallback.
    return err.get("code"), safe(err.get("message")), meta.get("limit_source") or err.get("limit_source")


def _http_stop(what, status, parsed):
    code, msg, src = error_of(parsed)
    bits = ["HTTP %s" % status]
    if code is not None:
        bits.append("code %s" % safe(code, 60))
    if src:
        bits.append("limit_source %s" % safe(src, 60))
    if msg:
        bits.append(msg)
    return SystemExit("OpenRouter %s failed: %s" % (what, ", ".join(bits)))


def retry_after_s(hdrs, attempt):
    """Seconds to wait before a retry: the Retry-After header in seconds when given, else 2, 4, 8, 16 seconds."""
    v = (hdrs or {}).get("retry-after")
    try:
        s = float(v)
        if s >= 0:
            return min(s, MAX_RETRY_AFTER_S)
    except (TypeError, ValueError):
        pass   # unverified: Retry-After as an HTTP date is not parsed; the backoff below is used instead
    return min(2.0 * 2 ** attempt, MAX_RETRY_AFTER_S)


# ---------------------------------------------------------------- prices
_MODELS_CACHE = {}


def fetch_prices(models):
    """Price rows for OpenRouter models from GET /models (no key needed), fetched at most once per process.
    pricing.prompt and pricing.completion are strings in USD per token, turned into USD per 1M tokens.
    Stops if a model is missing, if a price is missing or "-1" (a dynamic router), or if it is "0" (free) for a
    model whose ID does not end in ":free"."""
    if "data" not in _MODELS_CACHE:
        status, _, parsed = call("GET", "/models", auth=False)
        # unverified: the model list is under "data" (the docs show the fields of each model, not the wrapper)
        if status != 200 or not isinstance(parsed, dict) or not isinstance(parsed.get("data"), list):
            raise _http_stop("model list (GET /models)", status, parsed)
        _MODELS_CACHE["data"] = {m.get("id"): m for m in parsed["data"] if isinstance(m, dict)}
        _MODELS_CACHE["at"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    rows = []
    for model in models:
        m = _MODELS_CACHE["data"].get(model)
        if m is None:
            raise SystemExit("openrouter model %r is not in OpenRouter's model list (GET /models): check the ID "
                             "against the live list; nothing was sent" % model)
        pr = m.get("pricing") or {}
        vals = []
        for k in ("prompt", "completion"):
            v = pr.get(k)
            if v is None or str(v).strip() == "-1":
                raise SystemExit("openrouter model %s has no fixed %s price in the model list (%r): stop"
                                 % (model, k, v))
            try:
                f = float(v)
            except (TypeError, ValueError):
                raise SystemExit("openrouter model %s: %s price %r is not a number: stop" % (model, k, v))
            if f < 0:
                raise SystemExit("openrouter model %s: %s price %r is negative: stop" % (model, k, v))
            if f == 0 and not model.endswith(":free"):
                raise SystemExit("openrouter model %s lists a %s price of 0 but is not a :free model: stop"
                                 % (model, k))
            vals.append(f * 1e6)
        rows.append({"provider": "openrouter", "model": model, "input_per_1M": vals[0], "output_per_1M": vals[1],
                     "batch_discount": BATCH_MULTIPLIER, "prompt_per_token": str(pr.get("prompt")),
                     "completion_per_token": str(pr.get("completion")), "fetched_at": _MODELS_CACHE["at"],
                     "source": "OpenRouter GET /api/v1/models list price; the batch price is not in that list, so "
                               "the batch multiplier is 1.0 and the estimate errs high"})
    return rows


# ---------------------------------------------------------------- results
def _usage(body):
    u = (body or {}).get("usage") or {}
    cost = u.get("cost")
    # unverified: usage.cost is "in credits"; credits are taken as USD (the key's budget fields are named *_usd)
    reported = float(cost) if isinstance(cost, (int, float)) and not isinstance(cost, bool) else None
    return {"input_tokens": u.get("input_tokens") or 0, "output_tokens": u.get("output_tokens") or 0,
            "cached_input_tokens": (u.get("input_tokens_details") or {}).get("cached_tokens") or 0,
            "reasoning_tokens": (u.get("output_tokens_details") or {}).get("reasoning_tokens"),
            "reported_cost_usd": reported}


def parse_response(cid, code, body, asked_model):
    """One Responses answer (HTTP status and body) -> a normalized result."""
    body = body if isinstance(body, dict) else {}
    usage = _usage(body)
    got = body.get("model")
    status = body.get("status")
    reason = (body.get("incomplete_details") or {}).get("reason")
    native = {"status": status, "status_code": code, "incomplete_reason": reason, "response_model": got}
    ecode, emsg, src = error_of(body)
    if "error" in body and body.get("error"):
        # an error object can come with HTTP 200 and no answer: always an error
        native["error"] = {"code": ecode, "message": emsg, "limit_source": src}
        return result(cid, stop="error", error="openrouter error %s" % safe(ecode or emsg or "unknown", 80),
                      usage=usage, model=got, native=native)
    if code != 200:
        return result(cid, stop="error", error="HTTP %s" % code, usage=usage, model=got, native=native)
    if not model_ok(asked_model, got):
        native["model_mismatch"] = True
        return result(cid, text=None, stop="error", error="model_mismatch: asked %s, answered by %s"
                      % (asked_model, safe(got, 120)), usage=usage, model=got, native=native)
    texts, refusal = [], None
    for item in body.get("output") or []:
        if not isinstance(item, dict) or item.get("type") != "message":
            continue   # reasoning items and others carry no answer text
        for part in item.get("content") or []:
            if part.get("type") == "refusal":
                refusal = part.get("refusal") or ""
            elif part.get("type") == "output_text":
                texts.append(part.get("text") or "")
    if refusal is not None or reason == "content_filter":
        native["refusal"] = safe(refusal or "", 500)
        return result(cid, text=None, stop="refused", usage=usage, model=got, native=native)
    # unverified: a top-level output_text in the raw body; used only when no output_text part is found
    text = "".join(texts) if texts else body.get("output_text")
    if status == "incomplete":
        if reason == "max_output_tokens":
            return result(cid, text=text, stop="cut_off", usage=usage, model=got, native=native)
        return result(cid, text=text, stop="error", error="response incomplete (%s)" % safe(reason, 60),
                      usage=usage, model=got, native=native)
    if status == "completed":
        return result(cid, text=text, stop="done", usage=usage, model=got, native=native)
    return result(cid, text=text, stop="error", error="response %s" % safe(status, 60), usage=usage, model=got,
                  native=native)


def parse_batch_entry(entry, asked_model):
    """One entry of GET /batches/{id}/results -> a normalized result."""
    cid = entry.get("custom_id")
    if entry.get("error"):
        if isinstance(entry["error"], dict):
            code, msg, src = error_of({"error": entry["error"]})
        else:
            code, msg, src = None, safe(entry["error"]), None
        return result(cid, stop="error", error="openrouter error %s" % safe(code or msg or "unknown", 80),
                      native={"error": {"code": code, "message": msg, "limit_source": src}})
    resp = entry.get("response")
    # unverified: the shape of `response`. Taken as the Responses body itself; an OpenAI-style wrapper
    # {"status_code", "body"} is unwrapped if it appears.
    if isinstance(resp, dict) and "body" in resp and "status_code" in resp:
        return parse_response(cid, resp.get("status_code"), resp.get("body"), asked_model)
    if not isinstance(resp, dict):
        return result(cid, stop="error", error="no response in the batch result", native={})
    return parse_response(cid, 200, resp, asked_model)


class OpenRouter(Provider):
    name = "openrouter"
    one_model_per_batch = True   # "model: one per batch"
    count_delay_s = 0.0          # no counting endpoint: nothing is called
    validates_answers = True     # stage3_api.py checks each answer against the request's schema

    def make_client(self):
        """No call is made and the key is not read here; each call reads it for its own header."""
        return {"store_dir": CONFIG.get("store_dir")}

    def request(self, r):
        opts = options(r["model"], r.get("provider_options") or {})
        prov = {"require_parameters": True, "data_collection": opts["data_collection"]}
        if opts["zdr"]:
            prov["zdr"] = True
        # unverified: that a batch honours a provider object inside each request body (the batch docs show a
        # batch-level provider with only `only` and `allow_fallbacks`), and that `model` may be repeated in the body.
        # unverified: that a single `model` and no `models` array means no fallback to another model (an inference
        # from the routing docs); parse_response also rejects an answer from any other model.
        # unverified: strict json_schema enforcement varies by provider, and the docs conflict on what happens when
        # it is unsupported (fails, or is ignored). require_parameters excludes providers that lack a parameter, and
        # stage3_api.py checks every answer against the schema (validates_answers below).
        body = {"model": r["model"],
                "instructions": r["system"],
                "input": r["user"],
                "text": {"format": {"type": "json_schema", "name": "assay_" + r["kind"],
                                    "schema": strict_schema(r["schema"]), "strict": True}},
                "reasoning": {"effort": "high"},
                "max_output_tokens": r["max_tokens"],
                "provider": prov}
        return {"mode": opts["mode"], "body": body}

    def answer_schema(self, r):
        return strict_schema(r["schema"])   # the strict form the request sent

    def count_input_tokens(self, client, payload):
        b = payload["body"]
        schema_txt = json.dumps(b["text"]["format"]["schema"], sort_keys=True)
        n = chars_estimate(b["instructions"], b["input"], schema_txt)
        return int(math.ceil(n * TOKEN_MARGIN)), "estimated"

    def cost_usd(self, usage, price):
        """Cost from usage at the price basis, on the cautious side as for OpenAI. OpenRouter's own usage.cost is
        logged beside it (reported_cost_usd)."""
        # unverified: whether input_tokens already includes the cached tokens and output_tokens the reasoning tokens.
        # Both are added again, at the full prices, so this may overstate and never understates.
        a, b, batch = price
        inp = (usage.get("input_tokens") or 0) + (usage.get("cached_input_tokens") or 0)
        out = (usage.get("output_tokens") or 0) + (usage.get("reasoning_tokens") or 0)
        return batch * (inp * a + out * b) / 1e6

    # ------------------------------------------------------------ key
    def key_limit(self, client):
        """data.limit_remaining from GET /key: None when the key has no limit."""
        status, _, parsed = call("GET", "/key")
        if status != 200 or not isinstance(parsed, dict):
            raise _http_stop("key check (GET /key)", status, parsed)
        v = (parsed.get("data") or {}).get("limit_remaining")
        # unverified: limit_remaining is in USD (credits); the docs do not name its unit
        return None if v is None else float(v)

    # ------------------------------------------------------------ send
    def submit(self, client, items):
        models = sorted({pl["body"]["model"] for _, pl in items})
        if len(models) != 1:
            raise SystemExit("an OpenRouter batch holds one model; got %s" % models)
        modes = sorted({pl["mode"] for _, pl in items})
        if len(modes) != 1:
            raise SystemExit("the judges that use openrouter/%s ask for different modes (%s): give them the same "
                             "mode" % (models[0], ", ".join(modes)))
        if modes[0] == "sync":
            return self._submit_sync(client, items, models[0])
        if any(pl["body"]["provider"].get("zdr") for _, pl in items):
            raise SystemExit(ZDR_BATCH_STOP)
        # unverified: the most requests one batch may hold (not stated; OpenRouter answers 413 above it)
        body = {"endpoint": ENDPOINT, "model": models[0], "completion_window": "24h",
                "requests": [{"custom_id": cid, "body": pl["body"]} for cid, pl in items]}
        try:
            status, _, parsed = call("POST", "/batches", body=body, timeout=SUBMIT_TIMEOUT_S)
        except TransportError as e:
            raise SystemExit("%s. OpenRouter may have taken the batch for openrouter/%s anyway: check your OpenRouter "
                             "account's batches before sending again, so nothing is paid twice" % (e, models[0]))
        if status == 402:
            _, msg, src = error_of(parsed)
            raise SystemExit("OpenRouter refused the batch with 402 (limit_source: %s)%s: nothing was sent for "
                             "openrouter/%s. Add credit or raise the key's limit, then send again"
                             % (src or "not given", (": " + msg) if msg else "", models[0]))
        if status not in (200, 201, 202) or not isinstance(parsed, dict) or not parsed.get("id"):
            raise _http_stop("batch submit (POST /batches)", status, parsed)
        return parsed["id"]

    def _sync_path(self, client, bid):
        store = client.get("store_dir")
        if not store:
            raise SystemExit("the openrouter provider needs a store folder for sync mode (stage3_api.py sets it)")
        return os.path.join(store, bid + ".jsonl")

    def _submit_sync(self, client, items, model):
        h = hashlib.sha256()
        for cid, pl in items:
            h.update(("%s|%s\n" % (cid, model)).encode("utf-8"))
        bid = SYNC_PREFIX + h.hexdigest()[:16]
        path = self._sync_path(client, bid)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        if os.path.exists(path):
            raise SystemExit("%s already exists: these requests were sent; poll and collect them" % path)
        part = path + ".part"
        done = {}
        if os.path.exists(part):   # an earlier send stopped part way: keep its answers, send only the rest
            for ln in open(part, encoding="utf-8"):
                if ln.strip():
                    row = json.loads(ln)
                    done[row["custom_id"]] = row
        stop_reason = None
        with open(part, "a", encoding="utf-8", newline="\n") as f:
            first = True
            for cid, pl in items:
                if cid in done:
                    continue
                if stop_reason:
                    row = {"custom_id": cid, "model": model, "status_code": None, "body": None, "attempts": 0,
                           "error": "not sent: " + stop_reason}
                else:
                    if not first and CONFIG["pause_s"]:
                        CONFIG["sleep"](CONFIG["pause_s"])
                    first = False
                    row, stop_reason = self._send_one(cid, pl["body"], model)
                f.write(json.dumps(row, sort_keys=True, ensure_ascii=False) + "\n")
                f.flush()
        os.replace(part, path)
        if stop_reason:
            print("openrouter sync stopped: %s; the requests not sent are logged as errors" % stop_reason, flush=True)
        return bid

    @staticmethod
    def _stored_body(status, parsed):
        """What is kept on disk of one sync reply: an answer whole, but of an error reply only its code, a cleaned
        message, the limit_source, and the model, status and usage if given."""
        if not isinstance(parsed, dict):
            return None
        if status == 200 and not parsed.get("error"):
            return parsed
        code, msg, src = error_of(parsed)
        out = {k: parsed[k] for k in ("model", "status", "usage") if k in parsed}
        out["error"] = {"code": code, "message": msg, "metadata": {"limit_source": src}}
        return out

    def _send_one(self, cid, body, model):
        """Send one request, with retries. Returns (stored row, a reason to stop sending or None)."""
        attempt = 0
        while True:
            try:
                status, hdrs, parsed = call("POST", "/responses", body=body, timeout=SYNC_TIMEOUT_S)
            except TransportError as e:
                # not retried: the request may have been answered and billed
                return ({"custom_id": cid, "model": model, "status_code": None, "body": None,
                         "attempts": attempt + 1, "error": safe(e)}, None)
            _, msg, src = error_of(parsed)
            transient = status in RETRY_STATUSES or (status == 402 and src == TRANSIENT_402)
            if transient and attempt < MAX_RETRIES:
                CONFIG["sleep"](retry_after_s(hdrs, attempt))
                attempt += 1
                continue
            row = {"custom_id": cid, "model": model, "status_code": status, "body": self._stored_body(status, parsed),
                   "attempts": attempt + 1}
            if transient:
                row["error"] = "HTTP %s after %d retries%s" % (status, MAX_RETRIES,
                                                               (" (limit_source %s)" % src) if src else "")
                return row, None
            if status in (401, 402):
                # a bad key or no credit: every later request would fail the same way
                return row, "HTTP %s%s" % (status, (" (limit_source %s)" % src) if src else "")
            return row, None

    # ------------------------------------------------------------ poll and results
    def poll(self, client, batch_id):
        if batch_id.startswith(SYNC_PREFIX):
            ok = os.path.exists(self._sync_path(client, batch_id))
            return {"status": "ended" if ok else "failed", "native_status": "sync" if ok else "missing",
                    "counts": {}}
        try:
            status, _, parsed = call("GET", "/batches/" + urllib.parse.quote(batch_id, safe=""))
        except TransportError as e:
            return {"status": "in_progress", "native_status": safe(e, 80), "counts": {}}
        if status in (429, 500, 502, 503, 504):
            return {"status": "in_progress", "native_status": "HTTP %s" % status, "counts": {}}
        if status != 200 or not isinstance(parsed, dict):
            raise _http_stop("batch poll (GET /batches/{id})", status, parsed)
        st = parsed.get("status")
        rc = parsed.get("request_counts") or {}
        counts = {k: rc.get(k) for k in ("total", "completed", "failed") if k in rc}
        return {"status": STATUS.get(st, "in_progress"), "native_status": st, "counts": counts}

    def results(self, client, batch_id, model=None):
        if batch_id.startswith(SYNC_PREFIX):
            for ln in open(self._sync_path(client, batch_id), encoding="utf-8"):
                if not ln.strip():
                    continue
                row = json.loads(ln)
                asked = model or row.get("model")
                if row.get("error"):
                    yield result(row["custom_id"], stop="error", error=safe(row["error"], 200),
                                 usage=_usage(row.get("body")) if isinstance(row.get("body"), dict) else None,
                                 native={"status_code": row.get("status_code"), "attempts": row.get("attempts")})
                    continue
                res = parse_response(row["custom_id"], row.get("status_code"), row.get("body"), asked)
                res["native"]["attempts"] = row.get("attempts")
                yield res
            return
        if not model:
            raise SystemExit("the batch record names no model for OpenRouter batch %s: cannot check the answering "
                             "model" % batch_id)
        cursor, seen = None, set()
        path = "/batches/" + urllib.parse.quote(batch_id, safe="") + "/results"
        while True:
            q = {"limit": RESULTS_PAGE}
            if cursor:
                q["cursor"] = cursor   # unverified: the name of the cursor query parameter
            status, _, parsed = call("GET", path, query=q)
            if status != 200 or not isinstance(parsed, dict):
                raise _http_stop("batch results (GET /batches/{id}/results)", status, parsed)
            # unverified: the name of the list of entries; "data" is assumed, "results" accepted
            entries = parsed.get("data")
            if entries is None:
                entries = parsed.get("results") or []
            for e in entries:
                if not isinstance(e, dict) or e.get("custom_id") in seen:
                    continue
                seen.add(e.get("custom_id"))
                yield parse_batch_entry(e, model)
            if not parsed.get("has_more"):
                return
            nxt = parsed.get("next_cursor")
            if not nxt or nxt == cursor:
                raise SystemExit("OpenRouter batch results say has_more but give no new cursor: stop")
            cursor = nxt


PROVIDER = OpenRouter()
