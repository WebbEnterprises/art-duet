#!/usr/bin/env python3
"""Run one short lesson on a server that is already running, and print what happened.

What it does
    1. Signs in to the site (POST /login with the site's password) and keeps the cookie.
    2. Reads the trainer's own list of models, chapters and settings (GET /api/<trainer>/info) and checks that a
       model is there. If none is, it says how to get one and stops.
    3. Starts a lesson the same way the trainer's page does (POST /api/<trainer>/runs): one chapter, a short
       lesson of a few ideas, short answers, and otherwise the settings the page would send.
    4. Looks at the lesson every few seconds (GET /api/<trainer>/runs/<id>) and prints a line whenever the step it
       is on, the number of questions it has right, or an exam score changes.
    5. Prints a summary at the end: questions right the first time, repaired, exams, old answers held, changed
       weights and where the taught model was saved. The same lesson can be watched on <site>/watch/.

How to use it
    ART_PASSWORD=<the site's password> python tools/quick_lesson.py
    python tools/quick_lesson.py --site http://127.0.0.1:8000 --chapter 03-water-full-quinn.json --ideas 2 --minutes 90

What the server needs
    - The server must run with ART_RESIDENT_ORIGIN set to the same address this tool is given as --site, without
      a path (for example ART_RESIDENT_ORIGIN=http://127.0.0.1:8000). The trainer starts a lesson only for a
      request that carries that address as its Origin, and this tool sends "Origin: <site>".
    - ART_PASSWORD must be set on the server; give the same password here with --password or in ART_PASSWORD.
    - The site sends its sign-in cookie for https only. For 127.0.0.1 and localhost this tool sends it over plain
      http anyway. For any other plain-http address start the server with ART_INSECURE_COOKIE=1.
    - A model folder must be on the site (see its Models page), and the lesson needs helper agents: real ones
      saved on the site, or the stand-in in tools/standin_helper.py for a try-out without any AI key.

Exit code
    0  the lesson reached its normal end (add --must-pass to ask that it also passed its exam)
    1  it could not be started (sign-in, no model, no such chapter, the server said no)
    2  the lesson failed
    3  the lesson was paused or stopped
    4  the time was up; the lesson goes on on the server
    5  with --must-pass: the lesson ended but has not passed yet

The password is never printed, and nothing else that is secret is read or shown.
Standard library only. Python 3.10 or newer.
"""
import argparse
import http.cookiejar
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

DEFAULT_CHAPTER = "03-water-full-quinn.json"     # "Water": eight plain ideas, three short statements each
# The settings the trainer's page sends with Start. Any other setting keeps the value the server has for it.
PAGE_SETTINGS = ("short_lesson", "general", "prerun", "deep", "cache", "rounds", "exam_questions", "family_weights", "protect_everyday", "protect_chapters",
                 "threads", "short_ideas", "step_minutes", "longest", "fixing", "answers", "reading_level", "protect")
LOOPBACK = ("127.0.0.1", "localhost", "::1")
QUEUE_HINT_AFTER = 60     # seconds of waiting for a worker before it says what the server is busy with
ASKED = ("right", "fixed", "missed", "open", "aside", "fixing")     # a question in one of these states has been asked


class Stop(Exception):
    """The lesson cannot be started or followed. The text says why, in words for the person at the keyboard."""


class NoRedirect(urllib.request.HTTPRedirectHandler):
    """The sign-in answers with a redirect. It is read, not followed."""
    def redirect_request(self, *a, **k): return None


