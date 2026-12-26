#!/usr/bin/env python3
"""Self-test of tools/quick_lesson.py. Standard library only; no trainer and no model is needed.

    python tools/selftest_quick_lesson.py [-v]

It starts a small pretend site on a free port of this machine and runs the driver against it. The pretend site has
the handful of addresses the driver uses, and answers in the shapes the real site's code gives:
    POST /login                        a form with "password"; 303 to /app with a cookie marked Secure and HttpOnly,
                                       or 303 to /login?wrong=1                       (art_server/web.py: login)
    GET  /api/<trainer>/info           401 {"error": "sign in first"} without the cookie; else title, forks with
                                       models and prefs, chapters, agents, limits      (routes.py: info)
    POST /api/<trainer>/runs           403 unless Origin is the site's own address; 400 for a field or a setting the
                                       trainer does not know; else {"id": ...}          (routes.py: same_site, create)
    GET  /api/<trainer>/runs/<id>      status, board, chapters, calls, agents, metrics, has_model   (routes.py: one)
    GET  /api/<trainer>/runs           the lessons running now                         (routes.py: runs)
The lesson itself is a script: each look at it moves it one step on, from "waiting for a worker" to its end.
What this test cannot show is that a real server answers the same way; the shapes were read from its code, not
taken from a running one.
"""
import contextlib, io, json, os, sys, threading, urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import quick_lesson as QL

PASSWORD = "pretend-password-for-this-test"
JOBS = ("teacher", "examiner", "grader", "reviewer", "checker")
DEFAULTS = dict(rounds=8, exam_questions=4, family_weights=10000, protect_everyday=100, protect_chapters=150, max_calls=1_000_000, threads=0, short_lesson=True, general=False, prerun=False, short_ideas=3,
                step_minutes=30, reading_level="as the chapter says", way="one", answers="short", longest=120, fixing="strategic", protect="asked", deep=False, cache=True, finish=100)
CHOICES = dict(way=("one", "together"), fixing=("strategic", "grouped"), protect=("asked", "wide"), answers=("short", "long"), reading_level=("as the chapter says", "second grade", "fifth grade", "eighth grade", "high school", "college"))
LIMITS = dict(rounds=(1, 20), exam_questions=(3, 6), family_weights=(500, 40000), protect_everyday=(20, 100), protect_chapters=(0, 600), max_calls=(0, 1_000_000), threads=(0, 64), short_ideas=(1, 4), step_minutes=(5, 240), longest=(40, 200), finish=(80, 100))
PAGE_SENDS = {"short_lesson", "general", "prerun", "deep", "cache", "rounds", "exam_questions", "family_weights", "protect_everyday", "protect_chapters", "threads", "short_ideas", "step_minutes", "longest", "fixing", "answers", "reading_level", "protect"}
CHAPTERS = [dict(title="MMLU 1: Anatomy", ideas=16, problem=None, name="01-anatomy-quinn.json", group="Study MMLU"), dict(title="MMLU 3: Water", ideas=8, problem=None, name="03-water-full-quinn.json", group="Study MMLU"),
            dict(title="Broken", ideas=0, problem="This file can't be read.", name="zz-broken.json", group=None)]
IDEAS = [dict(id="evaporation", term="evaporation"), dict(id="condensation", term="condensation")]


