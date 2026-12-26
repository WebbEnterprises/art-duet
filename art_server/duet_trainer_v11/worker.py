"""One Duet Trainer run in one process: python -m art_server.duet_trainer_v11.worker <run folder>. The site's shared queue starts it."""
import glob, shutil, hashlib, json, os, subprocess, sys, threading, time, traceback
import torch
from .. import runs as RU, export
from ..worker import GENERAL, cpu_hours, model_size
from ..roles import Usage
from ..engine.learner import Learner, _shard_files, check_model_folder, clean, grade
from ..engine.loop import Stop
from ..engine import artcore
from . import ENGINE, TAUGHT_BY, TITLE, agents as A, cpu, forks as F, method as M, settings as SE
from .chapter import Chapter, Late
from .kinds import FLAG, Switch
from .board import Board, why
from .voice import Voice
from . import timing
from . import path_store as PS


def weight_key(L, b):
    """The file and name that block b's output weights have in the model's own files. A model can carry a second, unused stack whose block 0 has the
    same ending ("mtp.layers.0…"), and that one is not the one that answers."""
    from safetensors import safe_open
    own = L.down_key_suffix(b) + ".weight"; tail = ".".join(own.split(".")[-5:]); hits = []
    for f in _shard_files(L.folder):
        with safe_open(f, "pt") as fh:
            hits += [(f, k) for k in fh.keys() if k.endswith(tail) and "vision" not in k and "visual" not in k and "mtp" not in k.split(".")]
    if not hits: raise RuntimeError(f"weight {tail} not found in the model files")
    return min(hits, key=lambda h: (h[1] != own, len(h[1])))


EVERYDAY = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "assets", "everyday.json")

# The three unrelated questions every lesson holds, always the same: a fact, a list and counting.
FIXED = [dict(q="What is rain?", forms=["water", "drops of water"], term="rain"), dict(q="What are the days of the week?", forms=["Monday"], term="the days of the week"), dict(q="What are the first five numbers when you count?", forms=["1, 2, 3, 4, 5", "one, two, three, four, five"], term="counting to five")]


def shorten(ch, k, L, fast, voice, board, every=False):
    """The ideas of a short lesson. Straight to the questions: one question of each idea, in chapter order, until k ideas have a miss.
    `every` (the pre-run): up to four questions of every idea first, then the k it misses most."""
    own = lambda c: (list(c["practice"]) + [q for s in ("teach", "lessons") for w in c[s] for q in w])[:4]; cs = ch["concepts"]
    if len(cs) <= k: return ch
    ask = [(n, q) for n, c in enumerate(cs) for q in (own(c) if every else own(c)[:1])]; right, seen = [0] * len(cs), [0] * len(cs)
    def check(i, r):
        n, q = ask[i]; c = cs[n]; g = dict(r, **M.score(r, dict(c, q=q))); ok = bool(g["sure"])
        board.event("approved" if ok else "missed", "It knows this one" if ok else f"It misses this one: {board.reason(dict(g, forms=c['forms'], rivals=c['rivals'], term=c['term']))}", q=q, reply=r["text"], by="the answer key"); return ok
    if not every:
        pick = [n for n in range(len(cs)) if not own(cs[n])][:k]   # an idea with no question of its own can't be tried here, so it is taught
        for i, (n, q) in enumerate(ask):
            if len(pick) >= k: break
            with fast(), voice.asking("choose", lambda j, r, i=i: check(i, r)): r = L.reply_many([q], maxnew=24)[0]
            if not M.score(r, dict(cs[n], q=q))["sure"]: pick.append(n)
        pick = sorted(pick + [n for n in range(len(cs)) if n not in pick][:k - len(pick)]); return dict(ch, concepts=[cs[n] for n in pick])   # hardly a miss in the chapter: the first ideas fill it up
    with fast(), voice.asking("choose", check): rep = L.reply_many([q for _, q in ask], maxnew=24) if ask else []
    for (n, q), r in zip(ask, rep): seen[n] += 1; right[n] += M.score(r, dict(cs[n], q=q))["sure"]
    pick = sorted(sorted(range(len(cs)), key=lambda n: (right[n] / seen[n] if seen[n] else 0, n))[:k]); return dict(ch, concepts=[cs[n] for n in pick])


