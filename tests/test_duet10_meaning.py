"""Duet Trainer v10: grading by meaning. The key only approves, one reader reads the rest, and what nobody read is no miss. Made-up learner, no model, no keys."""
import os, runpy, sys, types, io, contextlib, re
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
with contextlib.redirect_stdout(io.StringIO()): H = types.SimpleNamespace(**runpy.run_path(os.path.join(os.path.dirname(os.path.abspath(__file__)), "test_duet10_hard_cases.py")))
from art_server.duet_trainer_v10 import method as M, agents as A, reading as RD
NS, idea, back = H.NS, H.idea, H.back
M.row_of = lambda L, r, tg, **k: dict(r, tg=list(tg))
class Reader:
    """`says` maps a reply to what the grader returns for it; a list is used up in turn. `raw` replaces a whole answer."""
    available, called, own = True, "grader", None
    def __init__(s, says=None, raw=None, used=0): s.says, s.raw, s.seen, s.counter = says or {}, list(raw or []), [], NS(limit=20, used=used)
    def read(s, task, prompt=None):
        s.counter.used += 1; s.seen.append([x["reply"] for x in task["replies"]])
        if s.raw:
            o = s.raw.pop(0)
            if isinstance(o, Exception): raise o
            if o is not None: return o
        out = []
        for x in task["replies"]:
            v = s.says.get(x["reply"], {}); v = (v.pop(0) if v else {}) if isinstance(v, list) else v
            out.append(dict(dict(n=x["n"], verdict="wrong", why="a different thing", first_false="", corrected="", clearer=""), **v))
        return dict(replies=out)
def make(mind, reader, qs, names=("precipitation",), **ag):
    s = H.chapter(mind, [idea(n[0], n) for n in names], {n[0]: (list(qs) if n == names[0] else [], []) for n in names}, reader, **ag); s.L.tok.encode = lambda t, **k: H.num(t); return s
def ask(s, q, **k): return s.judge(s.D.ask([s.item("p", q)]), **k)[0]
def edits(mind, order):
    def tiny(D, rows, choose=(), hold=(), **k):
        q = rows[0]["q"]; order.append((q, back(rows[0]["tg"]))); mind[q] = back(rows[0]["tg"]); return dict(ok=True, block=5, weights=8, right=1, broke=[], seconds=1, trial=[dict(block=5, nudge=1, right=1, of=1, low=1)], history=[], new_wordings=0, new_wordings_of=0, held=0)
    return tiny

# 1. the same words are right for one question and not for another, and no reply is read twice
r = Reader({"rain": [dict(verdict="fair", why="true for this question", clearer="What one word covers rain and snow?"), dict(verdict="wrong", why="only one kind")]}); s = make({"What falls from clouds?": "rain", "What covers rain and snow?": "rain"}, r, ["What falls from clouds?"])
a, b = ask(s, "What falls from clouds?"), ask(s, "What covers rain and snow?"); assert a["hit"] and a["fair"] and not b["hit"] and not b.get("open") and b["why"] == "only one kind", (a, b)
n = r.counter.used; assert ask(s, "What falls from clouds?")["hit"] and not ask(s, "What covers rain and snow?")["hit"] and r.counter.used == n
print("1. “rain” is fair for one question and wrong for another, each read once")
# 2. a fair answer is held as the everyday answer it is, never as proof of the name, and three at most for an idea
s.hold([a]); row = s.D.rows[-1]; assert row["forms"] == ["rain"] and row["cid"] == "everyday" and row["q"] == a["q"], row
for i in range(5): s.hold([dict(a, q=f"Fair {i}?")])
assert sum(x["cid"] == "everyday" for x in s.D.rows) == 3 and s.D.held(0, H.say("rain")) and not s.D.held(0, H.say("snow"))
print("2. a fair answer is held as an everyday answer, a few for each idea")
# 3. answers that come back out of shape: only what can be used is used, and the rest is “not graded yet”, never a miss
for raw in (dict(replies=[dict(n=9, verdict="right")]), dict(replies=[dict(n=0, verdict="maybe")]), dict(replies=["x", None, dict(verdict="right")]), dict(replies=None), dict(), [], A.R.RoleError("down"), dict(replies=[dict(n=True, verdict="right")])):
    s = make({"Q one?": "falling water"}, r := Reader(raw=[raw]), ["Q one?"]); x = ask(s, "Q one?"); assert x["open"] and not x["hit"] and x["why"] == "not graded yet" and r.counter.used == 1, (raw, x)
