"""Duet Trainer v11: the six cases the reviewer asked to force, each on a small made-up copy. No model, no keys. python tests/test_duet11_hard_cases.py"""
import contextlib, json, os, sys, tempfile, types
os.environ["ART_DATA_DIR"] = tempfile.mkdtemp()   # the site makes its folders there, not here
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import torch
from art_server.duet_trainer_v11 import chapter as C, method as M, agents as A, board as BO
NS, null = types.SimpleNamespace, lambda *a, **k: contextlib.nullcontext()
WORDS = {}   # the made-up learner's words, one number each
num = lambda t: [WORDS.setdefault(w, len(WORDS) + 1) for w in t.split()]; back = lambda ts, **k: " ".join(next((w for w, i in WORDS.items() if i == t), "") for t in ts)
say = lambda t: dict(text=t, tokens=num(t), stop=True)
idea = lambda i, name, *rivals: dict(id=i, term=name, forms=[name], rivals=list(rivals), statements=[f"A fact about {name}."] * 3, practice=[], teach=[], lessons=[], sealed=[], meaning=f"what {name} means")

class Grader:
    """Reads replies like the agent does: `false` holds the ones whose explanation is wrong."""
    available, called = True, "grader"
    def __init__(s, *false, limit=20): s.false, s.counter, s.seen = false, NS(limit=limit, used=0), []
    own = None
    def read(s, task, prompt=None):
        s.counter.used += 1; s.seen.append([x["reply"] for x in task["replies"]]); ok = lambda x: x["reply"] not in s.false and any(a in x["reply"] for a in x["accepted"])
        return dict(replies=[dict(n=x["n"], verdict="right" if ok(x) else "wrong", why="" if ok(x) else "the explanation is wrong", first_false="", corrected="", clearer="") for x in task["replies"]])

def desk(mind):
    """A desk without a model: `mind` is what the learner says to each question now."""
    class D:
        def __init__(d): d.rows, d.out, d.last, d.heard, d.near, d.deadline, d.limited, d.verdicts, d.spare, d.C = [], set(), (5, None), {}, None, None, False, {}, None, {}; d.asked = []; d.voice = NS(asking=null, verdict=lambda r: None); d.fast = null; d.family, d.trial, d.old = [0], [0], NS(rows=d.rows)
        team, together = None, lambda d, *a, **k: None
        guarded = property(lambda d: [i for i, r in enumerate(d.rows) if not r["quiet"]])
        now = property(lambda d: [1. if mind.get(r["q"]) == back(r["tokens"]) else -1. for r in d.rows])
        def ask(d, items, how="lesson", **k): d.asked += [x["q"] for x in items]; return [dict(x, **say(mind.get(x["q"], "wrong")), **M.score(say(mind.get(x["q"], "wrong")), x)) for x in items]
        def quiet(d, items): return [dict(x, **say(mind.get(x["q"], "wrong")), **M.score(say(mind.get(x["q"], "wrong")), x)) for x in items]
        def protect(d, rows):
            for r in rows:
                assert r["hit"]; i = next((i for i in d.guarded if d.rows[i]["q"] == r["q"]), None)
                if i is None: d.rows.append(dict(r, tg=r["tokens"], quiet=False))
                else: d.rows[i].update(text=r["text"], tokens=r["tokens"], tg=r["tokens"]); d.out.discard(i)
        def _really(d, ch): d.heard.update({i: say(mind.get(d.rows[i]["q"], "wrong")) for i in ch}); return [i for i in ch if not d.held(i, d.heard[i])]
        held = M.Desk.held
        def tick(d, *_): pass
        first = tick
        def work(d, *_): pass
        show = settle_in = note = log = tick
    d = D(); d.L = NS(tok=NS(decode=back)); return d

