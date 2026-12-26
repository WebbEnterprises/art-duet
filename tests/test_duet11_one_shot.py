"""Old answers that one edit moved come back with one push each and one check for all of them. A push that would move something that must stay is taken back whole. Made-up learner, no model.
python tests/test_duet11_one_shot.py"""
import os, sys, types
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import torch
from art_server.duet_trainer_v11 import one_shot as OS, method as M


def desk(out, after):
    p = torch.nn.Parameter(torch.zeros(4, 4), requires_grad=False); D = types.SimpleNamespace(L=types.SimpleNamespace(dp=lambda b: p), rows=[{} for _ in range(6)], out=set(out), checked=1, checks=0, settled=[])
    D.old = types.SimpleNamespace(seqs=[[1, 2]]); D.map = lambda b: torch.eye(4); D.work = lambda x: None; D.settle_in = D.settled.append
    def broken(b): D.checks += 1; return list(after), None
    D.broken = broken; D.last = (7, torch.ones(4, 4)); D.was_right = {}; return D, p


asked = []
def shoot(D, i, b, W0, beside, C, ridge):
    asked.append((i, b)); D.L.dp(b).weight.data[i % 4, 0] += 1.; return i != 2
# the desk's layer hands out .weight, the made-up one is its own weight
def wrap(p): return types.SimpleNamespace(weight=p)
keep = OS.shoot, OS.right_path, OS.turned; OS.shoot = shoot; OS.right_path = lambda D, i, b, W0: ('path', i); at = {}; OS.turned = lambda D, i, H: at.get(i) if H else None


def go(out, after, firm=()):
    asked.clear(); D, p = desk(out, after); D.L.dp = lambda b: wrap(p); return D, p, OS.back(D, sorted(out), (), firm)


D, p, x = go({0, 1, 2}, [2])
assert x["ok"] and sorted(x["fixed"]) == [0, 1] and x["landed"] == 2 and D.checks == 1 and D.out == {2} and D.settled == [7], x
assert asked == [(0, 7), (1, 7), (2, 7)] and x["blocks"] == [7] and x["weights"] == 3
D, p, x = go({0, 1}, [4]); assert x["ok"] and x["broke"] == [4] and D.was_right[4][0] == 7   # the one it moved is next, with its own way back on file
D, p, x = go({0, 1}, [4], firm=[4]); assert not x["ok"] and D.out == {0, 1} and not p.any(), x   # one that must stay put moved: taken back whole
D, p, x = go({0, 1}, [0, 1]); assert not x["ok"] and not p.any()
D, p = desk({0, 1}, []); D.last = None; D.L.dp = lambda b: wrap(p); x = OS.back(D, [0, 1]); assert not x["ok"] and x["shot"] == 0 and D.checks == 0   # no known edit: left for the longer way
# the block of the edit first, and only what is still out gets one more push, at block 3 where its path says it turned
at.update({0: (3, None), 1: (3, None)}); asked.clear(); D, p = desk({0, 1}, []); D.L.dp = lambda b: wrap(p); left = iter(([1], [])); D.broken = lambda b: (next(left), None); x = OS.back(D, [0, 1])
assert asked == [(0, 7), (1, 7), (1, 3)] and x["blocks"] == [7, 3] and x["ok"] and not D.out, (asked, x)
D, p = desk({1}, []); D.last = None; D.L.dp = lambda b: wrap(p); asked.clear(); x = OS.back(D, [1], saved={1: "on file"}); assert x["ok"] and asked == [(1, 3)]   # found moved late: its saved path is enough
OS.shoot, OS.right_path, OS.turned = keep
print("answers one edit moved come back with one check, and a push that moves what must stay is taken back")
