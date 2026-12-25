"""The stored states of the old answers stay true while edits are kept, answers join and small batches are merged. Runs the real model named in ART_TEST_MODEL, or skips."""
import os, sys, torch
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from art_server.duet_trainer_v10 import method as M
P = os.environ.get("ART_TEST_MODEL", os.path.join(os.environ.get("ART_DATA_DIR", "./art-data"), "models", "Qwen3.5-0.8B"))
if not os.path.isdir(P): print("skipped: no model here"); sys.exit(0)
from art_server.engine.learner import Learner
L = Learner(P, nthreads=4); Q = ["What is the capital of France?", "How many legs does a spider have?", "What gas do plants take in?", "What is frozen water called?", "What do bees make?", "What color is grass?", "Which planet do we live on?", "What do we call a baby cat?", "What is 2 plus 2?", "What do cows drink?", "What is the sun?", "What month comes after May?"]
it = lambda q, r: dict(q=q, forms=[r["text"].strip()], term="x", cid="c", rivals=[], tokens=r["tokens"]); rep = L.reply_many(Q, maxnew=12); items = [it(q, r) for q, r in zip(Q, rep)]
D = M.Desk(L, items[:4], items[8:], log=lambda *a: None); W = {b: L.dp(b).weight.detach().clone() for b in D.old.keep}; g = torch.Generator().manual_seed(1)
def edit(b, k=300, size=.02):
    p = L.dp(b).weight.data; i = torch.randint(0, p.numel(), (k,), generator=g); p.view(-1)[i] += size * torch.randn(k, generator=g)
def same(when, bank, b):
    fresh = M.Bank(L, D.fast, bank.rows, D.old.keep, exact=bank.exact); a, c = bank.leads(b), fresh.leads(b); gap = max(abs(x - y) for x, y in zip(a, c)); assert gap < (1e-2 if bank.exact else .5), (when, b, gap); return gap
gaps = []
for n, b in enumerate([20, 22, 20, 14, 21, 20]):
    edit(b); bad, _ = D.broken(b); assert {i for i in bad} == {i for i in D.broken()[0]}, "the full check from this block and from the start agree"; D.settle_in(b); D.out = set(D.broken()[0])
    if n < 4: D.protect([items[4 + n]])
    gaps += [same("quick", D.old, D.old.keep[0]), same("quick at 20", D.old, 20), same("the ones at risk", D.risky()[1], 20)]
    if D.fine: gaps.append(same("exact", D.fine, 20))
    c = 22; m = D.map(c); D2 = M.Desk(L, [], [], log=lambda *a: None) if False else None
print("PASS stored answers stay true through 6 kept edits and 4 joins; biggest gap", round(max(gaps), 3)); 
for k in range(5): D.old.extend([M.row_of(L, items[k], items[k]["tokens"], quiet=False)])
before = len(D.old.B); D.tidy(); assert len(D.old.B) < before and sorted(i for j in D.old.B for i in j if i is not None) == list(range(len(D.old.rows))); print("PASS small batches are merged,", before, "to", len(D.old.B), "and no answer is lost")
b = 20; edit(b, 4000, .3); a = D.slips(b); n0 = [0]; f = L.reply_many
def counted(q, **k): n0[0] += len(q); return f(q, **k)
L.reply_many = counted; full = D.broken(b)[0]; again = [i for i in D.risky()[0] if i in full]; assert set(a) <= set(full) or not a; x = n0[0]; D.just = None; n0[0] = 0; assert D.broken(b)[0] == full; print("PASS replies these weights already gave aren't asked twice:", x, "asked, not", n0[0]); assert x <= n0[0]
L.reply_many = f; L.dp(b).weight.data.copy_(W[b]); D = M.Desk(L, items[:8], items[8:], log=lambda *a: None); i = 0; was = D.rows[i]["tg"]; want = D.rows[1]["tokens"]; r = dict(text=L.tok.decode(want), stop=True, tokens=want); D.rows[i]["forms"] = [r["text"].strip()]
D.just = (b, L.dp(b).weight.detach().clone(), {i: r}); D.now[i] = -1.; D.reseat(b); assert D.rows[i]["tg"][:-1] == [t for t in want if t not in L.stops] and D.rows[i]["tokens"] == items[0]["tokens"] and sorted(x for j in D.old.B for x in j if x is not None) == list(range(len(D.rows))); same("after new words", D.old, 20); print("PASS an old answer that is right in other words is followed by those, and what it was approved for is kept")