def view(state, phase, rows=(), exams=(), status="running", **more):
    """One answer of GET runs/<id>, with the fields the real route returns."""
    ch = dict(number=1, title="MMLU 3: Water", ideas=IDEAS, status=status, stage="teach", round=len(exams), more_to_do=False, passed=None, before=None, after=None, held=0, protected=0, open_repairs=[], changed=None, moved=None, same=None,
              note=None, end=None, review=[], unread=[], reason=None, everyday=None, steps=[], unseen=[0, 0], exams=[dict(before=None, score=s, of=o, round=r, kept=None, kept_of=None, rows=[]) for s, o, r in exams])
    ch.update({k: v for k, v in more.items() if k in ch})
    board = dict(rows=[dict(q=f"Question {i}?", kind=k, idea="evaporation", first="x", reply="x", state=s, saved=False, **({"knew": kn} if kn is not None else {})) for i, (k, s, kn) in enumerate(rows)],
                 now=None, old=more.get("old"), unasked=more.get("unasked"), came_back=None, events=[], stage=2, done=[], done_n=more.get("done_n", 0), deep=[], sit=None)
    return dict(id="RUN", subjects=None, last_minutes=None, name="Quick lesson: MMLU 3: Water", created="2025-01-01T00:00:00Z", asked_at=0, board=board, fork="art", now=0, model="Qwen3.5-0.8B", settings={}, status=dict(state=state, phase=phase, updated="2025-01-01T00:00:00Z"),
                chapters=[ch], log="", calls=more.get("calls", {}), calls_kinds={}, calls_most=0, can_go_on=False, carry_adds=0, stages=[],
                agents={j: dict(job=j.capitalize(), agent=more.get("agent", ""), model="standin", ready=True, silent=False) for j in JOBS}, metrics=dict(wall_hours=more.get("hours", 0)), has_model=bool(more.get("has_model")), passed_model=None)


L = lambda s, knew=None: ("lesson", s, knew)
PASSING = [view("queued", "waiting for a worker", status="waiting"), view("running", "starting"), view("running", "loading a copy of the model"), view("running", "finding its first misses", [L("right", True), L("asked")]),
           view("running", "finding its first misses", [L("right", True), L("fixing", False), L("waiting")]), view("running", "the lesson", [L("right", True), L("fixed", False), L("right", True)], done_n=1),
           view("running", "the lesson", [L("right", True), L("fixed", False), L("right", True), L("fixed", False)], done_n=2), view("running", "exam 1", [L("right", True), L("fixed", False), L("right", True), L("fixed", False)], [(None, 10, 1)], done_n=2),
           view("running", "exam 1", [L("right", True), L("fixed", False), L("right", True), L("fixed", False)], [(8, 10, 1)], done_n=3), view("running", "exam 2", [L("right", True), L("fixed", False), L("right", True), L("fixed", False), ("exam", "fixed", False)], [(8, 10, 1), (10, 10, 2)], done_n=3),
           view("done", "finished", [L("right", True), L("fixed", False), L("right", True), L("fixed", False), ("exam", "fixed", False)], [(8, 10, 1), (10, 10, 2)], status="passed", passed=dict(exam=2, score=10, of=10), before="2/4", same="4/4", after="10/10",
                held=5, protected=5, changed=1234, unseen=[7, 8], done_n=3, calls=dict(teacher=3, grader=9, checker=2), hours=0.2, has_model=True)]
OPEN = PASSING[:9] + [view("done", "finished: The last exam got 8 of 10.", [L("right", True), L("fixed", False)], [(8, 10, 1)], status="open", note="The last exam got 8 of 10.", end="rounds", changed=900, has_model=True)]
FAILING = PASSING[:4] + [view("failed", "The model folder has no weights.")]
PAUSED = PASSING[:5] + [view("paused", "paused at your request; what it has learned so far is saved")]
ENDLESS = PASSING[:2] + [view("running", "the lesson", [L("right", True)])] * 2
WAITING = [view("queued", "waiting for a worker", status="waiting")] * 2


