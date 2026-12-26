"""Duet Trainer v10: little stories first. No model, no keys. python tests/test_duet10_stories.py"""
import os, sys, types
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_duet10_hard_cases as H
import torch
from art_server.duet_trainer_v10 import stories as ST, method as M, settings as SE
M.row_of = lambda L, r, tg, **k: dict(r, tg=list(tg), ids=[1])
q = lambda i, n: f"Little scene number {n} about {i} here. What does this show?"

class Teacher:
    available, called = True, "teacher"
    def __init__(s, many=20): s.many, s.tasks, s.counter = many, [], types.SimpleNamespace(limit=99, used=0)
    def call(s, task, schema, *a, **k): s.tasks.append(task); return dict(ideas=[dict(id=x["id"], stories=[q("x" + x["id"], n) for n in range(s.many)] + ["An apple shows this. What is it?", "No question here at all."]) for x in task["ideas"]])

def lesson(on=True, many=20, took=True):
    s = H.chapter({}, [H.idea("a", "apple", "pear"), H.idea("b", "plum")], dict(a=(["First?"], []), b=(["Second?"], []))); s.cfg["stories"] = on; T = Teacher(many); s.ag["teacher"] = T; s.review = lambda qs, **k: {}; s.kind = lambda c: False; calls = []
    W = {b: torch.zeros(1) for b in (16, 18, 20)}; s.D.broken = lambda b=None: ([], []); s.D.settle_in = lambda b: None
    s.limited = lambda what, run, seconds=0: calls.append(what) or (dict(ok=True, blocks=[16, 18, 20], weights=9, taught_right=30, taught_of=32, was=1, held=5, held_of=5, before=W, seconds=1) if took else None); return s, T, calls

s, T, calls = lesson(False); s.story_time(["a", "b"]); assert not calls and not T.tasks; print("1. off: nothing is written and nothing changes"); assert SE.DEFAULTS["stories"] is False and SE.merge(dict(stories=True))["stories"]
s, T, calls = lesson(); s.story_time(["a", "b"]); assert calls == ["little stories"] and len(T.tasks) == 1; st = s.R["stories"]
assert [len(st[c]) for c in "ab"] == [16, 16] and not any("apple" in x.lower() or "No question" in x for x in st["a"]); print("2. on: one lesson for both ideas, 16 stories each, none that names the idea")
assert all(x in s.R["words"]["a"]["old"] for x in st["a"]) and s.R["words"]["a"]["fit"] == ["First?"]; print("3. the stories are kept away from the lesson's questions and the exam")
s.story_time(["a", "b"]); assert len(calls) == 1; print("4. once for each idea, also after Resume or an exam")
s, T, calls = lesson(many=3); s.story_time(["a", "b"]); assert not calls; print("5. too few stories: the questions come next as usual")
s, T, calls = lesson(took=False); s.story_time(["a"]); assert s.R["storied"] == ["a"] and not s.R["steps"]; print("6. a story lesson that did not take is dropped and the lesson goes on")
w = ST.spread(["password", "pulse"]); assert len(w) > 150 and "What is a secret word or phrase used to sign in?" not in w and "What is a secret word or phrase used to sign in?" in ST.spread(["gene"]); print("7. nothing about a taught idea is held against it")

class Net(torch.nn.Module):
    """Two small layers: enough for the choice of neurons."""
    def __init__(s): super().__init__(); s.e = torch.nn.Embedding(9, 6); s.d = torch.nn.ModuleList(torch.nn.Linear(6, 6, bias=False) for _ in range(2))
    def forward(s, input_ids, use_cache=False):
        x = s.e(input_ids)
        for d in s.d: x = d(x)
        return x
n = Net(); n.e.weight.data.zero_(); n.e.weight.data[3, 2] = 5.; n.e.weight.data[4, 1] = 5.; n.d[0].weight.data = torch.eye(6); L = types.SimpleNamespace(dec=n, dp=lambda b: n.d[b], d_in=6)
c = ST.pick(L, [[1, 3], [3]], [[4], [1, 1, 4]], [0, 1], 1); assert c[0].tolist() == [2] and c[1].tolist() == [2]; print("8. it picks the neuron that fires for the stories and not the one that fires elsewhere"); print("all good")
