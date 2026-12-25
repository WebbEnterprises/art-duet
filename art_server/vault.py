"""Saved AI keys and the agent assignment.

Keys page: one key each for Claude (Anthropic), OpenAI and xAI. On the server they are kept encrypted in ART_DATA_DIR/keys.enc
with the server secret (ART_SECRET); in the desktop app (ART_DESKTOP=1) they live in the computer's own credential store
(Windows Credential Manager, macOS Keychain) through keyring. A provider's key in the server's environment counts as a fallback.
Keys are never returned to the page, written to logs, or put in results.

Agent assignment: ART_DATA_DIR/agents.json, no secrets. Named agents (an AI and a model each), which agent does each teaching
role, and which agents propose, check and decide in Teach from files. A proposal is never checked by the agent
that wrote it when another agent is available."""
import base64, hashlib, json, os, threading, time, urllib.request, urllib.error

from . import runs as RU

AIS = {
    "claude": dict(label="Claude (Anthropic)", short="Claude", api="anthropic", base_url="https://api.anthropic.com/v1",
                   env="ANTHROPIC_API_KEY", model="claude-opus-5-5", agent="Duet", where="console.anthropic.com → API keys"),
    "openai": dict(label="OpenAI", short="OpenAI", api="openai", base_url="https://api.openai.com/v1",
                   env="OPENAI_API_KEY", model="gpt-4.1-mini", agent="Dot", where="platform.openai.com → API keys"),
    "xai": dict(label="xAI (Grok)", short="xAI", api="openai", base_url="https://api.x.ai/v1",
                env="XAI_API_KEY", model="grok-4-fast", agent="Grokbot", where="console.x.ai → API keys"),
}
TEACH_ROLES = ("BUILDER", "LESSON", "SEALED", "GRADER", "OVERSEER")
FILE_JOBS = ("accuracy", "improvement", "decider")
_lock = threading.Lock()
SERVICE = "TheCrow"


def desktop(): return os.environ.get("ART_DESKTOP") == "1"


# ---------- keys ----------
def _fernet():
    from cryptography.fernet import Fernet
    sec = os.environ.get("ART_SECRET", "")
    if not sec: raise RuntimeError("ART_SECRET is not set, so keys can't be saved here. Set it, or set the providers' keys in the server's environment.")
    return Fernet(base64.urlsafe_b64encode(hashlib.sha256(("art-vault:" + sec).encode()).digest()))


def _file(): return RU.root("keys.enc")


def _load_file():
    p = _file()
    if not os.path.exists(p): return {}
    try: return json.loads(_fernet().decrypt(open(p, "rb").read()))
    except Exception: return {}


def _save_file(d):
    p = _file(); os.makedirs(os.path.dirname(p), exist_ok=True)
    if not d:
        if os.path.exists(p): os.remove(p)
        return
    tmp = p + ".tmp"; open(tmp, "wb").write(_fernet().encrypt(json.dumps(d).encode())); os.replace(tmp, p)


def _kr():
    import keyring
    return keyring


def saved(ai):
    """The saved key for one AI, or None."""
    if ai not in AIS: return None
    if desktop():
        try: return _kr().get_password(SERVICE, ai)
        except Exception: return None
    return (_load_file().get(ai) or {}).get("key")


def get(ai):
    """Key to use: the saved one, else the provider's key in the environment."""
    return saved(ai) or os.environ.get(AIS[ai]["env"]) if ai in AIS else None


def _meta():
    return RU.read_json(RU.root("keys_meta.json"), {}) or {}


def set_key(ai, key):
    key = (key or "").strip()
    if ai not in AIS: raise ValueError("Unknown AI")
    if len(key) < 12 or any(c.isspace() for c in key): raise ValueError("That doesn't look like an API key. Paste the whole key, with no spaces.")
    with _lock:
        if desktop(): _kr().set_password(SERVICE, ai, key)
        else:
            d = _load_file(); d[ai] = dict(key=key); _save_file(d)
        m = _meta(); m[ai] = dict(saved_at=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), test=None)
        RU.write_json(RU.root("keys_meta.json"), m)


def remove_key(ai):
    if ai not in AIS: raise ValueError("Unknown AI")
    with _lock:
        if desktop():
            try: _kr().delete_password(SERVICE, ai)
            except Exception: pass
        else:
            d = _load_file(); d.pop(ai, None); _save_file(d)
        m = _meta(); m.pop(ai, None); RU.write_json(RU.root("keys_meta.json"), m)


def status():
    """What the page may show: whether each AI has a key and where it comes from. Never the key."""
    m = _meta(); out = {}
    for ai, A in AIS.items():
        s = saved(ai)
        out[ai] = dict(label=A["label"], short=A["short"], where=A["where"], set=bool(s or os.environ.get(A["env"])),
                       source="saved" if s else "server" if os.environ.get(A["env"]) else None,
                       saved_at=(m.get(ai) or {}).get("saved_at") if s else None, test=(m.get(ai) or {}).get("test"),
                       models=models_cache().get(ai) or [], default_model=A["model"])
    return out


