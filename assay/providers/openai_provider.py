"""OpenAI: the Batch API on /v1/responses through the official `openai` Python SDK.

Built from OpenAI's API docs (read 2026-12-07). NOT YET RUN AGAINST THE LIVE API. Where the docs did not show a
detail, the code says so in a comment marked "unverified" and takes the cautious path.

- Batch: one JSONL line per request ({"custom_id", "method": "POST", "url": "/v1/responses", "body"}), written to a
  temp file, uploaded with purpose="batch", then client.batches.create(..., endpoint="/v1/responses",
  completion_window="24h"). One model per batch file. Results come from output_file_id and error_file_id.
- Structured output: text.format = {"type": "json_schema", "name", "schema", "strict": true}, with the schema
  converted to strict form (strict_schema below).
- Reasoning effort: reasoning.effort = "high". Max output: max_output_tokens.
- Token count: client.responses.input_tokens.count(...), marked "exact"; on any failure, a chars/4 estimate
  marked "estimated". Whether the count endpoint is free is unverified.
- Refusal: an output content part of type "refusal". Cut-off: response status "incomplete".

Credentials: OPENAI_API_KEY, read by the SDK's own default client (OpenAI() with no arguments). The key is never
printed, logged, saved or copied.
"""
import json
import os
import tempfile

from .base import Provider, chars_estimate, result

ENDPOINT = "/v1/responses"
MAX_REQUESTS = 50000
MAX_FILE_BYTES = 200 * 1000 * 1000   # "200 MB" per batch file; decimal megabytes assumed (unverified), the smaller reading
METADATA = {"tool": "assay-for-agents"}

# Strict-mode schema rules (structured outputs guide)
ALLOWED_KEYS = {"type", "properties", "required", "additionalProperties", "items", "enum", "anyOf", "description"}
FORBIDDEN_KEYS = {"allOf", "not", "if", "then", "else", "dependentRequired", "dependentSchemas"}
MAX_PROPERTIES = 5000
MAX_DEPTH = 10
MAX_ENUM_VALUES = 1000

# Batch status -> normalized status
STATUS = {"validating": "in_progress", "in_progress": "in_progress", "finalizing": "in_progress",
          "cancelling": "in_progress", "completed": "ended", "cancelled": "ended", "failed": "failed",
          "expired": "expired"}


class StrictSchemaError(SystemExit):
    pass


def strict_schema(schema):
    """Our JSON schema in OpenAI strict form: additionalProperties false on every object, every property listed in
    required, and properties that were optional made nullable (a type union with null). Stops with a clear error
    on any keyword strict mode does not allow, or any keyword we have not confirmed it allows."""
    if not isinstance(schema, dict) or schema.get("type") != "object":
        raise StrictSchemaError("OpenAI strict mode needs an object at the schema root")
    stats = {"properties": 0, "enum_values": 0}
    out = _strict(schema, "$", 1, stats)
    if stats["properties"] > MAX_PROPERTIES:
        raise StrictSchemaError("schema has %d properties; OpenAI strict mode allows %d" % (stats["properties"], MAX_PROPERTIES))
    if stats["enum_values"] > MAX_ENUM_VALUES:
        raise StrictSchemaError("schema has %d enum values; OpenAI strict mode allows %d" % (stats["enum_values"], MAX_ENUM_VALUES))
    return out


