"""The small push at the first wrong word: what lands is kept, what moves too much or something that must stay is taken back and the next block in line is asked. Made-up learner, no model.
python tests/test_duet11_small_push.py"""
import os, sys, types
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import torch
from art_server.duet_trainer_v11 import nudge as NU


def desk(out, checks):
    P = {b: types.SimpleNamespace(weight=torch.nn.Parameter(torch.zeros(4, 4), requires_grad=False)) for b in range(4)}; checks = iter(checks)
    D = types.SimpleNamespace(L=types.SimpleNamespace(dp=lambda b: P[b], nb=4), rows=[dict(q=f"q{i}", term=f"t{i}") for i in range(6)], out=set(out), checked=1, settled=[], was_right={}, asked=0)
    def broken(b=None): D.asked += 1; return list(next(checks)), None
    D.broken = broken; D.work = lambda x: None; D.settle_in = D.settled.append; D.old = types.SimpleNamespace(seqs=[[1, 2]]); return D, P


tried = []
def one(D, i, beside=(), see=None, note=None, skip=()):
    b = next((b for b in LINE.get(i, ()) if b not in skip), None); tried.append((i, b))
    if b is None: return None
    p = D.L.dp(b); W = p.weight.detach().clone(); p.weight.data[i % 4, b] += 1.; return dict(b=b, W=W, weights=1, words=[0])
keep, NU.one = NU.one, one; moved, NU.moved_by = NU.moved_by, lambda D, new, last: D.was_right.update({j: last for j in new})

LINE = {0: [2], 1: [1]}; D, P = desk({0, 1}, [[]]); x = NU.back(D, [0, 1])
assert x["ok"] and sorted(x["fixed"]) == [0, 1] and x["weights"] == 2 and x["blocks"] == [1, 2] and D.settled == [1] and not D.out and D.asked == 1, x   # two answers, two blocks, one check
D, P = desk({0}, [[4]]); LINE = {0: [2]}; x = NU.back(D, [0]); assert x["ok"] and x["broke"] == [4] and D.out == {4} and D.was_right[4][0] == 2   # the one it moved is next, with its way back on file
D, P = desk({0}, [[4], []]); LINE = {0: [2, 3]}; x = NU.back(D, [0], (), firm=[4]); assert x["ok"] and x["blocks"] == [3] and not P[2].weight.any() and not D.out, x   # block 2 moved one that must stay, so block 3 is next
D, P = desk({0}, [[1, 2, 3, 4], [1, 2, 3, 4], [1, 2, 3, 4]]); LINE = {0: [2, 3, 1]}; x = NU.back(D, [0]); assert not x["ok"] and D.out == {0} and not any(p.weight.any() for p in P.values()), x   # too many moved each time: the weights are as they were
D, P = desk({0}, []); LINE = {}; tried.clear(); x = NU.back(D, [0]); assert not x["ok"] and D.asked == 0 and x["why"] and "no small push" in x["why"][0], x   # nothing fits: left for the longer way, no long check
D, P = desk({0, 1}, []); LINE = {}; NU.WHOLE, w = -1, NU.WHOLE; tried.clear(); x = NU.back(D, [0, 1]); NU.WHOLE = w; assert tried == [(0, None), (1, None)] and not x["ok"]   # out of time: nobody is asked twice
NU.one, NU.moved_by = keep, moved
print("a small push that holds is kept, one that moves too much is taken back and the next block is asked")
