"""Duet Trainer v10, idea 3: "prove the idea, not the wording" (the setting `prove`). A made-up learner, no model, no keys.
What it proves: with prove at 1 the one-question loop does exactly what the loop did before the change (the old file is kept beside this one and run
against it); with 2 an idea is left only after two never-seen wordings in a row came right by themselves, after the repairs that follow an exam too; a missed
one is repaired where it is met and the count starts again; no exam question is ever asked as a new wording; and it always ends."""
import contextlib, importlib.machinery, importlib.util, json, os, random, sys, tempfile, types
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(HERE); sys.path.insert(0, ROOT)
from art_server.duet_trainer_v11 import chapter as C, method as M, one as ONE, settings as SE, forks as FK, agents as A
ONE.MATES = 0   # the made-up learner has no quiet look at other wordings: test_duet11_together.py checks that step

# the loop as it was before this change, from the copy kept beside this file
sys.dont_write_bytecode = True
name = "art_server.duet_trainer_v11.one_before"; spec = importlib.util.spec_from_loader(name, importlib.machinery.SourceFileLoader(name, os.path.join(HERE, "duet11_idea3_one_before.txt")))
OLD = importlib.util.module_from_spec(spec); sys.modules[name] = OLD; spec.loader.exec_module(OLD); OLD.MATES = 0
Before = type("Before", (C.Chapter,), {k: v for k, v in vars(OLD.One).items() if not k.startswith("__")})
assert Before.proven is not C.Chapter.proven and not hasattr(OLD.One, "proven_more")
TMP = tempfile.mkdtemp(prefix="idea3-", dir=HERE); __import__("atexit").register(__import__("shutil").rmtree, TMP, True)   # the sealed folder of the made-up lessons: beside this file, and gone when the test ends


def refused(f, *a, part=""):
    try: f(*a)
    except ValueError as e: return part in str(e)
    return False


class Teacher:
    """Writes "<idea> extra <n>?" wordings, three a call, as long as `stock` lasts. Every task it got is kept."""
    def __init__(s, stock=10 ** 6, make=None): s.available = True; s.counter = types.SimpleNamespace(limit=10 ** 6, used=0); s.tasks = []; s.stock = stock; s.n = 0; s.make = make
    def call(s, task, schema, **k):
        s.tasks.append(task); s.counter.used += 1
        if schema is not A.WORDS and schema is not A.WORDS_LONG: return dict(ideas=[])   # no shorter questions here
        out = []
        for x in task["ideas"]:
            qs = []
            while len(qs) < 3 and s.n < s.stock: s.n += 1; qs.append(s.make(x, s.n) if s.make else f"Extra {x['id']} {s.n}?")
            out.append(dict(id=x["id"], ordinary=qs, matching=[], checking=[]))
        return dict(ideas=out)