def known(model, asked):
    """Where the answers an unchanged model already gave to these same questions are kept, so the next lesson on it starts sooner."""
    f = os.path.join(model, "model.safetensors"); s = os.stat(f) if os.path.exists(f) else None
    return os.path.join(RU.root("duet-trainer-v11", "known"), hashlib.sha256(json.dumps(["marked strictly", os.path.abspath(model), s and [s.st_size, s.st_mtime_ns], asked]).encode()).hexdigest()[:24] + ".json") if s else None


def carried(model):
    """The answers a taught model was saved with, without the ones that were still to be adjusted."""
    x = RU.read_json(os.path.join(model, "protected.json")) or {}; out = set(x.get("out") or []); return [r for r in x.get("rows", []) if r["q"] not in out]


def asked_before(model):
    """What a taught model was asked in earlier quizzes, exams and repairs and had right. Everyday questions and other chapters' ones were only looked at, so they are not in it."""
    return [r for r in carried(model) if r.get("cid") not in ("everyday", "earlier", "quiet", "fixed")]


def sat_before(model):
    """Every exam question the lessons behind this model have already sat. They travel with the taught model."""
    x = RU.read_json(os.path.join(model, "protected.json"))
    if not x: return []
    return list(x.get("sat") or []) or [q for f in glob.glob(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(model))), "ch*", "record.json")) for e in (RU.read_json(f) or {}).get("exams", []) for q in e.get("qs", [])]


def before(model, mine, rid):
    """What this very model had right when it was last looked at: its own saved list, the one it was taught with, or an earlier lesson that began from it."""
    had = RU.read_json(mine) if mine else None
    if had: return had
    rows = carried(model); f = os.path.join(model, "model.safetensors"); made = os.path.getmtime(f) if os.path.exists(f) else None
    if rows:
        s = RU.read_json(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(model))), "start.json")) or {}
        if not s.get("wait") and not s.get("asked"): return dict(protected=rows, quiet=s.get("quiet", []))   # its own old answers were never asked, so this list isn't one of them
    for r in RU.list_runs():
        if r["id"] == rid or r.get("engine") not in TAUGHT_BY or made is None: continue
        d = RU.run_dir(r["id"]); x = RU.read_json(os.path.join(d, "run.json")) or {}; s = os.path.join(d, "start.json")
        if os.path.abspath(x.get("model") or "-") == os.path.abspath(model) and os.path.exists(s) and os.path.getmtime(s) > made:
            had = RU.read_json(s) or {}
            if had.get("protected") and not had.get("wait") and not had.get("asked"): return had
    return None


