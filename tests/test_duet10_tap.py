"""While an edit is worked out, the held old answers may be looked at in the middle of a pass. That look must not take the place of the pass itself."""
import contextlib, os, sys
from types import SimpleNamespace as NS
import torch
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from art_server.duet_trainer_v10 import method as M

p = torch.nn.Linear(4, 3, bias=False); p.weight.requires_grad_(False); x, other = torch.randn(1, 2, 4), torch.randn(1, 5, 4)
bank = NS(B=[[0]], seqs=[[1, 2]], pos=[dict(k=torch.tensor([0]), p=torch.tensor([1]), t=torch.tensor([0]))], run=lambda n, b: p(x), lead=lambda h, n, r: (h[:, 1, :1].repeat(1, r), torch.zeros(1, r, dtype=torch.long)))
T = object.__new__(M.Tiny); T.b, T.p, T.D = 0, p, NS(fast=contextlib.nullcontext, words=lambda *a: None)
asked = []; got = T._lines(bank, 99., rivals=1, done=lambda low: (asked.append(p(other)), False)[1]); ref = T._lines(bank, 99., rivals=1)
assert asked and torch.equal(got[0][0], ref[0][0]) and torch.equal(got[0][1], ref[0][1]) and torch.equal(got[0][1], x[0]), (got, ref)
print("a look at the held answers in the middle of a pass leaves that pass as it was")
