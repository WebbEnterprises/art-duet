"""Duet Trainer v10: the word is settled before anything is changed, then it is made to stick. Made-up learner, no model, no keys. python tests/test_duet10_word_first.py"""
import os, runpy, sys, types, io, contextlib
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
with contextlib.redirect_stdout(io.StringIO()): H = types.SimpleNamespace(**runpy.run_path(os.path.join(os.path.dirname(os.path.abspath(__file__)), "test_duet10_hard_cases.py")))
from art_server.duet_trainer_v10 import method as M, agents as A
import torch
NS, idea, chapter, say, num, back = H.NS, H.idea, H.chapter, H.say, H.num, H.back
M.row_of = lambda L, r, tg, **k: dict(r, tg=list(tg))
def learner(s): s.L.tok.encode = lambda t, **k: num(t); return s

class Reader:
    """The grader: `replies` says what it answers to each reply it reads, in turn. The one it doesn't know is wrong."""
    available, called, own = True, "grader", None
    def __init__(s, *replies, used=0): s.replies, s.asked, s.counter = list(replies), [], NS(limit=20, used=used)
    def read(s, task, prompt=None):
        s.counter.used += 1; s.asked.append(task); return dict(replies=[dict(dict(n=x["n"], verdict="wrong", why="a different thing", first_false="", corrected="", clearer=""), **(s.replies.pop(0) if s.replies else {})) for x in task["replies"]])

def fixes(mind, order):
    def tiny(D, rows, choose=(), hold=(), **k):
        q = rows[0]["q"]; order.append((q, back(rows[0]["tg"]))); mind[q] = back(rows[0]["tg"])
        return dict(ok=True, block=5, weights=8, right=1, broke=[], seconds=1, trial=[dict(block=5, nudge=1, right=1, of=1, low=1)], history=[], new_wordings=0, new_wordings_of=0, held=0)
    return tiny
def play(mind, reader, *qs, forms=None):
    order = []; s = chapter(mind, [dict(idea("d", "deposition", "freezing"), forms=forms or ["deposition"])], dict(d=(list(qs), [])), reader); learner(s); M.tiny_edit = fixes(mind, order); s.one_by_one(["d"]); return s, order

