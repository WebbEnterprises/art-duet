"""The web page and its API. Run with: uvicorn art_server.web:app --host 0.0.0.0 --port $PORT
Everything sits under ART_BASE_PATH (e.g. /art) so the server can live in its own section of a site.
The page is protected by ART_PASSWORD; without it set, the server shows nothing but a note to set it."""
import hashlib, hmac, importlib, json, os, pkgutil, re, shutil, tempfile, threading, time, zipfile
from html import escape as _esc
from fastapi import FastAPI, APIRouter, Request, UploadFile, File, Form, HTTPException
from fastapi.responses import HTMLResponse, JSONResponse, FileResponse, RedirectResponse, PlainTextResponse, Response
from . import runs as RU, settings as SE, data as D, roles as R, keys as K, jobs, sources as SO, vault as V
from .engine.learner import check_model_folder

BASE = "/" + os.environ.get("ART_BASE_PATH", "").strip("/") if os.environ.get("ART_BASE_PATH", "").strip("/") else ""
HERE = os.path.dirname(os.path.abspath(__file__))
SECRET = os.environ.get("ART_SECRET") or hashlib.sha256(os.environ.get("ART_PASSWORD", "unset").encode()).hexdigest()
COOKIE = "art_session"
app = FastAPI(title="The Crow", docs_url=None, redoc_url=None, openapi_url=None)
r = APIRouter(prefix=BASE)
NAME = re.compile(r"^[A-Za-z0-9._-]{1,80}$")


def _sign(v): return hmac.new(SECRET.encode(), v.encode(), hashlib.sha256).hexdigest()
def _token(): exp = str(int(time.time()) + 14 * 86400); return exp + "." + _sign(exp)
def _ok(req):
    t = req.cookies.get(COOKIE, "")
    if "." not in t: return False
    exp, sig = t.split(".", 1)
    return hmac.compare_digest(sig, _sign(exp)) and exp.isdigit() and int(exp) > time.time()


_WATCH = frozenset()          # filled in below, where the watch page is plugged in


@app.middleware("http")
async def guard(req: Request, call_next):
    p = req.url.path
    if p in (BASE + "/", BASE + "/login", BASE + "/healthz", BASE + "/crow.svg"): return await call_next(req)
    if p in _WATCH: return await call_next(req)                                         # the public Watch it learn page: a few read-only addresses, listed in watch/routes.py
    if p.startswith(BASE + "/icons/"): return await call_next(req)
    if not os.environ.get("ART_PASSWORD"):
        return PlainTextResponse("The ART server is installed. Set ART_PASSWORD (and ART_SECRET) to open it.", status_code=503)
    if not _ok(req):
        if p.startswith(BASE + "/api/"): return JSONResponse({"error": "sign in first"}, status_code=401)
        return RedirectResponse(BASE + "/login")
    return await call_next(req)


def _duet_version():
    """The newest Duet skill's number, from the same file its own page and download use."""
    try:
        with open(os.path.join(os.path.dirname(HERE), "public-duet", "versions.json")) as f: return json.load(f)["latest"].rsplit("-v", 1)[1]
    except (OSError, ValueError, KeyError, IndexError): return ""


def _trainers():
    """(title, address) of every trainer in this copy, oldest first."""
    return [(m.TITLE, BASE + m.PATH) for m in (importlib.import_module(f"{__package__}.{n}") for n in TRAINERS)]


def _page(name):
    html = open(os.path.join(HERE, "assets", name)).read().replace("__BASE__", BASE)
    if "__TRAINER" in html:
        ts = _trainers(); newest = ts[-1] if ts else ("Trainer", BASE + "/app")
        html = html.replace("__TRAINER_LINKS__", "".join(f'<a href="{_esc(p)}" style="color:var(--accent);padding:8px 10px;text-decoration:none;font-weight:600">{_esc(t)}</a>' for t, p in ts))
        html = html.replace("__TRAINER_PATH__", _esc(newest[1])).replace("__TRAINER_TITLE__", _esc(newest[0]))
    if "__DUET_VERSION__" in html:
        v = _duet_version()
        html = html.replace("__DUET_VERSION__", v) if v else html.replace(" (V__DUET_VERSION__)", "")
    return html


