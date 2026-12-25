"""Duet Trainer v10, the one-question loop with a made-up learner that gets things right, wrong, stuck and broken at random. No model, no keys.
What it proves: no question is left behind while it is wrong and unnamed, and no repair starts before the miss it belongs to was seen."""
import contextlib, os, random, sys, types
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from art_server.duet_trainer_v10 import chapter as C, method as M, board as BO, one as ONE
MATES, ONE.MATES = ONE.MATES, 0   # the made-up learner here has no quiet look at other wordings: test_duet10_together.py checks that step

def lesson(seed, p_fix, p_know, p_break, p_group=.7, drops=False, fixing="strategic"):
    R = random.Random(seed); log = []; ids = ["a", "b", "c"]; con = lambda i: dict(id=i, term=f"term{i}", forms=[f"term{i}"], rivals=[], statements=[f"Fact about term{i}."] * 3, practice=[f"Easy {i} {k}?" for k in range(3)], teach=[], lessons=[], meaning="")
    s = C.Chapter.__new__(C.Chapter); s.cfg = dict(step_minutes=30, family_weights=10, fixing=fixing); s.C = [con(i) for i in ids]; s.by = {c["id"]: c for c in s.C}; s.n = 1; s.ch = dict(title="T"); s.way = "one"; s.long = 0
    s.R = dict(words={i: dict(fit=[f"Lesson {i} {k}?" for k in range(8)], choose=[f"New {i} {k}?" for k in range(4)], old=[], spare=[]) for i in ids}, exams=[], round=1, verdicts={}); s.unread, s.pend, s.now, s.later, s.moved, s.repair, s.wrong = [], [], [], {}, False, None, []
    truth = {}; asked = []
    def right(q): return truth.setdefault(q, R.random() < p_know)
    class D:
        rows, guarded, out, last, heard, near, deadline, limited, now = [], [], set(), (5, None), {}, None, None, False, {}
        def ask(d, items, how="lesson", **k): asked.extend(x["q"] for x in items); return [dict(x, text=f"{x['term']}" if right(x["q"]) else "wrong", stop=True, tokens=[1], hit=right(x["q"]), exact=True, sure=True) for x in items]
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
    tok = types.SimpleNamespace(decode=lambda t, **k: "wrong"); s.L = types.SimpleNamespace(tok=tok, target_ids=lambda *_: [7], reply_many=lambda qs, **k: [dict(text="x", tokens=[1], stop=True)] * len(qs))
    def ev(kind, text, q=None, **k): log.append((kind, text, q))
    class B:
        def __getattr__(b, n): return lambda *a, **k: None
        def line(b, rows, known=()): b.on = [x["q"] for x in rows]
        def place(b, q): return b.on.index(q) + 1, len(b.on)
        def unasked(b, q): return q not in {x[2] for x in log if x[0] == "heard"}
        def leave(b, qs): b.on = [q for q in b.on if q not in qs]
        def reason(b, r): return "wrong"
    s.B = B(); s.B.event = ev; s.B.heard = lambda rows, k="lesson": [log.append(("heard", r["hit"], r["q"])) for r in rows]
    s.log = s.say = s.status = s.save = s.checkpoint = s.tally = s.held = lambda *a, **k: None
    def tiny(rows, choose=(), hold=(), **k):
        s.now = []; q = rows[0]["q"]; log.append(("tiny", k.get("k"), q)); s.repair = 1
        if R.random() < p_fix:
            for r in rows: truth[r["q"]] = True
            s.now = [dict(r, hit=True, text=r["term"]) for r in rows]; back = [i for i in s.D.guarded if s.D.rows[i]["q"] not in {r["q"] for r in rows}]
            if back and R.random() < p_break: i = R.choice(back); truth[s.D.rows[i]["q"]] = False; s.D.out.add(i)
            return True
        return False
    s.tiny = tiny; s.aims = lambda c, r, done=(): next(([k] for k in (7, 8) if (k,) not in done), None)
    def mend(limit=6, quick=False):
        s.moved = False
        for i in list(s.D.out):
            if R.random() < .6: truth[s.D.rows[i]["q"]] = True; s.D.out.discard(i); s.moved = True
    s.mend = mend; s.write = lambda cids, why="", full=False: None; s.look = lambda cs, part: s.D.ask([s.item(c, q) for c in cs for q in s.R["words"][c][part]])
    def group(cs, fit):
        assert fixing == "grouped", "Strategic taught a group"
        for c in cs:
            for q in s.R["words"][c]["fit"] + s.R["words"][c]["choose"]: truth[q] = truth.get(q) or R.random() < p_group
    s.lesson = group; s.ag = dict(grader=types.SimpleNamespace(available=False, called="agent", counter=types.SimpleNamespace(limit=20, used=0)), reviewer=types.SimpleNamespace(available=False), teacher=types.SimpleNamespace(available=False))
    # after the first questions the question checker says one of each idea's later wordings is unclear: it leaves, and the lesson goes on without it
    gone = {s.R["words"][i]["fit"][-1]: i for i in ids} if drops else {};
    def checker():
        if len(asked) < 3 or not gone: return
        out = [q for q in gone if s.B.unasked(q)]
        for q in out: W = s.R["words"][gone[q]]; W["fit"].remove(q); W["old"] = W.get("old", []) + [q]; s.blind[q] = dict(clear=False, why="unclear", answer="", said="")
        s.B.leave(out); left.extend(out); gone.clear()
    left = []; s.looked = checker
    keep = M.row_of; M.row_of = lambda L, r, tg: dict(r, tg=tg)
    try: s.one_by_one(ids)
    finally: M.row_of = keep
    line = [q for W in s.R["words"].values() for q in W["fit"] + W["choose"]]; named = {r["q"] for r in s.R["review"]}; held = {s.D.rows[i]["q"] for i in s.D.out}
    for q in line: assert q in asked, "never asked: " + q; assert truth[q] or q in named or q in held, (seed, "wrong and unnamed: " + q)
    for q in named: assert not truth[q], "named though right"
    assert not set(left) & set(asked) and (not drops or left), (seed, "asked though it left", left)
    # straight into the repair: the very next thing after a lesson question heard wrong is its own repair. One exception, on purpose: once an idea has had
    # every miss of a lesson question goes into its repair before the next question is asked
    tried = {i: set() for i in ids}; front = []; seen = set()
    for n, (k, a, q) in enumerate(log):
        i = q.split()[1] if q else None
        if k == "tiny" and a == "lesson" and q.startswith(("Lesson", "New")): tried[i].add(q)
        if k == "heard" and a is False and q.startswith(("Lesson", "New")) and q not in seen:
            nxt = next(((k2, q2) for k2, _, q2 in log[n + 1:] if k2 in ("heard", "tiny")), None); assert nxt == ("tiny", q), (seed, q, nxt); front.append(q)
        if k == "heard": seen.add(q)
    # a repair always follows the latest hearing of that question, and that hearing was wrong
    last = {}
    for k, a, q in log:
        if k == "heard": last[q] = a
        if k == "tiny" and q in last: assert last[q] is False, (seed, "repaired though right", q)
    return len(named), sum(k == "tiny" for k, *_ in log)

n = 0
for seed in range(400):
    for p in ((.95, .3, .1), (.5, .3, .3), (.1, .2, .5), (0, 0, 0), (1, 0, 1), (1, 1, 0)): a, b = lesson(seed, *p); n += 1
a, b = lesson(1, 0, 0, 0, 0); assert a == 45 and b < 100, (a, b)   # nothing can be learned: all 36 questions and the shorter ones asked are named, and it still ends
for seed in range(100): lesson(seed, .5, .3, .3, drops=True); lesson(seed, .5, .3, .3, drops=True, fixing="grouped")
for seed in range(200): lesson(seed, .5, .3, .3, fixing="grouped"); lesson(seed, .1, .2, .5, fixing="grouped")
keep, ONE.IDEA_TIME = ONE.IDEA_TIME, -1   # every idea is past its time: Strategic still fixes each miss by itself, where it is met
for seed in range(100): lesson(seed, .5, .3, .3)
ONE.IDEA_TIME = keep
a, b = lesson(1, 1, 1, 0); assert (a, b) == (0, 0)
print(f"all good: {n} made-up lessons, no question left wrong and unnamed")