def _strict(s, path, depth, stats):
    if not isinstance(s, dict):
        raise StrictSchemaError("schema at %s is not an object" % path)
    bad = sorted(set(s) & FORBIDDEN_KEYS)
    if bad:
        raise StrictSchemaError("schema at %s uses %s, which OpenAI strict mode does not allow" % (path, ", ".join(bad)))
    unknown = sorted(set(s) - ALLOWED_KEYS)
    if unknown:
        raise StrictSchemaError("schema at %s uses %s, not confirmed as allowed in OpenAI strict mode: stop"
                                % (path, ", ".join(unknown)))
    if depth > MAX_DEPTH:
        raise StrictSchemaError("schema nests deeper than %d levels at %s" % (MAX_DEPTH, path))
    out = {}
    for k in sorted(s):
        v = s[k]
        if k == "properties":
            props = {}
            req = set(s.get("required") or [])
            for name in v:
                stats["properties"] += 1
                sub = _strict(v[name], "%s.%s" % (path, name), depth + 1, stats)
                props[name] = sub if name in req else _nullable(sub)
            out[k] = props
        elif k == "items":
            out[k] = _strict(v, path + "[]", depth + 1, stats)
        elif k == "anyOf":
            out[k] = [_strict(x, "%s.anyOf[%d]" % (path, n), depth + 1, stats) for n, x in enumerate(v)]
        elif k == "enum":
            stats["enum_values"] += len(v)
            out[k] = list(v)
        elif k in ("required", "additionalProperties"):
            continue
        else:
            out[k] = v
    if s.get("type") == "object" or "properties" in s:
        out["properties"] = out.get("properties", {})
        given = [p for p in (s.get("required") or []) if p in out["properties"]]
        out["required"] = given + [p for p in out["properties"] if p not in given]
        out["additionalProperties"] = False
    # keep the key order of the input for readability: rebuild in the input's order, then the added keys
    order = [k for k in s if k in out] + [k for k in ("properties", "required", "additionalProperties")
                                              if k in out and k not in s]
    return {k: out[k] for k in order}


def _nullable(sub):
    """A property that was optional: allow null as well."""
    sub = dict(sub)
    if "anyOf" in sub:
        if not any(x.get("type") == "null" for x in sub["anyOf"]):
            sub["anyOf"] = sub["anyOf"] + [{"type": "null"}]
        return sub
    t = sub.get("type")
    if isinstance(t, list):
        if "null" not in t:
            sub["type"] = t + ["null"]
    elif t is not None:
        sub["type"] = [t, "null"]
    if "enum" in sub and None not in sub["enum"]:
        sub["enum"] = sub["enum"] + [None]
    return sub


def _get(o, k, default=None):
    """A field from a dict or an SDK object."""
    if isinstance(o, dict):
        return o.get(k, default)
    return getattr(o, k, default)


class OpenAI(Provider):
    name = "openai"
    one_model_per_batch = True   # "One model per input file"

    def make_client(self):
        try:
            import openai
        except ImportError:
            raise SystemExit("the openai SDK cannot be imported: stop (METHOD 7.9)")
        # unverified: OpenAI() with no arguments reads OPENAI_API_KEY (the docs' examples imply it)
        return openai.OpenAI()

    def request(self, r):
        # unverified: `instructions` carries the system prompt and `input` may be a plain string. Both are the
        # parameter names the token-count call takes; the docs read did not show a full Responses body.
        return {"model": r["model"],
                "instructions": r["system"],
                "input": r["user"],
                "text": {"format": {"type": "json_schema", "name": "assay_" + r["kind"],
                                    "schema": strict_schema(r["schema"]), "strict": True}},
                "reasoning": {"effort": "high"},
                "max_output_tokens": r["max_tokens"]}

    def cost_usd(self, usage, price):
        """Batch cost, on the cautious side. Unverified in the docs read: whether input_tokens already includes
        input_tokens_details.cached_tokens, and whether output_tokens already includes
        output_tokens_details.reasoning_tokens. Both details are added again, at the full input and output prices
        (no cached-input price was shown). If they are already included, this overstates the cost; it never
        understates it against the spend cap. The invoice is the authority."""
        a, b, batch = price
        inp = (usage.get("input_tokens") or 0) + (usage.get("cached_input_tokens") or 0)
        out = (usage.get("output_tokens") or 0) + (usage.get("reasoning_tokens") or 0)
        return batch * (inp * a + out * b) / 1e6

    def line(self, custom_id, payload):
        return {"custom_id": custom_id, "method": "POST", "url": ENDPOINT, "body": payload}

    def count_input_tokens(self, client, payload):
        schema_txt = json.dumps(payload["text"]["format"]["schema"], sort_keys=True)
        try:
            n = client.responses.input_tokens.count(model=payload["model"], input=payload["input"],
                                                    instructions=payload["instructions"]).input_tokens
            # unverified whether the count call accepts text.format, so the schema is not sent to it; its size is
            # added as a chars/4 estimate so the count does not run low
            return int(n) + chars_estimate(schema_txt), "exact"
        except Exception:
            return chars_estimate(payload["instructions"], payload["input"], schema_txt), "estimated"

    def submit(self, client, items):
        models = sorted({pr["model"] for _, pr in items})
        if len(models) != 1:
            raise SystemExit("an OpenAI batch holds one model; got %s" % models)
        if len(items) > MAX_REQUESTS:
            raise SystemExit("%d requests is more than the %d an OpenAI batch takes" % (len(items), MAX_REQUESTS))
        fd, path = tempfile.mkstemp(prefix="assay_openai_batch_", suffix=".jsonl")
        try:
            with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as f:
                for cid, pr in items:
                    f.write(json.dumps(self.line(cid, pr), ensure_ascii=False) + "\n")
            size = os.path.getsize(path)
            if size > MAX_FILE_BYTES:
                raise SystemExit("the batch file is %d bytes, over the 200 MB an OpenAI batch takes" % size)
            with open(path, "rb") as fh:
                up = client.files.create(file=fh, purpose="batch")
            batch = client.batches.create(input_file_id=up.id, endpoint=ENDPOINT, completion_window="24h",
                                          metadata=METADATA)
        finally:
            try:
                os.remove(path)
            except OSError:
                pass
        return batch.id

    def poll(self, client, batch_id):
        # unverified: client.batches.retrieve(id) and the request_counts field names (not shown in the docs read)
        bt = client.batches.retrieve(batch_id)
        st = _get(bt, "status")
        rc = _get(bt, "request_counts")
        counts = {k: _get(rc, k) for k in ("total", "completed", "failed")} if rc is not None else {}
        return {"status": STATUS.get(st, "in_progress"), "native_status": st, "counts": counts}

    def results(self, client, batch_id, model=None):
        bt = client.batches.retrieve(batch_id)   # unverified, as in poll
        seen = set()
        for fid in (_get(bt, "output_file_id"), _get(bt, "error_file_id")):
            if not fid:
                continue
            body = client.files.content(fid).text
            for ln in body.splitlines():
                if not ln.strip():
                    continue
                row = json.loads(ln)
                cid = row.get("custom_id")
                if cid in seen:
                    continue
                seen.add(cid)
                yield parse_line(row)