def lesson(cfg, right, ideas=("a", "b"), cls=C.Chapter, teacher=None, exams=(), spare=3, fit=4, choose=2, fixes=lambda q: True, breaks=0., seed=0, words=None, concepts=None, opens=()):
    """One pass of the one-question loop. `right(q)`: does it know this one before any repair? Returns the lesson and its log."""
    R = random.Random(seed); log = []
    con = lambda i: dict(id=i, term=f"term{i}", forms=[f"term{i}"], rivals=[], statements=[f"Fact one about term{i}.", f"Fact two about term{i}.", f"Fact three about term{i}."], practice=[], teach=[], lessons=[], meaning="", sealed=[[f"Sealed {i} 0?", f"Sealed {i} 1?"]])
    s = cls.__new__(cls); s.cfg = dict(dict(step_minutes=30, family_weights=10, fixing="strategic"), **cfg); s.C = concepts or [con(i) for i in ideas]; s.by = {c["id"]: c for c in s.C}; ids = [c["id"] for c in s.C]; s.n = 1; s.ch = dict(title="T"); s.way = "one"; s.long = 0; s.level = "second grade"
    s.R = dict(words=words or {i: dict(fit=[f"Lesson {i} {k}?" for k in range(fit)], choose=[f"New {i} {k}?" for k in range(choose)], old=[], spare=[f"Spare {i} {k}?" for k in range(spare)]) for i in ids}, exams=[dict(e) for e in exams], round=1, verdicts={})
    s.unread, s.pend, s.now, s.later, s.moved, s.repair, s.wrong = [], [], [], {}, False, None, []; s.sat_known = []; s.vault = os.path.join(TMP, f"sealed-{seed}-{len(log)}.json"); s.failed, s.edits = {}, 0
    truth = {}; asked = []
    def knows(q): return truth.setdefault(q, bool(right(q)))
    class D:
        last, near, deadline, limited = (5, None), None, None, False
        def ask(d, items, how="lesson", **k):
            asked.extend(x["q"] for x in items)
            return [dict(x, text="?", stop=True, tokens=[1], hit=False, exact=False, sure=False, open=True) if x["q"] in opens else dict(x, text=f"{x['term']}" if knows(x["q"]) else "wrong", stop=True, tokens=[1], hit=knows(x["q"]), exact=True, sure=True) for x in items]
        def protect(d, rows):
            have = {x["q"]: i for i, x in enumerate(d.rows)}
            for r in rows:
                assert r["hit"], "a wrong answer was protected"
                if r["q"] in have: d.out.discard(have[r["q"]])
                else: d.rows.append(dict(r)); d.guarded.append(len(d.rows) - 1); have[r["q"]] = len(d.rows) - 1
        def tick(d, *_): pass
        first = tick
        def work(d, x): pass
        fast = staticmethod(contextlib.nullcontext); voice = types.SimpleNamespace(asking=lambda *a, **k: contextlib.nullcontext(), verdict=lambda r: None)
    s.D = D(); s.D.rows, s.D.guarded, s.D.out, s.D.heard, s.D.now = [], [], set(), {}, {}
    s.L = types.SimpleNamespace(tok=types.SimpleNamespace(decode=lambda t, **k: "wrong"), target_ids=lambda *_: [7], reply_many=lambda qs, **k: [dict(text="x", tokens=[1], stop=True)] * len(qs))
    class B:
        def __getattr__(b, n): return lambda *a, **k: None
        def line(b, rows, known=()): b.on = [x["q"] for x in rows]
        def place(b, q): return b.on.index(q) + 1, len(b.on)
        def unasked(b, q): return q not in {x[2] for x in log if x[0] == "heard"}
        def leave(b, qs): b.on = [q for q in b.on if q not in qs]
        def reason(b, r): return "wrong"
    s.B = B(); s.B.event = lambda kind, text, q=None, **k: log.append((kind, text, q)); s.B.heard = lambda rows, k="lesson": [log.append(("heard", r["hit"], r["q"])) for r in rows]
    s.say = lambda phase, **k: log.append(("say", phase, None)); s.log = lambda x: log.append(("log", x, None)); s.status = s.save = s.checkpoint = s.tally = s.held = lambda *a, **k: None
    def tiny(rows, choose=(), hold=(), **k):
        s.now = []; q = rows[0]["q"]; log.append(("tiny", k.get("k"), q)); s.repair = 1
        if not fixes(q): return False
        for r in rows: truth[r["q"]] = True
        s.now = [dict(r, hit=True, text=r["term"]) for r in rows]; back = [i for i in s.D.guarded if s.D.rows[i]["q"] not in {r["q"] for r in rows}]
        if back and R.random() < breaks: i = R.choice(back); truth[s.D.rows[i]["q"]] = False; s.D.out.add(i)
        return True
    s.tiny = tiny; s.aims = lambda c, r, done=(): next(([k] for k in (7, 8) if (k,) not in done), None)
    def mend(limit=6, quick=False):
        s.moved = False
        for i in list(s.D.out): truth[s.D.rows[i]["q"]] = True; s.D.out.discard(i); s.moved = True
    s.mend = mend; s.write = lambda cids, why="", full=False: None; s.look = lambda cs, part: s.D.ask([s.item(c, q) for c in cs for q in s.R["words"][c][part]]); s.lesson = lambda cs, fit: None; s.looked = lambda: None; s.spare = lambda: 7   # the calls kept back for an exam: counting them takes the whole exam desk, which this made-up lesson has not got
    s.ag = dict(grader=types.SimpleNamespace(available=False, called="agent", counter=types.SimpleNamespace(limit=20, used=0)), reviewer=types.SimpleNamespace(available=False), teacher=teacher or types.SimpleNamespace(available=False))
    if opens: s.judge = lambda rows, **k: rows   # with no grader chosen the real one calls an unread answer a miss; here some stay unread, as when a grader does not answer
    keep = M.row_of; M.row_of = lambda L, r, tg: dict(r, tg=tg)
    try: s.one_by_one(ids)
    finally: M.row_of = keep
    s.asked, s.truth = asked, truth; return s, log


