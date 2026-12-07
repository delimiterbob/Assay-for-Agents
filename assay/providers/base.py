"""The provider interface for the review stage.

A neutral request (stage3_api.req) holds: custom_id, kind, provider, model, cases, system, schema, user and
max_tokens. Every provider asks for effort "high" and structured JSON output that follows the request's schema.

Methods:
  make_client()                         a client with the provider's standard credentials (never printed or saved)
  request(r) -> payload                 the provider's request body for one neutral request
  count_input_tokens(client, payload)   -> (n, "exact" | "estimated")
  submit(client, items) -> batch_id     items: [(custom_id, payload)], all for this provider
                                        (and for one model, when one_model_per_batch is set)
  poll(client, batch_id) -> dict        {"status": "in_progress" | "ended" | "failed" | "expired",
                                         "native_status": the provider's own word, "counts": {...}}
  results(client, batch_id, model=None) yields one dict per answered request (model: the model the batch record
                                        names, for providers that check the answering model):
                                          custom_id, text (the raw JSON string, or None), stop ("done" | "cut_off" |
                                          "refused" | "error"), usage (input_tokens, output_tokens,
                                          cached_input_tokens, reasoning_tokens where known, else None, and
                                          reported_cost_usd where the provider reports a cost), model,
                                          error (None or a short string), native (provider fields kept in the raw log)
  cost_usd(usage, price)                the batch cost of one answer from its usage and a prices.json row
  validates_answers, answer_schema(r)   when set, stage3_api.py checks each parsed answer against answer_schema(r)
                                        (schema_errors below) and logs an answer off the schema as a problem

A refusal, a cut-off or an empty answer is logged by stage3_api.py as a problem. No provider ever answers a request
with another model.
"""
import math

STOPS = ("done", "cut_off", "refused", "error")
STATUSES = ("in_progress", "ended", "failed", "expired")
TERMINAL = ("ended", "failed", "expired")


class Provider:
    name = None
    one_model_per_batch = False   # True when a batch may hold only one model
    count_delay_s = 0.25          # pause between token-count calls
    validates_answers = False     # True: stage3_api.py checks each parsed answer against the request's schema

    def make_client(self):
        raise NotImplementedError

    def request(self, r):
        raise NotImplementedError

    def answer_schema(self, r):
        """The schema an answer is checked against when validates_answers is set: the one the request sent."""
        return r["schema"]

    def count_input_tokens(self, client, payload):
        raise NotImplementedError

    def submit(self, client, items):
        raise NotImplementedError

    def poll(self, client, batch_id):
        raise NotImplementedError

    def results(self, client, batch_id, model=None):
        raise NotImplementedError

    def cost_usd(self, usage, price):
        """Batch cost: (input x input price + output x output price) x batch multiplier, per 1M tokens."""
        a, b, batch = price
        return batch * (usage["input_tokens"] * a + usage["output_tokens"] * b) / 1e6


def chars_estimate(*texts):
    """About 4 characters per token: a rough input-token estimate when no counting endpoint answers."""
    return int(math.ceil(sum(len(t or "") for t in texts) / 4.0))


def schema_errors(value, schema, path="$", limit=5):
    """Where a parsed answer breaks the request's JSON schema (the subset our schemas use: type, enum, properties,
    required, additionalProperties false, items, anyOf). An empty list means it fits. For providers whose structured
    output may be only a hint."""
    errs = []
    _check(value, schema, path, errs, limit)
    return errs[:limit]


_TYPES = {"object": dict, "array": list, "string": str, "boolean": bool, "null": type(None)}


def _type_ok(v, t):
    if t == "integer":
        return isinstance(v, int) and not isinstance(v, bool)
    if t == "number":
        return isinstance(v, (int, float)) and not isinstance(v, bool)
    return isinstance(v, _TYPES.get(t, object))


def _check(v, s, path, errs, limit):
    if len(errs) >= limit or not isinstance(s, dict):
        return
    if "anyOf" in s:
        if not any(not schema_errors(v, x, path, 1) for x in s["anyOf"]):
            errs.append("%s matches no anyOf option" % path)
        return
    t = s.get("type")
    if t is not None and not any(_type_ok(v, x) for x in (t if isinstance(t, list) else [t])):
        errs.append("%s is not %s" % (path, t))
        return
    if "enum" in s and v not in s["enum"]:
        errs.append("%s is not one of the allowed values" % path)
        return
    if isinstance(v, dict):
        props = s.get("properties") or {}
        for k in s.get("required") or []:
            if k not in v:
                errs.append("%s.%s is missing" % (path, k))
        if s.get("additionalProperties") is False:
            for k in v:
                if k not in props:
                    errs.append("%s.%s is not allowed" % (path, k))
        for k, sub in props.items():
            if k in v:
                _check(v[k], sub, "%s.%s" % (path, k), errs, limit)
    elif isinstance(v, list) and "items" in s:
        for i, x in enumerate(v):
            _check(x, s["items"], "%s[%d]" % (path, i), errs, limit)


def result(custom_id, text=None, stop="done", usage=None, model=None, error=None, native=None):
    """One normalized result row."""
    if stop not in STOPS:
        raise ValueError("unknown stop %r" % stop)
    u = {"input_tokens": 0, "output_tokens": 0, "cached_input_tokens": 0, "reasoning_tokens": None}
    u.update(usage or {})
    return {"custom_id": custom_id, "text": text, "stop": stop, "usage": u, "model": model, "error": error,
            "native": native or {}}