print("3. a reply that can't be read stays “not graded yet”")
# 4. no calls left: an answer without the exact name is repaired to it, so the lesson can go on to the end. With calls left again it is read as before
order = []; mind = {"Q one?": "water that falls"}; s = make(mind, r := Reader({"water that falls": dict(verdict="right", why="same meaning")}, used=20), ["Q one?"]); M.tiny_edit = edits(mind, order); s.one_by_one(["p"])
assert order == [("Q one?", "precipitation")] and not s.R["review"] and s.B.d["rows"][0]["state"] == "fixed" and r.counter.used == 20 and s.B.d["rows"][0]["wrong"] == "water that falls", (order, s.R["review"], s.B.d["rows"])
order = []; mind = {"Q one?": "water that falls"}; s = make(mind, r := Reader({"water that falls": dict(verdict="right", why="same meaning")}, used=2), ["Q one?"]); M.tiny_edit = edits(mind, order); s.one_by_one(["p"]); assert not order and s.B.d["rows"][0]["state"] == "right", (order, s.B.d["rows"])
print("4. with no calls left an answer without the exact name is repaired to it, and with calls left it is read")
# 5. no grader at all: the answer key decides, and nothing waits for ever
off = NS(available=False, down=False, called="agent", counter=NS(limit=20, used=0)); s = make({"Q one?": "falling water"}, off, ["Q one?"]); x = ask(s, "Q one?"); assert not x["hit"] and not x.get("open")
print("5. without a grader the answer key decides")
# 6. a longer answer: everything before its first false word is kept, and the corrected reply is read before it is taught
q = "Explain how frost forms on a window."; drift = "Frost forms when vapor in the air melts into tiny drops on the cold glass"; good = "Frost forms when vapor in the air turns straight into ice on the cold glass"
def run(says, raw=None, q=q, first=drift):
    order = []; mind = {q: first}; s = make(mind, r := Reader(says, raw), [q]); M.tiny_edit = edits(mind, order); s.one_by_one(["p"]); return s, r, order
s, r, order = run({drift: dict(verdict="part", why="vapor doesn't melt", first_false="melts into", corrected=good), good: dict(verdict="right", why="true")}); assert order == [(q, good)] and not s.R["review"] and r.counter.used == 2, (order, r.seen)
P = s.R["plans"][q]; assert P["whole"] and P["false"] == "melts into" and P["by"] == "the grader", P
# the corrected reply is wrong further on: that spot is corrected the same way
half = "Frost forms when vapor in the air turns straight into rocks on the cold glass"
s, r, order = run({drift: dict(verdict="part", why="no melting", first_false="melts", corrected=half), half: dict(verdict="part", why="not rocks", first_false="rocks", corrected=good), good: dict(verdict="right", why="true")}); assert order == [(q, good)] and r.counter.used == 3, (order, r.seen)
# a quoted word that isn't there, or is there twice: asked for once more, never guessed
for bad in ("boils away", "the"):
    s, r, order = run({drift.replace("in the air", "in the air"): [dict(verdict="part", why="x", first_false=bad, corrected=good), dict(verdict="part", why="x", first_false="melts into", corrected=good)], good: dict(verdict="right", why="true")}); assert order == [(q, good)] and r.counter.used == 2, (bad, order, r.seen)
    s, r, order = run({drift: dict(verdict="part", why="x", first_false=bad, corrected=good)}); assert order and order[0][1] != good and r.counter.used >= 2, (bad, order, r.seen)   # twice no use: the plain right answer is taught
print("6. a longer answer is fixed from its first false word, and read again before it is taught")
assert M.found("the cat and the dog", "the") is None and M.found("the cat and the dog", "the dog") == 12 and M.found("scatter", "cat") is None and M.found("", "") is None
# 7. one call reads the replies of the questions still to come
qs = [f"Question number {w}?" for w in "one two three four five".split()]; mind = {x: f"water falling {i}" for i, x in enumerate(qs)}; s = make(mind, r := Reader({f"water falling {i}": dict(verdict="right", why="same meaning") for i in range(5)}), qs); s.one_by_one(["p"]); assert r.counter.used == 1 and not s.R["review"], r.seen
print("7. one call reads the answers of a whole pass")
# 8. an old answer said in other words: read before it is called broken
s = make({"Old?": "whale"}, r := Reader({"a big whale-like animal": dict(verdict="right", why="same animal"), "a shark": dict(verdict="wrong", why="a shark")}), [], ("precipitation", "whale")); s.D.protect(s.D.ask([s.item("w", "Old?")])); s.D.heard = {0: H.say("a big whale-like animal")}; s.D.out = {0}; s.readall(); assert not s.D.out
s.D.heard = {0: H.say("a shark")}; s.D.out = {0}; s.readall(); assert s.D.out == {0}
print("8. an old answer in other words is read before it counts as broken")
print("all good")
