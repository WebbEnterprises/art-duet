"""One run in one process: python -m art_server.worker <run_dir>. A queue of workers pulls runs (jobs.py); each run stands alone."""
import json, os, sys, time, shutil, resource, traceback, glob
from . import runs as RU, settings as SE, data as D, roles as R, keys as K, prep, export
from .engine.learner import Learner, check_model_folder, clean, grade
from .engine.loop import ChapterRun, Stop

HERE = os.path.dirname(os.path.abspath(__file__)); REPO = os.path.dirname(HERE)

GENERAL = ["Tell me a fun fact about the ocean.", "What is two plus three?", "Name a color of the rainbow.", "What is the capital of France?",
           "Write one sentence about a dog.", "What do you call the first meal of the day?", "Spell the word cat.", "What comes after Tuesday?",
           "Say hello in Spanish.", "What is ten minus four?", "Name a fruit that is red.", "Who wrote Romeo and Juliet?",
           "What is the boiling point of water in Celsius?", "Give me a word that rhymes with hat.", "How many days are in a week?",
           "What do you use to write on a chalkboard?"]


def cpu_hours():
    a = resource.getrusage(resource.RUSAGE_SELF); b = resource.getrusage(resource.RUSAGE_CHILDREN)
    return (a.ru_utime + a.ru_stime + b.ru_utime + b.ru_stime) / 3600.0


def model_size(L):
    n = sum(p.numel() for p in L.model.parameters())
    by = sum(os.path.getsize(f) for f in glob.glob(os.path.join(L.folder, "*.safetensors")) if not os.path.islink(f))
    return dict(parameters=n, billions=round(n / 1e9, 3), weight_bytes=by, blocks=L.nb)