class Site:
    """The few requests this tool makes, with the sign-in cookie kept between them."""
    def __init__(self, site, slug):
        u = urllib.parse.urlsplit(site)
        if u.scheme not in ("http", "https") or not u.hostname: raise Stop(f"--site must be an address like http://127.0.0.1:8000, not {site!r}")
        self.site = site.rstrip("/"); self.origin = f"{u.scheme}://{u.netloc}"; self.api = f"{self.site}/api/{slug}"; self.slug = slug
        self.plain = u.scheme == "http"; self.local = u.hostname in LOOPBACK
        # The site marks its cookie "Secure". On this machine's own address it is safe to send it over plain http, and nothing else would work.
        policy = http.cookiejar.DefaultCookiePolicy(secure_protocols=("https", "wss", "http")) if self.plain and self.local else None
        self.jar = http.cookiejar.CookieJar(policy); self.open = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(self.jar), NoRedirect)

    def ask(self, url, data=None, headers=None, timeout=60):
        """(status, headers, body text). An answer with an error status is returned like any other; only a server that can't be reached raises."""
        req = urllib.request.Request(url, data=data, headers=headers or {}, method="POST" if data is not None else "GET")
        try:
            with self.open.open(req, timeout=timeout) as r: return r.status, r.headers, r.read().decode("utf-8", "replace")
        except urllib.error.HTTPError as e: return e.code, e.headers, e.read().decode("utf-8", "replace")
        except (urllib.error.URLError, OSError) as e: raise ConnectionError(str(getattr(e, "reason", e)))

    def json(self, path, body=None):
        """(status, parsed JSON or None, the server's own words when it said no)."""
        data = None if body is None else json.dumps(body).encode()
        code, _, text = self.ask(self.api + path, data, {"Content-Type": "application/json", "Origin": self.origin} if data is not None else {"Accept": "application/json"})
        try: d = json.loads(text)
        except ValueError: d = None
        said = d.get("detail") or d.get("error") if isinstance(d, dict) else None
        return code, d, said if isinstance(said, str) else ""

    def sign_in(self, password):
        try: code, head, _ = self.ask(self.site + "/login", urllib.parse.urlencode({"password": password}).encode(), {"Content-Type": "application/x-www-form-urlencoded"})
        except ConnectionError as e: raise Stop(f"No server answers at {self.site} ({e}). Start it first, or give its address with --site.")
        where = head.get("Location") or ""
        if code == 503: raise Stop("The server has no password set. Start it with ART_PASSWORD=<a password> and give the same one here.")
        if code == 404: raise Stop(f"{self.site} has no sign-in page. If the site sits under a path, give it in --site (for example http://127.0.0.1:8000/art).")
        if code not in (302, 303) or "wrong" in where: raise Stop("The site did not accept the password. Give the one the server was started with (ART_PASSWORD) in --password or in ART_PASSWORD.")
        if not len(self.jar): raise Stop("The site accepted the password but sent no sign-in cookie.")

    def cookie_hint(self):
        if self.plain and not self.local: return " The site sends its sign-in cookie for https only: start the server with ART_INSECURE_COOKIE=1, or use its https address."
        return ""


def clock(t0):
    s = int(time.time() - t0); return f"[{s // 60:3d}:{s % 60:02d}]"


def how_to_get_a_model(S, models):
    lines = ["No model is ready on this site, and a lesson needs one to teach.",
             f"  - Open {S.site}/app, choose Models, and under \"Download from Hugging Face\" enter owner/model, for example Qwen/Qwen3.5-0.8B.",
             "  - Or run tools/fetch_model.py on the server's machine: it downloads the same files into the data folder.",
             f"    (The page's own download is POST {S.site}/api/models/fetch with JSON {{\"repo\": \"owner/model\"}}, signed in.)",
             "  Then run this again. A model shows as ready once its download has ended."]
    for m in models:
        if m.get("problem"): lines.append(f"  On the site now, not ready: {m.get('name')}: {m['problem']}")
    return "\n".join(lines)