class Pretend:
    """What the pretend site is set to do in one test, and what it saw."""
    def __init__(self, slug="duet-trainer-v11", script=PASSING, models=None, origin=None, base=""):
        self.slug, self.script, self.origin, self.base = slug, script, origin, base; self.step = 0; self.posted = None; self.headers = None; self.cookie_seen = False; self.logins = 0; self.without = ()          # without: settings an older trainer does not have
        self.models = [dict(id="Qwen3.5-0.8B", name="Qwen3.5-0.8B", kind="uploaded", problem=None), dict(id="half-there", name="half-there", kind="uploaded", problem="still downloading")] if models is None else models

    def info(self):
        prefs = dict(settings={k: v for k, v in DEFAULTS.items() if k not in self.without}, agents={j: "helper" for j in JOBS}, model=None, chapters=[], agent_models={}, prompts={})
        return dict(title="Duet Trainer v11", version=11, forks=dict(art=dict(name="ART Trainer", line="", how="", models=self.models, prefs=prefs), tideline=dict(name="Tideline", line="", how="", models=[], prefs=prefs)), checking=False, chapters=CHAPTERS,
                    agents=[dict(id="helper", name="Helper", service="A service", model="standin", models=["standin"], ready=True)], jobs={j: dict(name=j, does="", prompt="") for j in JOBS}, no_limit=1_000_000, limits=LIMITS, help={}, choices=CHOICES)

    def create(self, b):
        """The checks of the real create(), as far as they can be made without a trainer. Returns (status, answer)."""
        no = lambda text: (400, dict(detail=text))
        if not isinstance(b, dict) or set(b) - {"fork", "model", "chapters", "name", "settings", "agents", "agent_models", "prompts"}: return no("That request holds something this page doesn't use.")
        if b.get("fork") not in ("art", "tideline"): return no("Choose ART Trainer or Tideline.")
        m = next((x for x in self.models if x["id"] == b.get("model")), None)
        if not m: return no("Choose one of the models on this site.")
        if m["problem"]: return no(m["problem"])
        names = b.get("chapters"); known = {c["name"]: c for c in CHAPTERS}
        if not isinstance(names, list) or not names or any(n not in known for n in names): return no("Choose at least one chapter.")
        if any(known[n]["problem"] for n in names): return no(known[names[0]]["problem"])
        given = b.get("settings")
        if given is not None and not isinstance(given, dict): return no("Settings must be a set of names and values.")
        for k, v in (given or {}).items():
            if k not in DEFAULTS: return no(f"Unknown setting: {k}")
            if k in CHOICES:
                if v not in CHOICES[k]: return no(f"{k} must be one of: {', '.join(CHOICES[k])}.")
            elif isinstance(DEFAULTS[k], bool):
                if not isinstance(v, bool): return no(f"{k} must be on or off.")
            elif isinstance(v, bool) or not isinstance(v, int) or not LIMITS[k][0] <= v <= LIMITS[k][1]: return no(f"{k} must be a whole number between {LIMITS[k][0]} and {LIMITS[k][1]}.")
        for k in ("agents", "agent_models", "prompts"):
            x = b.get(k) or {}
            if not isinstance(x, dict) or set(x) - set(JOBS) or any(not isinstance(v, str) for v in x.values()): return no("Unknown agent job.")
        if not isinstance(b.get("name") or "x", str): return no("Give the run a plain name.")
        return 200, dict(id="RUN")


def handler(P):
    class H(BaseHTTPRequestHandler):
        def log_message(self, *a): pass

        def send(self, code, obj=None, headers=()):
            data = b"" if obj is None else json.dumps(obj).encode()
            self.send_response(code)
            for k, v in headers: self.send_header(k, v)
            self.send_header("Content-Type", "application/json"); self.send_header("Content-Length", str(len(data))); self.end_headers(); self.wfile.write(data)

        def signed_in(self): return "art_session=pretend-token" in (self.headers.get("Cookie") or "")

        def path_(self):
            p = self.path.split("?")[0]
            return p[len(P.base):] if P.base and p.startswith(P.base + "/") else None if P.base else p

        def do_GET(self):
            p = self.path_(); api = "/api/" + P.slug
            if p is None: return self.send(404, dict(detail="Not Found"))
            if p.startswith("/api/") and not self.signed_in(): return self.send(401, dict(error="sign in first"))
            if p == api + "/info": P.cookie_seen = True; return self.send(200, P.info())
            if p == api + "/runs": return self.send(200, dict(runs=[], busy=[dict(id="OTHER", name="Another lesson", engine="duet_trainer_v11", minutes=12)], versions={}))
            if p == api + "/runs/RUN":
                v = P.script[min(P.step, len(P.script) - 1)]; P.step += 1; return self.send(200, v)
            self.send(404, dict(detail="Not Found"))

        def do_POST(self):
            p = self.path_(); raw = self.rfile.read(int(self.headers.get("Content-Length") or 0))
            if p is None: return self.send(404, dict(detail="Not Found"))
            if p == "/login":
                P.logins += 1; ok = urllib.parse.parse_qs(raw.decode()).get("password") == [PASSWORD]
                return self.send(303, None, [("Location", P.base + "/app"), ("Set-Cookie", "art_session=pretend-token; HttpOnly; Max-Age=1209600; Path=/; SameSite=lax; Secure")] if ok else [("Location", P.base + "/login?wrong=1")])
            if p.startswith("/api/") and not self.signed_in(): return self.send(401, dict(error="sign in first"))
            if p == "/api/" + P.slug + "/runs":
                if self.headers.get("Origin") != P.origin: return self.send(403, dict(detail="Open Duet Trainer on this site to do that."))
                try: b = json.loads(raw)
                except ValueError: return self.send(400, dict(detail="That request could not be read."))
                P.posted = b; P.headers = dict(self.headers.items()); return self.send(*P.create(b))
            self.send(404, dict(detail="Not Found"))
    return H


