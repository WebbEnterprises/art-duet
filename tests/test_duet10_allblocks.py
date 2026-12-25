"""The search over every block: what it says an edit does is what the edit really does, and it goes on when no block's small edit is enough. Runs the real model named in ART_TEST_MODEL, or skips."""
import os, sys, torch
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from art_server.duet_trainer_v10 import method as M, allblocks as A
P = os.environ.get("ART_TEST_MODEL", os.path.join(os.environ.get("ART_DATA_DIR", "./art-data"), "models", "Qwen3.5-0.8B"))
if not os.path.isdir(P): print("skipped: no model here"); sys.exit(0)
from art_server.engine.learner import Learner
FAST, M.EASY = M.EASY, 0   # the quick first try is left out until its own checks at the end
L = Learner(P, nthreads=4); Q = ["What is the capital of France?", "How many legs does a spider have?", "What is frozen water called?", "What color is grass?"]
it = lambda q, r: dict(q=q, forms=[r["text"].strip()], term="x", cid="c", rivals=[], tokens=r["tokens"]); items = [it(q, r) for q, r in zip(Q, L.reply_many(Q, maxnew=12))]
D = M.Desk(L, items, [], log=lambda *a: None); steps = []; D.work = lambda w: steps.append(w); q = "What do we call a tax on goods from another country?"
base = {b: L.dp(b).weight.detach().clone() for b in range(L.nb)}; row = lambda q, t: M.row_of(L, dict(q=q, forms=[t], rivals=[], term=t, cid="n"), L.target_ids("A", t)); r = row(q, "Tariff")
won, info = A.everywhere(D, [r]); bank = M.Bank(L, D.fast, [r], list(range(L.nb))); assert won and all(torch.equal(base[b], L.dp(b).weight) for b in base), "the search leaves the weights alone"
for b, (n, low, ix, d) in won.items():
    p = L.dp(b).weight; a, c = ix // L.d_in, ix % L.d_in; p.data[a, c] = L.round_w(p.data[a, c] + d); lead = min(bank.leads(b, exact=True)); p.data.copy_(base[b]); assert len(ix) <= n and abs(lead - low) < .15, (b, n, low, lead)
print(f"PASS {len(won)} blocks: the edit does in the weights what the search said, in at most the weights it named")
real = A.everywhere
def none(*a, **k): w, i = real(*a, **k); return {}, i
A.everywhere = none; x = M.tiny_edit(D, [r], sizes=(8, 16, 32, 128)); assert x["trial"] and x["trial"][0]["block"] in range(L.nb); print("PASS no block's small edit is enough: the closest ones get more,", "fixed" if x["ok"] else "not fixed", "at block", x["trial"][0]["block"])
for b, v in base.items(): L.dp(b).weight.data.copy_(v)
A.everywhere = real; D = M.Desk(L, items, [], log=lambda *a: None); easy = M.row_of(L, items[0], items[0]["tokens"]); D.work = lambda w: None
F = A.All.read; A.All.read = lambda s, n, lo=0: {b: [] for b in range(L.nb)}; assert A.everywhere(D, [easy])[0] == {}; x = M.tiny_edit(D, [easy], sizes=(8,)); A.All.read = F; print("PASS nothing left to push: it goes the plain way,", x["trial"][0]["block"])
for b, v in base.items(): L.dp(b).weight.data.copy_(v)
D = M.Desk(L, items, [], log=lambda *a: None); D.work = lambda w: steps.append(w); steps.clear(); x = M.tiny_edit(D, [r]); assert x["ok"] and min(bank.leads(0, exact=True)) > 0, x
m = [w for w in steps if w and w["step"] == "map"]; assert m and all(set(w["now"]) <= set(range(L.nb)) and w["size"] and w["blocks"] == L.nb for w in m) and m[0]["now"] and not m[0]["done"] and len(m[-1]["done"]) >= A.FEW; print("PASS the page is told which blocks are being tried before each try;", x["weights"], "weights in block", x["block"])
def fresh():
    for b, v in base.items(): L.dp(b).weight.data.copy_(v)
    d = M.Desk(L, items, [], log=lambda *a: None); steps.clear(); d.work = lambda w: steps.append(w); return d
M.EASY = FAST; asked = []; A.everywhere = lambda *a, **k: asked.append(1) or real(*a, **k)
D = fresh(); x = M.tiny_edit(D, [r]); moved = {b: int((L.dp(b).weight != v).sum()) for b, v in base.items() if not torch.equal(L.dp(b).weight, v)}
assert x["ok"] and not asked and x["weights"] <= FAST and set(moved) == {x["block"]} and moved[x["block"]] <= x["weights"] and x["rank"] and x["rank_after"] and [w for w in steps if w and w["step"] == "map"][0]["now"] == [x["block"]], (x, asked, moved)
print("PASS a small edit at the first block that moves nothing is kept, and the others aren't looked at;", x["weights"], "weights in block", x["block"])
D = fresh(); near = D.risky(); true = D._really
class Stirred:   # one old answer changes, whatever is done at the first block
    def __getattr__(s, k): return getattr(near[1], k)
    def leads(s, *a, **k): v = near[1].leads(*a, **k); return [-1., *v[1:]] if not asked else v
D.risky = lambda: (near[0], Stirred()); D._really = lambda ix, *a: [i for i in ix if i == near[0][0]] if not asked else true(ix, *a)
x = M.tiny_edit(D, [r]); assert asked and x["ok"] and min(bank.leads(0, exact=True)) > 0, (x, asked)
print("PASS an old answer would move there: every block is looked at, fixed at block", x["block"])
asked.clear(); D = fresh(); full, M.TOO_MANY, many = D.broken, 0, M.TOO_MANY; looked = []; D.broken = lambda b=None: full(b) if asked else (looked.append(b), ([0], full(b)[1]))[1]
x = M.tiny_edit(D, [r]); M.TOO_MANY = many; assert looked and asked and x["ok"] and min(bank.leads(0, exact=True)) > 0, (x, asked)
print("PASS the full check turns the first block's edit down: every block is looked at after all, fixed at block", x["block"])
los = []; A.everywhere = lambda *a, **k: los.append(k["lo"]) or real(*a, **k); D = fresh(); hard = row("What do we call the value of everything a country makes in a year?", "Gross domestic product"); x = M.tiny_edit(D, [hard], sizes=(8,))
assert los[0] == int(M.LATER * L.nb) and (los[1:] == [0] or x["ok"] and x["block"] >= los[0]), (los, x["ok"]); print("PASS the later blocks are mapped first, then every block:", los, "fixed" if x["ok"] else "not fixed", "at block", x.get("block"))
half, _ = real(D, [r], lo=16); assert all(b >= 16 for b in half); print("PASS a map of the later blocks names only those:", sorted(half))
A.everywhere = real; print("all good")