def asked_for(a, d):
    """The settings asked for with --set name=value, each as the kind of value the trainer's own setting holds (d): on or off, a whole number, or a word."""
    out = {}
    for item in getattr(a, "more", None) or []:
        k, eq, v = str(item).partition("="); k = k.strip(); v = v.strip()
        if not eq or not k: raise Stop(f"--set {item}: write it as name=value, as in --set prove=2.")
        if k not in d: raise Stop(f"--set {item}: this trainer has no setting called {k!r}. It has: " + ", ".join(sorted(d)) + ".")
        if isinstance(d[k], bool):
            if v.lower() not in ("on", "off"): raise Stop(f"--set {item}: {k} is on or off.")
            out[k] = v.lower() == "on"
        elif isinstance(d[k], int):
            try: out[k] = int(v)
            except ValueError: raise Stop(f"--set {item}: {k} is a whole number.")
        else: out[k] = v
    return out


def choose(S, info, a):
    """The fork, model, chapter and settings for the lesson, from what the trainer's /info lists."""
    forks = info.get("forks") or {}
    if not forks: raise Stop("The trainer listed nothing to teach with.")
    fork = "art" if "art" in forks else next(iter(forks)); F = forks[fork]; models = F.get("models") or []; usable = [m for m in models if not m.get("problem")]
    if a.model:
        m = next((m for m in models if a.model in (m.get("id"), m.get("name"))), None)
        if not m: raise Stop(f"The site has no model called {a.model!r}. It has: " + (", ".join(str(x.get("id")) for x in models) or "none") + ".")
        if m.get("problem"): raise Stop(f"The model {a.model!r} is not ready: {m['problem']}")
    elif usable: m = usable[0]
    else: raise Stop(how_to_get_a_model(S, models))
    chapters = info.get("chapters") or []; want = a.chapter or DEFAULT_CHAPTER
    ch = next((c for c in chapters if c.get("name") in (want, want + ".json")), None)
    if not ch and not a.chapter:          # the usual small chapter is not on this site: the smallest one that is
        ok = [c for c in chapters if not c.get("problem") and c.get("ideas")]
        ch = min(ok, key=lambda c: (c["ideas"] < a.ideas, c["ideas"])) if ok else None
    if not ch: raise Stop(f"The site has no chapter file called {want!r}." + (" It has: " + ", ".join(c.get("name", "") for c in chapters[:12]) + (" ..." if len(chapters) > 12 else "") if chapters else " It has no chapters at all."))
    if ch.get("problem"): raise Stop(f"The chapter {ch['name']} can't be taught: {ch['problem']}")
    prefs = F.get("prefs") or {}; have = prefs.get("settings") or {}; limits = info.get("limits") or {}
    settings = {k: have[k] for k in PAGE_SETTINGS if k in have}
    low, high = (limits.get("short_ideas") or [1, 4])[:2]; ideas = max(low, min(high, a.ideas))
    if ideas != a.ideas: print(f"--ideas {a.ideas} is outside what this trainer takes ({low} to {high}); using {ideas}.")
    for k, v in dict(short_lesson=True, short_ideas=ideas, answers="short", general=False, prerun=False, deep=False).items():
        if k in settings: settings[k] = v          # a setting this version of the trainer does not have is not sent
    if a.finish is not None:
        if "finish" in have: settings["finish"] = a.finish
        else: print(f"--finish {a.finish} is left out: this trainer has no finish mark.")
    settings.update(asked_for(a, have))          # anything asked for with --set; the trainer itself checks the value
    body = dict(fork=fork, model=m["id"], chapters=[ch["name"]], settings=settings, agents=prefs.get("agents") or {}, agent_models=prefs.get("agent_models") or {}, prompts=prefs.get("prompts") or {},
                name=f"Quick lesson: {ch.get('title') or ch['name']}"[:80])
    return body, m, ch, ideas