FAILS, DONE, VERBOSE = [], [0], [False]


def check(name, ok, detail=""):
    DONE[0] += 1
    if not ok: FAILS.append(name); print(f"FAIL  {name}" + (f": {detail}" if detail else ""))
    elif VERBOSE[0]: print(f"ok    {name}")


def drive(P, args, password_in_env=True, wrong_origin=False):
    """Run the driver against the pretend site. Returns (exit code, what it printed, what it printed as errors)."""
    srv = ThreadingHTTPServer(("127.0.0.1", 0), handler(P)); srv.daemon_threads = True; site = f"http://127.0.0.1:{srv.server_address[1]}"
    P.origin = "http://elsewhere.example" if wrong_origin else site
    threading.Thread(target=srv.serve_forever, daemon=True).start(); out, err = io.StringIO(), io.StringIO(); old = os.environ.pop("ART_PASSWORD", None)
    if password_in_env: os.environ["ART_PASSWORD"] = PASSWORD
    try:
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            try: code = QL.main(["--site", site + P.base, "--poll", "0.01"] + args)
            except SystemExit as e: code = e.code
    finally:
        os.environ.pop("ART_PASSWORD", None)
        if old is not None: os.environ["ART_PASSWORD"] = old
        srv.shutdown(); srv.server_close()
    return code, out.getvalue(), err.getvalue(), site