def said(log, kind): return [(a, q) for k, a, q in log if k == kind]
def proofs(log): return [q for (k, a, q), nxt in zip(log, log[1:] + [(None,) * 3]) if k == "say" and "it has never seen" in a for q in [nxt[2]]]   # the wordings asked as never-seen ones, in order


def test_setting():
    """prove is a setting like the others: it starts at 1, takes 1 to 3, and has a box on the page that asks for 2."""
    assert SE.DEFAULTS["prove"] == 1 and SE.LIMITS["prove"] == (1, 3) and "prove" not in SE.CHOICES and "never seen" in SE.HELP["prove"]
    for fork in FK.FORKS: assert SE.merge(None, fork)["prove"] == 1 and SE.merge({}, fork)["prove"] == 1, fork
    assert [SE.merge(dict(prove=n))["prove"] for n in (1, 2, 3)] == [1, 2, 3] and SE.merge(dict(prove=2, fixing="grouped", answers="both"))["answers"] == "both"
    for bad in (0, 4, -1): assert refused(SE.merge, dict(prove=bad), part="prove must be between 1 and 3.")
    for bad in ("2", True, 2.0, None): assert refused(SE.merge, dict(prove=bad), part="prove must be a whole number.")
    ui = os.path.join(ROOT, "art_server", "duet_trainer_v11", "ui"); js = open(os.path.join(ui, "app.js")).read(); assert 'id="prove2"' in open(os.path.join(ui, "index.html")).read() and 'prove: $("prove2").checked ? Math.max(2, info.kept_prove || 1) : 1' in js   # its box on the page: ticked is 2 (or the 3 that was saved), unticked is 1
    if os.path.exists(os.path.join(ROOT, "tools", "quick_lesson.py")):   # the local lesson driver, where there is one: its --set prove=2 reaches the trainer as the whole number 2
        sys.path.insert(0, os.path.join(ROOT, "tools")); import quick_lesson as Q
        assert Q.asked_for(types.SimpleNamespace(more=["prove=2", "fixing=grouped"], recheck=None), SE.merge(None)) == dict(prove=2, fixing="grouped")
    print("1. the setting: 1 to start with, 1 to 3 allowed, and a box on the page that asks for 2")


def test_off_is_today():
    """With prove left out or at 1, hundreds of made-up lessons go word for word as they did in the file from before the change: first pass and after an exam,
    Strategic and Grouped, deep or not, with and without a teacher."""
    down, C.Chapter.step_down = C.Chapter.step_down, lambda s, last=False: None   # a later change of its own, with its own test file
    n = 0; sat = [dict(qs=["Lesson a 0?", "Lesson b 1?"], cids=["a", "b"], hits=[False, False], prints=[])]
    for seed in range(120):
        for p_know, p_fix, exams, more in ((.3, 1., (), {}), (.6, .7, (), {}), (.5, 1., sat, {}), (.5, .8, sat, dict(deep=True)), (.1, .5, (), dict(fixing="grouped")), (.8, 1., sat, dict(fixing="grouped"))):
            got = []
            for cls, cfg in ((Before, {}), (C.Chapter, {}), (C.Chapter, dict(prove=1))):
                rnd = random.Random(seed); fix = random.Random(seed + 1); T = Teacher() if seed % 2 else None
                s, log = lesson(dict(more, **cfg), lambda q: rnd.random() < p_know, cls=cls, exams=exams, fixes=lambda q: fix.random() < p_fix, breaks=.3, seed=seed, teacher=T)
                got.append((log, s.asked, json.dumps(s.R, sort_keys=True, default=str), [r["q"] for r in s.D.rows], T and len(T.tasks)))
            assert got[0] == got[1] == got[2], (seed, p_know, p_fix, more); assert "proofs" not in got[2][2]; n += 1
    C.Chapter.step_down = down
    print(f"2. prove at 1 or left out: {n} made-up lessons, each the same as before the change, to the last question and record entry")