def chapter(mind, ideas, words, grader=None, folder=None, **ag):
    folder = folder or tempfile.mkdtemp(); d = desk(mind); d.L = NS(tok=NS(decode=back), stops=[], store_dtype=torch.float32, dp=lambda b: NS(weight=torch.zeros(1)), target_ids=lambda k, t: num(t), folder="", reply_many=lambda qs, **k: [say("no idea") for _ in qs])
    d.board = BO.Board(os.path.join(folder, "live.json"), d.L); off = NS(available=False, counter=NS(limit=20, used=0), called="agent")
    s = C.Chapter(d, dict(title="T", concepts=ideas), 1, dict(rounds=3, exam_questions=4, family_weights=10, step_minutes=5, reading_level="second grade", way="one", threads=0, short_lesson=True, shot=False), folder, dict(teacher=off, reviewer=off, examiner=off, grader=grader or off, **{}) | ag, lambda *a, **k: None, lambda **k: None)
    s.checkpoint = lambda *a: (s.B.saved(1), s.save())
    if not s.R["words"]: s.R["words"] = {i: dict(fit=list(f), choose=list(c), old=[], spare=[]) for i, (f, c) in words.items()}; s.R["round"] = 1; s.R["stage"] = "teach"
    s.pull = lambda *a: False; s.adjust = lambda part, *_: False; s.events = lambda: [json.loads(x) for x in open(os.path.join(folder, "events.jsonl"))]; s.folder = folder; return s

def edits(mind, plan, order):
    """Stands in for the tiny edit: plan[question] says what the learner says after it: {question: words}, or None when no edit works."""
    def tiny(D, rows, choose=(), hold=(), **k):
        q = rows[0]["q"]; order.append((q, k.get("old", False))); new = plan(q)
        if new is None: return dict(ok=False, trial=[dict(block=5, nudge=0, right=0, of=1, low=0)], seconds=1, broke=[], right=0, weights=0)
        mind.update(new); broke = D._really([i for i in D.guarded if D.rows[i]["q"] in new and D.rows[i]["q"] != q])
        return dict(ok=True, block=5, weights=8, right=len(rows), broke=broke, seconds=1, trial=[dict(block=5, nudge=1, right=1, of=1, low=1)], history=[], new_wordings=0, new_wordings_of=0, held=0)
    return tiny
keep_row, keep_tiny = M.row_of, M.tiny_edit; M.row_of = lambda L, r, tg, **k: dict(r, tg=list(tg))

# 1. a fix that breaks an old answer is kept, and the old answer opens as the next box
mind = {"Old?": "whale", "New?": "wrong"}; order = []; s = chapter(mind, [idea("a", "apple"), idea("w", "whale")], dict(a=(["New?"], []), w=([], [])))
s.D.protect(s.D.ask([s.item("w", "Old?")])); M.tiny_edit = edits(mind, lambda q: {"New?": "apple", "Old?": "shark"} if q == "New?" else {"Old?": "whale"}, order); s.one_by_one(["a"])
assert order == [("New?", False), ("Old?", True)] and mind == {"Old?": "whale", "New?": "apple"} and not s.D.out and not s.R["review"], (order, mind)
box = [e["repair"] for e in s.events() if e["kind"] == "repair opened"]; assert [(b["why"], b["depth"], b.get("parent_q")) for b in box] == [("missed", 0, None), ("old answer", 1, "New?")], box
print("1. kept with a broken old answer, which opened as the next box and came back")

# 1a. the adjustment comes first, holds the new answer, and is counted on the card of the fix that moved it
mind = {"Old?": "whale", "New?": "wrong"}; order = []; s = chapter(mind, [idea("a", "apple"), idea("w", "whale")], dict(a=(["New?"], []), w=([], []))); del s.adjust; got = []
def adj(D, ids, hold=(), **k): got.append(([D.rows[i]["q"] for i in ids], [h["q"] for h in hold])); mind["Old?"] = "whale"; D.out = set(); return dict(ok=True, block=5, weights=8, seconds=1, history=[], broke=[])
keep_adjust, M.adjust = M.adjust, adj; s.D.protect(s.D.ask([s.item("w", "Old?")])); M.tiny_edit = edits(mind, lambda q: {"New?": "apple", "Old?": "shark"}, order); s.one_by_one(["a"]); M.adjust = keep_adjust
assert order == [("New?", False)] and [g[0] for g in got] == [["Old?"]] and "New?" in got[0][1] and mind == {"Old?": "whale", "New?": "apple"} and not s.D.out, (order, got)
card = next(e["repair"] for e in reversed(s.events()) if (e.get("repair") or {}).get("q") == "New?" and "adjusted" in e["repair"]); assert card["adjusted"] == [1, 8], card
print("1a. a moved old answer is adjusted next with 8 weights, and the card of its fix says so")

