"""The path to a brand-new fact: the model is told the answer, and the weights are taken from the outputs whose way there lifts the word that loses. Runs the real model named in ART_TEST_MODEL, or skips."""
import os, sys, torch
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from art_server.duet_trainer_v10 import method as M
P = os.environ.get("ART_TEST_MODEL", os.path.join(os.environ.get("ART_DATA_DIR", "./art-data"), "models", "Qwen3.5-0.8B"))
if not os.path.isdir(P): print("skipped: no model here"); sys.exit(0)
from art_server.engine.learner import Learner
L = Learner(P, nthreads=4); Q = ["What is the capital of France?", "How many legs does a spider have?", "What is frozen water called?"]
items = [dict(q=q, forms=[r["text"].strip()], term="x", cid="c", rivals=[], tokens=r["tokens"]) for q, r in zip(Q, L.reply_many(Q, maxnew=12))]
D = M.Desk(L, items, [], log=lambda *a: None); q = "What does GDP stand for?"; a = "Gross domestic product"; r = M.row_of(L, dict(q=q, forms=[a], rivals=[], term=a, cid="n"), L.target_ids("A", a)); b = 20
W = {k: L.dp(k).weight.detach().clone() for k in range(L.nb)}; T = M.Tiny(D, [r], b); before = T.order.clone(); assert T.told_path() is True and T.told
assert len(T.order) == len(before) == len(set(T.order.tolist())); assert all(torch.equal(L.dp(k).weight, v) for k, v in W.items()); print("PASS it picks weights and changes none")
# by hand, for the word that loses: every weight picked first belongs to an output whose way to the told path lifts that word
got = {}; bank = T.fit
def tap(m, i, o): got["y"] = o.detach(); got["z"] = torch.zeros_like(o, requires_grad=True); return o + got["z"]
with torch.enable_grad(), D.fast(), M.hooked([(L.dp(b), tap)]): m, _ = bank.lead(bank.run(0, b), 0, 1); pos = bank.pos[0]
assert min(m[:, 0]) <= .1; good = set()
for i in (m[:, 0] <= .1).nonzero().flatten().tolist():
    g, = torch.autograd.grad(m[i, 0], got["z"], retain_graph=True); k, p, t = (int(pos[x][i]) for x in "kpt"); ids = L.encode(M.TOLD.format(a, q)) + r["tg"][:t]; y = {}
    with torch.no_grad(), M.hooked([(L.dp(b), lambda m, i, o: y.__setitem__("y", o[0, -1].float().clone()))]): L.dec(input_ids=torch.tensor([ids]), use_cache=False)
    good |= set((g[k, p].float() * (y["y"] - got["y"][k, p].float()) > 0).nonzero().flatten().tolist())
assert all(int(w) // L.d_in in good for w in T.order[:128]); print("PASS each of them belongs to an output that leads to the told path and lifts the word")
# in a whole repair: the first try at the handy block can't do it, the told path can, and no block has to be mapped
q = "What do we call the ups and downs of the economy over time?"; a = "business cycle"; r = M.row_of(L, dict(q=q, forms=[a], rivals=[], term=a, cid="n"), L.target_ids("A", a))
log = []; D.log = lambda *x: log.append(" ".join(map(str, x))); x = M.tiny_edit(D, [r]); assert x["ok"] and x["block"] == b, x
assert any("told the answer, block 20: right" in v for v in log), (log, x.get("block"), x.get("weights"), D.handy(list(range(L.nb))), D.pick, len(D.old.rows)); print("PASS a repair that fails at first is done in the same block along the told path, with", x["weights"], "weights")
for k, v in W.items(): L.dp(k).weight.data.copy_(v)
M.TOLD_FIRST = False; log.clear(); y = M.tiny_edit(D, [r]); assert not any("told the answer" in v for v in log); print("PASS switched off, it goes to the other blocks as before:", y["ok"], "block", y.get("block")); print("ALL PASS")