def models_cache(): return RU.read_json(RU.root("models_cache.json"), {}) or {}


def _keep_model(ai, mid):
    m = mid.lower()
    if ai == "claude": return m.startswith("claude")
    if ai == "xai": return m.startswith("grok") and "image" not in m and "vision" not in m
    bad = ("embed", "whisper", "tts", "dall", "image", "audio", "realtime", "moderation", "transcribe", "search", "davinci", "babbage", "computer")
    return (m.startswith("gpt") or m.startswith("o")) and not any(b in m for b in bad)


def test(ai):
    """Lists the AI's models with the saved key. Free: no tokens are used. Saves the model list for the drop-downs."""
    k = get(ai)
    if not k: return dict(ok=False, message="No key saved for " + AIS[ai]["short"] + " yet.")
    A = AIS[ai]
    if A["api"] == "anthropic":
        req = urllib.request.Request(A["base_url"] + "/models?limit=100", headers={"x-api-key": k, "anthropic-version": "2023-06-01"})
    else:
        req = urllib.request.Request(A["base_url"] + "/models", headers={"Authorization": "Bearer " + k})
    try:
        with urllib.request.urlopen(req, timeout=20) as r: data = json.loads(r.read())
        ids = sorted({x.get("id") for x in data.get("data", []) if x.get("id") and _keep_model(ai, x["id"])})
        res = dict(ok=True, message=f"Key works. {len(ids)} models available.", at=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()))
    except urllib.error.HTTPError as e:
        ids = None
        res = dict(ok=False, message={401: "The key was refused. Check that you copied the whole key.", 403: "The key works but isn't allowed to list models. It may still work for calls."}.get(e.code, f"The AI's server answered with error {e.code}."))
    except Exception:
        ids = None; res = dict(ok=False, message="Couldn't reach the AI's server. Try again in a minute.")
    with _lock:
        if ids is not None:
            c = models_cache(); c[ai] = ids; RU.write_json(RU.root("models_cache.json"), c)
        m = _meta()
        if ai in m: m[ai]["test"] = res; RU.write_json(RU.root("keys_meta.json"), m)
    return res


# ---------- agent assignment ----------
def _default_assignment():
    agents = [dict(id=ai, name=A["agent"], ai=ai, model=A["model"]) for ai, A in AIS.items() if get(ai)]
    if not agents: agents = [dict(id="claude", name="Duet", ai="claude", model=AIS["claude"]["model"])]
    first = agents[0]["id"]
    return dict(agents=agents, roles={r: first for r in TEACH_ROLES},
                files=dict(proposers=[a["id"] for a in agents], accuracy="auto", improvement="auto", decider=first), saved=False)


def assignment():
    a = RU.read_json(RU.root("agents.json"))
    return a if a and a.get("agents") else _default_assignment()


def save_assignment(body):
    agents = []; seen = set()
    for x in (body.get("agents") or [])[:8]:
        ai = x.get("ai") if x.get("ai") in AIS else "claude"
        aid = "".join(c for c in str(x.get("id") or "") if c.isalnum() or c in "-_")[:24] or ai
        while aid in seen: aid += "2"
        seen.add(aid)
        agents.append(dict(id=aid, name=(str(x.get("name") or AIS[ai]["agent"]).strip() or AIS[ai]["agent"])[:40], ai=ai,
                           model=(str(x.get("model") or AIS[ai]["model"]).strip())[:80]))
    if not agents: raise ValueError("Keep at least one agent.")
    ids = [a["id"] for a in agents]; pick = lambda v, d: v if v in ids else d
    roles = {r: pick((body.get("roles") or {}).get(r), ids[0]) for r in TEACH_ROLES}
    f = body.get("files") or {}
    props = [p for p in (f.get("proposers") or []) if p in ids] or ids[:]
    files = dict(proposers=props, accuracy=f.get("accuracy") if f.get("accuracy") in ids else "auto",
                 improvement=f.get("improvement") if f.get("improvement") in ids else "auto", decider=pick(f.get("decider"), props[0]))
    out = dict(agents=agents, roles=roles, files=files, saved=True, saved_at=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()))
    RU.write_json(RU.root("agents.json"), out)
    return public_assignment()


def agent(aid):
    return next((a for a in assignment()["agents"] if a["id"] == aid), None)


def public_assignment():
    a = assignment()
    for x in a["agents"]: x["key_set"] = bool(get(x["ai"]))
    return a


def role_from_assignment(role):
    """Provider settings for a teaching role from the Agent assignment page, or None if the page hasn't been saved
    (so environment settings stay in charge until someone uses the page)."""
    a = RU.read_json(RU.root("agents.json"))
    if not a or not a.get("agents"): return None
    ag = next((x for x in a["agents"] if x["id"] == (a.get("roles") or {}).get(role)), None)
    if not ag: return None
    A = AIS[ag["ai"]]
    return dict(provider=A["api"], model=ag["model"], key=get(ag["ai"]), base_url=A["base_url"] if A["api"] == "openai" else None,
                agent=ag["name"], ai=ag["ai"])