# 1b. the same rule inside the edit itself: the smallest edit that is right stays, and names the old answers it moved, never more than 15
class Tiny:
    def __init__(t, D, rows, b, bank=None): t.D, t.p = D, NS(weight=D.w); t.snap = D.w.clone(); t.fit = NS(leads=lambda b: [1.])
    def solve(t, size, hold, relin=0, **more): t.D.size = size; t.D.w.data = t.snap + size; return [1.]
    def undo(t): t.D.w.data = t.snap.clone()
    def _hold(t, rows): return NS(leads=lambda b, exact=False: [1.])
def edit(broken, old=False, n=20, firm=None):
    d = desk({}); d.rows = [dict(q=f"r{i}", quiet=False) for i in range(n)]; d.w = torch.nn.Parameter(torch.zeros(3)); d.w.requires_grad_(False); d.L = NS(nb=24, dp=lambda b: NS(weight=d.w), tok=NS(decode=back), stops=[]); d.trial = [5]; d.said = lambda row: "not yet"
    d.risky = lambda: ([], None); d.slips = lambda b: broken(d.size)[:3]; d.broken = lambda b: (broken(d.size), []); r = keep_tiny(d, [dict(q="x", tg=[])], blocks=[5], old=old, **(dict(firm=firm) if firm is not None else {})); return r, d
type(desk({})).now = None
old = (M.Tiny, M.Bank); M.Tiny, M.Bank = Tiny, lambda *a, **k: None
_now = [1.] * 20
def run(*a, **k): return edit(*a, **k)
r, d = run(lambda size: [1]); assert r["ok"] and r["broke"] == [1] and float(d.w[0]) > 0, r            # one stubborn old answer at every size: kept, and named
r, d = run(lambda size: [1, 2] if size < 100 else [3]); assert r["ok"] and r["broke"] == [1, 2] and float(d.w[0]) < 100, r   # a bigger edit that moves fewer is not looked for
r, d = run(lambda size: [1] if size < 100 else []); assert r["ok"] and r["broke"] == [1] and float(d.w[0]) < 100, r   # nor is a bigger one that moves none
r, d = run(lambda size: list(range(16)) if size < 100 else [4]); assert r["ok"] and r["broke"] == [4], r   # too many moved: a gentler edit is looked for
r, d = run(lambda size: list(range(16))); assert not r["ok"] and float(d.w.sum()) == 0, r                    # 16 is too many: put back
r, d = run(lambda size: [1], old=True); assert not r["ok"] and float(d.w.sum()) == 0, r                      # one old answer for another gains nothing
r, d = run(lambda size: [1, 2], old=True, firm=()); assert r["ok"] and r["broke"] == [1, 2] and float(d.w[0]) < 100, r   # it brings an old answer back and moves two others: the small edit is kept, and those come next
r, d = run(lambda size: [1, 2], old=True, firm={2}); assert not r["ok"] and float(d.w.sum()) == 0, r        # never at the cost of one that was brought back already
r, d = run(lambda size: list(range(9)), old=True, firm=()); assert not r["ok"] and float(d.w.sum()) == 0, r  # nine for one is no gain
r, d = run(lambda size: list(range(5)), old=True, firm=()); assert r["ok"] and len(r["broke"]) == 5, r       # five: only once nothing smaller moves fewer
M.Tiny, M.Bank = old
print("1b. inside one edit: the smallest that is right is kept with what it moved, never over 15")
# 1c. what moved is adjusted next, from 8 weights up, with the new answer held. It is kept only when the moved one is right and nothing else moves
def adjusted(need, moves, n=20, far=None, **more):
    """`need`: weights the moved answer takes. `moves`: what else changes at a size, until it is held."""
    d = desk({}); d.rows = [dict(q=f"r{i}", quiet=False) for i in range(n)]; d.w = torch.nn.Parameter(torch.zeros(4096)); d.w.requires_grad_(False); d.L = NS(nb=24, dp=lambda b: NS(weight=d.w)); d.trial = [5, 6]; d.last = (5, d.w.clone()); d.out = {1}
    d.held = []; d.settle_in = lambda b: None; d.work = d.tick = lambda *a, **k: None; d.size = 0
    class T(Tiny):
        def __init__(t, D, rows, b, top=None): t.D, t.p, t.snap = D, NS(weight=D.w), D.w.clone()
        def solve(t, size, hold, relin=0, **k): t.D.size = size; t.D.held = list(hold); t.D.w.data = t.snap.clone(); t.D.w.data[:size] += 1; return [1. if size >= need else -1.]
        def undo(t): t.D.w.data = t.snap.clone(); t.D.size = 0
        def reaches(t, sizes): return {k: 1. if far is None or k >= far else -1. for k in sizes}
        def cut(t, hold=(), see=lambda n: None): see(need); t.D.size = need; t.D.w.data = t.snap.clone(); t.D.w.data[:need] += 1
    other = lambda: [i for i in moves(d.size) if all(d.rows[i] is not h for h in d.held)]; d.slips = lambda b: other(); d.broken = lambda b=0: (other(), []); new = dict(q="new"); M.Tiny = T; r = M.adjust(d, [1], [new], **more); assert new in d.held or more or not r["ok"]; return r, d