def test_two_in_a_row():
    """One miss, then one wording right by itself: that was proof. With 2 it takes one more, from the wordings it has never seen."""
    know = lambda q: q != "Lesson a 0?"
    s, log = lesson(dict(prove=1), know, ideas=("a",), fit=1, choose=1); assert proofs(log) == [] and len(s.R["words"]["a"]["spare"]) == 3   # "New a 0?" came right by itself: proven on one wording
    s, log = lesson(dict(prove=2), know, ideas=("a",), fit=1, choose=1); assert proofs(log) == ["Spare a 0?"], proofs(log)   # one more made two in a row
    P = s.R["proofs"]; assert len(P) == 1 and P[0]["proven"] and (P[0]["had"], P[0]["asked"], P[0]["right"], P[0]["missed"], P[0]["need"], P[0]["exams"]) == (1, 1, 1, 0, 2, 0) and P[0]["qs"] == [["Spare a 0?", True]]
    assert "Spare a 0?" in s.R["words"]["a"]["old"] and s.R["words"]["a"]["spare"] == ["Spare a 1?", "Spare a 2?"] and s.R["unproven"] == []
    assert {"Lesson a 0?", "New a 0?", "Spare a 0?"} <= {r["q"] for r in s.D.rows}   # asked and right: it joins the protected answers
    s, log = lesson(dict(prove=3), know, ideas=("a",), fit=1, choose=1); assert proofs(log) == ["Spare a 0?", "Spare a 1?"] and s.R["proofs"][0]["proven"]
    # two right in a row in the lesson's own line after the repair: nothing more is asked, with 2 as with 1
    s, log = lesson(dict(prove=2), know, ideas=("a",), fit=1, choose=2); assert proofs(log) == [] and "proofs" not in s.R
    # nothing missed, nothing to prove
    s, log = lesson(dict(prove=2), lambda q: True, ideas=("a",)); assert proofs(log) == [] and not said(log, "tiny")
    print("3. prove=2: two never-seen wordings in a row, counted from the idea's last repair; prove=3: three")


def test_miss_is_repaired_and_count_restarts():
    """A never-seen wording that is missed is repaired at once, as a new wording, and the next two must both be right."""
    know = lambda q: q not in ("Lesson a 0?", "Spare a 1?")
    s, log = lesson(dict(prove=2), know, ideas=("a",), fit=1, choose=0, teacher=Teacher())
    assert proofs(log) == ["Spare a 0?", "Spare a 1?", "Spare a 2?", "Extra a 1?"], proofs(log)   # right, missed (count back to 0), right, right
    assert said(log, "tiny") == [("lesson", "Lesson a 0?"), ("new", "Spare a 1?")]   # the miss was fixed where it was met
    i = log.index(("heard", False, "Spare a 1?")); assert next(x for x in log[i + 1:] if x[0] in ("tiny", "heard"))[::2] == ("tiny", "Spare a 1?")
    P = s.R["proofs"][0]; assert P["proven"] and (P["asked"], P["right"], P["missed"]) == (4, 3, 1) and s.truth["Spare a 1?"] and len(s.ag["teacher"].tasks) == 1
    assert {"Spare a 0?", "Spare a 1?", "Spare a 2?", "Extra a 1?"} <= {r["q"] for r in s.D.rows}
    print("4. a missed never-seen wording is repaired where it is met, and the count of rights in a row starts again")


