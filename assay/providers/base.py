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
  results(client, batch_id)             yields one dict per answered request:
                                          custom_id, text (the raw JSON string, or None), stop ("done" | "cut_off" |
                                          "refused" | "error"), usage (input_tokens, output_tokens,
                                          cached_input_tokens, reasoning_tokens where known, else None), model,
                                          error (None or a short string), native (provider fields kept in the raw log)
  cost_usd(usage, price)                the batch cost of one answer from its usage and a prices.json row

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

    def make_client(self):
        raise NotImplementedError

    def request(self, r):
        raise NotImplementedError

    def count_input_tokens(self, client, payload):
        raise NotImplementedError

    def submit(self, client, items):
        raise NotImplementedError

    def poll(self, client, batch_id):
        raise NotImplementedError

    def results(self, client, batch_id):
        raise NotImplementedError

    def cost_usd(self, usage, price):
        """Batch cost: (input x input price + output x output price) x batch multiplier, per 1M tokens."""
        a, b, batch = price
        return batch * (usage["input_tokens"] * a + usage["output_tokens"] * b) / 1e6


def chars_estimate(*texts):
    """About 4 characters per token: a rough input-token estimate when no counting endpoint answers."""
    return int(math.ceil(sum(len(t or "") for t in texts) / 4.0))


def result(custom_id, text=None, stop="done", usage=None, model=None, error=None, native=None):
    """One normalized result row."""
    if stop not in STOPS:
        raise ValueError("unknown stop %r" % stop)
    u = {"input_tokens": 0, "output_tokens": 0, "cached_input_tokens": 0, "reasoning_tokens": None}
    u.update(usage or {})
    return {"custom_id": custom_id, "text": text, "stop": stop, "usage": u, "model": model, "error": error,
            "native": native or {}}