r, d = adjusted(8, lambda size: []); assert r["ok"] and r["weights"] == 8 and not d.out and int((d.w != 0).sum()) == 8, r
r, d = adjusted(20, lambda size: []); assert r["ok"] and r["weights"] == 20 and [h[1] for h in r["history"]] == [8, 32], r   # 32 works, and weights are taken away down to the 20 it needs
r, d = adjusted(100, lambda size: [], far=64); assert r["ok"] and r["weights"] == 100 and [h[3] for h in r["history"]] == ["out of reach", "out of reach", 0], r   # sizes that could never get there are passed over
r, d = adjusted(20, lambda size: [7] if size == 20 else []); assert r["ok"] and r["weights"] == 20 and d.rows[7] in d.held, r   # the smaller one moves another: that one is held too
r, d = adjusted(8, lambda size: [], clock=1e-9); assert not r["ok"] and r["history"] == [(5, "clock")] and d.out == {1} and not bool(d.w.any()), r   # out of time: put back
r, d = adjusted(8, lambda size: [7]); assert r["ok"] and r["weights"] == 8 and d.rows[7] in d.held and [h[3] for h in r["history"]] == [1, 0], r   # it would move another one: that one is held, at the same size
r, d = adjusted(9999, lambda size: []); assert not r["ok"] and d.out == {1} and not bool(d.w.any()), r   # no size does it: put back, and it still waits
r, d = adjusted(8, lambda size: [], firm=()); assert r["ok"] and r["weights"] == 8 and r["broke"] == [] and not d.out, r   # clean: nothing changes with the new rule
r, d = adjusted(8, lambda size: [7], firm=()); assert r["ok"] and r["weights"] == 8 and r["broke"] == [] and d.rows[7] in d.held, r   # held once and it fits: clean
M.Tiny = old[0]
print("1c. what an edit moved is adjusted next, from 8 weights up, and nothing else moves")

