"""Anthropic: the Claude API through the official `anthropic` Python SDK.

The calls are the ones 0.1 made, unchanged: Message Batches (50% off), the free token-counting endpoint, adaptive
thinking, effort "high" and structured output through output_config.format (json_schema). Batches cannot set
fallbacks, and a refusal is logged as a problem: the reviewing model is never swapped.

Credentials: the SDK's own default (ANTHROPIC_API_KEY, or a profile from `ant auth login`). The key is never
printed, logged, saved or copied into another variable name.
"""
from .base import Provider, result

# stop_reason -> normalized stop. Any other stop_reason counts as "done", and the answer is parsed as usual.
STOP = {"end_turn": "done", "stop_sequence": "done", "max_tokens": "cut_off",
        "model_context_window_exceeded": "cut_off", "refusal": "refused"}


class Anthropic(Provider):
    name = "anthropic"
    one_model_per_batch = False   # one Message Batch may mix models

    def make_client(self):
        try:
            import anthropic
        except ImportError:
            raise SystemExit("the anthropic SDK cannot be imported: stop (METHOD 7.9)")
        return anthropic.Anthropic(max_retries=6)

    def request(self, r):
        return {"model": r["model"], "max_tokens": r["max_tokens"], "thinking": {"type": "adaptive"},
                "output_config": {"effort": "high", "format": {"type": "json_schema", "schema": r["schema"]}},
                "system": r["system"], "messages": [{"role": "user", "content": r["user"]}]}

    def count_input_tokens(self, client, payload):
        pr = payload
        n = client.messages.count_tokens(model=pr["model"], system=pr["system"], messages=pr["messages"],
                                         thinking=pr["thinking"], output_config=pr["output_config"]).input_tokens
        return n, "exact"

    def submit(self, client, items):
        from anthropic.types.message_create_params import MessageCreateParamsNonStreaming
        from anthropic.types.messages.batch_create_params import Request
        batch = client.messages.batches.create(requests=[
            Request(custom_id=cid, params=MessageCreateParamsNonStreaming(**pr)) for cid, pr in items])
        return batch.id

    def poll(self, client, batch_id):
        bt = client.messages.batches.retrieve(batch_id)
        rc = bt.request_counts
        counts = {"processing": rc.processing, "succeeded": rc.succeeded, "errored": rc.errored,
                  "canceled": rc.canceled, "expired": rc.expired}
        return {"status": "ended" if bt.processing_status == "ended" else "in_progress",
                "native_status": bt.processing_status, "counts": counts}

    def results(self, client, batch_id, model=None):
        for res in client.messages.batches.results(batch_id):
            if res.result.type != "succeeded":
                # errored, canceled or expired: no answer
                yield result(res.custom_id, stop="error", error=res.result.type, native={"type": res.result.type})
                continue
            m = res.result.message
            u = m.usage
            cc = u.cache_creation_input_tokens or 0
            cr = u.cache_read_input_tokens or 0
            usage = {"input_tokens": u.input_tokens, "output_tokens": u.output_tokens,
                     "cached_input_tokens": cr, "reasoning_tokens": None,
                     "cache_creation_input_tokens": cc, "cache_read_input_tokens": cr}
            text = next((bl.text for bl in m.content if bl.type == "text"), None)
            yield result(res.custom_id, text=text, stop=STOP.get(m.stop_reason, "done"), usage=usage, model=m.model,
                         native={"type": res.result.type, "stop_reason": m.stop_reason})

    def cost_usd(self, usage, price):
        """Batch cost with cache writes at 1.25x and cache reads at 0.1x the input price (as in 0.1)."""
        ia, oa, batch = price
        return batch * (usage["input_tokens"] * ia + usage["output_tokens"] * oa
                        + usage.get("cache_creation_input_tokens", 0) * ia * 1.25
                        + usage.get("cache_read_input_tokens", 0) * ia * 0.1) / 1e6


PROVIDER = Anthropic()