@r.get("/healthz")
def healthz(): return {"ok": True}


@r.get("/crow.svg")
def crow(): return FileResponse(os.path.join(HERE, "assets", "crow.svg"), media_type="image/svg+xml")

# Public, static Dreaming documentation; only these exact paths bypass member authentication.
ICONS = {"dot.png": "image/png", "grokbot.png": "image/png", "duet.svg": "image/svg+xml"}


@r.get("/icons/{name}")
def icon(name: str):
    if name not in ICONS: raise HTTPException(404)
    if not os.path.exists(os.path.join(HERE, "assets", name)): raise HTTPException(404)
    return FileResponse(os.path.join(HERE, "assets", name), media_type=ICONS[name], headers={"Cache-Control": "public, max-age=86400"})


@r.get("/login", response_class=HTMLResponse)
def login_page(req: Request):
    if os.environ.get("ART_PASSWORD") and _ok(req): return RedirectResponse(BASE + "/app")
    return _page("login.html")


@r.post("/login")
def login(password: str = Form(...)):
    pw = os.environ.get("ART_PASSWORD", "")
    if not pw or not hmac.compare_digest(password.encode(), pw.encode()):
        time.sleep(1.5); return RedirectResponse(BASE + "/login?wrong=1", status_code=303)
    resp = RedirectResponse(BASE + "/app", status_code=303)
    resp.set_cookie(COOKIE, _token(), httponly=True, samesite="lax", secure=os.environ.get("ART_INSECURE_COOKIE") != "1", max_age=14 * 86400)
    return resp


@r.post("/logout")
def logout():
    resp = RedirectResponse(BASE + "/", status_code=303); resp.delete_cookie(COOKIE); return resp


@r.get("/", response_class=HTMLResponse)
def home():
    name = "home.html" if os.path.exists(os.path.join(HERE, "assets", "home.html")) else "local.html"
    return _page(name)


@r.get("/app", response_class=HTMLResponse)
def index(): return _page("app.html")


# ---------- info ----------
@r.get("/api/info")
def info():
    return dict(defaults=SE.DEFAULTS, help={k: dict(label=v[0], text=v[1], example=v[2]) for k, v in SE.HELP.items()},
                roles={x: R.public_config(x) for x in R.ROLES}, prices=R.KNOWN_PRICES, workers=jobs.MAX,
                byo_keys=bool(os.environ.get("ART_SECRET")), desktop=V.desktop(),
                keys_ok=V.desktop() or bool(os.environ.get("ART_SECRET")), any_key=any(v["set"] for v in V.status().values()))


# ---------- Keys page and Agent assignment page ----------
@r.get("/api/keys")
def keys_status():
    return dict(ais=V.status(), desktop=V.desktop(), can_save=V.desktop() or bool(os.environ.get("ART_SECRET")))


@r.put("/api/keys/{ai}")
async def keys_set(ai: str, req: Request):
    b = await req.json()
    try: V.set_key(ai, b.get("key"))
    except (ValueError, RuntimeError) as e: raise HTTPException(400, str(e))
    except Exception: raise HTTPException(400, "The key couldn't be saved on this computer.")
    return dict(saved=True, test=V.test(ai))


@r.delete("/api/keys/{ai}")
def keys_remove(ai: str):
    try: V.remove_key(ai)
    except ValueError as e: raise HTTPException(400, str(e))
    return dict(removed=True)


@r.post("/api/keys/{ai}/test")
def keys_test(ai: str):
    if ai not in V.AIS: raise HTTPException(404, "Unknown AI")
    return V.test(ai)


@r.get("/api/agents")
def agents_get():
    return dict(V.public_assignment(), ais={k: dict(label=v["label"], short=v["short"], model=v["model"]) for k, v in V.AIS.items()},
                keys=V.status(), teach_roles=list(V.TEACH_ROLES))


@r.put("/api/agents")
async def agents_put(req: Request):
    try: return V.save_assignment(await req.json())
    except ValueError as e: raise HTTPException(400, str(e))