def parse_line(row):
    """One batch result line -> a normalized result."""
    cid = row.get("custom_id")
    err = row.get("error")
    resp = row.get("response")
    if err or resp is None:
        code = (err or {}).get("code") or (err or {}).get("message") or "error"
        return result(cid, stop="error", error=str(code), native={"error": err})
    code = resp.get("status_code")
    body = resp.get("body") or {}
    if code != 200:
        e = body.get("error") if isinstance(body, dict) else None
        msg = (e or {}).get("code") or (e or {}).get("message") or "status %s" % code
        return result(cid, stop="error", error=str(msg), native={"status_code": code, "error": e})
    u = body.get("usage") or {}
    usage = {"input_tokens": u.get("input_tokens") or 0, "output_tokens": u.get("output_tokens") or 0,
             "cached_input_tokens": (u.get("input_tokens_details") or {}).get("cached_tokens") or 0,
             "reasoning_tokens": (u.get("output_tokens_details") or {}).get("reasoning_tokens")}
    status = body.get("status")
    native = {"status": status, "status_code": code,
              "incomplete_reason": (body.get("incomplete_details") or {}).get("reason")}
    texts, refusal = [], None
    for item in body.get("output") or []:
        if item.get("type") != "message":
            continue   # reasoning items and others carry no answer text
        for part in item.get("content") or []:
            if part.get("type") == "refusal":
                refusal = part.get("refusal") or ""
            elif part.get("type") == "output_text":   # unverified name of the text part in the raw body
                texts.append(part.get("text") or "")
    if refusal is not None:
        native["refusal"] = refusal
        return result(cid, text=None, stop="refused", usage=usage, model=body.get("model"), native=native)
    text = "".join(texts) if texts else body.get("output_text")   # output_text: an SDK convenience; unverified in raw
    if status == "incomplete":
        stop = "cut_off"
    elif status in ("failed", "cancelled"):
        return result(cid, text=text, stop="error", usage=usage, model=body.get("model"),
                      error="response %s" % status, native=native)
    else:
        stop = "done"
    return result(cid, text=text, stop=stop, usage=usage, model=body.get("model"), native=native)


PROVIDER = OpenAI()
