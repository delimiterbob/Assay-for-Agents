"""Model providers for the review stage (stage3_api.py).

Each provider turns a neutral request (stage3_api.req) into its own payload, counts input tokens, sends a batch,
polls it and reads the results back in one normalized shape. See base.py for the interface.

  anthropic  the Claude API through the official `anthropic` SDK (Message Batches). Tested.
  openai     the OpenAI Batch API on /v1/responses through the official `openai` SDK. Built from OpenAI's docs,
             not yet run against the live API.
  openrouter OpenRouter's REST API (batch or sync, on /v1/responses) through the standard library. Tested live
             (Dec 2026) in sync and batch mode with Anthropic, OpenAI and Google models on the fixture team.
  fake       offline: replays answers from a file or writes schema-valid placeholders. For tests.

Prices are in assay/prices.json, one row per provider and model. An OpenRouter model with no row there is priced
from OpenRouter's model list at the dry run (stage3_api.py, stage3/openrouter_prices.json), with its batch price from
the list's "<model>:batch" entry. stage3_api.py prices an OpenRouter judge in sync mode at the list price.
"""
import json
import os

NAMES = ("anthropic", "openai", "openrouter", "fake")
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
        elif name == "openrouter":
            from . import openrouter_provider as mod
        else:
            from . import fake_provider as mod
        _LOADED[name] = mod.PROVIDER
    return _LOADED[name]


def judge(value, default_model, override=None):
    """A review_models entry as {"provider": ..., "model": ...}.
    A plain string (or nothing) is an Anthropic model, with the short names in MODEL_ALIASES.
    An openrouter judge also carries its options, with defaults: mode ("batch" or "sync"), zdr and data_collection,
    and reasoning when the config sets it.
    `override` (for example "fake") replaces the provider and keeps the model name (and any options)."""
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
        if prov == "openrouter":
            from . import openrouter_provider
            out.update(openrouter_provider.options(model, value))   # stops on zdr with batch mode
    else:
        raise SystemExit("review model %r is neither a model name nor {\"provider\": ..., \"model\": ...}" % (value,))
    if override:
        out["provider"] = override
    get(out["provider"])   # stops on an unknown provider
    return out


def as_recorded(j):
    """A judge as a manifest records it: an openrouter judge gets its effective reasoning option (the default when
    the config does not set one). Requests never carry the default, so a default judge's requests are unchanged."""
    if j.get("provider") == "openrouter" and "reasoning" not in j:
        from . import openrouter_provider
        return dict(j, reasoning=dict(openrouter_provider.REASONING_DEFAULT))
    return dict(j)


def judges(cfg, override=None):
    """{"primary": judge, "second": judge} from a unit config's review_models."""
    rm = cfg.get("review_models") or {}
    return {"primary": judge(rm.get("primary"), DEFAULT_MODELS[0], override),
            "second": judge(rm.get("second"), DEFAULT_MODELS[1], override)}


def cost_totals(usage):
    """The run's cost from stage3/api_usage.jsonl rows. Each row has cost_usd, computed from usage at the price basis;
    an OpenRouter row also has reported_cost_usd, OpenRouter's own usage.cost (or null). The total is the reported
    cost when every row has one, else the computed cost, and `cost_basis` says which."""
    computed = round(sum(u["cost_usd"] for u in usage), 4)
    rep = [u.get("reported_cost_usd") for u in usage]
    have = [x for x in rep if x is not None]
    all_reported = bool(usage) and len(have) == len(usage)
    return {"total_cost_usd": round(sum(have), 4) if all_reported else computed,
            "cost_basis": "reported by the provider on every row" if all_reported else
                          "computed from usage at the price basis",
            "computed_cost_usd": computed,
            "reported_cost_usd": round(sum(have), 4) if have else None,
            "rows_with_reported_cost": len(have)}


def load_prices(path=PRICES_PATH):
    """{(provider, model): row} from prices.json."""
    doc = json.load(open(path, encoding="utf-8"))
    return {(p["provider"], p["model"]): p for p in doc["prices"]}


def price(provider, model, table=None):
    """(input $/1M, output $/1M, batch multiplier) for a provider and model. The fake provider costs nothing.
    Stops if the table has no row for a real model: a run is never priced on a guess. (stage3_api.py adds the
    OpenRouter rows it fetched from OpenRouter's model list to the table it passes.)"""
    if provider == "fake":
        return (0.0, 0.0, 1.0)
    table = table if table is not None else load_prices()
    row = table.get((provider, model))
    if row is None:
        raise SystemExit("no price basis for review model %s/%s: add it to assay/prices.json" % (provider, model))
    return (float(row["input_per_1M"]), float(row["output_per_1M"]), float(row["batch_discount"]))