def count(run):
    """The numbers the lines are made of, from the run as the server reports it."""
    b = run.get("board") or {}; rows = [r for r in b.get("rows") or [] if isinstance(r, dict)]; L = [r for r in rows if r.get("kind") == "lesson"]
    c = (run.get("chapters") or [{}])[-1] or {}
    return dict(lesson=len(L), asked=sum(r.get("state") in ASKED for r in L), right=sum(r.get("state") in ("right", "fixed") for r in L), first=sum(bool(r.get("knew")) for r in L),
                fixed=sum(r.get("state") == "fixed" for r in L), open=sum(r.get("state") in ("missed", "open", "aside", "fixing") for r in L), repairs=b.get("done_n") or 0,
                exams=[(e.get("score"), e.get("of"), e.get("round")) for e in c.get("exams") or [] if isinstance(e, dict)], chapter=c, board=b)


def exam_text(i, e): return f"exam {i}: " + (f"{e[0]} of {e[1]} right" if e[0] is not None else "not graded yet") + (f" (round {e[2]})" if e[2] else "")


def follow(S, rid, a, t0):
    """Look at the lesson until it ends, is held, or the time is up. Returns (how it ended, the last answer of the server)."""
    seen = dict(phase=None, state=None, right=None, exams=[]); run = None; misses = 0; told_queue = False; end = t0 + a.minutes * 60
    while True:
        try: code, d, said = S.json(f"/runs/{rid}")
        except ConnectionError as e: code, d, said = 0, None, str(e)
        if code == 200 and isinstance(d, dict):
            run = d; misses = 0; st = run.get("status") or {}; state, phase = st.get("state"), st.get("phase") or ""; n = count(run)
            if (state, phase) != (seen["state"], seen["phase"]):
                print(f"{clock(t0)} {state or 'no state yet'}: {phase}" if phase else f"{clock(t0)} {state}", flush=True); seen.update(state=state, phase=phase)
            if (n["right"], n["asked"], n["fixed"]) != seen["right"] and n["asked"]:
                print(f"{clock(t0)} questions: {n['right']} of {n['asked']} asked are right" + (f", {n['fixed']} of them after a repair" if n["fixed"] else "") + (f"; {n['open']} being worked on" if n["open"] else ""), flush=True); seen["right"] = (n["right"], n["asked"], n["fixed"])
            for i, e in enumerate(n["exams"], 1):
                if i > len(seen["exams"]) or seen["exams"][i - 1] != e: print(f"{clock(t0)} {exam_text(i, e)}", flush=True)
            seen["exams"] = n["exams"]
            if state == "done": return "done", run
            if state == "failed": return "failed", run
            if state in ("paused", "stopped"): return "held", run
            if state == "queued" and not told_queue and time.time() - t0 >= QUEUE_HINT_AFTER:          # one lesson runs at a time unless the server is set up for more
                told_queue = True; _, others, _ = S.json("/runs"); busy = (others or {}).get("busy") or [] if isinstance(others, dict) else []
                print(f"{clock(t0)} still waiting for a worker" + ("; running now: " + ", ".join(f"{x.get('name') or x.get('id')} ({x.get('minutes')} min)" for x in busy[:3]) if busy else "; no lesson is running, so the server's queue may be switched off (ART_RUN_WORKERS=1 turns it on)"), flush=True)
        elif code == 404: raise Stop(f"The site no longer has lesson {rid}.")
        elif code == 401: raise Stop("The site signed this tool out while the lesson ran. The lesson goes on on the server.")
        else:
            misses += 1
            if misses in (1, 10) or misses % 60 == 0: print(f"{clock(t0)} the site did not answer ({said or code}); trying again", flush=True)
        if time.time() >= end: return "time", run
        time.sleep(max(0.05, min(a.poll, end - time.time())))