def main():
    VERBOSE[0] = "-v" in sys.argv[1:]; shown = None
    # 1. a lesson that passes
    P = Pretend(); code, out, err, site = drive(P, []); shown = out
    check("a passing lesson ends with exit code 0", code == 0, (code, err))
    check("the cookie from the sign-in was sent back, though the site marks it Secure", P.cookie_seen)
    b = P.posted or {}
    check("the lesson was started with the fields the page sends", set(b) == {"fork", "model", "chapters", "settings", "agents", "agent_models", "prompts", "name"}, sorted(b))
    check("the settings sent are the ones the page sends, and no other", set(b.get("settings") or {}) == PAGE_SENDS, sorted(set(b.get("settings") or {}) ^ PAGE_SENDS))
    s = b.get("settings") or {}
    check("a short lesson of two ideas with short answers was asked for", (s.get("short_lesson"), s.get("short_ideas"), s.get("answers"), s.get("general"), s.get("prerun"), s.get("deep")) == (True, 2, "short", False, False, False), s)
    check("the first ready model and the small chapter were chosen", (b.get("fork"), b.get("model"), b.get("chapters")) == ("art", "Qwen3.5-0.8B", ["03-water-full-quinn.json"]), b)
    check("the request carried the site's address as Origin and JSON as its type", (P.headers or {}).get("Origin") == site and (P.headers or {}).get("Content-Type") == "application/json", P.headers)
    for part in ("waiting for a worker", "finding its first misses", "questions: 1 of 1 asked are right", "questions: 4 of 4 asked are right, 2 of them after a repair", "exam 1: not graded yet", "exam 1: 8 of 10 right", "exam 2: 10 of 10 right",
                 "finished and passed its exam", "right the first time:", "repaired:", "old answers held:           5 of 5", "changed weights:            1,234", "passed:                     exam 2 with 10 of 10",
                 "runs/RUN/export/taught-model", f"{site}/api/runs/RUN/download/model", f"watch page:                 {site}/watch/", "helper calls:               14", "Helpers: Teacher: standin"):
        check(f"the output of a passing lesson holds: {part}", part in out, out[-1500:] if not VERBOSE[0] else "")
    check("questions right the first time and repaired are counted from the lesson's own rows", "right the first time:       2" in out and "repaired:                   2 (3 repairs saved)" in out, out[-1200:])
    check("the password is never printed", PASSWORD not in out + err)
    # 2. the password given on the command line, a model and a chapter named, another trainer page
    P = Pretend(slug="duet-trainer-v11"); code, out, err, site = drive(P, ["--password", PASSWORD, "--trainer", "duet-trainer-v11", "--model", "Qwen3.5-0.8B", "--chapter", "01-anatomy-quinn", "--ideas", "9"], password_in_env=False)
    check("a later trainer page works by its name, with the password, model and chapter given", code == 0 and (P.posted or {}).get("chapters") == ["01-anatomy-quinn.json"], (code, err, P.posted))
    check("more ideas than the trainer takes are brought down to its limit", (P.posted or {}).get("settings", {}).get("short_ideas") == 4 and "using 4" in out, out[:300])
    check("the password given on the command line is not printed either", PASSWORD not in out + err)
    check("with no --finish, the finish mark is left to the site", "finish" not in (P.posted or {}).get("settings", {}), (P.posted or {}).get("settings"))
    P = Pretend(); code, out, err, site = drive(P, ["--finish", "90"])
    check("--finish 90 is sent with the lesson's settings", code == 0 and (P.posted or {}).get("settings", {}).get("finish") == 90, (code, err, (P.posted or {}).get("settings")))
    P = Pretend(); P.without = ("finish",); code, out, err, site = drive(P, ["--finish", "90"])
    check("--finish is left out, and said so, for a trainer that has no finish mark", code == 0 and "finish" not in (P.posted or {}).get("settings", {}) and "is left out" in out, (code, err, out[:300]))
    P = Pretend(); code, out, err, site = drive(P, ["--set", "deep=on", "--set", "rounds=3", "--set", "fixing=grouped"]); sent = (P.posted or {}).get("settings", {})
    check("--set sends each setting as the kind of value the trainer holds", code == 0 and sent.get("deep") is True and sent.get("rounds") == 3 and sent.get("fixing") == "grouped", (code, err, sent))
    P = Pretend(); code, out, err, site = drive(P, ["--set", "nosuch=1"])
    check("--set with a name the trainer does not have stops before a lesson starts", code != 0 and P.posted is None and "no setting called" in (out + err), (code, out[-200:], err[-200:]))
    P = Pretend(); code, out, err, site = drive(P, ["--set", "deep=maybe"])
    check("--set with a value that is not on or off for an on or off setting stops before a lesson starts", code != 0 and P.posted is None and "on or off" in (out + err), (code, out[-200:], err[-200:]))
    # 3. a site under a path
    P = Pretend(base="/art"); code, out, err, site = drive(P, [])
    check("a site that sits under a path works, and Origin is the address without the path", code == 0 and (P.headers or {}).get("Origin") == site and f"{site}/art/watch/" in out, (code, err, P.headers))
    # 4. no model on the site
    P = Pretend(models=[dict(id="half-there", name="half-there", kind="uploaded", problem="still downloading")]); code, out, err, site = drive(P, [])
    check("no ready model: exit code 1, and nothing was started", code == 1 and P.posted is None, (code, P.posted))
    for part in (f"{site}/app", "Models", "Download from Hugging Face", "tools/fetch_model.py", f"POST {site}/api/models/fetch", '{"repo": "owner/model"}', "half-there: still downloading"):
        check(f"no ready model: the help says: {part}", part in err, err)
    # 5. things that stop it before a lesson starts
    P = Pretend(); code, out, err, _ = drive(P, ["--password", "not-the-password"], password_in_env=False)
    check("a wrong password: exit code 1, said plainly, and the password is not shown", code == 1 and "did not accept the password" in err and "not-the-password" not in out + err and P.posted is None, (code, err))
    P = Pretend(); code, out, err, _ = drive(P, [], password_in_env=False)
    check("no password at all: exit code 1 before anything is sent", code == 1 and "No password" in err and P.logins == 0, (code, err))
    P = Pretend(); code, out, err, site = drive(P, [], wrong_origin=True)
    check("a server with another ART_RESIDENT_ORIGIN: exit code 1, and the line to set is shown", code == 1 and f"ART_RESIDENT_ORIGIN={site}" in err, (code, err))
    P = Pretend(); code, out, err, _ = drive(P, ["--chapter", "no-such-chapter.json"])
    check("a chapter the site does not have: exit code 1, and the ones it has are listed", code == 1 and "03-water-full-quinn.json" in err and P.posted is None, (code, err))
    P = Pretend(); code, out, err, _ = drive(P, ["--chapter", "zz-broken.json"])
    check("a chapter that can't be taught: exit code 1 with the site's reason", code == 1 and "can't be read" in err, (code, err))
    P = Pretend(); code, out, err, _ = drive(P, ["--model", "half-there"])
    check("a model that is still downloading: exit code 1 with the site's reason", code == 1 and "still downloading" in err, (code, err))
    P = Pretend(); code, out, err, _ = drive(P, ["--trainer", "duet-trainer-v99"])
    check("a trainer page the site does not have: exit code 1", code == 1 and "--trainer" in err, (code, err))
    code = None
    with contextlib.redirect_stderr(io.StringIO()) as e:
        os.environ["ART_PASSWORD"] = PASSWORD
        try: code = QL.main(["--site", "http://127.0.0.1:9", "--poll", "0.01"])
        finally: os.environ.pop("ART_PASSWORD", None)
    check("no server at the address: exit code 1, said plainly", code == 1 and "No server answers" in e.getvalue() and PASSWORD not in e.getvalue(), (code, e.getvalue()))
    # 6. lessons that do not reach a normal, passed end
    P = Pretend(script=FAILING); code, out, err, _ = drive(P, [])
    check("a lesson that fails: exit code 2, with the server's last words", code == 2 and "Lesson RUN failed." in out and "The model folder has no weights." in out, (code, out[-600:]))
    P = Pretend(script=PAUSED); code, out, err, _ = drive(P, [])
    check("a lesson that is paused: exit code 3", code == 3 and "was paused" in out, (code, out[-600:]))
    P = Pretend(script=ENDLESS); code, out, err, _ = drive(P, ["--minutes", "0.005"])
    check("a lesson that outlasts --minutes: exit code 4, and it is said that it goes on", code == 4 and "goes on on the server" in out, (code, out[-600:]))
    P = Pretend(script=OPEN); code, out, err, _ = drive(P, [])
    check("a lesson that ends without passing: exit code 0, and it is said that it has not passed", code == 0 and "has not passed yet" in out and "The last exam got 8 of 10." in out, (code, out[-700:]))
    P = Pretend(script=OPEN); code, out, err, _ = drive(P, ["--must-pass"])
    check("the same with --must-pass: exit code 5", code == 5, code)
    P = Pretend(script=PASSING[:-1] + [dict(PASSING[-1], agents={j: dict(job=j.capitalize(), agent="A saved agent", model="some-model", ready=True, silent=False) for j in JOBS})]); code, out, err, _ = drive(P, [])
    check("a lesson answered by saved agents says that a real service was used", code == 0 and "real AI service" in out, out[-900:])
    QL.QUEUE_HINT_AFTER = 0
    P = Pretend(script=WAITING); code, out, err, _ = drive(P, ["--minutes", "0.005"])
    check("a lesson that waits for a worker is told what the server is busy with", code == 4 and "still waiting for a worker; running now: Another lesson (12 min)" in out, (code, out[-600:]))
    print(f"{DONE[0] - len(FAILS)} of {DONE[0]} checks passed")
    if FAILS: print("FAILED: " + "; ".join(FAILS[:8]) + (" ..." if len(FAILS) > 8 else "")); return 1
    print("driver self-test: all passed"); print(); print("What the driver prints for a lesson that passes (from the pretend site):"); print(shown.rstrip())
    return 0


if __name__ == "__main__":
    sys.exit(main())