def test_it_ends():
    """No wording left and nobody to write one: it goes on as today. A teacher with no end of wordings and a learner that misses every one: it stops after
    PROOFS wordings for each right one it needs. Answers nobody can read: the same."""
    none = lambda q: False
    s, log = lesson(dict(prove=2), none, ideas=("a",), fit=1, choose=0)   # three spare wordings, no teacher
    assert proofs(log) == [f"Spare a {k}?" for k in range(3)] and not s.R["proofs"][0]["proven"] and s.R["proofs"][0]["why"] == "no wording it has never seen was left" and s.R["unproven"] == ["a"]
    s, log = lesson(dict(prove=2), none, ideas=("a",), fit=1, choose=0, spare=0); assert proofs(log) == [] and s.R["proofs"][0]["asked"] == 0 and s.R["unproven"] == ["a"]
    T = Teacher(); s, log = lesson(dict(prove=2), none, ideas=("a",), fit=1, choose=0, teacher=T)
    assert len(proofs(log)) == ONE.PROOFS * 2 == 6 and len(T.tasks) == 1 and s.R["proofs"][0]["why"] == "6 wordings were asked" and s.R["proofs"][0]["missed"] == 6 and len(said(log, "tiny")) == 7
    T = Teacher(); s, log = lesson(dict(prove=3), none, ideas=("a",), fit=1, choose=0, teacher=T); assert len(proofs(log)) == 9 and len(T.tasks) == 2
    T = Teacher(stock=2); s, log = lesson(dict(prove=2), none, ideas=("a",), fit=1, choose=0, teacher=T)   # the teacher runs dry: asked twice at most, then it goes on
    assert proofs(log) == ["Spare a 0?", "Spare a 1?", "Spare a 2?", "Extra a 1?", "Extra a 2?"] and len(T.tasks) == 2 and not s.R["proofs"][0]["proven"]
    T = Teacher(); T.call = lambda task, schema, **k: (_ for _ in ()).throw(A.R.RoleError("down"))   # a teacher that does not answer
    s, log = lesson(dict(prove=2), none, ideas=("a",), fit=1, choose=0, spare=1, teacher=T); assert proofs(log) == ["Spare a 0?"] and not s.R["proofs"][0]["proven"]
    T = Teacher(); every = [f"Spare a {k}?" for k in range(3)] + [f"Extra a {k}?" for k in range(1, 40)]
    s, log = lesson(dict(prove=2), lambda q: q != "Lesson a 0?", ideas=("a",), fit=1, choose=0, teacher=T, opens=every)   # the grader reads none of them
    assert len(proofs(log)) == 6 and s.R["proofs"][0]["right"] == 0 == s.R["proofs"][0]["missed"] and not s.R["proofs"][0]["proven"] and said(log, "tiny") == [("lesson", "Lesson a 0?")]
    keep, ONE.IDEA_TIME = ONE.IDEA_TIME, -1   # the idea's time is up: nothing is asked
    try: s, log = lesson(dict(prove=2, fixing="grouped"), none, ideas=("a",), fit=1, choose=0); assert proofs(log) == [] and s.R["proofs"][0]["why"] == "its time in this pass was up"
    finally: ONE.IDEA_TIME = keep
    print("5. it always ends: no wording left, a teacher that runs dry or is silent, every wording missed, answers nobody reads, time up")


def test_after_an_exam():
    """After an exam only what was missed is worked on, and with 1 nothing new is asked before the next exam. With 2 each repaired idea must show it."""
    sat = [dict(qs=["Exam a 0?", "Exam b 0?"], cids=["a", "b"], hits=[False, True], prints=[])]
    W = lambda: dict(a=dict(fit=["Exam a 0?"], choose=[], old=["Lesson a 0?"], spare=["Spare a 0?", "Spare a 1?", "Spare a 2?"]))
    con = [dict(id="a", term="terma", forms=["terma"], rivals=[], statements=["Fact one.", "Fact two."], practice=[], teach=[], lessons=[], meaning="", sealed=[])]
    s, log = lesson(dict(prove=1), lambda q: not q.startswith("Exam"), exams=sat, words=W(), concepts=con); assert proofs(log) == [] and said(log, "tiny") == [("lesson", "Exam a 0?")]
    s, log = lesson(dict(prove=2), lambda q: not q.startswith("Exam"), exams=sat, words=W(), concepts=con)
    assert proofs(log) == ["Spare a 0?", "Spare a 1?"] and s.R["proofs"][0]["exams"] == 1 and s.R["proofs"][0]["proven"] and s.R["proofs"][0]["had"] == 0
    # the missed exam question is right when it is asked again (something else put it right): no repair, so nothing to prove
    s, log = lesson(dict(prove=2), lambda q: True, exams=sat, words=W(), concepts=con); assert proofs(log) == [] and not said(log, "tiny")
    print("6. after an exam: with 1 no new wording is asked (as today), with 2 each repaired idea needs its two in a row")


