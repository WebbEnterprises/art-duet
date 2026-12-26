"""The two forks on the page. ART Trainer teaches the uploaded model with Duet's ART skill. Tideline teaches Duet's separate fork of
Little Quinn. Each has its own model, settings, lessons and results; a lesson on one never touches the other.

Tideline isn't uploaded: it is built here, as a new copy, from the 57-chapter Little Quinn on the site plus the changes in private/.
Both fingerprints have to match, before and after, or the tab stays off. private/ is never served: the page hands out two named files only."""
import hashlib, json, os, shutil, threading, time

FORKS = dict(
    art=dict(name="ART Trainer", line="Duet's ART method on your uploaded model", how="https://thecrow.ai/methods/duet/latest/", family_at=(18 / 24, 20 / 24, 21 / 24), trial_at=(6 / 24, 10 / 24, 14 / 24, 17 / 24, 20 / 24, 22 / 24), defaults={}),
    tideline=dict(name="Tideline", line="Still being tested. The fork that keeps its lessons and gets the old knowledge back", how="https://thecrow.ai/methods/tideline/latest/",
                  family_at=(18 / 24, 20 / 24, 21 / 24), trial_at=(10 / 24, 14 / 24, 17 / 24, 20 / 24), defaults=dict(protect_chapters=300, stories=False)))
HERE = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "duet_trainer_v6", "private"); CHANGES = os.path.join(HERE, "tideline.safetensors"); CARD = os.path.join(HERE, "tideline.json")
_seen, _lock = {}, threading.Lock()


def sha(path):
    """A file's fingerprint, remembered until the file changes."""
    st = os.stat(path); key = (os.path.realpath(path), st.st_size, st.st_mtime_ns)
    with _lock:
        if key not in _seen:
            with open(path, "rb") as f: _seen[key] = hashlib.file_digest(f, "sha256").hexdigest()
        return _seen[key]


def card():
    try: return json.load(open(CARD))
    except Exception: return None


def home():
    from .. import runs as RU
    return RU.root("duet-trainer-v6", "tideline")   # the same built copy as version 6; lessons only read it


def built(): return os.path.isfile(os.path.join(home(), "built.json"))


def base():
    """The uploaded copy Tideline's changes were made on, or None."""
    from .. import runs as RU
    c = card()
    if not c or not os.path.isfile(CHANGES): return None
    for n in sorted(os.listdir(RU.models_dir())):
        p = os.path.join(RU.models_dir(), n); f = os.path.join(p, "model.safetensors")
        if os.path.isfile(f) and not os.path.exists(os.path.join(p, ".fetching")) and os.path.getsize(f) == c["base_bytes"] and sha(f) == c["base_sha256"]: return p
    return None


def problem():
    """Why the Tideline tab can't be used, in a sentence; None when it can."""
    if built(): return None
    c = card()
    if not c or not os.path.isfile(CHANGES): return "Tideline is coming. Its changes aren't on The Crow yet."
    if sha(CHANGES) != c["changes_sha256"]: return "Tideline is off: its saved changes don't match their fingerprint."
    if base() is None: return "Tideline needs the 57-chapter Little Quinn it was made from. No model on The Crow has that fingerprint."
    from .. import runs as RU
    if shutil.disk_usage(RU.root()).free < 4e9: return "Tideline needs 4 GB of free disk space to be built."
    return None


def build(log=print):
    """Write Tideline as its own model folder. The uploaded model is only read."""
    if built(): return home()
    why = problem()
    if why: raise RuntimeError(why)
    import torch
    from safetensors import safe_open
    from safetensors.torch import save_file
    src, c, t0 = base(), card(), time.time(); tmp = home() + ".building"; shutil.rmtree(tmp, ignore_errors=True); os.makedirs(tmp)
    for f in os.listdir(src):
        if f != "model.safetensors" and os.path.isfile(os.path.join(src, f)): shutil.copy2(os.path.join(src, f), os.path.join(tmp, f), follow_symlinks=True)
    with safe_open(os.path.join(src, "model.safetensors"), "pt") as b, safe_open(CHANGES, "pt") as d:
        have = set(d.keys()); T = {}
        for k in b.keys():
            w = b.get_tensor(k)
            if k.endswith(".mlp.down_proj.weight") and ".layers." in k and "vis" not in k: w = w.float()   # tables that lessons edit are kept in 32 bits
            if k in have: w = d.get_tensor(k).float()
            elif k + "|at" in have: w = w.float().clone(); w.view(-1)[d.get_tensor(k + "|at").long()] = d.get_tensor(k + "|to").float()
            T[k] = w.contiguous()
        meta = b.metadata() or {"format": "pt"}
    h = hashlib.sha256()
    for k in sorted(c["tables"]): h.update(k.encode()); h.update(T[k].float().numpy().tobytes())
    if h.hexdigest() != c["values_sha256"]: shutil.rmtree(tmp, ignore_errors=True); raise RuntimeError("Tideline is off: the copy built here doesn't match Tideline's fingerprint.")
    out = os.path.join(tmp, "model.safetensors"); save_file(T, out, metadata=meta); del T
    h = hashlib.sha256()   # read back what is on the disk, not what was in memory
    with safe_open(out, "pt") as f:
        for k in sorted(c["tables"]): h.update(k.encode()); h.update(f.get_tensor(k).float().numpy().tobytes())
    if h.hexdigest() != c["values_sha256"]: shutil.rmtree(tmp, ignore_errors=True); raise RuntimeError("Tideline is off: the saved copy doesn't match Tideline's fingerprint.")
    json.dump(dict(values_sha256=h.hexdigest(), base_sha256=c["base_sha256"], seconds=round(time.time() - t0)), open(os.path.join(tmp, "built.json"), "w"))
    shutil.rmtree(home(), ignore_errors=True); os.replace(tmp, home()); log(f"Tideline built as its own copy in {time.time() - t0:.0f} s; both fingerprints match"); return home()
