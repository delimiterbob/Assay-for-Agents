"""Fake: an offline provider for tests. No network, no key, no cost.

Answers come from a replay file when one is given (stage3_api.py --fake-answers <file>): a JSON object of
custom_id -> answer. A string is used as the raw answer text, an object or list is written out as JSON, and null
stands for a refusal. Every other request gets a schema-valid placeholder answer, made deterministically from the
schema and the custom_id: one answer per case for an "answers" list, each with its case ID, and enum values picked
by a hash. Usage counts are fake (about 4 characters per token).

A sent batch is kept as <run>/stage3/fake_batches/<batch id>.jsonl, so send, poll and collect can run as separate
commands, like the real providers. stage3_api.py sets CONFIG before it makes a client.
"""
import hashlib
import json
import os

from .base import Provider, chars_estimate, result

CONFIG = {"store_dir": None, "answers": None}


class FakeClient:
    def __init__(self, store_dir, answers):
        self.store_dir = store_dir
        self.answers = answers


def _h(*parts):
    return int(hashlib.sha256("|".join(str(p) for p in parts).encode("utf-8")).hexdigest()[:8], 16)


def placeholder(schema, key, cases=()):
    """A schema-valid answer, the same every time for the same schema, key and cases. With no cases given, the
    cases are the answer schema's own case enum (0.3.2 on), so each answer still names its case, not a hashed pick."""
    cases = list(cases) or _case_enum(schema)
    return _gen(schema, key, "$", cases, None)


def _case_enum(schema):
    try:
        return [c for c in schema["properties"]["answers"]["items"]["properties"]["case"]["enum"] if c is not None]
    except (KeyError, TypeError):
        return []


def _gen(s, key, path, cases, case):
    # An answer's "case" is filled with its case ID by name (the object branch below), never by the enum branch:
    # from 0.3.2 the case property is itself an enum of the request's case IDs.
    if "anyOf" in s:
        opts = [x for x in s["anyOf"] if x.get("type") != "null"] or s["anyOf"]
        return _gen(opts[0], key, path, cases, case)
    if "enum" in s:
        opts = [x for x in s["enum"] if x is not None]
        return opts[_h(key, path, case) % len(opts)]
    t = s.get("type")
    if isinstance(t, list):
        t = next((x for x in t if x != "null"), "null")
    if t == "object":
        out = {}
        for name, sub in (s.get("properties") or {}).items():
            if name == "answers" and sub.get("type") == "array" and cases:
                out[name] = [_gen(sub["items"], key, path + ".answers[]", cases, c) for c in cases]
            elif name == "case" and case is not None:
                out[name] = case
            else:
                out[name] = _gen(sub, key, path + "." + name, cases, case)
        return out
    if t == "array":
        return [_gen(s.get("items") or {"type": "string"}, key, path + "[]", cases, case)]
    if t == "string":
        return "placeholder %s%s" % (path, " for " + case if case else "")
    if t in ("integer", "number"):
        return 0
    if t == "boolean":
        return False
    return None


class Fake(Provider):
    name = "fake"
    one_model_per_batch = True   # like OpenAI, so a mixed config exercises one batch per model
    count_delay_s = 0.0

    def make_client(self):
        store = CONFIG.get("store_dir")
        if not store:
            raise SystemExit("the fake provider needs a store folder (stage3_api.py sets it)")
        answers = {}
        if CONFIG.get("answers"):
            answers = json.load(open(CONFIG["answers"], encoding="utf-8"))
        return FakeClient(store, answers)

    def request(self, r):
        return {"model": r["model"], "system": r["system"], "user": r["user"], "schema": r["schema"],
                "max_tokens": r["max_tokens"], "effort": "high", "kind": r["kind"], "cases": list(r["cases"])}

    def count_input_tokens(self, client, payload):
        return chars_estimate(payload["system"], payload["user"], json.dumps(payload["schema"])), "estimated"

    def submit(self, client, items):
        h = hashlib.sha256()
        for cid, pr in items:
            h.update(("%s|%s\n" % (cid, pr["model"])).encode("utf-8"))
        bid = "fakebatch_" + h.hexdigest()[:16]
        os.makedirs(client.store_dir, exist_ok=True)
        with open(os.path.join(client.store_dir, bid + ".jsonl"), "w", encoding="utf-8", newline="\n") as f:
            for cid, pr in items:
                f.write(json.dumps({"custom_id": cid, "payload": pr}, sort_keys=True, ensure_ascii=False) + "\n")
        return bid

    def poll(self, client, batch_id):
        ok = os.path.exists(os.path.join(client.store_dir, batch_id + ".jsonl"))
        return {"status": "ended" if ok else "failed", "native_status": "ended" if ok else "missing",
                "counts": {}}

    def results(self, client, batch_id, model=None):
        p = os.path.join(client.store_dir, batch_id + ".jsonl")
        for ln in open(p, encoding="utf-8"):
            if not ln.strip():
                continue
            row = json.loads(ln)
            cid, pr = row["custom_id"], row["payload"]
            inp = chars_estimate(pr["system"], pr["user"], json.dumps(pr["schema"]))
            if cid in client.answers:
                a = client.answers[cid]
                if a is None:
                    yield result(cid, text=None, stop="refused", usage={"input_tokens": inp, "output_tokens": 0},
                                 model=pr["model"], native={"replayed": True})
                    continue
                text = a if isinstance(a, str) else json.dumps(a, ensure_ascii=False)
                replayed = True
            else:
                text = json.dumps(placeholder(pr["schema"], cid, pr["cases"]), ensure_ascii=False)
                replayed = False
            usage = {"input_tokens": inp, "output_tokens": chars_estimate(text), "cached_input_tokens": 0,
                     "reasoning_tokens": 0}
            yield result(cid, text=text, stop="done", usage=usage, model=pr["model"], native={"replayed": replayed})


PROVIDER = Fake()