def test_never_an_exam_question():
    """A wording that is an exam question, sat, in the chapter's sealed sets or waiting in the sealed folder, or too like one, is never asked as a new wording."""
    con = [dict(id="a", term="terma", forms=["terma"], rivals=[], statements=["Fact one.", "Fact two."], practice=[], teach=[], lessons=[], meaning="", sealed=[["Which change turns a gas straight into a solid thing?"], ["Sealed two for later?"]])]
    sat = [dict(qs=["Sat in the first exam, what is it?"], cids=["a"], hits=[True], prints=[])]
    words = dict(a=dict(fit=["Lesson a 0?"], choose=[], old=[], spare=["Which change turns a gas straight into a solid thing?", "Which change turns a gas straight into a solid thing now?", "Sat in the first exam, what is it?", "Waiting in the sealed folder?", "Sealed two for later?", "A fair new wording one?", "A fair new wording two?"]))
    T = Teacher(make=lambda x, n: ["Sealed two for later?", "Waiting in the sealed folder?", "A fair wording from the teacher?"][(n - 1) % 3])
    class Vault(C.Chapter):
        def sealed_like(s, c, q): json.dump(dict(a=["Waiting in the sealed folder?"]), open(s.vault, "w")); return C.Chapter.sealed_like(s, c, q)
    s, log = lesson(dict(prove=3), lambda q: q != "Lesson a 0?", exams=sat, words=words, concepts=con, cls=Vault, teacher=T, seed=77)
    assert proofs(log) == ["A fair new wording one?", "A fair new wording two?", "A fair wording from the teacher?"], proofs(log)
    assert not {q for q in s.asked} & {"Which change turns a gas straight into a solid thing?", "Which change turns a gas straight into a solid thing now?", "Sat in the first exam, what is it?", "Waiting in the sealed folder?", "Sealed two for later?"}
    W = s.R["words"]["a"]; assert not [q for q in W["old"] + W["spare"] if "ealed" in q or "Sat in" in q or "gas straight" in q]   # not asked, so not put with the asked ones either: the exam can still use them
    assert T.tasks[0]["ideas"][0]["already"] == ["Lesson a 0?", "A fair new wording one?", "A fair new wording two?"] and "3 ordinary, 0 matching, 0 checking" in T.tasks[0]["ask"]
    print("7. an exam question, sat or sealed, or one too like it, is never asked as a new wording")


def test_same_statement_first():
    """The never-seen wordings of the statement it just missed come first, and the teacher is asked for more of that statement. On the Water chapter itself."""
    ch = json.load(open(os.path.join(ROOT, "art_server", "duet_trainer_v11", "chapters", "03-water-full-quinn.json"))); dep = next(c for c in ch["concepts"] if c["id"] == "deposition"); eva = next(c for c in ch["concepts"] if c["id"] == "evaporation")
    s = C.Chapter.__new__(C.Chapter); s.by = {c["id"]: c for c in (dep, eva)}; s.by["deposition#long"] = dict(dep, id="deposition#long", long=120); s.long = 0; s.mixed = True
    for c in (dep, eva):   # every wording of the chapter is placed with its own statement: the nine taught ones, and all 18 sealed ones
        for i, group in enumerate(c["teach"]): assert [s.stated(c["id"], q) for q in group] == [i] * 3, (c["id"], i)
        got = [s.stated(c["id"], q) for S in c["sealed"] for q in S]; assert None not in got and sorted(set(got)) == [0, 1, 2], got
    assert s.stated("deposition", "A cold window gets frost crystals growing on it. What is the process called?") == 2 and s.stated("deposition", "Gas directly to solid: which change is that?") == 0
    assert s.stated("deposition", "Here is a question. Frost crystals grow on a cold window. Which process is that?") == 2 and s.stated("deposition", "What is this called?") is None and s.stated("deposition#long", "Frost crystals grow on a cold window. Explain it.") is None
    frost = "A cold window gets frost crystals growing on it. What is the process called?"; spare = ["Here is a question. A gas changes directly to a solid. What is that change called?", "Water vapor can form ice without first forming liquid drops. By which process? Say the exact name.", "Frost crystals grow on a cold window by what process?"]
    T = Teacher(make=lambda x, n: f"Think about this, number {n}. " + x["statements"][0])
    con = [dict(dep, sealed=[])]; sat = [dict(qs=[frost], cids=["deposition"], hits=[False], prints=[])]
    s, log = lesson(dict(prove=3, fixing="grouped"), lambda q: q != frost, exams=sat, words=dict(deposition=dict(fit=[frost], choose=[], old=list(dep["teach"][0]), spare=list(spare))), concepts=con, teacher=T)
    got = proofs(log); assert got == [spare[2], dep["teach"][2][0], dep["teach"][2][1]] and not T.tasks, got   # the frost wording first, then the chapter's own unused wordings of the frost statement, before any teacher
    used = [q for w in dep["teach"] for q in w] + dep["practice"][:1]   # as in the real lesson: every wording of the chapter itself was asked in the first pass
    s, log = lesson(dict(prove=3, fixing="grouped"), lambda q: q != frost, exams=sat, words=dict(deposition=dict(fit=[frost], choose=[], old=list(used), spare=list(spare))), concepts=con, teacher=T)
    got = proofs(log); assert got[0] == spare[2] and len(got) == 3 and all(q.startswith("Think about this") and "Frost crystals grow on a cold window" in q for q in got[1:]), got   # then two more of the frost statement, from the teacher
    assert len(T.tasks) == 1 and T.tasks[0]["ideas"][0]["statements"] == [dep["statements"][2]] and s.R["proofs"][0]["on"] == [2] and s.R["words"]["deposition"]["spare"][:2] == spare[:2] and set(used) <= set(T.tasks[0]["ideas"][0]["already"])
    print("8. the statement it missed is the one it is asked again in new words; the teacher writes more of that statement")