# 1d. the order of work: each moved answer comes back once, what that moves comes next, and no failed try is made twice
def mended(moves, stuck=(), quick=True, start=(0,)):
    """`moves`: what bringing one answer back moves. `stuck`: answers no edit brings back."""
    s = chapter({}, [idea("a", "apple")], dict(a=([], []))); D = s.D = NS(); D.rows = [dict(q=f"old {i}", term=f"t{i}", tg=[]) for i in range(9)]; D.guarded = list(range(9)); D.out = set(start); D.last = (5, None); log = []; s.taught_n = 1
    s.recheck = lambda: set(D.out); s.meant = s.checkpoint = s.tally = lambda *a: None; s.beside = lambda part: []; s.adjust = lambda *a, **k: False; s.pull = lambda *a: False; s.log = lambda *a: None
    def tiny(rows, hold=(), kind="", names="", ids=(), firm=(), **k):
        log.append(list(ids))
        if set(ids) & set(stuck): return False
        new = {m for i in ids for m in moves.get(i, ())}
        if new & set(firm): return False
        D.out = D.out - set(ids) | new; return True
    s.tiny = tiny; C.Chapter.mend(s, quick=quick); return log, D.out
log, out = mended({0: (1, 2), 1: (3,)}); assert log == [[0], [1, 2], [3]] and not out, (log, out)      # 0 comes back and moves 1 and 2, those come next, then 3
log, out = mended({0: (1,), 1: (0,)}); assert log == [[0], [1]] and out == {1}, (log, out)             # it never goes round in circles
log, out = mended({}, stuck=(0,)); assert log == [[0]] and out == {0}, (log, out)                      # the same failed try is not made again
log, out = mended({}, stuck=(0,), start=(0, 1, 2)); assert log[0] == [0, 1, 2] and [0] in log and log.count([0]) == 1 and out == {0}, (log, out)   # together it won't go, so each gets its own
# 1d2. an old answer whose own try used up its whole time waits for the next round, and the others go on
s = chapter({}, [idea("a", "apple")], dict(a=([], []))); D = s.D = NS(); D.rows = [dict(q=f"old {i}", term=f"t{i}", tg=[]) for i in range(3)]; D.guarded = [0, 1, 2]; D.out = {0, 1}; D.last = (5, None); log = []; s.taught_n = 1; s.R["round"] = 1; said = []
s.recheck = lambda: set(D.out); s.meant = s.checkpoint = s.tally = lambda *a: None; s.beside = lambda part: []; s.log = said.append
def way(name):
    def go(part, *a, **k):
        ids = k.get("ids") or ([part] if isinstance(part, int) else list(part)); log.append((name, ids)); s.late = 0 in ids
        if s.late: return False
        D.out -= set(ids); return True
    return go
s.adjust, s.pull, s.tiny = way("adjust"), way("pull"), way("tiny"); C.Chapter.mend(s, limit=6)
assert log == [("adjust", [0, 1]), ("adjust", [0]), ("adjust", [1])] and D.out == {0} and s.timed_out == {0} and any("waits for the next round" in x for x in said), (log, D.out)   # together its minutes are not held against it, alone they are: no second way is tried now
log.clear(); s.taught_n = 2; C.Chapter.mend(s); assert log == [] and D.out == {0}, log          # another answer taught in the same round doesn't start it all again
s.R["round"] = 2; C.Chapter.mend(s); assert log == [("adjust", [0])] and s.timed_out == {0}, log   # the next round gives it one more
print("1d. each moved answer comes back once, what that moves comes next, and no failed try is made twice")