@r.post("/api/estimate")
async def estimate(req: Request):
    b = await req.json(); s = SE.merge(b.get("settings", {})); n = int(b.get("concepts") or 16)
    e = SE.estimate(s, n_concepts=n)
    over = b.get("roles") or {}
    def price(role):
        c = R.role_config(role, {role: {k: v for k, v in (over.get(role) or {}).items() if k in ("provider", "model")}})
        return c["price"]
    pl, ps = price("LESSON"), price("SEALED")
    # output tokens split by writer; input is the system prompt (~3k tokens) per call plus the task
    tl = e["writer_output_tokens"] - e["sealed_questions"] * 22; ts = e["sealed_questions"] * 22
    d = 0.0; known = True
    for p, out, calls in ((pl, tl, n), (ps, ts, 1)):
        if p: d += (out * p[1] + calls * 4000 * p[0]) / 1e6
        else: known = False
    e["writer_dollars_per_chapter"] = round(d, 2) if known else None
    return e


# ---------- models ----------
def _size(p): return sum(os.path.getsize(os.path.join(a, f)) for a, _, fs in os.walk(p) for f in fs if not os.path.islink(os.path.join(a, f)))


@r.get("/api/models")
def models():
    RU.ensure(); out = []
    for n in sorted(os.listdir(RU.models_dir())):
        p = os.path.join(RU.models_dir(), n)
        if not os.path.isdir(p): continue
        fetching = os.path.exists(os.path.join(p, ".fetching"))
        err = RU.read_json(os.path.join(p, ".fetch_error.json"))
        out.append(dict(name=n, path=p, gb=round(_size(p) / 1e9, 2), fetching=fetching,
                        problem=(err or {}).get("error") or (None if fetching else check_model_folder(p))))
    return out


@r.post("/api/models/upload")
async def upload_model(name: str = Form(...), files: list[UploadFile] = File(...), paths: list[str] = Form(...)):
    if not NAME.match(name): raise HTTPException(400, "Use letters, numbers, dots, dashes or underscores for the model name.")
    dest = os.path.join(RU.models_dir(), name); os.makedirs(dest, exist_ok=True)
    for f, rel in zip(files, paths):
        base = os.path.basename(rel.replace("\\", "/"))
        if not base or base.startswith("."): continue
        with open(os.path.join(dest, base), "wb") as fh:
            while chunk := await f.read(8 << 20): fh.write(chunk)
    return dict(name=name, problem=check_model_folder(dest))


