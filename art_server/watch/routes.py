"""The public Watch it learn page.

Every route here answers GET only and reads files a lesson has already written. Nothing from the visitor is used but
Accept-Encoding and one optional word, r, on the feed: which finished lesson to replay. That word is only ever compared with
the short keys of the list this page itself gives out (see _replays); it is never used as a name, a path or an id.
With no such word the server shows the lesson running now, or else the newest finished lesson that used long questions,
or else the newest finished one, or else the sample that ships with the page.
There is no route here that can start, pause, stop or change a lesson.

Site switch (environment, read at each look): ART_WATCH=off shows only the bundled sample; ART_WATCH=library shows only
lessons taught from the built-in library; anything else shows any lesson of the public ART kind on trainer V8 or later."""
import gzip, hashlib, importlib, importlib.util, json, os, re, threading, time
from pathlib import Path
from starlette.requests import Request
from starlette.responses import RedirectResponse, Response
from . import feed

PUBLIC = ("/watch", "/watch/", "/watch/style.css", "/watch/map.js", "/watch/app.js", "/watch/feed", "/watch/now", "/watch/list")   # the only addresses the sign-in guard lets through for this page
HERE = Path(__file__).parent
SAFE = {"X-Content-Type-Options": "nosniff", "Referrer-Policy": "same-origin", "X-Robots-Tag": "all",
        "Content-Security-Policy": "default-src 'none'; script-src 'self'; style-src 'self'; connect-src 'self'; img-src 'self' data:; base-uri 'none'; frame-ancestors 'none'; form-action 'none'"}
STALE = 20 * 60          # a lesson marked as running whose files have not changed for this long is not shown as live
_lock = threading.Lock()
LISTED = 12              # how many finished lessons the replay list offers, newest first
_KEY = re.compile(r"[0-9a-f]{12}")
_shelf_lock = threading.Lock()
_shelf = dict(at=0.0, order=[], by={}, first=None)
_have = dict(at=0.0, picked=0.0, src=None, stamp=None, built=0.0, body=b"", gz=b"", tag="", mode="replay", clock=0, d=None, hide=())


def _file(name, kind):
    data = (HERE / "ui" / name).read_bytes()
    return data, kind


_FILES = {"index.html": _file("index.html", "text/html; charset=utf-8"), "style.css": _file("style.css", "text/css; charset=utf-8"),
          "map.js": _file("map.js", "text/javascript; charset=utf-8"), "app.js": _file("app.js", "text/javascript; charset=utf-8")}


def _send(req, data, kind, cache="no-cache", tag=None, gz=None):
    h = dict(SAFE); h["Cache-Control"] = cache; h["Vary"] = "Accept-Encoding"
    if tag: h["ETag"] = '"%s"' % tag
    if "gzip" in (req.headers.get("accept-encoding") or "").lower():
        data = gz if gz is not None else gzip.compress(data, 6); h["Content-Encoding"] = "gzip"
    return Response(data, media_type=kind, headers=h)


def _library(engine):
    try: return set(importlib.import_module("art_server.%s.library" % engine).names())
    except Exception: return None


def _may_show(run):
    """A lesson of the public ART kind. With ART_WATCH=library, only one taught from the built-in library."""
    if os.environ.get("ART_WATCH", "").strip().lower() != "library": return True
    names = _library(run.get("engine")); files = run.get("chapter_files") or []
    return bool(names) and bool(files) and all(isinstance(f, str) and f in names for f in files)


def _hide():
    """Names that must never reach the page: the saved helper names and their model names."""
    out = []
    try:
        from .. import runs as RU
        a = RU.read_json(RU.root("agents.json")) or {}
        for x in (a.get("agents") or []) if isinstance(a, dict) else []:
            if isinstance(x, dict): out += [x.get(k) for k in ("name", "model", "id", "label") if isinstance(x.get(k), str) and len(x.get(k)) >= 3]
    except Exception: pass
    return out


def _pick():
    """(folder, mode, names to hide) of the lesson to show, or (None, "replay", ()) for the bundled sample."""
    if os.environ.get("ART_WATCH", "").strip().lower() == "off": return None, "replay", ()
    try:
        from .. import runs as RU
        runs = RU.list_runs(); now = time.time(); fresh = []
        for r in runs:
            if (r.get("status") or {}).get("state") == "running":
                d = RU.run_dir(r["id"]); seen = 0
                for n in ("stream.json", "live.json", "events.jsonl", "status.json"):
                    try: seen = max(seen, os.path.getmtime(os.path.join(d, n)))
                    except OSError: pass
                if now - seen > STALE: r = dict(r, status=dict(r.get("status") or {}, state="quiet"))
            fresh.append(r)
        run, mode = feed.pick(fresh, _may_show)
        if not run: return None, "replay", ()
        hide = _hide() + [run.get("name")] if isinstance(run.get("name"), str) and len(run.get("name")) >= 3 else _hide()
        return RU.run_dir(run["id"]), mode, tuple(h for h in hide if h)
    except Exception:
        return None, "replay", ()


def _sample():
    s = json.loads((HERE / "sample.json").read_text(encoding="utf-8")); s["mode"] = "replay"; return s


def _stamp(d):
    out = []
    for n in ("live.json", "events.jsonl", "status.json", "metrics.json"):
        try: st = os.stat(os.path.join(d, n)); out.append((st.st_mtime_ns, st.st_size))
        except OSError: out.append(None)
    return tuple(out)


