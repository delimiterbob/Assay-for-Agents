"""Model providers for the review stage (stage3_api.py).

Each provider turns a neutral request (stage3_api.req) into its own payload, counts input tokens, sends a batch,
polls it and reads the results back in one normalized shape. See base.py for the interface.

  anthropic  the Claude API through the official `anthropic` SDK (Message Batches). Tested.
  openai     the OpenAI Batch API on /v1/responses through the official `openai` SDK. Built from OpenAI's docs,
             not yet run against the live API.
  fake       offline: replays answers from a file or writes schema-valid placeholders. For tests.

Prices are in assay/prices.json, one row per provider and model.
"""
import json
import os

NAMES = ("anthropic", "openai", "fake")
DEFAULT_PROVIDER = "anthropic"
# Short names for Claude models (a plain string in review_models means an Anthropic model).
MODEL_ALIASES = {"the evaluator's own model": "claude-opus-5-5", "opus": "claude-opus-5-5",
                 "sonnet": "claude-sonnet-5-5", "fable": "claude-fable-5-2"}
DEFAULT_MODELS = ("claude-opus-5-5", "claude-sonnet-5-5")   # METHOD 7.9 defaults (primary, second)
PRICES_PATH = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "prices.json")

_LOADED = {}


def get(name):
    """The provider object for a name in NAMES."""
    if name not in NAMES:
        raise SystemExit("unknown provider %r: use one of %s" % (name, ", ".join(NAMES)))
    if name not in _LOADED:
        if name == "anthropic":
            from . import anthropic_provider as mod
        elif name == "openai":
            from . import openai_provider as mod
        else:
            from . import fake_provider as mod
        _LOADED[name] = mod.PROVIDER
    return _LOADED[name]


def judge(value, default_model, override=None):
    """A review_models entry as {"provider": ..., "model": ...}.
    A plain string (or nothing) is an Anthropic model, with the short names in MODEL_ALIASES.
    `override` (for example "fake") replaces the provider and keeps the model name."""
    if value is None or value == "":
        out = {"provider": DEFAULT_PROVIDER, "model": default_model}
    elif isinstance(value, str):
        out = {"provider": DEFAULT_PROVIDER, "model": MODEL_ALIASES.get(value, value)}
    elif isinstance(value, dict):
        prov = value.get("provider") or DEFAULT_PROVIDER
        model = value.get("model") or (default_model if prov == DEFAULT_PROVIDER else None)
        if not model:
            raise SystemExit("review model %r names no model" % (value,))
        if prov == DEFAULT_PROVIDER:
            model = MODEL_ALIASES.get(model, model)
        out = {"provider": prov, "model": model}
    else:
        raise SystemExit("review model %r is neither a model name nor {\"provider\": ..., \"model\": ...}" % (value,))
    if override:
        out["provider"] = override
    get(out["provider"])   # stops on an unknown provider
    return out


def judges(cfg, override=None):
    """{"primary": judge, "second": judge} from a unit config's review_models."""
    rm = cfg.get("review_models") or {}
    return {"primary": judge(rm.get("primary"), DEFAULT_MODELS[0], override),
            "second": judge(rm.get("second"), DEFAULT_MODELS[1], override)}


def load_prices(path=PRICES_PATH):
    """{(provider, model): row} from prices.json."""
    doc = json.load(open(path, encoding="utf-8"))
    return {(p["provider"], p["model"]): p for p in doc["prices"]}


def price(provider, model, table=None):
    """(input $/1M, output $/1M, batch multiplier) for a provider and model. The fake provider costs nothing.
    Stops if prices.json has no row for a real model: a run is never priced on a guess."""
    if provider == "fake":
        return (0.0, 0.0, 1.0)
    table = table if table is not None else load_prices()
    row = table.get((provider, model))
    if row is None:
        raise SystemExit("no price basis for review model %s/%s: add it to assay/prices.json" % (provider, model))
    return (float(row["input_per_1M"]), float(row["output_per_1M"]), float(row["batch_discount"]))