@r.post("/api/models/fetch")
async def fetch_model(req: Request):
    b = await req.json(); repo = (b.get("repo") or "").strip(); rev = (b.get("revision") or "").strip() or None
    if not re.match(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$", repo): raise HTTPException(400, "Give a Hugging Face repo id like owner/model.")
    name = (b.get("name") or repo.split("/")[1]).strip()
    if not NAME.match(name): raise HTTPException(400, "Bad folder name.")
    dest = os.path.join(RU.models_dir(), name); os.makedirs(dest, exist_ok=True)
    open(os.path.join(dest, ".fetching"), "w").write(repo)
    def go():
        try:
            from huggingface_hub import snapshot_download
            snapshot_download(repo, revision=rev, local_dir=dest, token=os.environ.get("HF_TOKEN") or None,
                              allow_patterns=["*.json", "*.safetensors", "*.txt", "*.model", "*.jinja", "*.tiktoken", "tokenizer*", "merges*", "vocab*"])
            ef = os.path.join(dest, ".fetch_error.json")
            if os.path.exists(ef): os.remove(ef)
        except Exception as e:
            RU.write_json(os.path.join(dest, ".fetch_error.json"), dict(error=f"Download failed: {type(e).__name__}: {str(e)[:300]}"))
        finally:
            try: os.remove(os.path.join(dest, ".fetching"))
            except OSError: pass
    threading.Thread(target=go, daemon=True).start()
    return dict(name=name, fetching=True)


@r.delete("/api/models/{name}")
def delete_model(name: str):
    if not NAME.match(name): raise HTTPException(400)
    shutil.rmtree(os.path.join(RU.models_dir(), name), ignore_errors=True); return {"ok": True}


# ---------- training data ----------
def _load_data(name):
    p = os.path.join(RU.data_dir(), name)
    if not NAME.match(name) or not os.path.exists(p): raise HTTPException(404, "No such chapter file.")
    return D.load_chapter(p)


@r.get("/api/data")
def data_list():
    RU.ensure(); out = []
    for n in sorted(os.listdir(RU.data_dir())):
        try:
            ch = D.load_chapter(os.path.join(RU.data_dir(), n)); pr = D.check(ch)
            out.append(dict(name=n, title=ch["title"], concepts=len(ch["concepts"]), blocking=D.blocking(pr)[:8],
                            warnings=len(pr) - len(D.blocking(pr)), missing=sorted(D.needs_writing(ch, SE.DEFAULTS))))
        except Exception as e:
            out.append(dict(name=n, error=f"Can't read this file: {type(e).__name__}: {str(e)[:200]}"))
    return out


@r.post("/api/data/upload")
async def data_upload(files: list[UploadFile] = File(...)):
    RU.ensure(); saved = []
    for f in files:
        n = os.path.basename(f.filename or "")
        if not NAME.match(n) or not n.lower().endswith((".json", ".md", ".markdown", ".txt")):
            saved.append(dict(name=n, error="Use .json or .md chapter files.")); continue
        open(os.path.join(RU.data_dir(), n), "wb").write(await f.read()); saved.append(dict(name=n))
    return saved


@r.get("/api/data/{name}")
def data_get(name: str): return _load_data(name)


@r.put("/api/data/{name}")
async def data_put(name: str, req: Request):
    if not NAME.match(name): raise HTTPException(400)
    ch = D.normalize(await req.json()); n = name if name.endswith(".json") else os.path.splitext(name)[0] + ".json"
    RU.write_json(os.path.join(RU.data_dir(), n), ch); return dict(name=n, problems=D.check(ch))


@r.delete("/api/data/{name}")
def data_delete(name: str):
    p = os.path.join(RU.data_dir(), name)
    if NAME.match(name) and os.path.exists(p): os.remove(p)
    return {"ok": True}


# ---------- teach from files: uploads turned into chapters by a team of agents ----------
def _src(sid):
    try: return SO.public(sid)
    except (KeyError, OSError): raise HTTPException(404, "No such set.")


@r.get("/api/sources")
def sources_list(): return dict(sets=SO.list_sets(), providers={k: dict(label=v["label"], model=v["model"]) for k, v in SO.PROVIDERS.items()},
                                levels=SO.LEVELS, defaults=SO.DEFAULTS)


@r.post("/api/sources")
async def sources_new(req: Request):
    b = await req.json()
    return _src(SO.create(b.get("name", ""), b.get("level"), b.get("notes", ""), b.get("settings")))


@r.get("/api/sources/{sid}")
def sources_get(sid: str): return _src(sid)


@r.put("/api/sources/{sid}")
async def sources_put(sid: str, req: Request):
    b = await req.json(); _src(sid)
    if "notes" in b: SO.set_notes(sid, b.get("notes") or "")
    try: return SO.update(sid, b.get("name"), b.get("settings"), b.get("agents"))
    except RuntimeError as e: raise HTTPException(400, str(e))


@r.delete("/api/sources/{sid}")
def sources_delete(sid: str): _src(sid); SO.delete(sid); return {"ok": True}


@r.post("/api/sources/{sid}/files")
async def sources_upload(sid: str, files: list[UploadFile] = File(...)):
    _src(sid); out = []
    for f in files:
        err = SO.add_file(sid, f.filename, await f.read()); out.append(dict(name=os.path.basename(f.filename or ""), error=err))
    return out


@r.delete("/api/sources/{sid}/files/{name}")
def sources_unfile(sid: str, name: str): _src(sid); SO.remove_file(sid, name); return {"ok": True}


@r.get("/api/sources/{sid}/estimate")
def sources_estimate(sid: str): _src(sid); return SO.estimate(sid)


@r.get("/api/sources/{sid}/preview")
def sources_preview(sid: str):
    _src(sid); ch = SO.chunk_all(sid)
    return [dict(id=c["id"], file=c["file"], part=c["part"], chars=len(c["text"]), start=c["text"][:400]) for c in ch[:60]]


@r.post("/api/sources/{sid}/build")
def sources_build(sid: str):
    _src(sid)
    try: SO.start(sid)
    except RuntimeError as e: raise HTTPException(400, str(e))
    return _src(sid)


@r.post("/api/sources/{sid}/stop")
def sources_stop(sid: str): _src(sid); SO.stop(sid); return {"ok": True}


@r.put("/api/sources/{sid}/concepts/{cid}")
async def sources_concept(sid: str, cid: str, req: Request):
    _src(sid)
    try: return SO.set_concept(sid, cid, await req.json())
    except KeyError: raise HTTPException(404, "No such concept.")


@r.post("/api/sources/{sid}/approve-all")
def sources_approve_all(sid: str): _src(sid); return dict(changed=SO.set_all(sid, "approved"))


@r.post("/api/sources/{sid}/chapters")
def sources_chapters(sid: str):
    _src(sid)
    try: return dict(files=SO.build_chapters(sid))
    except RuntimeError as e: raise HTTPException(400, str(e))


# ---------- runs ----------
@r.post("/api/runs")
async def new_run(req: Request):
    b = await req.json()
    model = os.path.join(RU.models_dir(), b.get("model") or "")
    if not b.get("model") or not NAME.match(b["model"]): raise HTTPException(400, "Pick a model.")
    bad = check_model_folder(model)
    if bad: raise HTTPException(400, bad)
    chapters = [_load_data(n) for n in b.get("data") or []]
    topic = (b.get("topic") or "").strip() or None
    if not chapters and not topic: raise HTTPException(400, "Pick training data or type what the model should learn.")
    if topic and not R.Role("BUILDER", b.get("roles")).available: raise HTTPException(400, "The chapter builder role has no API provider set up yet.")
    s = SE.merge(b.get("settings") or {})
    rid = RU.new_run(model, chapters, s, topic=topic if not chapters else None, review_before_run=bool(b.get("review")), name=(b.get("name") or "").strip()[:80] or None)
    over = {k: v for k, v in (b.get("roles") or {}).items() if k in R.ROLES}
    if any((v or {}).get("api_key") for v in over.values()):
        try: K.save(RU.run_dir(rid), over)
        except RuntimeError as e: RU.delete(rid); raise HTTPException(400, str(e))
    return dict(id=rid)


@r.get("/api/runs")
def runs_list(): return RU.list_runs()


def _rid(rid):
    if not NAME.match(rid) or not os.path.isdir(RU.run_dir(rid)): raise HTTPException(404, "No such run.")
    return RU.run_dir(rid)


@r.get("/api/runs/{rid}")
def run_get(rid: str):
    d = _rid(rid); chapters = []
    for x in sorted(os.listdir(d)):
        if re.match(r"^ch\d\d$", x):
            rec = RU.read_json(os.path.join(d, x, "record.json"))
            if rec: rec = {k: v for k, v in rec.items() if k != "settings"}; chapters.append(rec)
    logp = os.path.join(d, "log.txt"); log = open(logp).read()[-12000:] if os.path.exists(logp) else ""
    ex = os.path.join(d, "export")
    st=RU.status(rid)
    has_model=os.path.isdir(os.path.join(ex,"taught-model"))
    return dict(run=RU.read_json(os.path.join(d, "run.json")), status=st, settings=RU.read_json(os.path.join(d, "settings.json")),
                chapters=chapters, results=RU.read_json(os.path.join(d, "results.json")), metrics=RU.read_json(os.path.join(d, "metrics.json")),
                usage=RU.read_json(os.path.join(d, "api_usage.json")), roles=RU.read_json(os.path.join(d, "roles.json")), own_keys=K.public(d),
                log=log, has_model=has_model,
                ggufs=[f for f in os.listdir(ex) if f.endswith(".gguf")] if os.path.isdir(ex) else [])


@r.post("/api/runs/{rid}/{act}")
async def run_act(rid: str, act: str):
    d = _rid(rid); st = RU.status(rid).get("state")
    if act == "stop": RU.flag(rid, "stop", "stopped from the page"); return {"ok": True}
    if act == "pause": RU.flag(rid, "pause", "paused from the page"); return {"ok": True}
    if act in ("resume", "approve"):
        if st == "running": raise HTTPException(400, "It is already running.")
        if act == "approve":
            run = RU.read_json(os.path.join(d, "run.json")); run["approved"] = True; RU.write_json(os.path.join(d, "run.json"), run)
        RU.clear_flags(rid); RU.set_status(rid, state="queued", phase="waiting for a worker"); return {"ok": True}
    raise HTTPException(404)


@r.delete("/api/runs/{rid}")
def run_delete(rid: str):
    _rid(rid)
    if RU.status(rid).get("state") == "running": raise HTTPException(400, "Stop the run first.")
    RU.delete(rid); return {"ok": True}


@r.get("/api/runs/{rid}/chapters")
def run_chapters(rid: str):
    d = _rid(rid); pdir = os.path.join(d, "chapters", "prepared"); out = []
    for f, ch in RU.chapters(rid):
        pp = os.path.join(pdir, f)
        c = RU.read_json(pp) if os.path.exists(pp) else ch
        rep = RU.read_json(pp.replace(".json", ".report.json"))
        out.append(dict(file=f, prepared=os.path.exists(pp), chapter=c, problems=D.check(D.normalize(c)), review=(rep or {}).get("review")))
    return out


@r.put("/api/runs/{rid}/chapters/{f}")
async def run_chapter_put(rid: str, f: str, req: Request):
    d = _rid(rid)
    if not re.match(r"^\d\d\.json$", f): raise HTTPException(400)
    if RU.status(rid).get("state") == "running": raise HTTPException(400, "Pause the run before editing its chapters.")
    ch = D.normalize(await req.json()); pp = os.path.join(d, "chapters", "prepared", f)
    RU.write_json(pp if os.path.exists(pp) else os.path.join(d, "chapters", f), ch)
    return dict(problems=D.check(ch))


@r.get("/api/runs/{rid}/download/{what}")
def download(rid: str, what: str):
    d = _rid(rid); ex = os.path.join(d, "export")
    if what.endswith(".gguf"):
        p = os.path.join(ex, os.path.basename(what))
        if not os.path.exists(p): raise HTTPException(404)
        return FileResponse(p, filename=f"{rid}-{os.path.basename(what)}")
    tmp = tempfile.NamedTemporaryFile(suffix=".zip", delete=False, dir=RU.root()); tmp.close()
    with zipfile.ZipFile(tmp.name, "w", zipfile.ZIP_DEFLATED if what == "results" else zipfile.ZIP_STORED) as z:
        if what == "model":
            src = os.path.join(ex, "taught-model")
            if not os.path.isdir(src): raise HTTPException(404, "No taught model yet.")
            for f in os.listdir(src): z.write(os.path.join(src, f), f"taught-model/{f}")
        elif what == "results":
            for a, _, fs in os.walk(d):
                if os.path.relpath(a, d).split(os.sep)[0] in ("export", "work") or "/work" in a: continue
                for f in fs:
                    if f in ("keys.enc", "stop", "pause") or f.endswith(".tmp"): continue
                    z.write(os.path.join(a, f), os.path.relpath(os.path.join(a, f), d))
        else: raise HTTPException(404)
    from starlette.background import BackgroundTask
    return FileResponse(tmp.name, filename=f"{rid}-{what}.zip", background=BackgroundTask(os.remove, tmp.name))


# Every trainer folder (art_server/duet_trainer_v9, a later duet_trainer_v10, ...) plugs in here: its page and API behind the
# sign-in, its lessons in the shared queue. To add a version, put its folder beside the others and restart.
TRAINERS = sorted((m.name for m in pkgutil.iter_modules([HERE]) if re.match(r"^duet_trainer_v\d+$", m.name)), key=lambda n: int(n.rsplit("v", 1)[1]))
for _name in TRAINERS:
    importlib.import_module(f"{__package__}.{_name}.routes").register(r, _load_data)
try:                                                      # the public, view-only Watch it learn page; a fault in it must never stop the site
    from .watch import routes as _watch
    _watch.register(r); _WATCH = frozenset(BASE + p for p in _watch.PUBLIC)
except Exception as e: print("watch page not loaded:", type(e).__name__, flush=True)
app.include_router(r)
if BASE:
    @app.get("/")
    def root_redirect(): return RedirectResponse(BASE + "/")


@app.on_event("startup")
def _start():
    RU.ensure()
    if os.environ.get("ART_RUN_WORKERS", "1") == "1": jobs.start()