def _look():
    """The lesson as the page is given it. Looked up at most once a second, however many people are watching."""
    now = time.time()
    with _lock:
        H = _have
        if now - H["at"] < 1.0 and H["body"]: return H
        H["at"] = now
        if now - H["picked"] >= 4.0 or H["src"] is None:
            H["picked"] = now; src = _pick()
            if src != H["src"]: H["src"] = src; H["stamp"] = None
        d, mode, hide = H["src"]
        stamp = ("sample",) if d is None else _stamp(d)
        if stamp != H["stamp"] or not H["body"]:
            try: snap = _sample() if d is None else feed.snapshot(d, mode=mode, hide=hide, now=now)
            except Exception: snap = _sample(); d = None; mode = "replay"
            if d is not None and mode != "live" and not snap.get("nodes"): snap = _sample(); d = None                 # a finished lesson with nothing to show
            steady = dict(snap); steady.pop("clock", None)
            tag = feed.pack(steady)[1]; body = json.dumps(snap, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
            H.update(stamp=stamp, built=now, body=body, gz=gzip.compress(body, 6), tag=tag, mode=snap.get("mode") or "replay", clock=snap.get("clock") or 0, d=d, hide=hide)
        return H


def _key(r):
    """A replay's key: the same at every start and on every copy of the site, so a visitor's choice keeps working. It is a one-way mix of things the feed never sends."""
    return hashlib.sha256(("watch replay|%s|%s" % (r.get("id"), r.get("created"))).encode("utf-8", "replace")).hexdigest()[:12]


def _replays():
    """The finished lessons a visitor may replay: only ones that passed, of the public ART kind, on trainer V8 or later.
    Looked up at most every 15 seconds. Each one is read once and kept, since a finished lesson no longer changes."""
    now = time.time()
    with _shelf_lock:
        S = _shelf
        if S["at"] and now - S["at"] < 15.0: return S
        S["at"] = now; by, order, first = {}, [], None
        if os.environ.get("ART_WATCH", "").strip().lower() != "off":
            try:
                from .. import runs as RU
                done = feed.finished(RU.list_runs(), _may_show); names = _hide()
                star = next((r for r in done[:60] if feed.used_long(RU.run_dir(r["id"]))), None)          # the newest one that used long questions is shown first
                show = done[:LISTED] + ([star] if star is not None and star not in done[:LISTED] else [])
                for r in show:
                    d = RU.run_dir(r["id"]); k = _key(r); st = _stamp(d); e = S["by"].get(k)
                    if not e or e["stamp"] != st:
                        try: snap = feed.snapshot(d, mode="replay", hide=tuple(h for h in names + [r.get("name") if isinstance(r.get("name"), str) and len(r.get("name")) >= 3 else None] if h))
                        except Exception: continue
                        body = json.dumps(snap, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
                        e = dict(stamp=st, ok=bool(snap.get("nodes")) and snap.get("state") == "passed", body=body, gz=gzip.compress(body, 6), tag=feed.pack(snap)[1], card=feed.card(snap))
                    if e["ok"]: by[k] = e; order.append(k)
                    else: by["-" + k] = e                                                        # kept so it is not read again; never listed, never served
                if star is not None and _key(star) in order: first = _key(star)
                elif order: first = order[0]
            except Exception: by, order, first = {}, [], None
        S.update(by=by, order=order, first=first)
        return S


def root(request: Request): return RedirectResponse("watch/", status_code=308, headers=dict(SAFE))
def page(request: Request): return _send(request, *_FILES["index.html"])
def css(request: Request): return _send(request, *_FILES["style.css"])
def mapjs(request: Request): return _send(request, *_FILES["map.js"])
def appjs(request: Request): return _send(request, *_FILES["app.js"])


def _live(H): return H["mode"] == "live" and H["d"] is not None


def lesson(request: Request):
    H = _look(); r = request.query_params.get("r") or ""
    if r or not _live(H):
        S = _replays(); k = r if _KEY.fullmatch(r) and r in S["order"] else None if _live(H) else S["first"]
        if k: H = S["by"][k]
    return _send(request, H["body"], "application/json", cache="no-store", tag=H["tag"], gz=H["gz"])


def listing(request: Request):
    """What can be watched: whether a lesson is running now, and the finished lessons that can be replayed."""
    H = _look(); S = _replays()
    out = dict(live=_live(H), first=S["first"], items=[dict(S["by"][k]["card"], k=k) for k in S["order"]])
    return _send(request, json.dumps(out, separators=(",", ":"), ensure_ascii=False).encode("utf-8"), "application/json", cache="no-store")


def now(request: Request):
    H = _look(); live = _live(H); tag = H["tag"]
    if not live:
        S = _replays()
        if S["first"]: tag = S["by"][S["first"]]["tag"]
    out = dict(v=tag, mode=H["mode"], clock=int(H["clock"] + (time.time() - H["built"])) if live else H["clock"], words=None)
    if live:
        try: out["words"] = feed.words(H["d"], H["hide"])
        except Exception: out["words"] = None
    return _send(request, json.dumps(out, separators=(",", ":"), ensure_ascii=False).encode("utf-8"), "application/json", cache="no-store")


ROUTES = (("/watch", root), ("/watch/", page), ("/watch/style.css", css), ("/watch/map.js", mapjs), ("/watch/app.js", appjs), ("/watch/feed", lesson), ("/watch/now", now), ("/watch/list", listing))
assert tuple(p for p, _ in ROUTES) == PUBLIC


def register(r):
    """Called from web.py with the site's router. GET only."""
    for path, fn in ROUTES: r.add_api_route(path, fn, methods=["GET"], include_in_schema=False, response_model=None)