# 1. a reply that is exactly on the answer key passes without any agent
s, order = play({"One?": "deposition"}, r := Reader(), "One?"); assert not order and not r.asked and s.B.d["rows"][0]["state"] in ("right", "fixed"), (order, s.B.d["rows"])
# 2. right in other words: read once, approved, nothing is changed
s, order = play({"One?": "deposition happens to vapor"}, r := Reader(dict(verdict="right", why="same meaning")), "One?"); assert not order and len(r.asked) == 1, order
print("1, 2. a right word is approved at once, by the answer key or by the reviewer, and nothing is changed")
# 3. fair but vague: asked again in clearer words, and repaired only when that misses too
mind = {"Which process at the window?": "some deposition-like frost", "Which exact word names it?": "deposition"}; s, order = play(mind, r := Reader(dict(verdict="fair", why="an everyday description", clearer="Which exact word names it?")), "Which process at the window?")
assert not order and s.R["words"]["d"]["fit"] == ["Which exact word names it?"] and any(x.get("asked_first") for x in s.B.d["rows"]), (order, s.R["words"], s.B.d["rows"])
mind = {"Which process at the window?": "some deposition-like frost", "Which exact word names it?": "freezing"}; s, order = play(mind, r := Reader(dict(verdict="fair", clearer="Which exact word names it?")), "Which process at the window?"); assert [q for q, _ in order] == ["Which exact word names it?"], order
print("3. a fair answer gets a clearer question, and is repaired only when that misses too")
# 3b. "Phase change" is a wider word: asked again without any agent
mind = {"Vapor turns right into ice. Name the change.": "phase change", "Vapor turns right into ice. Name the change. Give its exact name.": "deposition"}; s, order = play(mind, r := H.NS(available=False, called="agent", counter=NS(limit=20, used=0)), "Vapor turns right into ice. Name the change."); assert not order and s.R["clearer"], order
# 4. the box shows the approved word before the edit, and "fixed" only after the learner says it by itself
seen = []; mind = {"One?": "some deposition-like frost"}; r = Reader(dict()); s = chapter(mind, [idea("d", "deposition", "freezing")], dict(d=(["One?"], [])), r); learner(s)
def looks(D, rows, *a, **k): seen.append([dict(f) for f in s.B.d["deep"]]); return fixes(mind, [])(D, rows)
M.tiny_edit = looks; s.one_by_one(["d"]); f = seen[0][-1]; assert f["ok"]["text"] == "deposition" and not f.get("done") and not f.get("by"), f
kinds = [e["kind"] for e in s.events()]; assert kinds.index("word") < kinds.index("repair closed"), kinds
print("4. the word is approved first, and marked fixed only after it was said with no help")
# 5. wordings put off to the group lesson are counted and named as waiting
s.B.line([dict(q="Two?", term="deposition"), dict(q="Three?", term="deposition")]); [x.update(state="missed") for x in s.B.d["rows"] if x["q"] in ("Two?", "Three?")]; s.B.waiting(["Two?"]); assert [bool(x.get("later")) for x in s.B.d["rows"] if x["q"] in ("Two?", "Three?")] == [True, False]; s.B.waiting(["Two?"], False); assert not any(x.get("later") for x in s.B.d["rows"])
print("5. wordings waiting for the group lesson are counted as waiting")
# 6. a reply that starts right and drifts: everything before the first false word is kept, also when it drifts late
tok = NS(decode=lambda t, **k: "".join(CH[i] for i in t), encode=lambda t, **k: [CH.append(w) or len(CH) - 1 for w in __import__("re").findall(r"\s*\S+", t)]); CH = []; L = NS(tok=tok, stops=[])
for text, false, fixed in ((" Deposition is when a liquid turns into gas.", "a liquid turns into gas", "Deposition is when a gas turns straight into a solid."), (" Deposition turns a gas straight into a solid, and frost is one example made by melting.", "melting", "Deposition turns a gas straight into a solid, and frost is one example made by deposition.")):
    t = tok.encode(text); out = M.mended(L, dict(tokens=t), false, fixed); k = next(i for i, (a, b) in enumerate(zip(t, out)) if a != b); assert tok.decode(out).strip() == fixed and tok.decode(t[:k]).strip() == text.strip()[:text.strip().index(false)].strip(), (tok.decode(out), tok.decode(t[:k]))
assert M.mended(L, dict(tokens=t), "words it never said", "x") is None
print("6. a drifting reply keeps every word before the first false one, early or late")

# 7. the search itself: which blocks are tested, and where it stops
class Tiny:
    """An edit that is right from `need[block]` weights on, and breaks an old answer below `safe[block]`; holding that answer costs the new one."""
    def __init__(t, D, rows, b, bank=None): t.D, t.b, t.p = D, b, NS(weight=D.w[b]); t.snap = D.w[b].clone(); t.fit = NS(leads=lambda b, exact=False: [t.lead])
    def solve(t, size, hold, relin=0, **more): t.D.w[t.b].data = t.snap + size; t.D.size, t.D.at = size, t.b; t.D.used.append((t.b, size, relin)); t.lead = 1. if size >= t.D.need[t.b] and not (hold and size < t.D.safe[t.b]) else -1.; t.now, t.reach = (size, 0), t.lead; return [t.lead]
    def set(t, size, d): t.D.w[t.b].data = t.snap + size; t.D.size, t.D.at = size, t.b
    def cut(t, hold=(), least=8, rivals=2, see=lambda n: None):
        n = t.now[0]
        while n // 2 >= max(least, t.D.need[t.b], t.D.safe[t.b] if hold else 0): n //= 2; see(n)
        t.set(n, 0); t.now = (n, 0); t.D.used.append((t.b, n, "cut")); return []
    def undo(t): t.D.w[t.b].data = t.snap.clone(); t.D.size = 0
    def _hold(t, rows): return NS(leads=lambda b, exact=False: [1. if t.D.size >= t.D.safe[t.b] else -1.])
