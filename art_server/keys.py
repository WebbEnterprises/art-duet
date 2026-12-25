"""Per-run API keys, kept encrypted on disk with the server secret (ART_SECRET), read only by that run's worker and deleted when
the run ends. Keys never go into logs, status files, the page or results."""
import base64, hashlib, json, os
from cryptography.fernet import Fernet


def _fernet():
    sec = os.environ.get("ART_SECRET", "")
    if not sec: raise RuntimeError("ART_SECRET is not set, so per-run keys can't be stored. Set it, or use the role keys in the server's environment.")
    return Fernet(base64.urlsafe_b64encode(hashlib.sha256(("art-keys:" + sec).encode()).digest()))


def save(run_dir, overrides):
    """overrides: {ROLE: {provider, model, api_key, base_url, effort}}; only roles with something set are kept."""
    keep = {r: {k: v for k, v in d.items() if v} for r, d in (overrides or {}).items()}
    keep = {r: d for r, d in keep.items() if d}
    if not keep: return False
    open(os.path.join(run_dir, "keys.enc"), "wb").write(_fernet().encrypt(json.dumps(keep).encode()))
    return True


def load(run_dir):
    p = os.path.join(run_dir, "keys.enc")
    if not os.path.exists(p): return {}
    return json.loads(_fernet().decrypt(open(p, "rb").read()))


def public(run_dir):
    """What the page may show: which roles have their own settings, never the key."""
    try: o = load(run_dir)
    except Exception: return {}
    return {r: {k: (v if k != "api_key" else True) for k, v in d.items()} for r, d in o.items()}


def forget(run_dir):
    p = os.path.join(run_dir, "keys.enc")
    if os.path.exists(p): os.remove(p)
