"""Run folders. Everything about a run lives in ART_DATA_DIR/runs/<id>/:
run.json (what to do), settings.json, chapters/NN.json (the chapters as given, then as prepared), status.json, log.txt,
api_usage.json, metrics.json, state/ (edited matrices), chNN/ (per-chapter record, misses, credits), export/ (taught model, GGUF),
prompts_used/, keys.enc (per-run keys, deleted at the end), stop / pause flags."""
import json, os, re, time, uuid, shutil

DATA = os.environ.get("ART_DATA_DIR", os.path.abspath("art-data"))


def root(*p): return os.path.join(DATA, *p)
def run_dir(rid): return root("runs", rid)
def models_dir(): return root("models")
def data_dir(): return root("training-data")


def ensure():
    for d in (root("runs"), models_dir(), data_dir()): os.makedirs(d, exist_ok=True)


def write_json(path, obj):
    tmp = path + ".tmp"; json.dump(obj, open(tmp, "w"), indent=1); os.replace(tmp, path)


def read_json(path, default=None):
    try: return json.load(open(path))
    except Exception: return default


def new_run(model, chapters, settings, topic=None, review_before_run=False, name=None, engine=None, resident_roles=None, resident_agent_ids=None, resident_agent_models=None, resident_prompts=None, resident_ordered_chapters=None, resident_parent_id=None, resident_parent_sha256=None):
    if engine is not None and not re.fullmatch(r"duet_trainer_v\d+", engine): raise ValueError("unknown trainer")   # any trainer folder: duet_trainer_v9, a later duet_trainer_v10, ...
    ensure()
    rid = time.strftime("%Y%m%d-%H%M%S") + "-" + uuid.uuid4().hex[:4]
    d = run_dir(rid); os.makedirs(os.path.join(d, "chapters"))
    for i, ch in enumerate(chapters, 1): write_json(os.path.join(d, "chapters", f"{i:02d}.json"), ch)
    write_json(os.path.join(d, "run.json"), dict(id=rid, name=name or rid, model=model, topic=topic, review_before_run=review_before_run,
                                                  created=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())))
    if engine is not None:
        r = read_json(os.path.join(d, "run.json"))
        r.update(engine=engine, resident_roles=resident_roles, resident_agent_ids=resident_agent_ids, resident_agent_models=resident_agent_models, resident_prompts=resident_prompts, resident_ordered_chapters=resident_ordered_chapters, resident_parent_id=resident_parent_id, resident_parent_sha256=resident_parent_sha256)
        write_json(os.path.join(d, "run.json"), r)
    write_json(os.path.join(d, "settings.json"), settings)
    set_status(rid, state="queued", phase="waiting for a worker")
    return rid


def status(rid): return read_json(os.path.join(run_dir(rid), "status.json"), {})


def set_status(rid, **kw):
    p = os.path.join(run_dir(rid), "status.json"); st = read_json(p, {}) or {}
    st.update(kw); st["updated"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    write_json(p, st); return st


def list_runs():
    ensure(); out = []
    for rid in sorted(os.listdir(root("runs")), reverse=True):
        r = read_json(os.path.join(run_dir(rid), "run.json"))
        if r: out.append(dict(r, status=status(rid)))
    return out


def chapters(rid):
    d = os.path.join(run_dir(rid), "chapters")
    return [(f, read_json(os.path.join(d, f))) for f in sorted(os.listdir(d)) if f.endswith(".json")]


def flag(rid, name, text=""):
    open(os.path.join(run_dir(rid), name), "w").write(text)


def clear_flags(rid):
    for f in ("stop", "pause"):
        p = os.path.join(run_dir(rid), f)
        if os.path.exists(p): os.remove(p)


def delete(rid): shutil.rmtree(run_dir(rid), ignore_errors=True)

