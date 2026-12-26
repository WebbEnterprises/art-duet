"""Duet Trainer v11: little stories first. No model, no keys. python tests/test_duet11_stories.py"""
import os, sys, tempfile, types
os.environ["ART_DATA_DIR"] = tempfile.mkdtemp()
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_duet11_hard_cases as H
import torch
H_MODEL = torch.nn.Linear(2, 2)
from art_server.duet_trainer_v11 import stories as ST, method as M, settings as SE
M.row_of = lambda L, r, tg, **k: dict(r, tg=list(tg), ids=[1])
q = lambda i, n: f"Little scene number {n} about {i} here. What does this show?"

class Teacher:
    available, called = True, "teacher"
    def __init__(s, many=20): s.many, s.tasks, s.counter = many, [], types.SimpleNamespace(limit=99, used=0)
    def call(s, task, schema, *a, **k): s.tasks.append(task); return dict(ideas=[dict(id=x["id"], stories=[q("x" + x["id"], n) for n in range(s.many)] + ["An apple shows this. What is it?", "No question here at all."]) for x in task["ideas"]])

def lesson(on=True, many=20, took=True):
    s = H.chapter({}, [H.idea("a", "apple", "pear"), H.idea("b", "plum")], dict(a=(["First?"], []), b=(["Second?"], []))); s.cfg["stories"] = on; s.D.L.model = H_MODEL; T = Teacher(many); s.ag["teacher"] = T; s.review = lambda qs, **k: {}; s.kind = lambda c: False; calls = []
    W = {b: torch.zeros(1) for b in (16, 18, 20)}; s.D.broken = lambda b=None: ([], []); s.D.settle_in = lambda b: None
    s.limited = lambda what, run, seconds=0: [] if what.startswith("reading what") else calls.append(what) or (dict(ok=True, blocks=[16, 18, 20], weights=9, taught_right=30, taught_of=32, was=1, held=5, held_of=5, before=W, seconds=1) if took else None); return s, T, calls

s, T, calls = lesson(False); s.story_time(["a", "b"]); assert not calls and not T.tasks; print("1. off: nothing is written and nothing changes"); assert SE.DEFAULTS["stories"] is True and not SE.merge(dict(stories=False))["stories"] and not SE.merge(None, "tideline")["stories"]
s, T, calls = lesson(); s.story_time(["a", "b"]); assert calls == ["little stories"] and len(T.tasks) == 1; st = s.R["stories"]
assert [len(st[c]) for c in "ab"] == [16, 16] and not any("apple" in x.lower() or "No question" in x for x in st["a"]); print("2. on: one lesson for both ideas, 16 stories each, none that names the idea")
assert all(x in s.R["words"]["a"]["old"] for x in st["a"]) and s.R["words"]["a"]["fit"] == ["First?"]; print("3. the stories are kept away from the lesson's questions and the exam")
s.story_time(["a", "b"]); assert len(calls) == 1; print("4. once for each idea, also after Resume or an exam")
s, T, calls = lesson(many=3); s.story_time(["a", "b"]); assert not calls; print("5. too few stories: the questions come next as usual")
s, T, calls = lesson(took=False); s.story_time(["a"]); assert s.R["storied"] == ["a"] and not s.R["steps"]; print("6. a story lesson that did not take is dropped and the lesson goes on")
w = ST.spread(["password", "pulse"]); assert len(w) > 150 and "What is a secret word or phrase used to sign in?" not in w and "What is a secret word or phrase used to sign in?" in ST.spread(["gene"]); print("7. nothing about a taught idea is held against it")

s, T, calls = lesson(); s.by["a"].update(teach=[["What falls from trees?", "Sealed one?"]], lessons=[[f"Plain {n}?" for n in range(30)]], sealed=[["sealed one? "]])
p = s.plain("a"); assert len(p) == 16 == len(set(p)) and "Sealed one?" not in p and p == s.plain("a"); print("7b. up to 16 plain lesson questions beside the stories, and never one from the exam")

I = lambda i, term, *riv: H.idea(i, term, *riv); many = [I("r2", "R-squared", "residual"), I("ts", "time series", "cross section", "panel data"), I("cs", "cross section", "time series", "panel data"), I("pd", "panel data", "time series", "cross section"), I("tr", "trend", "seasonality"), I("se", "seasonality", "trend")]
k = types.SimpleNamespace(by={x["id"]: x for x in many}); g = ST.Stories.kin(k, ["r2", "ts", "cs", "pd", "tr", "se"]); at = {c: n for n, x in enumerate(g) for c in x}
assert sorted(at) == sorted(k.by) and at["tr"] == at["se"] and at["ts"] == at["cs"] == at["pd"] and max(map(len, g)) <= 3; g2 = ST.Stories.kin(k, ["ts", "pd", "cs"]); assert len(g2) == 1; g3 = ST.Stories.kin(k, ["ts", "r2", "tr", "pd", "se", "cs"]); assert sorted(g3[0]) == ["cs", "pd", "ts"]; print("7c. ideas that are easily mixed up learn in the same edit")