# 2. two edit tries miss, so shorter questions come: a missed one is repaired, and only an unseen one that comes right by itself leads back up to the question
short = lambda *qs: NS(available=True, called="teacher", counter=NS(limit=20, used=0), call=lambda *a, **k: dict(ideas=[dict(id="a", short=[dict(question=q, answers=["apple"]) for q in qs])]))
mind = {"Third short one, what is it?": "apple"}; order = []; s = chapter(mind, [idea("a", "apple")], dict(a=(["Hard one?"], [])), teacher=short("Which red fruit is it?", "Name the red fruit.", "Third short one, what is it?", "Never needed, what is it?"))
s.answers = lambda c, r: [num("apple"), num("an apple")]; ready = lambda: mind.get("Name the red fruit.") == "apple"
M.tiny_edit = edits(mind, lambda q: {q: "apple"} if q != "Hard one?" or ready() else None, order); s.one_by_one(["a"])
assert [q for q, _ in order] == ["Hard one?", "Hard one?", "Which red fruit is it?", "Name the red fruit.", "Hard one?"] and mind["Hard one?"] == "apple" and not s.R["review"], order
assert "Never needed, what is it?" not in s.D.asked and s.D.asked.index("Third short one, what is it?") > s.D.asked.index("Name the red fruit."), s.D.asked
box = [e["repair"] for e in s.events() if e["kind"] == "repair opened"]; assert [b["parent_q"] for b in box if b.get("why") == "simpler step"] == ["Hard one?"] * 2, box
print("2. two tries, then shorter questions until an unseen one is right, then back up to the question")
# 2b. an edit that failed is never searched for again on the same weights
order = []; mind = {}; s = chapter(mind, [idea("a", "apple")], dict(a=(["Hard one?"], []))); s.answers = lambda c, r: [num("apple"), num("an apple")]; M.tiny_edit = edits(mind, lambda q: None, order)
r = s.ask1("a", "Hard one?"); assert not s.single("a", r) and not s.single("a", r) and len(order) == 2, order
s.edits += 1; s.single("a", r); assert len(order) == 4, order
print("2b. the same search never runs twice on the same weights")

# 3. a group lesson with one broken old answer: its own push; when no push can bring it back, only it is left out
def family(low):
    d = desk({}); d.rows = [dict(q=f"o{i}", quiet=False) for i in range(6)]; d.old = NS(rows=d.rows); d.w = torch.nn.Parameter(torch.zeros(3), requires_grad=False); d.L = NS(nb=24, dp=lambda b: NS(weight=d.w), round_w=lambda w: w); d.scale = 1.; d.broken = lambda b: ([], []); said = []; d.log = said.append; got = {}
    type(d).now = [1.] * 6
    def solve(D, fit, first, *a): got["taught"] = [r["q"] for r in fit.rows]; return {0: torch.ones(3)}, {}
    def push(D, fit, held, idea, z, sites, first_k): got["idea"] = idea; got["z"] = z[0].flatten().tolist(); return {0: torch.ones(3)}
    keep = M.Bank, M.find_push, M.write_push, M.solve_outcome, M.gradual
    M.Bank = lambda L, f, rows, *a, **k: NS(rows=rows, leads=lambda: [1.] * len(rows)); M.find_push = lambda D, fit, idea, n, sites: ({0: torch.arange(float(n))[:, None]}, low, 1); M.write_push, M.solve_outcome, M.gradual = push, solve, lambda *a: None
    try: return M.family_lesson(d, [dict(q=q) for q in ("a1", "a2", "b1", "b2", "old")], [0, 0, 1, 1, 2], ["a", "b", "old"], [], taught=4), got
    finally: M.Bank, M.find_push, M.write_push, M.solve_outcome, M.gradual = keep
r, got = family([1., 1., 1.]); assert r["ok"] and got["taught"] == ["a1", "a2", "b1", "b2", "old"] and got["idea"] == [0, 0, 1, 1, 2]
r, got = family([1., 1., -1.]); assert r["ok"] and r["taught_right"] == 4 and got["taught"] == ["a1", "a2", "b1", "b2"] and got["idea"] == [0, 0, 1, 1] and got["z"] == [0., 1.], (r, got)
r, got = family([1., -1., 1.]); assert not r["ok"], r
seen = {}; mind = {"Old?": "shark"}; s = chapter(mind, [idea("a", "apple"), idea("b", "bread"), idea("w", "whale")], dict(a=(["A1?"], []), b=(["B1?"], []), w=([], []))); s.D.protect([dict(s.item("w", "Old?"), **say("whale"), hit=True)]); s.D.out = {0}
M.tiny_edit = edits(mind, lambda q: None, []); keep = M.family_lesson; M.family_lesson = lambda D, items, idea, names, *a, **k: seen.update(q=[x["q"] for x in items], idea=idea, names=names, taught=k.get("taught")) or dict(ok=False, why="test", seconds=0); s.lesson(["a", "b"], []); M.family_lesson = keep
assert seen == dict(q=["A1?", "B1?", "Old?"], idea=[0, 1, 2], names=["apple", "bread", "whale"], taught=2), seen
print("3. the broken old answer had its own push, and never sank the lesson")

