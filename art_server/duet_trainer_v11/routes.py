"""The page and its API, added to the site's existing signed-in router. Uses the site's models, chapters, saved agents and shared queue."""
import calendar, glob, os, re, tempfile, threading, time, zipfile
from pathlib import Path
from . import ENGINE, TAUGHT_BY, PATH, TITLE, VERSION, agents as A, forks as F, settings as SE, library
from .board import STAGES
from .kinds import FLAG, base


def after(x):
    """What a missed exam question was given once it was fixed: its new wordings and its little story, each right by itself or not."""
    return dict(need=x.get("need", 1), done=bool(x.get("done")), wordings=[h for _, h in x.get("tried") or []], stories=[h for _, h in x.get("asked") or []]) if x else None

NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,159}$"); PREFS = "duet-trainer-v11-settings.json"; BEFORE = "duet-trainer-v10-settings.json"; ADMIN = "duet-trainer-v11-admin.json"; SLUG = PATH.strip("/")


def register(router, load_data):
    from fastapi import HTTPException, Request
    from fastapi.responses import FileResponse, HTMLResponse, RedirectResponse
    from starlette.background import BackgroundTask
    from .. import data as D, jobs, runs as RU, vault as V, roles as R
    from ..engine.learner import check_model_folder
    ui = Path(__file__).with_name("ui"); api = "/api/" + SLUG; lock = threading.Lock()
    if os.environ.get("ART_DUET_CHAPTERS", "1") == "1":
        try: library.put_in()
        except Exception as e: print("the trainer's chapters were not added:", e)
    headers = {"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff", "Referrer-Policy": "same-origin",
               "Content-Security-Policy": "default-src 'none'; script-src 'self'; style-src 'self'; connect-src 'self'; img-src 'self' data:; base-uri 'none'; frame-ancestors 'none'; form-action 'self'"}

    def same_site(req):
        """Only this site's own pages may start or stop anything."""
        if req.headers.get("sec-fetch-site") == "same-origin" or req.headers.get("origin") == os.environ.get("ART_RESIDENT_ORIGIN", "http://127.0.0.1:8000"): return
        raise HTTPException(403, "Open Duet Trainer on this site to do that.")

    def own_run(rid):
        if not NAME.match(rid): raise HTTPException(404)
        run = RU.read_json(os.path.join(RU.run_dir(rid), "run.json"))
        if not run or run.get("engine") != ENGINE: raise HTTPException(404, "No such Duet Trainer run.")
        return run

    checked = {}   # what the last fingerprint check of Tideline's parts said

    def tideline():
        """(ready, message). The first check reads a 1.7 GB file, so it runs beside the page and the page asks again."""
        if F.built(): return True, None
        with lock:
            last = (checked["why"] is None, checked["why"]) if "at" in checked else (False, "Checking Tideline's fingerprint")   # a later check never hides the last answer
            if checked.get("busy") or time.time() - checked.get("at", 0) < 60: return last
            checked["busy"] = True
        def look():
            try: why = F.problem()
            except Exception: why = "Tideline's files could not be read."
            checked.update(busy=False, at=time.time(), why=why)
        threading.Thread(target=look, daemon=True).start(); return last

    def fork_of(v):
        if not isinstance(v, str) or v not in F.FORKS: raise ValueError("Choose ART Trainer or Tideline.")
        return v

    short = lambda t: re.sub(r"^(MMLU|Chapter) \d+\s*[:\u2014\u2013-]\s*", "", t).strip()   # "MMLU 1: Anatomy" is "Anatomy" inside a sentence

    def learned(rid, own=True, seen=()):
        """Where a model comes from: the uploaded one it began as, and what it was taught since, oldest first."""
        d = RU.run_dir(rid); run = RU.read_json(os.path.join(d, "run.json"), {}) or {}; path = run.get("model") or ""; m = re.search(r"([^/\\]+)[/\\]export[/\\]taught-model[/\\]?$", path); up = m.group(1) if m else None
        if run.get("began"): root, told = run["began"]["root"], list(run["began"]["taught"])
        elif up and up not in seen and os.path.exists(os.path.join(RU.run_dir(up), "run.json")): root, told = learned(up, True, (*seen, rid))
        else: root, told = (run.get("model_name") or "your model") if not up else "an earlier model", []
        if own: told += [short(ch["title"]) for (_, ch), r in zip(RU.chapters(rid), records(d)) if r.get("changed_weights") or r.get("exams")]
        return root, list(dict.fromkeys(reversed(told)))[::-1]

    def named(root, told):
        return root + ("" if not told else f", taught {' and '.join(told)}" if len(told) < 3 else f", taught {len(told)} chapters, last {told[-1]}")

    def taught(rid, own=True):
        try: return named(*learned(rid, own))
        except (OSError, ValueError, KeyError): return "your model"

    def models(fork):
        RU.ensure(); out = []
        if fork == "tideline":
            ok, why = tideline(); out.append(dict(id="tideline", name="Tideline", kind="ready" if F.built() else "ready to be made as its own copy when your first lesson starts", problem=None if ok else why))
        for n in sorted(os.listdir(RU.models_dir())) if fork == "art" else ():
            p = os.path.join(RU.models_dir(), n)
            if os.path.isdir(p) and NAME.match(n) and not os.path.islink(p):
                out.append(dict(id=n, name=n, kind="uploaded", problem="still downloading" if os.path.exists(os.path.join(p, ".fetching")) else check_model_folder(p)))
        for r in RU.list_runs():
            p = os.path.join(RU.run_dir(r["id"]), "export", "taught-model")
            if r.get("engine") in TAUGHT_BY and (r.get("fork") or "art") == fork and r["status"].get("state") == "done" and not check_model_folder(p): out.append(dict(id="run:" + r["id"], name=taught(r["id"]), kind="taught here" if r["engine"] == ENGINE else "taught in version " + r["engine"].rsplit("_v", 1)[-1], at=r["created"], problem=None))
        return out

    def model_path(mid, fork):
        m = next((x for x in models(fork) if x["id"] == mid), None)
        if not m: raise ValueError("Choose one of the models on The Crow.")
        if m["problem"]: raise ValueError(m["problem"])
        if mid == "tideline" and fork == "tideline": return F.home()
        return os.path.join(RU.run_dir(mid[4:]), "export", "taught-model") if mid.startswith("run:") else os.path.join(RU.models_dir(), mid)

    read_before = {}

    def chapter_list():
        """Every chapter file, read again only when the file changed: with 58 of them that is the difference between a second and nothing."""
        out, ours = [], library.names()
        for n in sorted(os.listdir(RU.data_dir()), key=lambda x: (x in ours, x)):
            if not NAME.match(n): continue
            try: s = os.stat(os.path.join(RU.data_dir(), n)); mark = (s.st_mtime_ns, s.st_size)
            except OSError: continue
            if read_before.get(n, (None,))[0] != mark:
                try: ch = load_data(n); row = dict(title=ch["title"], ideas=len(ch["concepts"]), problem="; ".join(map(str, D.blocking(D.check(ch))[:2])) or None)
                except Exception: row = dict(title=n, ideas=0, problem="This file can't be read.")
                read_before[n] = (mark, row)
            out.append(dict(read_before[n][1], name=n, group=library.GROUP if n in ours else None))
        return out

    def agent_list():
        a = V.public_assignment(); more = V.models_cache(); return [dict(id=x["id"], name=x["name"], service=V.AIS[x["ai"]]["label"], model=x["model"], models=list(dict.fromkeys([x["model"]] + list(more.get(x["ai"]) or []))), ready=bool(x["key_set"]) or A.on_server()) for x in a["agents"]]

    def reads(who): return any(x["ready"] and x["id"] in (who.get("grader"), who.get("reviewer")) for x in agent_list())   # someone can read an explanation

    def who_for(ids):
        """Agent for each job: the one picked here, else the one the Agents page gives to that role. When that page was never saved, or its agent has no key,
        the agents that do have one share the jobs, so Start works with nothing to fill in."""
        ids = {} if ids is None else ids
        if not isinstance(ids, dict) or set(ids) - set(A.JOBS): raise ValueError("Unknown agent job.")
        known = {x["id"]: x for x in agent_list()}; page_ = V.public_assignment(); site = page_.get("roles") if page_.get("saved") else {}; ready = [k for k, x in known.items() if x["ready"]]; out = {}
        for n, j in enumerate(A.JOBS):
            v = ids.get(j) or (site or {}).get(A.JOBS[j][0]) or ""
            if not ids.get(j) and v not in ready: v = ready[(n if n < 3 else 1) % len(ready)] if ready else next(iter(known), "")
            if not isinstance(v, str) or (v and v not in known): raise ValueError(f"Choose a saved agent for the {A.JOBS[j][1].lower()}.")
            out[j] = v
        return out

    def extras(b, who):
        """Another model for a job, and the job's own instructions when they were changed. Both are optional."""
        md, pr = b.get("agent_models") or {}, b.get("prompts") or {}; known = {x["id"]: x for x in agent_list()}
        for x in (md, pr):
            if not isinstance(x, dict) or set(x) - set(A.JOBS) or any(not isinstance(v, str) for v in x.values()): raise ValueError("Unknown agent job.")
        md = {j: v for j, v in md.items() if v and v != known.get(who[j], {}).get("model")}; pr = {j: v.strip() for j, v in pr.items() if v.strip() and v.strip() != A.PROMPTS[j]}
        for j, v in md.items():
            if v not in known.get(who[j], {}).get("models", ()): raise ValueError(f"{known.get(who[j], {}).get('name', 'That agent')} has no saved model called {v[:60]}.")
        if any(len(v) > 6000 for v in pr.values()): raise ValueError("Keep each agent's instructions under 6,000 characters.")
        return dict(agent_models=md, prompts=pr)

    def remember(fork, new):
        with lock: RU.ensure(); RU.write_json(RU.root(PREFS), dict({k: v for k, v in (RU.read_json(RU.root(PREFS), {}) or {}).items() if k in F.FORKS}, **{fork: dict(new, stories_on=True)}))
        return new

    def newest(fork, raw):
        """The model the page opens with. When the lesson these choices last started has passed, that is the model it made, so the next one builds on it.
        Choices saved by hand since then (they carry no lesson) stand."""
        mid = raw.get("model"); rid = raw.get("lesson", "")
        if rid == "" and mid:   # saved before the page kept the lesson: the newest one, if it started from this same model
            top = next((r for r in RU.list_runs() if r.get("engine") == ENGINE and (r.get("fork") or "art") == fork), None)
            path = os.path.join(RU.run_dir(mid[4:]), "export", "taught-model") if mid.startswith("run:") else os.path.join(RU.models_dir(), mid)
            rid = top["id"] if top and os.path.normpath(top.get("model") or "") == os.path.normpath(path) else None
        try: ok = bool(rid) and RU.status(rid).get("state") == "done" and outcome(rid)["result"] == "passed" and not check_model_folder(os.path.join(RU.run_dir(rid), "export", "taught-model"))
        except (OSError, ValueError, KeyError): ok = False
        return "run:" + rid if ok else mid

    def call_limit():
        """The most helper calls one lesson may make, as set under Admin. Nothing set there: no limit."""
        n = (RU.read_json(RU.root(ADMIN), {}) or {}).get("max_calls"); return n if isinstance(n, int) and not isinstance(n, bool) and 0 < n < SE.NO_LIMIT else SE.NO_LIMIT

    def finish_mark():
        """What an exam must get for a lesson to finish, as set under Admin. Nothing set there: every question right."""
        n = (RU.read_json(RU.root(ADMIN), {}) or {}).get("finish"); return n if n in SE.MARKS and not isinstance(n, bool) else 100

    def spent_on(d): return RU.read_json(os.path.join(d, "calls.json"), {}) or {}, RU.read_json(os.path.join(d, "calls-kinds.json"), {}) or {}

    @router.get(api + "/admin")
    def admin():
        n = call_limit(); out = []
        for r in RU.list_runs():
            if r.get("engine") != ENGINE or len(out) == 12: continue
            by, kinds = spent_on(RU.run_dir(r["id"])); out.append(dict(id=r["id"], name=r["name"], created=r["created"], calls=sum(by.values()), kinds=kinds))
        return dict(max_calls=None if n >= SE.NO_LIMIT else n, finish=finish_mark(), marks=SE.MARKS, lessons=out)

    @router.post(api + "/admin")
    async def set_admin(req: Request):
        """A new limit counts from the next lesson on. One that is under way keeps what it started with."""
        same_site(req); b = await body(req, {"max_calls", "finish"}); n = b.get("max_calls"); now = RU.read_json(RU.root(ADMIN), {}) or {}
        if not b or "finish" in b and (isinstance(b["finish"], bool) or b["finish"] not in SE.MARKS): raise HTTPException(400, "Pick 100, 95, 90, 85 or 80 percent.")
        if "max_calls" in b and n is not None and (isinstance(n, bool) or not isinstance(n, int) or not 12 <= n < SE.NO_LIMIT): raise HTTPException(400, "Pick no limit, or a whole number of 12 or more. With fewer, a lesson can end before its exam is graded.")
        with lock: RU.ensure(); RU.write_json(RU.root(ADMIN), dict(now, **b))
        return admin()

    def prefs(fork):
        raw = (RU.read_json(RU.root(PREFS), {}) or {}).get(fork) or (RU.read_json(RU.root(BEFORE), {}) or {}).get(fork) or {}   # until this page has its own, start from what was chosen in version 9
        old = raw.get("settings"); old = dict(old, exam_questions=SE.DEFAULTS["exam_questions"]) if isinstance(old, dict) and old.get("exam_questions") in (1, 2) else old   # saved before exams grew
        if isinstance(old, dict) and not raw.get("stories_on"): old = {k: v for k, v in old.items() if k != "stories"}   # saved while little stories started off: they start on once, and a choice made after that stands
        try: cfg = SE.merge(old, fork)
        except ValueError: cfg = SE.merge(None, fork)
        cfg["max_calls"] = call_limit(); cfg["finish"] = finish_mark()
        try: who = who_for(raw.get("agents"))
        except ValueError: who = who_for(None)
        try: ex = extras(raw, who)
        except ValueError: ex = dict(agent_models={}, prompts={})
        return dict(settings=cfg, agents=who, model=newest(fork, raw), chapters=raw.get("chapters") or [], **ex)

    def versions(fork):
        """Every taught model still on the server, newest first."""
        out = []
        for r in RU.list_runs():
            d = RU.run_dir(r["id"])
            if r.get("engine") != ENGINE or (r.get("fork") or "art") != fork or not os.path.isfile(os.path.join(d, "export", "taught-model", "config.json")): continue
            v = RU.read_json(os.path.join(d, "version.json"), {}) or {}; all_ = records(d); rec = [x for x in all_ if x.get("exams")]; e = [x for x in rec[-1]["exams"] if x.get("score") is not None] if rec else []
            out.append(dict(id=r["id"], name=taught(r["id"]), lesson=r["name"], at=v.get("at") or r["created"], sha256=v.get("sha256"), bytes=v.get("bytes"), **(scores(rec[-1]) if e else dict(score=None)), kept=f"{e[-1]['old_kept']}/{e[-1]['old_of']}" if e else None, subjects=[sum(x.get("status") == "passed" for x in all_), len(all_)] if is_set(d) else None))
        return out

    def other_questions(names):
        """One or two plain questions for every idea in the chapters that aren't in this run, spread evenly."""
        rows = []
        for n in chapter_list():
            if n["problem"] or n["name"] in names: continue
            for c in load_data(n["name"])["concepts"]:
                pool = list(c.get("practice") or []) + [w[0] for k in ("teach", "lessons") for w in c.get(k) or [] if w]
                rows += [dict(q=q, forms=c["forms"], rivals=c["rivals"], term=c["term"], cid="earlier") for q in pool[:2]]
        return rows[::max(1, -(-len(rows) // 600))]

    async def body(req, allowed):
        try: b = await req.json()
        except Exception: raise HTTPException(400, "That request could not be read.")
        if not isinstance(b, dict) or set(b) - allowed: raise HTTPException(400, "That request holds something this page doesn't use.")
        return b

    @router.get("/" + SLUG, include_in_schema=False)
    def bare(): return RedirectResponse(router.prefix + PATH)

    @router.get(PATH, response_class=HTMLResponse, include_in_schema=False)
    def page(): return HTMLResponse((ui / "index.html").read_text(encoding="utf8").replace("__BASE__", router.prefix), headers=headers)

    @router.get(PATH + "{asset}", include_in_schema=False)
    def asset(asset: str):
        kinds = {"style.css": "text/css", "app.js": "application/javascript"}
        if asset not in kinds: raise HTTPException(404)
        return FileResponse(ui / asset, media_type=kinds[asset], headers=headers)

    @router.get(api + "/info")
    def info():
        return dict(title=TITLE, version=VERSION, forks={k: dict(name=v["name"], line=v["line"], how=v["how"], models=models(k), prefs=prefs(k)) for k, v in F.FORKS.items()}, checking=bool(checked.get("busy")), chapters=chapter_list(), agents=agent_list(), jobs={j: dict(name=v[1], does=v[2], prompt=A.PROMPTS[j]) for j, v in A.JOBS.items()},
                    no_limit=SE.NO_LIMIT, limits=SE.LIMITS, help=SE.HELP, choices=SE.CHOICES)

    @router.post(api + "/settings")
    async def save(req: Request):
        same_site(req); b = await body(req, {"fork", "settings", "agents", "agent_models", "prompts", "model", "chapters"})
        try:
            fork = fork_of(b.get("fork")); who = who_for(b.get("agents")); chs = b.get("chapters") or []; mid = b.get("model")
            if not isinstance(chs, list) or len(chs) > 100 or any(not isinstance(n, str) or not NAME.match(n) for n in chs) or not isinstance(mid, (str, type(None))) or len(mid or "") > 170: raise ValueError("Those choices could not be read.")
            new = dict(settings=SE.merge(b.get("settings"), fork), agents=who, model=mid, chapters=chs, lesson=None, **extras(b, who))
        except ValueError as e: raise HTTPException(400, str(e))
        return remember(fork, new)

    @router.get(api + "/runs")
    def runs():
        busy = [dict(id=r["id"], name=r.get("name"), engine=r.get("engine"), minutes=ago(r.get("created"))) for r in RU.list_runs() if r["status"].get("state") == "running"]
        return dict(runs=[dict(id=r["id"], name=r["name"], created=r["created"], fork=r.get("fork") or "art", model=taught(r["id"], own=False), state=r["status"].get("state"), phase=r["status"].get("phase"), **outcome(r["id"])) for r in RU.list_runs() if r.get("engine") == ENGINE], busy=busy, versions={k: versions(k) for k in F.FORKS})

    @router.post(api + "/runs")
    async def create(req: Request):
        same_site(req); b = await body(req, {"fork", "model", "chapters", "name", "settings", "agents", "agent_models", "prompts"})
        try:
            fork = fork_of(b.get("fork")); path = model_path(b.get("model"), fork); names = b.get("chapters")
            if not isinstance(names, list) or not 0 < len(names) <= 100 or any(not isinstance(n, str) or not NAME.match(n) for n in names) or len(set(names)) != len(names): raise ValueError("Choose at least one chapter.")
            chs = [load_data(n) for n in names]
            for ch in chs:
                bad = D.blocking(D.check(ch))
                if bad: raise ValueError(f"{ch['title']}: {bad[0]}")
            others = other_questions(names)
            given = b.get("settings"); cfg, who = SE.merge(dict(given, max_calls=given.get("max_calls", call_limit()), finish=given.get("finish", finish_mark())) if isinstance(given, dict) else dict(max_calls=call_limit(), finish=finish_mark()) if given is None else given, fork), who_for(b.get("agents")); ex = extras(b, who); name = b.get("name") or f"{F.FORKS[fork]['name']}: {library.GROUP if len(chs) > 1 and set(names) <= library.names() else chs[0]['title'] + (f' and {len(chs) - 1} more' if len(chs) > 1 else '')}"
            if not isinstance(name, str): raise ValueError("Give the run a plain name.")
            if cfg["answers"] != "short" and not reads(who): raise ValueError("Long answers have to be read, so choose a grader with a saved key, or go back to short answers.")
        except ValueError as e: raise HTTPException(400, str(e))
        with jobs.transition():   # the queue must not see the run before its record is whole
            began = learned(b["model"][4:]) if b["model"].startswith("run:") else (next(m["name"] for m in models(fork) if m["id"] == b["model"]), [])
            rid = RU.new_run(path, chs, cfg, name=name[:80], engine=ENGINE); f = os.path.join(RU.run_dir(rid), "run.json")
            RU.write_json(os.path.join(RU.run_dir(rid), "guard.json"), others)
            RU.write_json(f, dict(RU.read_json(f), agents=who, **ex, set=bool(cfg["short_lesson"]) and len(chs) > 1, asked_at=round(time.time()), fork=fork, chapter_files=names, model_name=named(*began), began=dict(root=began[0], taught=began[1])))
        remember(fork, dict(settings=cfg, agents=who, model=b["model"], chapters=names, lesson=rid, **ex))   # the next visit opens with the same choices
        return dict(id=rid)

    @router.get(api + "/runs/{rid}")
    def one(rid: str):
        run = own_run(rid); d = RU.run_dir(rid); recs = []
        subjects = [dict(number=n, title=ch["title"], status=r.get("status") or "waiting", **scores(r)) for n, ((_, ch), r) in enumerate(zip(RU.chapters(rid), records(d)), 1)] if is_set(d) else None   # one line each; the subject being taught comes whole, below
        for n, ch in [(subject(d), RU.read_json(os.path.join(d, "chapters", f"{subject(d):02d}.json")))] if subjects else [(n, ch) for n, (_, ch) in enumerate(RU.chapters(rid), 1)]:
            r = RU.read_json(os.path.join(d, f"ch{n:02d}", "record.json")) or {}
            terms = {c["id"]: c["term"] for c in ch["concepts"]}
            recs.append(dict(number=n, title=ch["title"], ideas=r.get("ideas") or [dict(id=c["id"], term=c["term"]) for c in ch["concepts"]], status=r.get("status") or "waiting", stage=r.get("stage"), round=r.get("round", 0), more_to_do=bool(r.get("more_to_do")), closed=bool(r.get("closed")), mark=r.get("mark"), passed={k: r["passed"][k] for k in ("exam", "score", "of")} if r.get("passed") else None, before=r.get("old_score"),
                             after=r.get("new_score"), held=r.get("held", 0), protected=r.get("protected", 0), new_words=[dict(q=q, was=x.get("was"), now=x.get("now")) for q, x in list((r.get("new_words") or {}).items())[-60:]], open_repairs=(r.get("carried") or [])[:50], changed=r.get("changed_weights"), moved=r.get("moved"), same=r.get("same_score"), note=r.get("note"), end=r.get("end"), review=(r.get("review") or [])[:60], unread=[dict(q=x["q"], reply=(x.get("text") or "").strip()[:200], idea=x.get("term")) for x in (r.get("unread") or [])[:60]], reason=dict(zip(("before", "after", "of"), r["reason"])) if isinstance(r.get("reason"), list) else r.get("reason"), everyday=r.get("everyday"), steps=(r.get("steps") or [])[-60:],
                             unseen=[sum(v[0] for v in (r.get("unseen") or {}).values()), sum(v[1] for v in (r.get("unseen") or {}).values())], exams=[dict(before=e.get("before"), score=e.get("score"), of=e.get("of"), round=e.get("round"), kept=e.get("old_kept"), kept_of=e.get("old_of"), rows=[dict(q=q, was=w, reply=t, hit=h, answer=terms.get(base(i)), aside=(e.get("aside") or {}).get(q), after=None if h else after((r.get("echo") or {}).get(q))) for q, w, t, h, i in zip(e["qs"], e.get("was") or [None] * len(e["qs"]), e.get("replies", []), e.get("hits", []), e.get("cids") or [None] * len(e["qs"]))]) for e in r.get("exams") or []]))
        log = ""
        p = os.path.join(d, "log.txt")
        if os.path.exists(p):
            with open(p, "rb") as f: f.seek(0, 2); f.seek(max(0, f.tell() - 12000)); log = f.read().decode("utf8", "replace")
        b = RU.read_json(os.path.join(d, "live.json"), {}) or {}
        return dict(id=rid, switching=os.path.exists(os.path.join(d, FLAG)), subjects=subjects, last_minutes=usual(dict(run, id=rid)), name=run["name"], created=run["created"], asked_at=clock(d, run), board=dict(rows=(b.get("rows") or [])[-400:], now=b.get("now"), old=b.get("old"), unasked=b.get("unasked"), came_back=b.get("came_back"), events=(b.get("events") or [])[-60:], stage=b.get("stage"), done=(b.get("done") or [])[-60:], done_n=len(b.get("done") or []), deep=b.get("deep") or [], sit=b.get("sit")), fork=run.get("fork") or "art", now=round(time.time()), model=taught(rid, own=False), settings=RU.read_json(os.path.join(d, "settings.json"), {}), status=RU.status(rid), chapters=recs, log=log, calls=RU.read_json(os.path.join(d, "calls.json"), {}) or {}, calls_kinds=spent_on(d)[1], calls_most=most_calls(d), can_go_on=can_go_on(rid), carry_adds=adds(rid), stages=STAGES,
                    agents=RU.read_json(os.path.join(d, "roles.json"), {}) or {}, metrics=(lambda m: dict(m, wall_hours=SE.hours(m, RU.status(rid))))(RU.read_json(os.path.join(d, "metrics.json"), {}) or {}), has_model=os.path.isfile(os.path.join(d, "export", "taught-model", "config.json")), passed_model=RU.read_json(os.path.join(d, "export", "passed-model.json")), file_check=RU.read_json(os.path.join(d, "file-check.json")))

    @router.get(api + "/runs/{rid}/passed-model")
    def passed_model(rid: str):
        """The version that passed its exam, when repairs went on after it."""
        own_run(rid); src = os.path.join(RU.run_dir(rid), "export", "passed-model")
        if not os.path.isfile(src + ".json"): raise HTTPException(404, "This lesson has no separate passed version.")
        tmp = tempfile.NamedTemporaryFile(suffix=".zip", delete=False, dir=RU.root()); tmp.close()
        with zipfile.ZipFile(tmp.name, "w", zipfile.ZIP_STORED) as z:
            for f in os.listdir(src): z.write(os.path.join(src, f), f"passed-model/{f}")
        return FileResponse(tmp.name, filename=f"{rid}-passed-model.zip", background=BackgroundTask(os.unlink, tmp.name))

    @router.get(api + "/runs/{rid}/stream")
    def stream(rid: str):
        """The words being said right now. Small and read every second while a lesson runs."""
        own_run(rid); d = RU.run_dir(rid); w = RU.read_json(os.path.join(d, "stream.json"), {}) or {}; st = RU.status(rid)
        return dict(w, now=time.time(), state=st.get("state"), phase=st.get("phase"), busy=st.get("busy"), why=st.get("why") or "", since=st.get("since"), limit=st.get("limit"))

    def clock(d, run):
        """When this lesson would have started had it never been stopped: the page's clock counts the time it worked, not the hours it was put away."""
        m = RU.read_json(os.path.join(d, "metrics.json"), {}) or {}
        if m.get("open"): return m["open"][0] - m["open"][1] * 3600
        return time.time() - m["wall_hours"] * 3600 if m.get("wall_hours") else run.get("asked_at")

    def ago(at):
        """Minutes since a lesson was started, or None when its time can't be read."""
        try: return max(0, int((time.time() - calendar.timegm(time.strptime(at, "%Y-%m-%dT%H:%M:%SZ"))) // 60))
        except (TypeError, ValueError): return None

    def scores(r):
        """The exam that passed, and a later one that came out below 90%. Neither hides the other."""
        p = r.get("passed"); last = next((e for e in reversed(r.get("exams") or []) if e.get("score") is not None), None)
        return dict(score=f'{p["score"]}/{p["of"]}' if p else r.get("new_score"), later=f'{last["score"]}/{last["of"]}' if p and last and last["score"] < SE.reach(last["of"], min(90, r.get("mark", 100))) else None)

    def outcome(rid):
        """How a lesson ended, for the list: passed or still open, and its newest exam."""
        d = RU.run_dir(rid); recs = records(d); done = [r for r in recs if r.get("status")]
        return dict(subjects=[sum(r.get("status") == "passed" for r in recs), len(recs)] if is_set(d) else None, result=None if not done else "passed" if len(done) == len(recs) and all(r["status"] == "passed" for r in done) else "open", **dict(zip(("exam", "later"), next(((x["score"], x["later"]) for x in map(scores, reversed(done)) if x["score"]), (None, None)))), minutes=round((RU.read_json(os.path.join(d, "metrics.json"), {}) or {}).get("wall_hours", 0) * 60) or None if RU.status(rid).get("state") == "done" else None)

    def usual(run):
        """How long the last finished lesson of the same size took, in minutes. Said as what it was, never as a promise."""
        cfg = lambda i: RU.read_json(os.path.join(RU.run_dir(i), "settings.json"), {}) or {}; mine = cfg(run["id"]); size = lambda c: (bool(c.get("short_lesson")), c.get("short_ideas") if c.get("short_lesson") else None)
        for r in RU.list_runs():
            if r["id"] == run["id"] or r.get("engine") != ENGINE or (r.get("fork") or "art") != (run.get("fork") or "art") or r["status"].get("state") != "done" or size(cfg(r["id"])) != size(mine): continue
            h = (RU.read_json(os.path.join(RU.run_dir(r["id"]), "metrics.json"), {}) or {}).get("wall_hours")
            if h: return max(1, round(h * 60))
        return None

    def many(d): return len(glob.glob(os.path.join(d, "chapters", "*.json")))
    def records(d): return [RU.read_json(os.path.join(d, f"ch{n:02d}", "record.json")) or {} for n in range(1, many(d) + 1)]
    def is_set(d): return bool((RU.read_json(os.path.join(d, "run.json"), {}) or {}).get("set")) and many(d) > 1   # an older short lesson with more files taught only the first
    def subject(d): return (RU.read_json(os.path.join(d, "status.json"), {}) or {}).get("chapter") or 1
    def share(d): return RU.read_json(os.path.join(d, f"ch{subject(d):02d}-calls.json"), {}) or {}
    def capped(d): return ((RU.read_json(os.path.join(d, "settings.json"), {}) or {}).get("max_calls") or 0) < SE.NO_LIMIT
    def most_calls(d): return 0 if not capped(d) else ((RU.read_json(os.path.join(d, "settings.json"), {}) or {}).get("max_calls") or 0) * (1 + (RU.read_json(os.path.join(d, "more.json"), 0) or 0)) * (many(d) if is_set(d) else 1)
    def spent(d):
        """Too few helper calls left for an exam to be written and checked."""
        if is_set(d): x = share(d); return bool(x) and x["start"] + ((RU.read_json(os.path.join(d, "settings.json"), {}) or {}).get("max_calls") or 0) - sum((RU.read_json(os.path.join(d, "calls.json"), {}) or {}).values()) < 2
        most = most_calls(d); return bool(most) and most - sum((RU.read_json(os.path.join(d, "calls.json"), {}) or {}).values()) < 2
    def adds(rid):
        """How many more helper calls one press of Resume allows: another helping for a finished lesson, and for a held one only when its calls are used up."""
        d = RU.run_dir(rid); st = RU.status(rid).get("state"); return ((RU.read_json(os.path.join(d, "settings.json"), {}) or {}).get("max_calls") or 0) * (sum(bool(r.get("status") == "open" or r.get("more_to_do")) for r in records(d)) if st == "done" and is_set(d) else 1) if capped(d) and can_go_on(rid) and (st == "done" or spent(d)) else 0
    def can_go_on(rid):
        """Whether Resume does something: a held lesson, or a finished one that hasn't passed yet."""
        st = RU.status(rid).get("state"); d = RU.run_dir(rid)
        return st in ("paused", "stopped", "failed") or st == "done" and any(r.get("status") == "open" or r.get("more_to_do") for r in records(d))

    def force(rid):
        """End this lesson's own process now, without waiting for a safe point. The last save stays."""
        import psutil
        st = RU.status(rid); d = RU.run_dir(rid)
        if st.get("state") != "running": raise HTTPException(409, "This run isn't working right now.")
        RU.flag(rid, "stop"); me = RU.read_json(os.path.join(d, "worker-identity.json"), {}) or {}
        if jobs.running_identity(rid, st) and me.get("pid"):
            try:
                p = psutil.Process(me["pid"])
                if d not in " ".join(p.cmdline()): raise HTTPException(409, "That process isn't this lesson's.")
                for x in p.children(recursive=True) + [p]: x.kill()
            except psutil.NoSuchProcess: pass
        f = os.path.join(d, "metrics.json"); m = RU.read_json(f, {}) or {}; RU.write_json(f, dict(m, wall_hours=SE.hours(m, RU.status(rid)), open=None))
        RU.set_status(rid, state="stopped", busy=None, since=None, phase="stopped at once; " + ("everything up to the last save is kept" if os.path.exists(os.path.join(d, "latest.json")) else "nothing had been saved yet")); return dict(ok=True)

    @router.post(api + "/runs/{rid}/{act}")
    async def act(rid: str, act: str, req: Request):
        same_site(req); own_run(rid)
        if act == "rename":
            n = (await body(req, {"name"})).get("name")
            if not isinstance(n, str) or not n.strip(): raise HTTPException(400, "Give the lesson a plain name.")
            with lock: f = os.path.join(RU.run_dir(rid), "run.json"); RU.write_json(f, dict(RU.read_json(f), name=n.strip()[:80]))
            return dict(ok=True)
        if act == "answers":   # while the lesson works, waits or is paused. The worker turns at its next safe point, and one that isn't running reads its settings when it starts
            now = (await body(req, {"answers"})).get("answers"); d = RU.run_dir(rid)
            if now not in SE.CHOICES["answers"]: raise HTTPException(400, "Choose Short or Long.")
            with jobs.transition(), lock:
                st = RU.status(rid).get("state")
                if st == "done" and not can_go_on(rid): raise HTTPException(409, "This lesson has ended. Pick the answers for the next one before you press Start.")
                f = os.path.join(d, "settings.json"); cfg = RU.read_json(f) or {}
                if now != "short" and not reads(RU.read_json(os.path.join(d, "run.json")).get("agents") or {}): raise HTTPException(400, "Long answers have to be read, and this lesson has no grader with a saved key.")
                if cfg.get("answers", "short") != now: RU.write_json(f, dict(cfg, answers=now)); RU.write_json(os.path.join(d, FLAG), now)
            return dict(ok=True, answers=now)
        if act not in ("stop", "pause", "resume", "force"): raise HTTPException(404)
        if act == "force":
            with jobs.transition(): return force(rid)
        with jobs.transition():
            st = RU.status(rid).get("state")
            if act == "resume":
                if not can_go_on(rid): raise HTTPException(409, "This run isn't waiting to carry on.")
                if st != "done" and is_set(RU.run_dir(rid)): d = RU.run_dir(rid); adds(rid) and RU.write_json(os.path.join(d, f"ch{subject(d):02d}-calls.json"), dict(share(d), start=sum((RU.read_json(os.path.join(d, "calls.json"), {}) or {}).values())))   # this subject gets another helping; the ones that need another go keep their turn for the end
                elif st == "done" or adds(rid): f = os.path.join(RU.run_dir(rid), "more.json"); RU.write_json(f, (RU.read_json(f, 0) or 0) + 1)   # another helping of rounds and agent calls, as the button says
                f = os.path.join(RU.run_dir(rid), "metrics.json"); m = RU.read_json(f, {}) or {}; m.get("open") and RU.write_json(f, dict(m, wall_hours=SE.hours(m, RU.status(rid)), open=None))   # the clock stands still while it was held
                RU.write_json(os.path.join(RU.run_dir(rid), "resumed.json"), True); RU.clear_flags(rid); RU.set_status(rid, state="queued", phase="waiting to carry on")
            elif st == "queued": RU.set_status(rid, state="stopped" if act == "stop" else "paused", phase="held before it started")
            elif st == "running": RU.flag(rid, act); RU.set_status(rid, phase=("stopping" if act == "stop" else "pausing") + " at the next safe point")
            else: raise HTTPException(409, "This run isn't working right now.")
        return dict(ok=True)