def test_standin_supply():
    """The stand-in teacher of the local test has enough never-seen wordings for both Water ideas, by name and explained, and says so plainly when it runs out."""
    if not os.path.exists(os.path.join(ROOT, "tools", "standin_helper.py")): print("9. (no local stand-in helper here, so its supply is not checked)"); return
    sys.path.insert(0, os.path.join(ROOT, "tools")); import standin_helper as H
    ch = json.load(open(os.path.join(ROOT, "art_server", "duet_trainer_v11", "chapters", "03-water-full-quinn.json")))
    for cid in ("evaporation", "deposition"):
        c = next(x for x in ch["concepts"] if x["id"] == cid); own = [q for w in c["teach"] for q in w] + list(c["practice"]); sealed = [q for S in c["sealed"] for q in S]
        for long, part in ((False, c["statements"]), (False, c["statements"][2:]), (True, c["statements"])):
            had = [] if long else list(own); calls = 0
            while calls < 40:
                out, _ = H.teacher(dict(ideas=[dict(id=cid, term=c["term"], accepted=c["forms"], look_alikes=c["rivals"], statements=part, already=had[-80:])], ask="For every idea: 3 ordinary, 0 matching, 0 checking.", reading_level="second grade"), long); new = out["ideas"][0]["ordinary"]; calls += 1
                assert not set(map(C.clean, new)) & set(map(C.clean, had)) and not [q for q in new for t in sealed if C.fingerprint(q) == C.fingerprint(t) or C.near(q, t)], (cid, long, new)   # never a repeat, never like a sealed question
                if not new: break
                had += new
            n = len(had) - (0 if long else len(own)); assert calls < 40 and n >= (12 if len(part) == 1 or long else 36), (cid, long, len(part), n)   # 12 or more for one statement and for an explanation, 36 or more for an idea by name
    print("9. the stand-in teacher: at least 12 more wordings of one Water statement, 36 of an idea by name, 12 of an explanation, then none, and never one like a sealed question")


def test_both_kinds_from_exam_one():
    """Short, then Long: both halves of every idea are in the lesson from the start, so every exam, the first too, asks both kinds. Nothing to change here."""
    s = C.Chapter.__new__(C.Chapter); s.R = dict(answers="both"); s.cfg = dict(answers="both", longest=120, exam_questions=4)
    s.ideas(dict(concepts=[dict(id="a", term="A"), dict(id="b", term="B")])); assert s.mixed and [c["id"] for c in s.C] == ["a", "a#long", "b", "b#long"] and [bool(s.kind(c["id"])) for c in s.C] == [False, True, False, True]
    per = max(-(-s.cfg["exam_questions"] // len({bool(s.kind(c["id"])) for c in s.C})), -(-C.EXAM_LEAST // len(s.C))); assert per == 3   # three of each half: 6 by name and 6 explained in a 12-question exam, as the real lesson's first exam had
    print("10. answers=both: every exam has both kinds from exam 1 already (6 by name, 6 explained for two ideas)")


if __name__ == "__main__":
    for f in (test_setting, test_off_is_today, test_two_in_a_row, test_miss_is_repaired_and_count_restarts, test_it_ends, test_after_an_exam, test_never_an_exam_question, test_same_statement_first, test_standin_supply, test_both_kinds_from_exam_one): f()
    print("all good: idea 3, prove the idea and not the wording")