# 4. a false explanation first heard in the last look before the exam: read before it counts, repaired, never kept as right
false = "apple a kind of blue fish that swims far"; mind = {"One?": "apple", "Two?": "apple"}; order = []; g = Grader(false); s = chapter(mind, [idea("a", "apple")], dict(a=(["One?", "Two?"], [])), g); look = s.listed
def listed(cids): mind["Two?"] = false; return look(cids)
s.listed = listed; M.tiny_edit = edits(mind, lambda q: {"Two?": "apple"}, order); s.one_by_one(["a"])
assert order == [("Two?", False)] and mind["Two?"] == "apple" and not s.R["review"] and not s.unread and any(false in x for x in g.seen), (order, mind, s.R["review"])
assert all(back(s.D.rows[i]["tokens"]) != false for i in s.D.guarded)
mind = {"One?": "apple", "Two?": false}; order = []; s = chapter(mind, [idea("a", "apple")], dict(a=(["One?", "Two?"], [])), Grader(false)); M.tiny_edit = edits(mind, lambda q: None, order); s.one_by_one(["a"])   # and when nothing repairs it
assert [x["q"] for x in s.R["review"]] == ["Two?"] and all(s.D.rows[i]["q"] != "Two?" for i in s.D.guarded), s.R["review"]
print("4. a false explanation was read, repaired, and never kept; unrepaired, it is named")

# 5. Stop with replies nobody has read yet: they are still waiting after Carry on, and then get read
mind = {"One?": false, "Two?": "apple"}; s = chapter(mind, [idea("a", "apple")], dict(a=(["One?", "Two?"], [])), Grader(limit=0)); r = s.judge(s.D.ask([s.item("a", "One?")])); assert r[0]["hit"] and [x["q"] for x in s.unread] == ["One?"]; s.save()
s2 = chapter(mind, [idea("a", "apple")], {}, Grader(false), folder=s.folder); assert [x["q"] for x in s2.unread] == ["One?"]; bad = s2.readall(); assert [x["q"] for x in bad] == ["One?"] and not s2.unread and not s2.D.guarded, bad
s3 = chapter(mind, [idea("a", "apple")], {}, Grader(false, limit=14), folder=tempfile.mkdtemp()); s3.ag["grader"].counter.used = 7; s3.R["unread"] = [dict(r[0])]; assert not s3.readall() and [x["q"] for x in s3.unread] == ["One?"]   # no call to spare: it keeps waiting, by name
print("5. unread replies survive Stop and Carry on")

# 6. an exam writer that fails: no pass on a few questions, the score is shown, and the question still wrong stays named
def fails(*a, **k): raise A.R.RoleError("down")
def sit(sealed, mind, passed=None, writer=NS(available=True, called="exam writer", counter=NS(limit=20, used=0), call=fails)):
    x = dict(idea("a", "apple"), sealed=sealed); s = chapter(mind, [x], dict(a=(["One?", "Two?"], [])), examiner=writer); s.R.update(todo=["a"], reason=[5, 5, 8], **(dict(passed=passed) if passed else {})); s.recheck = lambda: set(s.D.out); s.reload = lambda rows, n=0: (s.D.ask(rows), [dict(r, hit=False, sure=False, exact=False) for r in s.D.ask(rows[:n])]); return s, s.run_all()
