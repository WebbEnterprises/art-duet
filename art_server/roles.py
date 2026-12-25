"""API roles. Each role picks its own provider, model and key, so costs can be spread across labs' keys.

Environment (ROLE is BUILDER, LESSON, SEALED, GRADER or OVERSEER):
  ART_ROLE_<ROLE>_PROVIDER   anthropic | openai | none          (openai = any OpenAI-compatible chat-completions endpoint)
  ART_ROLE_<ROLE>_MODEL      e.g. claude-opus-5-5, gpt-..., or a model served by a compatible endpoint
  ART_ROLE_<ROLE>_API_KEY    the key for this role (falls back to ANTHROPIC_API_KEY / OPENAI_API_KEY for that provider)
  ART_ROLE_<ROLE>_BASE_URL   for openai-compatible endpoints (default https://api.openai.com/v1)
  ART_ROLE_<ROLE>_EFFORT     anthropic effort: low | medium | high | xhigh | max (default medium)
  ART_ROLE_<ROLE>_PRICE      optional "input,output" dollars per million tokens, for the cost log
Once the Agent assignment page is saved, it decides each role (agent, AI, model, saved key) instead of these variables.
A run may also carry its own keys (bring-your-own-key); those override both for that run only.
Keys are never written to logs, results, or the page."""
import json, os, time, threading

ROLES = ("BUILDER", "LESSON", "SEALED", "GRADER", "OVERSEER")
PROMPTS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "prompts")
FILES = dict(BUILDER="builder.md", LESSON="lesson_writer.md", SEALED="sealed_writer.md", GRADER="grader.md", OVERSEER="overseer.md")
KNOWN_PRICES = {"claude-opus-5-5": (4, 20), "claude-sonnet-5-5": (2, 10), "claude-haiku-5-5": (0.1, 0.5), "claude-fable-5-2": (8, 40)}


class RoleError(Exception):
    pass


def system_prompt(role):
    return open(os.path.join(PROMPTS, "common.md")).read() + "\n\n" + open(os.path.join(PROMPTS, FILES[role])).read()


def role_config(role, overrides=None):
    o = (overrides or {}).get(role, {})
    try:
        from . import vault as V
        page = None if o.get("provider") else V.role_from_assignment(role)       # the Agent assignment page, once saved
    except Exception:
        page = None
    if page:
        o = dict(provider=page["provider"], model=page["model"], api_key=o.get("api_key") or page["key"],
                 base_url=page["base_url"], effort=o.get("effort"), agent=page["agent"], ai=page["ai"])
    g = lambda k, d=None: o.get(k.lower()) or (None if page else os.environ.get(f"ART_ROLE_{role}_{k}")) or d
    prov = (g("PROVIDER") or ("anthropic" if os.environ.get("ANTHROPIC_API_KEY") else "none")).lower()
    base = g("BASE_URL", "https://api.openai.com/v1")
    key = g("API_KEY") or (os.environ.get("ANTHROPIC_API_KEY") if prov == "anthropic" else
                           (os.environ.get("XAI_API_KEY") if "api.x.ai" in base else os.environ.get("OPENAI_API_KEY")) if prov == "openai" else None)
    model = g("MODEL") or ("claude-opus-5-5" if prov == "anthropic" else None)
    price = g("PRICE")
    if price:
        try: price = tuple(float(x) for x in price.split(","))[:2]
        except ValueError: price = None
    return dict(role=role, provider=prov, model=model, key=key, base_url=base,
                effort=g("EFFORT", "medium"), price=price or KNOWN_PRICES.get(model or ""), agent=o.get("agent"), ai=o.get("ai"))


def public_config(role, overrides=None):
    c = role_config(role, overrides)
    return dict(role=role, provider=c["provider"], model=c["model"], key_set=bool(c["key"]), agent=c.get("agent"), ai=c.get("ai"),
                base_url=c["base_url"] if c["provider"] == "openai" else None, effort=c["effort"] if c["provider"] == "anthropic" else None)


class Usage:
    def __init__(self, path=None):
        self.path = path; self.rows = {}; self.lock = threading.Lock()
        if path and os.path.exists(path): self.rows = json.load(open(path))

    def add(self, role, model, tin, tout, price, secs):
        with self.lock:
            r = self.rows.setdefault(role, dict(model=model, calls=0, input_tokens=0, output_tokens=0, dollars=0.0, seconds=0.0))
            r["calls"] += 1; r["input_tokens"] += tin; r["output_tokens"] += tout; r["seconds"] += secs; r["model"] = model
            if price: r["dollars"] = round(r["dollars"] + (tin * price[0] + tout * price[1]) / 1e6, 4)
            if self.path: json.dump(self.rows, open(self.path, "w"), indent=1)


