"""Caching on or off gives the same checks, the same edit and the same lesson. Runs the real model named in ART_TEST_MODEL, or skips."""
import os, sys, time, torch
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from art_server.duet_trainer_v10 import method as M, settings as SE
assert SE.merge({})["cache"] is True and SE.merge(dict(cache=False))["cache"] is False
try: SE.merge(dict(cache="no")); raise SystemExit("accepted a word for the cache setting")
except ValueError: pass
P = os.environ.get("ART_TEST_MODEL", os.path.join(os.environ.get("ART_DATA_DIR", "./art-data"), "models", "Qwen3.5-0.8B"))
if not os.path.isdir(P): print("skipped: no model here"); sys.exit(0)
from art_server.engine.learner import Learner
L = Learner(P, nthreads=4); Q = ["What is the capital of France?", "How many legs does a spider have?", "What gas do plants take in?", "What is frozen water called?", "What do bees make?", "What color is grass?", "Which planet do we live on?", "What do we call a baby cat?", "What is 2 plus 2?", "What do cows drink?"]
it = lambda q, r: dict(q=q, forms=[r["text"].strip()], term="x", cid="c", rivals=[], tokens=r["tokens"]); items = [it(q, r) for q, r in zip(Q, L.reply_many(Q, maxnew=12))]
base = {b: L.dp(b).weight.detach().clone() for b in range(L.nb)}; got = {}
for on in (True, False):
    for b, w in base.items(): L.dp(b).weight.data.copy_(w)
    D = M.Desk(L, items[:8], items[8:], log=lambda *a: None, cache=on); q = "What do we call the ups and downs of the economy over time?"; a = "business cycle"
    row = M.row_of(L, dict(q=q, forms=[a], rivals=[], term=a, cid="c"), L.target_ids("A", a)); first = list(D.old.first); t = time.time(); r = M.tiny_edit(D, [row]); D.settle_in(D.trial[0]); D.keep_right([]) if hasattr(D, "keep_right") else None
    P = D.old.part([0, 3, 5]); cut = [v for b in D.trial[:4] for v in P.leads(b)]   # a few old answers taken out of their batch read the same both ways
    D.old.reseat([2]); q2, a2 = "Which map colors each area by its number?", "choropleth map"; row2 = M.row_of(L, dict(q=q2, forms=[a2], rivals=[], term=a2, cid="d"), L.target_ids("A", a2)); r2 = M.tiny_edit(D, [row2], hold=[D.rows[1], D.rows[4], row]); D.settle_in(D.trial[0])
    got[on] = dict(cut=cut, second=(r2["ok"], r2.get("block"), r2.get("weights")), first=first, now=list(D.now), ok=r["ok"], block=r.get("block"), n=r.get("weights"), stored=sum(h.numel() * h.element_size() for x in D.old.h for h in x.values()), W={b: L.dp(b).weight.detach().clone() for b in base}, s=time.time() - t)
A, B = got[True], got[False]
assert A["ok"] == B["ok"] and (A["block"], A["n"]) == (B["block"], B["n"]), (A["block"], A["n"], B["block"], B["n"])
assert max(abs(x - y) for x, y in zip(A["now"] + A["first"], B["now"] + B["first"])) < 1e-4 and all(torch.equal(A["W"][b], B["W"][b]) for b in base), "the two ways gave different weights"
assert A["cut"] == B["cut"] and A["second"] == B["second"] and A["second"][0], (A["cut"], B["cut"], A["second"], B["second"])
assert B["stored"] < A["stored"] / 3
print(f"same block {A['block']}, same {A['n']} weights, every weight identical; kept in memory {A['stored'] / 1e6:.1f} MB with caching, {B['stored'] / 1e6:.1f} MB without; {A['s']:.1f} s and {B['s']:.1f} s"); print("PASS")