def main(d):
    d = os.path.abspath(d); rid = os.path.basename(d); T0 = time.time()
    run = RU.read_json(os.path.join(d, "run.json")); s = SE.merge(RU.read_json(os.path.join(d, "settings.json"), {}))
    logf = open(os.path.join(d, "log.txt"), "a")
    def log(msg):
        logf.write(time.strftime("%H:%M:%S ") + str(msg) + "\n"); logf.flush()
    def status(**kw): RU.set_status(rid, **kw)
    metrics_p = os.path.join(d, "metrics.json"); M = RU.read_json(metrics_p, {}) or {}
    cpu0 = M.get("cpu_hours", 0.0); wall0 = M.get("wall_hours", 0.0)
    def save_metrics(**kw):
        M.update(kw, cpu_hours=round(cpu0 + cpu_hours(), 4), wall_hours=round(wall0 + (time.time() - T0) / 3600, 4)); RU.write_json(metrics_p, M)
    RU.write_json(os.path.join(d, "settings_used.json"), s)
    status(state="running", phase="starting", pid=os.getpid())
    try:
        over = K.load(d)
        usage = R.Usage(os.path.join(d, "api_usage.json"))
        roles = {r: R.Role(r, over, usage, log) for r in R.ROLES}
        RU.write_json(os.path.join(d, "roles.json"), {r: R.public_config(r, over) for r in R.ROLES})
        pu = os.path.join(d, "prompts_used"); shutil.copytree(os.path.join(REPO, "prompts"), pu, dirs_exist_ok=True)
        bad = check_model_folder(run["model"])
        if bad: raise RuntimeError(bad)
        status(phase="loading the model")
        L = Learner(run["model"], nthreads=s["threads"] or None)
        size = model_size(L); save_metrics(model=size)
        note = f"a {size['billions']}B-parameter language model with {L.nb} blocks; write at {s['level']} level for it"
        log(f"model loaded: {size['billions']}B parameters, {L.nb} blocks, matrices stored as {L.store_dtype}")
        chs = RU.chapters(rid)
        if not chs and run.get("topic"):
            status(phase="building a chapter from your topic")
            ch = prep.build_chapter(run["topic"], s, note, roles["BUILDER"])
            RU.write_json(os.path.join(d, "chapters", "01.json"), ch); chs = RU.chapters(rid)
            log(f"chapter built from the topic: {ch['title']}, {len(ch['concepts'])} concepts")
        if not chs: raise RuntimeError("No training data and no topic were given.")
        # prepare every chapter first, so a review can see all of them
        prepared = []
        for f, ch in chs:
            pp = os.path.join(d, "chapters", "prepared", f)
            if os.path.exists(pp): prepared.append(RU.read_json(pp)); continue
            status(phase=f"preparing chapter {f[:2]}: lessons, sealed questions, review")
            ch2, rep = prep.prepare(ch, s, note, roles, log)
            bl = D.blocking(rep["problems"])
            os.makedirs(os.path.dirname(pp), exist_ok=True); RU.write_json(pp, ch2)
            RU.write_json(pp.replace(".json", ".report.json"), rep)
            if D.needs_writing(ch2, s) & {"teach", "sealed"}:
                os.remove(pp)
                raise RuntimeError(f"Chapter {f[:2]} still needs lessons or sealed questions and no writer role is set up. "
                                   "Set the lesson and sealed writer roles, or upload a chapter that has them.")
            if bl: log(f"chapter {f[:2]}: problems left after review: {bl[:5]}")
            prepared.append(ch2)
        if run.get("review_before_run") and not run.get("approved"):
            status(state="review", phase="chapters ready for your review; press Approve and run"); return
        bank = os.path.join(d, "protected.json")
        if not os.path.exists(bank):
            prot = []
            if s["protect_everyday"]:
                status(phase="recording the answers it already gives (protected list)")
                items = json.load(open(os.path.join(HERE, "assets", "everyday.json")))[:s["protect_everyday"]]
                wrong = 0
                for it, r in zip(items, L.reply_many([it["q"] for it in items])):
                    t = clean(r["text"])
                    if t and len(t.split()) <= 8 and grade(r, it["a"])["hit"]:
                        prot.append(dict(q=it["q"], forms=list(it["a"]), rivals=[], term=it["a"][0], cid="everyday", set="everyday", text=r["text"], stop=True, tokens=r["tokens"], hit=True))
                    else:
                        wrong += 1
                log(f"protected list: {len(prot)} everyday questions it already answers right (left out {wrong} it gets wrong or rambles on)")
            json.dump(prot, open(bank, "w"))
        everyday_used = {r["q"] for r in json.load(open(bank))}
        rest = [it["q"] for it in json.load(open(os.path.join(HERE, "assets", "everyday.json"))) if it["q"] not in everyday_used]
        caps = SE.capped(s)
        results = []
        for n, ch in enumerate(prepared, 1):
            later = [st for c2 in prepared[n:] for c in c2["concepts"] for st in c["statements"][:1]]
            general = (GENERAL + later + rest)[:s["general_prompts"]] if s["general_prompts"] else []
            status(chapter=n, chapters=len(prepared), title=ch["title"], phase=f"chapter {n}: starting")
            cr = ChapterRun(L, ch, n, s, d, bank, general, roles, log, lambda **kw: status(chapter=n, **kw), capped=caps, threads=s["threads"])
            rec = cr.run(); results.append(dict(chapter=n, title=ch["title"], status=rec["status"], old=rec["old_score"], new=rec["new_score"], rounds=rec["rounds_used"]))
            RU.write_json(os.path.join(d, "results.json"), results); save_metrics()
        out = os.path.join(d, "export")
        if s["export_full_model"] or s["export_gguf"]:
            status(phase="writing the taught model")
            full = export.full_model(L, os.path.join(d, "state"), os.path.join(out, "taught-model"), log)
            if s["export_gguf"]:
                status(phase="making the GGUF")
                export.gguf(full, os.path.join(out, f"taught-model-{s['gguf_type']}.gguf"), s["gguf_type"], log)
        save_metrics(finished=True)
        K.forget(d)
        status(state="done", phase="finished", results=results)
        log("run finished")
    except Stop as e:
        save_metrics(); status(state="paused" if "stopped" not in e.why else "stopped", phase=e.why); log(f"run paused: {e.why}")
    except Exception as e:
        save_metrics(); log("ERROR: " + "".join(traceback.format_exception_only(type(e), e)).strip())
        log(traceback.format_exc()[-3000:]); status(state="failed", phase=str(e)[:500])
    finally:
        logf.close()


if __name__ == "__main__":
    main(sys.argv[1])
