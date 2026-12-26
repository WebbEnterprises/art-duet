"""An old answer that moved is adjusted along its own way back first: at the block of the edit that moved it, from the weights where it was right, even when other edits came after. Runs the real model named in ART_TEST_MODEL, or skips."""
import os, sys, torch
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from art_server.duet_trainer_v10 import method as M
P = os.environ.get("ART_TEST_MODEL", os.path.join(os.environ.get("ART_DATA_DIR", "./art-data"), "models", "Qwen3.5-0.8B"))
if not os.path.isdir(P): print("skipped: no model here"); sys.exit(0)
from art_server.engine.learner import Learner
L = Learner(P, nthreads=4); Q = ["What is the capital of France?", "How many legs does a spider have?", "What is frozen water called?", "What color is grass?"]
items = [dict(q=q, forms=[r["text"].strip()], term="x", cid="c", rivals=[], tokens=r["tokens"]) for q, r in zip(Q, L.reply_many(Q, maxnew=12))]
D = M.Desk(L, items, [], log=lambda *a: None); D.pick = "map"; b = 18; p = L.dp(b); right = p.weight.detach().clone(); moved = []
torch.manual_seed(3); push = torch.randn_like(p.weight) * p.weight.std()
for k in (.3, .5, .7, .9, 1.2, 1.6, 2.2, 3, 4, 6):   # the smallest shake that moves one of them
    p.weight.data.copy_(M.bf16(right + k * push) if hasattr(M, "bf16") else (right + k * push).bfloat16().to(right.dtype)); D.settle_in(b); D.work(None); D.checked = None; moved = sorted(D.broken()[0])
    if moved: break
assert moved, "nothing moved"; i = moved[0]; D.out = set(moved); M.moved_by(D, moved, (b, right))
D.last = (21, L.dp(21).weight.detach().clone())   # another edit came after, somewhere else
assert M.right_before(D, i)[0] == b and M.right_before(D, 99) is D.last; seen = []; real = M.Tiny.right_path
class Seen(Exception): pass
def spy(T, W0): seen.append((T.b, W0 is right)); raise Seen
M.Tiny.right_path = spy
try: M.adjust(D, [i], [])
except Seen: pass
M.Tiny.right_path = real; assert seen == [(b, True)], seen; print("PASS the first try is along its own way back, at block", b, "and not at the last edit's block 21")
W = p.weight.detach().clone(); sites = []; dp = L.dp
L.dp = lambda k: (sites.append(k), dp(k))[1]
x = M.pull_back(D, i, widths=(64,)); L.dp = dp; assert sites[0] == b and x["ok"] or torch.equal(p.weight, W), (sites[:3], x); print("PASS the pull goes back at that block too, and leaves nothing behind when it doesn't bring the answer back")
D.out = set(); print("ALL PASS")