M.Tiny, M.nudge, M.Bank = Tiny, lambda *a, **k: 1, lambda *a, **k: None
def search(need, safe, won=None, **k):
    d = H.desk({}); d.rows = [dict(q=f"r{i}", quiet=False) for i in range(5)]; d.trial = list(need); d.w = {b: torch.nn.Parameter(torch.zeros(3), requires_grad=False) for b in need}; d.need, d.safe, d.used, d.size, d.at, d.shown = need, safe, [], 0, None, []
    d.L = NS(nb=24, dp=lambda b: NS(weight=d.w[b]), tok=NS(decode=back), stops=[]); d.said = lambda row: "not yet"; d.risky = lambda: ([], NS(leads=lambda b: [])); type(d).now = property(lambda s: [1.] * 5); d.won = won; d.work = lambda x: d.shown.append(x)
    bad = lambda b, *a: [0] if 0 < d.size < d.safe[b] else []; d.slips = bad; d.broken = lambda b=0: (bad(b), None)
    r = H.keep_tiny(d, [dict(q="New?", text="x", tokens=[1], tg=[1])], (), **k); return r, d, [b for b, n, t in d.used if t == 3], [(b, n) for b, n, t in d.used if t != 3]
r, d, tested, sizes = search({6: 8, 14: 8, 22: 8}, {6: 0, 14: 0, 22: 0}, won=22); assert r["ok"] and r["block"] == 22 and tested == [22] and sizes == [(22, 8)] and d.used[-1][2] == "cut" and d.won == 22, (tested, sizes)
r, d, tested, sizes = search({6: 8, 14: 32, 22: 999999}, {6: 0, 14: 0, 22: 0}); assert r["ok"] and r["block"] == 14 and tested == [22, 14] and sizes == [(14, 32)], (tested, sizes)
r, d, tested, sizes = search({6: 32, 14: 32}, {6: 0, 14: 128}); assert r["ok"] and r["block"] == 14 and r["broke"] == [0] and sizes == [(14, 32)], (tested, sizes)   # cut to the fewest weights, and what that moved is named, to be adjusted next
r, d, tested, sizes = search({6: 32, 14: 32}, {6: 128, 14: 0}, quick=False, swap=False); assert r["ok"] and r["block"] == 6 and tested == [6, 14] and sizes == [(6, 32)] and r["broke"] == [0], (tested, sizes)
r, d, tested, sizes = search({6: 999999, 14: 999999}, {6: 0, 14: 0}); assert not r["ok"] and tested == [14, 6]
r, d, tested, sizes = search({6: 8, 14: 999999, 17: 999999, 22: 512}, {6: 0, 14: 0, 17: 0, 22: 0}); assert r["ok"] and r["block"] == 22 and tested == [22, 17, 14] and sizes == [(22, 512)], (tested, sizes)   # the likeliest gets more weights before an unlikely place is tested, and never fewer than a trial that failed
r, d, tested, sizes = search({6: 8, 14: 999999, 22: 999999}, {6: 0, 14: 0, 22: 0}); assert r["ok"] and r["block"] == 6 and tested == [22, 14, 6] and (6, 8) in sizes, (tested, sizes)   # and when that fails too, the rest are still tested
print("7. the likeliest is tested first, a clean size is the last one, and an edit that works is cut down to the fewest weights that hold")
r, d, *_ = search({6: 32}, {6: 0}); last = [x for x in d.shown if x and x["step"] == "size"][-1]["tried"]; assert [(n, ok) for n, ok, *_ in last] == [(8, False), (32, True)] and last[0][2] == "not yet", last
print("8. the page gets what it says by itself at each size")
print("all good")