def main(d):
    d = os.path.abspath(d); rid = os.path.basename(d); t0 = time.time(); run = RU.read_json(os.path.join(d, "run.json")); fork = run.get("fork") or "art"; FK = F.FORKS[fork]; cfg = SE.merge(RU.read_json(os.path.join(d, "settings.json"), {}), fork); late = RU.read_json(os.path.join(d, "late.json"), 0) or 0; more = RU.read_json(os.path.join(d, "more.json"), 0) or 0; cfg["more"] = more; cfg["sat"] = sat_before(run["model"]); cfg["step_minutes"] *= 1 + late   # a step that ran out of time gets more on the next try
    logf = open(os.path.join(d, "log.txt"), "a"); mp = os.path.join(d, "metrics.json"); m = RU.read_json(mp, {}) or {}; was = RU.status(rid) or {}; c0, w0 = m.get("cpu_hours", 0.), SE.hours(m, was); L = None
    def log(x): logf.write(time.strftime("%H:%M:%S ") + str(x) + "\n"); logf.flush()
    desk, beat, told = {}, [time.time()], [0.]
    def status(**k):
        beat[0] = time.time()
        if "phase" in k: k = dict(dict(why=why(k["phase"]), since=round(time.time()), limit=60 * cfg["step_minutes"], busy=None), **k)
        RU.set_status(rid, **k)
    def busy(text): beat[0] = time.time(); RU.set_status(rid, busy=text)
    def watch():
        """If nothing at all has moved for far longer than a step may take, say so and end, so the page never waits on a dead lesson."""
        quiet = max(2400, 120 * cfg["step_minutes"])
        while True:
            time.sleep(20)
            if time.time() - beat[0] > quiet: log("ERROR: nothing moved for a long time, so this lesson was ended"); RU.set_status(rid, state="failed", busy=None, phase=f"Nothing moved for {quiet // 60} minutes, so the lesson was ended. What it learned is saved: press Resume."); os._exit(3)
    def metrics(done=False, **k): m.update(k, took=timing.report(time.time() - t0), cpu_hours=round(c0 + cpu_hours(), 4), wall_hours=round(w0 + (time.time() - t0) / 3600, 4), open=None if done else [t0, w0]); RU.write_json(mp, m)
    looked = [0.0]
    def tick(text=None, *_):
        if text: busy(text)
        beat[0] = time.time(); D = desk.get("D"); V = desk.get("V")
        if V: V.beat(); V.board.flush()
        end = getattr(D, "deadline", None)
        for f in ("stop", "pause"):
            if os.path.exists(os.path.join(d, f)): raise Stop("stopped at your request" if f == "stop" else "paused at your request")
        if time.time() - looked[0] > 2:
            looked[0] = time.time(); left = cpu.room()
            if left is not None and left < cpu.LEAST: raise Stop(f"paused because the computer is nearly out of memory ({left / 1e9:.1f} GB left)")
        if end and time.time() > end: raise Late(f"One step took longer than its limit of {cfg['step_minutes']} minutes. What it learned is saved: press Resume and it gets more time.")
    def pulse(text):
        """Progress inside one long pass, at most once a second."""
        if time.time() - told[0] >= 1: told[0] = time.time(); tick(text)
    def deliver():
        latest = RU.read_json(os.path.join(d, "latest.json"))
        if latest and L is not None:
            status(phase="writing the taught model"); os.path.exists(os.path.join(d, "file-check.json")) and os.remove(os.path.join(d, "file-check.json")); export.full_model(L, os.path.join(d, latest["state"]), os.path.join(d, "export", "taught-model"), log)
            f = os.path.join(d, "export", "taught-model", "protected.json"); p = os.path.join(d, "export", "taught-model", "model.safetensors")
            RU.write_json(os.path.join(d, "version.json"), dict(at=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), sha256=F.sha(p) if os.path.exists(p) else None, bytes=os.path.getsize(p) if os.path.exists(p) else None)); RU.write_json(f, RU.read_json(os.path.join(d, latest["state"], "protected.json"))); passed_too(latest); return True
    teacher = []   # the lesson that ran last, whose reviewer also reads what the finished file says in new words
    def ask_file():
        """The file that will be downloaded, read on its own in a clean process and asked every protected answer once more."""
        folder, f, out = os.path.join(d, "export", "taught-model"), os.path.join(d, "file-check.in.json"), os.path.join(d, "file-check.json")
        if os.path.exists(out): os.remove(out)
        if not os.path.isfile(os.path.join(folder, "protected.json")): return
        status(phase="asking the finished file every old answer again"); at = time.time(); p = subprocess.Popen([sys.executable, "-m", "art_server.duet_trainer_v11.filecheck", folder, f, str(cpu.threads(cfg["threads"])), L.folder, os.path.join(d, RU.read_json(os.path.join(d, "latest.json"))["state"])], stdout=subprocess.DEVNULL, stderr=open(os.path.join(d, "file-check.err"), "w"))
        try:
            while p.poll() is None:
                time.sleep(.3); tick()
                if time.time() - at > 60 * cfg["step_minutes"]: raise Late("too long")
        except (Stop, Late) as e: p.kill(); p.wait(); RU.clear_flags(rid); log(f"the finished file was not asked again: {getattr(e, 'why', e)}"); return   # the lesson itself is over and saved, so it ends as it would have
        got = RU.read_json(f)
        if p.returncode or not got: log("the finished file could not be asked again; see file-check.err"); got = dict(asked=0, same=0, right=0, wrong=[], failed=True)
        else:
            try:
                if got["wrong"] and teacher:
                    status(phase="the reviewer reads what the finished file says in new words"); rows = (RU.read_json(os.path.join(folder, "protected.json")) or {}).get("rows") or []; got = teacher[0].second_look(got, rows)
                    if got["new"]: keep = RU.read_json(os.path.join(folder, "protected.json")); RU.write_json(os.path.join(folder, "protected.json"), dict(keep, rows=M.approve(keep["rows"], teacher[0].R["verdicts"])))
            except (Stop, Late) as e: RU.clear_flags(rid); log(f"the finished file's new wordings were not read: {getattr(e, 'why', e)}")
            if "unread" not in got: got["unread"] = [x for x in got["wrong"] if x.get("stop") and clean(x.get("text") or "")]; got["wrong"] = [x for x in got["wrong"] if x not in got["unread"]]   # nobody was there to read them, so they are not graded, not wrong
            new, un = len(got.get("new") or ()), len(got.get("unread") or ())
            log(f"the finished file, read on its own: {got['right']}/{got['asked']} old answers right, {got['same']} word for word, {new} in new words" + (f", {un} not graded yet" if un else "") + f", {round(time.time() - at)} s"); os.remove(f)
        sp = got.get("spots")
        if sp: log("the finished file: only the taught weights changed" if not sp["missing"] and not sp["elsewhere"] else f"the finished file is not what was saved: blocks {sp['missing']} answer without their lesson, and {sp['elsewhere']} changed")
        for k in ("wrong", "unread"): got[k] = [{a: v for a, v in x.items() if a not in ("text", "stop")} for x in got.get(k) or ()]
        for x in got["wrong"]: log(f"  the file answers differently: {x['q']} -> {x['said'][:120]}")
        RU.write_json(out, dict(got, seconds=round(time.time() - at), sha256=(RU.read_json(os.path.join(d, "version.json")) or {}).get("sha256")))
    def passed_too(latest):
        """Repairs went on after a passed exam: the exact version that passed stays downloadable beside the newest one."""
        rec = RU.read_json(os.path.join(d, f"ch{latest['chapter']:02d}", "record.json")) or {}; at = (rec.get("passed") or {}).get("state"); out = os.path.join(d, "export", "passed-model"); mark = out + ".json"
        if (RU.read_json(mark) or {}).get("state") == at and at and at != latest["state"] and not finished(rec): return
        shutil.rmtree(out, ignore_errors=True); os.path.exists(mark) and os.remove(mark)
        if at and at != latest["state"] and not finished(rec) and os.path.isdir(os.path.join(d, at)): export.full_model(L, os.path.join(d, at), out, log); keep = RU.read_json(os.path.join(d, at, "protected.json")); keep and RU.write_json(os.path.join(out, "protected.json"), keep); RU.write_json(mark, dict(state=at, exam=rec["passed"]["exam"], score=rec["passed"]["score"], of=rec["passed"]["of"]))
    def finished(rec): return rec.get("status") == "passed" and not rec.get("more_to_do") and not rec.get("closed")   # its last exam had no misses, so the newest version is the one to keep
    def line(n, ch, r): return dict(chapter=n, title=ch["title"], status=r["status"], old=r["old_score"], new=r["new_score"], rounds=r["rounds_used"], kept=f"{r['held']}/{r.get('protected', 0)}")
    threading.Thread(target=watch, daemon=True).start(); status(state="running", phase="starting", pid=os.getpid())
    try:
        if fork == "tideline" and run["model"] == F.home() and not F.built(): status(phase="building Tideline as its own copy and checking its fingerprint"); F.build(log)
        chapters = [c for _, c in RU.chapters(rid)]
        bad = check_model_folder(run["model"])
        if bad: raise RuntimeError(bad)
        count = A.Counter(os.path.join(d, "calls.json"), cfg["max_calls"] * (1 + more)); usage = Usage(os.path.join(d, "api_usage.json")); who = run.get("agents") or {}
        ag = {j: A.Agent(j, who.get(j), count, usage, log, (run.get("agent_models") or {}).get(j), (run.get("prompts") or {}).get(j), cfg["answers"] == "long") for j in A.JOBS}; [setattr(a, "busy", busy) for a in ag.values()]; RU.write_json(os.path.join(d, "roles.json"), {j: a.public() for j, a in ag.items()})
        shown, heard = os.path.join(d, "live.json"), os.path.join(d, "stream.json"); again = RU.read_json(shown); opening = dict(mode="open", lines=[], recent=[], done=0, of=0, beat=time.time())
        if again and again.get("events"): RU.write_json(shown, dict(again, now=None, deep=[])); RU.write_json(heard, opening)   # the page must not go on showing the question it stopped at while the model loads
        status(phase="loading a copy of the model", busy="loading the model, about half a minute"); threads = cpu.threads(cfg["threads"]); L = Learner(run["model"], nthreads=threads); L.file_key = lambda b: weight_key(L, b); L._duet_fast = M.Fast(L); size = model_size(L); metrics(model=size)
        log(f"{TITLE}, {FK['name']}: {size['billions']}B parameters, {L.nb} blocks. The model it started from is only read; every change is saved in this run's own folder")
        log(f"using {threads} processor threads; this machine reports {os.cpu_count()} processors")
        board = Board(os.path.join(d, "live.json"), L, t0 - w0 * 3600); V = desk["V"] = Voice(L, os.path.join(d, "stream.json"), tick); again and V.d.update(mode="open"); V.board = board; M.PULSE = pulse; [setattr(a, "note", board.event) for a in ag.values()]
        asked = os.path.join(d, "resumed.json"); board.d.pop("came_back", None)
        if board.d["events"] and not os.path.exists(asked):   # it was working when the site was restarted, and nobody pressed Resume: say so
            board.d["came_back"] = dict(at=round(time.time()), saved=os.path.exists(os.path.join(d, "latest.json"))); board.event("stage", "The site was restarted, so this lesson started again by itself " + ("from its last save" if board.d["came_back"]["saved"] else "from the beginning: nothing had been saved yet"))
        os.path.exists(asked) and os.remove(asked)
        a_set = bool(run.get("set")) and len(chapters) > 1   # several subjects, each a short lesson, on one model that keeps growing
        def chosen(n, ch):
            """The ideas of this subject that the model misses most, picked once, when its lesson starts."""
            f = os.path.join(d, "short.json" if n == 1 else f"ch{n:02d}-short.json"); pick = RU.read_json(f)
            if pick is None: board.stage(0); say = "the pre-run: choosing the ideas it misses most" if cfg["prerun"] else "finding its first misses"; status(phase=say); board.asking(say); tick(); pick = [c["id"] for c in shorten(ch, cfg["short_ideas"], L, L._duet_fast, V, board, every=cfg["prerun"])["concepts"]]; RU.write_json(f, pick); board.event("stage", "Chosen for this lesson: " + ", ".join(c["term"] for c in ch["concepts"] if c["id"] in pick))
            return dict(ch, concepts=[c for c in ch["concepts"] if c["id"] in pick])
        if cfg["short_lesson"]:
            if not a_set: chapters = [chosen(1, chapters[0])]
        once = cfg["rounds"]; cfg["rounds"] *= 1 + more; base = {b: L.dp(b).weight.detach().to(L.store_dtype, copy=True) for b in range(L.nb)}   # any block may be edited: all are remembered, in the model's own number type
        everyday = json.load(open(EVERYDAY)); latest = RU.read_json(os.path.join(d, "latest.json")); start = os.path.join(d, "start.json"); saved = None
        general = cfg["general"]; g = RU.read_json(os.path.join(d, "guard.json"), []) or []; w = min(cfg["protect_chapters"], 40 if cfg["short_lesson"] else 600)
        it = [dict(q=x["q"], forms=list(x["a"]), rivals=[], term=x["a"][0], cid="everyday") for x in everyday][:cfg["protect_everyday"]] + (g[::max(1, -(-len(g) // w))] if w else [])
        later = list(dict.fromkeys(GENERAL + [c["statements"][0] for ch in chapters[1:] for c in ch["concepts"]]))[:80]; kept = known(run["model"], [[x["q"], x["forms"]] for x in it] + later); mine = known(run["model"], "its own list")
        def survey():
            """Ask the everyday questions once and keep what it gets right, for this lesson and for the next one on the same model."""
            board.stage(1); status(phase="recording the answers it already gives"); tick(); rows = []
            for k in range(0, len(it), 64):
                part = it[k:k + 64]; tick()
                board.asking("asking what it already knows", None, k, len(it))
                with L._duet_fast(), V.asking("know", lambda i, r: bool(M.score(r, part[i])["sure"])): rep = L.reply_many([x["q"] for x in part], maxnew=24)
                rows += [dict(x, text=r["text"], tokens=r["tokens"], hit=M.score(r, x)["sure"] and len(clean(r["text"]).split()) <= 8) for x, r in zip(part, rep) if r["stop"]]
                if rows: board.asking("asking what it already knows", rows[-1], min(k + 64, len(it)), len(it)); right = sum(x["hit"] for x in rows); board.old(right, right)
            prot = [x for x in rows if x["hit"]]; have = {x["q"] for x in prot}; prot += [x for x in carried(run["model"]) if x["q"] not in have]; tick()
            with V.asking("know"): said = L.reply_many(later, maxnew=24)
            quiet = [x for x in rows if not x["hit"]][:80] + [dict(q=q, forms=[], rivals=[], term="", cid="quiet", text=r["text"], tokens=r["tokens"]) for q, r in zip(later, said) if r["stop"] or r["tokens"]]
            out = dict(protected=prot, quiet=quiet); RU.write_json(start, out); log(f"{len(prot)} answers it already gives are protected; {len(quiet)} other replies are watched so they stay as they are")
            if kept: os.makedirs(os.path.dirname(kept), exist_ok=True); RU.write_json(kept, out); RU.write_json(mine, out)
            return out
        def three():
            """Only what was asked before in a quiz, an exam or a repair, and three fixed questions. Every question of this lesson joins them once it is right."""
            board.stage(1); status(phase="asking its three fixed questions"); tick(); it3 = [dict(x, rivals=[], cid="fixed") for x in FIXED]
            with L._duet_fast(), V.asking("know", lambda i, r: bool(M.score(r, it3[i])["hit"])): rep = L.reply_many([x["q"] for x in it3], maxnew=40)
            held = [dict(x, text=r["text"], tokens=r["tokens"], hit=True) for x, r in zip(it3, rep) if r["stop"] and M.score(r, x)["hit"]]; had = asked_before(run["model"]); have = {x["q"] for x in held}; prot = held + [x for x in had if x["q"] not in have]
            RU.write_json(start, dict(protected=prot, quiet=[], asked=True)); board.old(len(prot), len(prot)); log(f"{len(held)} of 3 fixed questions right and held, with {len(prot) - len(held)} questions asked in earlier lessons")
            board.event("stage", f"Straight to the chapter. Held from the start: {len(held)} fixed question{'' if len(held) == 1 else 's'} ({', '.join(x['term'] for x in held)})" + (f" and {len(prot) - len(held)} from earlier lessons" if len(prot) > len(held) else "") + ". Each question of this lesson joins them once it is right" if prot else "Straight to the chapter. Each question of this lesson is held once it is right")
        if not os.path.exists(start) and cfg["protect"] == "asked" and not general: three()
        if not os.path.exists(start):
            had = RU.read_json(kept) if kept and general else before(run["model"], mine, rid) if not general else None
            if had: RU.write_json(start, had); n = len(had["protected"]); board.old(n, n); board.event("stage", f"The model hasn't changed since its last lesson, so the {n} answers it knew then are protected again" if general else f"Straight to the chapter. The {n} answers this model had right before are protected from its saved list")
            elif general: survey()
            else: RU.write_json(start, dict(protected=[], quiet=[], wait=True)); board.event("stage", "Straight to the chapter. This model has no saved list of old answers yet, so none are checked for now. Before the first repair they are asked once, and the list is kept for next time")
        S = RU.read_json(start); prot, out = S["protected"], []
        if latest:
            f = os.path.join(d, latest["state"]); artcore.load_state(L, f); saved = RU.read_json(os.path.join(f, "protected.json")); prot, out = saved["rows"], saved["out"]; log(f"carrying on from the last saved state of chapter {latest['chapter']}")
        status(phase="reading the protected answers"); D = desk["D"] = M.Desk(L, prot, S["quiet"], log, tick, FK["family_at"], FK["trial_at"], cache=cfg["cache"]); D.base = base; D.board = board; PS.start(M, L, os.path.join(d, "work", "paths"), on=None if cfg.get("paths", True) else False, log=log); D.voice = V; D.note = board.event; D.show = board.live; D.work = lambda w: V.work(dict(w, row=L.nb, can=D.can) if w and w.get("step") in ("size", "adjust") else w); D.out = {i for i in D.guarded if D.rows[i]["q"] in set(out)}
        board.d["unasked"] = bool(S.get("wait"))
        if S.get("wait"):
            def first():
                """No list for this model yet: nothing is changed before its old answers are known."""
                D.first = lambda: None; at = board.d.get("stage"); board.event("stage", "Before the first repair, it is asked once what it already knows, so that everything it knows is held"); o = survey(); board.d["unasked"] = False; D.watch(o["quiet"]); D.protect(o["protected"]); n = len(D.guarded); board.old(n, n); board.event("stage", f"{len(o['protected'])} old answers are protected now, and the list is kept for the next lesson on this model")
                if at is not None: board.stage(at)
            D.first = first
        results = []
        for n, ch in enumerate(chapters, 1):
            if a_set:
                rec = RU.read_json(os.path.join(d, f"ch{n:02d}", "record.json")) or {}
                if rec.get("status") == "passed" and not rec.get("more_to_do") or rec.get("status") in ("open", "passed") and rec.get("more", 0) >= more: results.append(line(n, ch, rec)); continue   # had its turn already
                if board.d.get("subject") not in (None, n): board.fresh()
                board.d["subject"] = n; f = os.path.join(d, f"ch{n:02d}-calls.json"); turn = RU.read_json(f) or {}
                if not turn or turn["more"] < more: turn = dict(first=turn.get("first", more), more=more, start=count.used); RU.write_json(f, turn)
                count.base = turn["start"]; count.limit = count.base + cfg["max_calls"]; cfg = dict(cfg, rounds=once * (1 + more - turn["first"]));
                for a in ag.values(): a.down, a.missed = False, 0   # each subject asks again an agent that went quiet
                status(chapter=n, chapters=len(chapters), title=ch["title"]); board.event("stage", f"Subject {n} of {len(chapters)}: {ch['title']}"); ch = chosen(n, ch)
            status(chapter=n, chapters=len(chapters), title=ch["title"])
            while True:
                if os.path.exists(os.path.join(d, FLAG)): os.remove(os.path.join(d, FLAG)); cfg = dict(cfg, answers=(RU.read_json(os.path.join(d, "settings.json")) or {}).get("answers") or cfg["answers"]); metrics(answers=cfg["answers"]); log(f"the Answers switch is on {cfg['answers']}")
                try: teacher[:] = [Chapter(D, ch, n, cfg, d, ag, log, status)]; r = teacher[0].run_all(); break
                except Switch: D.deadline = None; V.clear()   # everything is saved, and the taught model stays in memory: the same subject goes on with the new kind
            results.append(line(n, ch, r)); RU.write_json(os.path.join(d, "results.json"), results); metrics(calls=count.n)
            PS.close(M, D, f"chapter {n}: {ch['title']}")   # every held answer's path as the chapter ends; never stops the lesson
            if a_set: D.deadline = None; V.clear(); n < len(chapters) and deliver(); log(f"subject {n} of {len(chapters)}: {r['status']}")   # one that needs another go doesn't hold up the rest
            quiet = [a.called for a in ag.values() if a.down] if a_set and n < len(chapters) else []
            if quiet: raise Stop(f"paused, because the {quiet[0]} isn't answering. Press Resume to try the next subject")
            if a_set: continue
            if r["status"] != "passed": log("later chapters wait until this one passes" if n < len(chapters) else "the learning so far is kept"); break
        D.deadline = None; V.clear(); deliver() and ask_file(); metrics(done=True, finished=True, calls=count.n); log("where the time went: " + ", ".join(f"{k} {v} s" for k, v in m["took"].items()))
        status(state="done", phase="finished" if all(r["status"] == "passed" for r in results) and len(results) == len(chapters) else f"finished: {sum(x['status'] == 'passed' for x in results)} of {len(results)} subjects passed" if a_set else "finished: " + (r.get("note") or "a chapter is still open"), results=results); log(f"run finished; agent calls: {json.dumps(count.n)}")
    except Stop as e:
        try: "out of memory" in e.why or deliver()   # writing the model out needs memory too; what it learned is already saved
        except Exception: log("the taught model so far could not be written")
        metrics(done=True); status(state="stopped" if "stopped" in e.why else "paused", since=None, phase=e.why + ("" if not os.path.exists(os.path.join(d, "latest.json")) else "; what it has learned so far is saved")); log(e.why)
    except Exception as e:
        late_now = isinstance(e, Late); RU.write_json(os.path.join(d, "late.json"), late + late_now); metrics(done=True); log("ERROR: " + "".join(traceback.format_exception_only(type(e), e)).strip()); log(traceback.format_exc()[-3000:]); status(state="failed", phase=str(e)[:400])
    finally: logf.close()


if __name__ == "__main__": main(sys.argv[1])