sealed = [[f"Which sealed fruit number {w}?" for w in ("one", "two", "three", "four")]]; apple = lambda n: {q: "apple" for q in ["One?", "Two?"] + sealed[0][:n]}; M.tiny_edit = edits({}, lambda q: None, [])
s, R = sit(sealed, apple(4)); assert R["status"] == "open" and R["new_score"] == "4/4" and "too few" in R["note"], R
s, R = sit(sealed, apple(4), dict(exam=1, score=11, of=12, state=None)); assert R["status"] == "passed" and "passed exam 1 with 11 of 12" in R["note"] and "too few for a full exam" in R["note"] and "too few to call it passed" not in R["note"], R["note"]   # a pass and "too few to call it passed" never stand in one note
s, R = sit([], apple(0)); assert R["status"] == "open" and "no unused exam questions" in R["note"] and not R["exams"], R
# and with enough questions it passes, the one it missed still named
qs = [[f"Sealed {w} about the red fruit?" for w in "alpha bravo delta echo golf hotel india kilo lima mike".split()]]; mind = {q: "apple" for q in qs[0][:9] + ["One?", "Two?"]}; s, R = sit(qs, mind)
assert R["status"] == "passed" and R["new_score"] == "9/10" and [x["q"] for x in R["review"]] == [qs[0][9]], (R["status"], R["new_score"], R["review"])
print("6. a failing exam writer gives a score, never a pass; a passed lesson still names what it missed")
# 7. the writer is asked once for two exams: the second set waits unseen, costs no writer or reviewer, and leaves the grader a call
W = "alpha bravo delta echo golf hotel india kilo lima mike november oscar papa quebec romeo sierra tango uniform victor whiskey xray yankee".split(); asked = []
def writes(task, schema): asked.append(task["ask"]); return dict(ideas=[dict(id="a", questions=[f"Sealed {w} about the red fruit?" for w in W])])
s = chapter({}, [idea("a", "apple")], dict(a=(["One?", "Two?"], [])), examiner=NS(available=True, called="exam writer", counter=NS(limit=20, used=0), call=writes))
assert s.exam_calls() == 3; one = [r["q"] for r in s.exam()]; assert len(one) == 10 and len(json.load(open(s.vault))["a"]) == 12 and "sealed" not in s.R and "22 questions" in asked[0] and s.exam_calls() == 1
s.R["exams"] = [dict(prints=[C.fingerprint(q) for q in one], qs=one, cids=["a"] * 10, hits=[True] * 10)]; gone = json.load(open(s.vault))["a"][0]; s.R["words"]["a"]["fit"].append(gone)
two = [r["q"] for r in s.exam()]; assert len(two) == 10 and len(asked) == 1 and not set(one) & set(two) and gone not in two, two
assert s.exam_calls() == 3   # the bank is short now, so the next one needs the writer and the reviewer again
s.R["exams"][0]["hits"] = [True] * 10; assert s.spare() == 5; s.R["exams"] = []; assert s.spare() == 7
json.dump(dict(a=[f"Sealed {w} about the red fruit?" for w in W[:10]]), open(s.vault, "w")); s.R["words"]["a"]["fit"] = ["One?"]; assert s.exam_calls() == 1; s.R["words"]["a"]["fit"].append("Sealed alpha about the red fruit?"); assert s.exam_calls() == 3   # a copy that was taught no longer counts as written
import art_server.web as WEB, inspect; assert '"work"' in inspect.getsource(WEB)   # the folder it waits in is left out of the download
x = [idea("a", "apple"), idea("b", "bread")]; s = chapter({}, x, dict(a=(["One?"], []), b=(["Two?"], [])), examiner=NS(available=True, called="exam writer", counter=NS(limit=20, used=18), call=writes)); s.ag["grader"].counter.used = 18; n = len(asked)
json.dump(dict(a=[f"Sealed {w} about the red fruit?" for w in W[:7]], b=[f"Sealed {w} about the baked loaf?" for w in W[:4]]), open(s.vault, "w")); assert len(s.exam()) >= 10 and len(asked) == n   # one idea is a question short: the last calls are kept for reading the exam
print("7. one call writes two sealed exams, and a taught wording is never used in the second")
M.row_of, M.tiny_edit = keep_row, keep_tiny; print("all good")