class Role:
    """call(task, schema) -> parsed JSON dict. task is a dict serialised into the user turn."""

    def __init__(self, role, overrides=None, usage=None, log=None):
        self.cfg = role_config(role, overrides); self.role = role; self.usage = usage; self.log = log or (lambda *a: None)
        self.system = system_prompt(role)
        self._client = None

    @property
    def available(self): return self.cfg["provider"] in ("anthropic", "openai") and bool(self.cfg["key"] or self.cfg["provider"] == "openai" and "api.openai.com" not in self.cfg["base_url"])

    def call(self, task, schema, max_tokens=16000, tries=3):
        if not self.available:
            raise RoleError(f"No API provider set for the {self.role.lower()} role. Set ART_ROLE_{self.role}_PROVIDER, _MODEL and _API_KEY.")
        msg = "Task:\n" + json.dumps(task, ensure_ascii=False, indent=1) + "\n\nReturn JSON matching this schema:\n" + json.dumps(schema)
        last = None
        for t in range(tries):
            t0 = time.time()
            try:
                if self.cfg["provider"] == "anthropic": text, tin, tout = self._anthropic(msg, schema, max_tokens)
                else: text, tin, tout = self._openai(msg, schema, max_tokens)
                if self.usage: self.usage.add(self.role, self.cfg["model"], tin, tout, self.cfg["price"], time.time() - t0)
                return _parse_json(text)
            except RoleError: raise
            except Exception as e:          # never log the exception text in full: some client errors echo request headers
                last = type(e).__name__; self.log(f"{self.role.lower()} call failed ({last}), retry {t + 1}/{tries}"); time.sleep(3 * (t + 1))
        raise RoleError(f"The {self.role.lower()} role failed after {tries} tries ({last}).")

    def _anthropic(self, msg, schema, max_tokens):
        import anthropic
        if self._client is None: self._client = anthropic.Anthropic(api_key=self.cfg["key"], max_retries=2, timeout=600)
        kw = dict(model=self.cfg["model"], max_tokens=max_tokens, system=self.system, messages=[{"role": "user", "content": msg}],
                  output_config={"effort": self.cfg["effort"], "format": {"type": "json_schema", "schema": schema}})
        try:   # refusal fallbacks on by default (routes a declined request to another model inside the same call)
            with self._client.beta.messages.stream(betas=["server-side-fallback-2026-07-01"], fallbacks="default", **kw) as st:
                r = st.get_final_message()
        except anthropic.BadRequestError:
            with self._client.messages.stream(**kw) as st:
                r = st.get_final_message()
        if r.stop_reason == "refusal": raise RoleError(f"The {self.role.lower()} model declined this request.")
        if r.stop_reason == "max_tokens": raise RuntimeError("output cut at max_tokens")
        text = "".join(b.text for b in r.content if b.type == "text")
        return text, r.usage.input_tokens, r.usage.output_tokens

    def _openai(self, msg, schema, max_tokens):
        import httpx
        headers = {"Content-Type": "application/json"}
        if self.cfg["key"]: headers["Authorization"] = "Bearer " + self.cfg["key"]
        body = dict(model=self.cfg["model"], max_tokens=max_tokens,
                    messages=[{"role": "system", "content": self.system}, {"role": "user", "content": msg}],
                    response_format={"type": "json_schema", "json_schema": {"name": "answer", "schema": schema}})
        r = httpx.post(self.cfg["base_url"].rstrip("/") + "/chat/completions", json=body, headers=headers, timeout=600)
        if r.status_code == 400 and "response_format" in r.text:   # endpoint without JSON-schema support: ask for plain JSON
            body["response_format"] = {"type": "json_object"}
            r = httpx.post(self.cfg["base_url"].rstrip("/") + "/chat/completions", json=body, headers=headers, timeout=600)
        if r.status_code >= 400: raise RuntimeError(f"HTTP {r.status_code}")
        d = r.json(); u = d.get("usage") or {}
        return d["choices"][0]["message"]["content"], u.get("prompt_tokens", 0), u.get("completion_tokens", 0)


def _parse_json(text):
    text = text.strip()
    if text.startswith("```"): text = text.split("\n", 1)[1].rsplit("```", 1)[0]
    try: return json.loads(text)
    except json.JSONDecodeError:
        a, b = text.find("{"), text.rfind("}")
        return json.loads(text[a:b + 1])


# ---------- schemas ----------
def S_obj(props, req=None): return {"type": "object", "properties": props, "required": req or list(props), "additionalProperties": False}
S_str = {"type": "string"}; S_strs = {"type": "array", "items": S_str}; S_strss = {"type": "array", "items": S_strs}

BUILD = S_obj(dict(title=S_str, note=S_str, concepts={"type": "array", "items": S_obj(dict(
    id=S_str, term=S_str, forms=S_strs, rivals=S_strs, meaning=S_str, statements=S_strs))}))
LESSONS = S_obj(dict(teach=S_strss, lessons=S_strss, practice=S_strs))
SEALED = S_obj(dict(concepts={"type": "array", "items": S_obj(dict(id=S_str, sets=S_strss))}))
GRADE = S_obj(dict(verdicts={"type": "array", "items": S_obj(dict(n={"type": "integer"}, credit={"type": "boolean"}, why=S_str))}))
REVIEW = S_obj(dict(ok={"type": "boolean"}, summary=S_str, issues={"type": "array", "items": S_obj(dict(
    concept=S_str, where=S_str, text=S_str, problem=S_str, fix=S_str, blocking={"type": "boolean"}))}))