def summary(S, rid, how, run, t0, a):
    n = count(run or {}); c = n["chapter"]; st = (run or {}).get("status") or {}; passed = how == "done" and c.get("status") == "passed"
    head = {"done": "finished and passed its exam" if passed else "finished, but has not passed yet", "failed": "failed", "held": f"was {st.get('state') or 'held'}", "time": f"was still going after {a.minutes:g} minutes; it goes on on the server"}[how]
    print(); print(f"Lesson {rid} {head}.")
    row = lambda k, v: print(f"  {k + ':' if k else '':28}{v}")
    if how != "done" and st.get("phase"): row("last step", st["phase"])
    if c.get("note"): row("note", c["note"])
    if run:
        if c.get("title"): row("chapter", f"{c['title']}" + (" (ideas: " + ", ".join(str(i.get("term")) for i in c.get("ideas") or [] if isinstance(i, dict))[:120] + ")" if c.get("ideas") else ""))
        row("questions asked", f"{n['asked']}" + (f" of {n['lesson']} in the lesson" if n["lesson"] != n["asked"] else ""))
        row("right the first time", n["first"]); row("repaired", f"{n['fixed']}" + (f" ({n['repairs']} repairs saved)" if n["repairs"] else ""))
        if n["open"]: row("not right yet", n["open"])
        row("exams", "; ".join(exam_text(i, e) for i, e in enumerate(n["exams"], 1)) or "none was given")
        if c.get("passed"): p = c["passed"]; row("passed", f"exam {p.get('exam')} with {p.get('score')} of {p.get('of')}")
        if c.get("before") or c.get("same"): row("first questions, again", f"{c.get('before') or '?'} right at the start, {c.get('same') or '?'} at the end")
        if (c.get("unseen") or [0, 0])[1]: row("new wordings", f"{c['unseen'][0]} of {c['unseen'][1]} right")
        old = [c.get("held"), c.get("protected")] if c.get("protected") else n["board"].get("old")
        row("old answers held", f"{old[0]} of {old[1]}" if isinstance(old, list) and len(old) == 2 else "not asked: nothing was repaired" if n["board"].get("unasked") else "none were listed")
        row("changed weights", f"{c['changed']:,}" if isinstance(c.get("changed"), int) else "none saved")
        calls = run.get("calls") or {}
        if calls: row("helper calls", f"{sum(v for v in calls.values() if isinstance(v, int))} (" + ", ".join(f"{k} {v}" for k, v in calls.items()) + ")")
        hours = (run.get("metrics") or {}).get("wall_hours")
        if isinstance(hours, (int, float)) and hours: row("time worked", f"{hours * 60:.0f} minutes")
        if run.get("has_model"):
            row("taught model", f"saved on the server in runs/{rid}/export/taught-model of its data folder (ART_DATA_DIR)")
            row("", f"as a zip, signed in: {S.site}/api/runs/{rid}/download/model")
            row("", f"and on the trainer's page as a model to start the next lesson from ({S.site}/{S.slug}/)")
        else: row("taught model", "none was written")
    row("watch page", f"{S.site}/watch/")
    if how == "failed": print("  The trainer's page shows the whole story, and its Resume button carries on from the last save.")
    if how == "done" and not passed: print("  Its Resume button on the trainer's page gives it another go from where it stopped.")
    return {"done": 0 if passed or not a.must_pass else 5, "failed": 2, "held": 3, "time": 4}[how]