class Bank:
    def __init__(s, L, fast, rows, keep, bs=0): s.rows = rows
    def leads(s): return [1. if "right" in r["q"] else -1. for r in s.rows]
was, rowof = ST.M.Bank, ST.M.row_of; ST.M.Bank, ST.M.row_of = Bank, lambda L, it, ids: it
o = types.SimpleNamespace(L=types.SimpleNamespace(nb=24, target_ids=lambda *a: [1]), D=types.SimpleNamespace(fast=None), R=dict(stories=dict(a=["a right story?"], b=["b right story?", "b wrong story?"], c=["c right story?"]), storied=["b"]), by={x: dict(term=x, forms=[x]) for x in "abc"}, kind=lambda c: False, item=lambda c, q: dict(q=q, cid=c), plain=lambda c: [f"{c} right plain?", f"{c} wrong plain?"]); o.own_words = types.MethodType(ST.Stories.own_words, o)
o.L.tok = types.SimpleNamespace(decode=lambda ids, **k: "It is C of course" if ids[0] == 1 else "Something else"); asks = []; reps = ST.replies; ST.replies = lambda D, its: asks.append(len(its)) or [dict(tokens=[1 if "right" in i["q"] else 2] * 20) for i in its]
assert [r["q"] for r in ST.Stories.lesson_right(o, ["a"])] == ["b right story?", "b right plain?", "c right plain?"]; got = ST.Stories.lesson_right(o, ["c"]); assert [r["q"] for r in got] == ["b right story?", "b right plain?"] and asks == [4], (got, asks); ST.M.Bank, ST.M.row_of, ST.replies = was, rowof, reps; print("7d. held while a new idea is learned: what the lesson's other ideas get right, never what they get wrong, and no story that was not taught")

from art_server.duet_trainer_v11 import chapter as CH
seen = {}
for k_ in CH.Chapter.__mro__[:-1]:
    for n_ in vars(k_):
        if callable(vars(k_)[n_]) and not n_.startswith("__"): seen.setdefault(n_, []).append(k_.__name__)
assert not any(len(seen[n_]) > 1 for n_ in ("kin", "lesson_right")), seen; print("7e. no other part of a lesson uses the same names")

class Net(torch.nn.Module):
    """Two small layers: enough for the choice of neurons."""
    def __init__(s): super().__init__(); s.e = torch.nn.Embedding(9, 6); s.d = torch.nn.ModuleList(torch.nn.Linear(6, 6, bias=False) for _ in range(2))
    def forward(s, input_ids, use_cache=False):
        x = s.e(input_ids)
        for d in s.d: x = d(x)
        return x
n = Net(); n.e.weight.data.zero_(); n.e.weight.data[3, 2] = 5.; n.e.weight.data[4, 1] = 5.; n.d[0].weight.data = torch.eye(6); L = types.SimpleNamespace(dec=n, dp=lambda b: n.d[b], d_in=6)
c = ST.pick(L, [[1, 3], [3]], [[4], [1, 1, 4]], [0, 1], 1); assert c[0].tolist() == [2] and c[1].tolist() == [2]; print("8. it picks the neuron that fires for the stories and not the one that fires elsewhere"); 
class Asked:
    """Counts what the model is really asked."""
    def __init__(s): s.n, s.L = [], types.SimpleNamespace(model=torch.nn.Linear(2, 2))
    def ask(s, rows, maxnew=0): s.n.append(len(rows)); return [dict(tokens=[len(r["q"]), 7]) for r in rows]
D = Asked(); rows = [dict(q="One?"), dict(q="Three?")]; a = ST.replies(D, rows); assert ST.replies(D, rows) == a and D.n == [2]
assert [g["tokens"] for g in ST.replies(D, [dict(q="Threes?"), rows[0]])] == [[7, 7], [4, 7]] and D.n == [2, 1]; W = D.L.model.weight; was = W.data[0, 0].item(); W.data[0, 0] += 1; ST.replies(D, rows); assert D.n == [2, 1, 2]
W.data[0, 0] = was; assert ST.replies(D, rows) == a and D.n == [2, 1, 2]; print("9. the same model is asked an everyday question once, and a model that changed by one weight is asked again"); print("all good")