def main(argv=None):
    ap = argparse.ArgumentParser(description="Run one short lesson on a running server and print what happened.")
    ap.add_argument("--site", default="http://127.0.0.1:8000", help="address of the site (default http://127.0.0.1:8000)")
    ap.add_argument("--password", default=None, help="the site's password (default: the environment's ART_PASSWORD)")
    ap.add_argument("--trainer", default="duet-trainer-v11", help="the trainer page's name in the address (default duet-trainer-v11)")
    ap.add_argument("--model", default=None, help="name of a model folder on the site (default: the first ready one the trainer lists)")
    ap.add_argument("--chapter", default=None, help=f"chapter file name (default {DEFAULT_CHAPTER})")
    ap.add_argument("--ideas", type=int, default=2, help="how many ideas the short lesson teaches (default 2)")
    ap.add_argument("--minutes", type=float, default=90, help="give up after this many minutes (default 90)")
    ap.add_argument("--finish", type=int, choices=(100, 95, 90, 85, 80), default=None, help="the exam score in percent at which the lesson finishes (default: what the site has under Admin, 100 when nothing is set there)")
    ap.add_argument("--set", dest="more", action="append", default=[], metavar="NAME=VALUE", help="any other setting of the trainer, as in --set prove=2 or --set stories=off (may be given more than once)")
    ap.add_argument("--poll", type=float, default=5, help="seconds between two looks at the lesson (default 5)")
    ap.add_argument("--must-pass", action="store_true", help="exit with 5 when the lesson ended without passing its exam")
    a = ap.parse_args(argv); password = a.password if a.password is not None else os.environ.get("ART_PASSWORD", ""); t0 = time.time()
    try:
        if not password: raise Stop("No password. Give the site's password with --password, or set ART_PASSWORD.")
        S = Site(a.site, a.trainer.strip("/")); S.sign_in(password)
        try: code, info, said = S.json("/info")
        except ConnectionError as e: raise Stop(f"The site stopped answering ({e}).")
        if code == 401: raise Stop("The sign-in did not hold." + S.cookie_hint())
        if code == 404: raise Stop(f"This site has no trainer at {S.site}/{S.slug}/. Give the trainer page's name with --trainer.")
        if code != 200 or not isinstance(info, dict): raise Stop(f"The trainer's list could not be read ({said or code}).")
        body, model, ch, ideas = choose(S, info, a)
        ready = [x for x in info.get("agents") or [] if isinstance(x, dict) and x.get("ready")]
        print(f"{info.get('title') or S.slug} at {S.site}")
        print(f"  model:   {model.get('name')} ({model.get('kind')})"); print(f"  chapter: {ch.get('title')} ({ch['name']}, {ch.get('ideas')} ideas), a short lesson of {ideas}")
        if not ready: print("  No helper agent is ready on this site. The lesson has only the chapter's own questions and the answer key, and may not get far.\n  For a try-out without an AI key, start tools/standin_helper.py and the server as that file's first lines say.")
        try: code, d, said = S.json("/runs", body)
        except ConnectionError as e: raise Stop(f"The site stopped answering ({e}).")
        if code == 403: raise Stop(f"The site refused to start the lesson: {said or 'not allowed'}\n  The server must run with ART_RESIDENT_ORIGIN={S.origin} (the address given as --site, without a path). Set it and start the server again.")
        if code == 401: raise Stop("The sign-in did not hold." + S.cookie_hint())
        if code != 200 or not isinstance(d, dict) or not d.get("id"): raise Stop(f"The site did not start the lesson: {said or code}")
        rid = d["id"]; print(f"  lesson:  {rid}, started. Watch it at {S.site}/watch/ or on {S.site}/{S.slug}/")
        how, run = follow_and_tell_helpers(S, rid, a, t0)
        return summary(S, rid, how, run, t0, a)
    except Stop as e:
        print(str(e), file=sys.stderr); return 1
    except KeyboardInterrupt:
        print("\nStopped looking. A lesson that was started goes on on the server.", file=sys.stderr); return 130


def follow_and_tell_helpers(S, rid, a, t0):
    """Follow the lesson, and say once it is over who answered the helper jobs. A job answered by a saved agent went to a real, paid service."""
    how, run = follow(S, rid, a, t0); jobs = (run or {}).get("agents") or {}
    if isinstance(jobs, dict) and jobs:
        print(); print("Helpers: " + "; ".join(f"{v.get('job') or k}: {(v.get('agent') + ', ') if v.get('agent') else ''}{v.get('model') or 'no model'}" + ("" if v.get("ready") else " (not ready)") + (" (stopped answering)" if v.get("silent") else "") for k, v in jobs.items() if isinstance(v, dict)))
        saved = sorted({v["agent"] for v in jobs.values() if isinstance(v, dict) and v.get("agent")})
        if saved: print("  Saved agents answered here (" + ", ".join(saved) + "), so this lesson used a real AI service, not the stand-in.")
    return how, run


if __name__ == "__main__":
    sys.exit(main())
