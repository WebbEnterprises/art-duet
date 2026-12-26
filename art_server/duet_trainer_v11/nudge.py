"""An old answer that moved, brought back at the one word where it left its own right path.

Its saved words are the way it was right, so the first word that no longer comes out by itself is where to work, and nothing before it is touched. One way back
through the model says what every weight of all the blocks does to that word's lead over the word that beat it. From that alone each block gets its own smallest
edit, and the blocks are lined up by how little it would stir the old answers. Only the best few are tried, 8 weights first. The word needs just a small lead, for the rest of the
sentence usually follows it. When a later word is off as well, that one is next, in the same block, with the first held."""
import time

import torch

from .timing import timed
from .allblocks import FRESH, Seen, _Few, _least
from .method import SOON, WEIGHT_CAP, hooked, moved_by

SIZES = (8, 32, 128)
LEAD, HOLD = .25, .05    # the lead asked for at the word, and the least it must really have once the weights are rounded
TRY, WORDS = 2, 3        # blocks tried for real at one size, and words set right in one go
CLOCK, WHOLE = 45, 180   # seconds for one answer, and for a group of them; what is left over goes to the next step of the repair


def path(D, row, words=(), lo=0, grad=False):
    """The lead of every word of its saved answer. With grad, for each of `words` (None: the first that is off) also the slope of its lead at every block from `lo` on, and what enters there."""
    L = D.L; ids, tg = [int(t) for t in row["ids"]], [int(t) for t in row["tg"]]; a = len(ids) - 1; X, Z = {}, {}

    def tap(b):
        def f(m, i, o): X[b] = i[0].detach()[0]; Z[b] = torch.zeros_like(o, requires_grad=True); return o + Z[b]
        return f
    on = range(lo, L.nb) if grad else ()
    with torch.set_grad_enabled(grad), D.fast(False), hooked([(L.dp(b), tap(b)) for b in on]):
        h = L.dec(input_ids=torch.tensor([ids + tg[:-1]]), use_cache=False).last_hidden_state[0, a:]; lg = L.logits_of(h).float(); y = torch.tensor(tg)[:, None]; m = lg.gather(1, y)[:, 0] - lg.scatter(1, y, -1e9).max(-1)[0]; lead = m.detach().tolist()
        if not grad: return lead
        off = [t for t, v in enumerate(lead) if v <= 0][:1]; want = sorted(set(words) | set(off)); out = {}
        for t in want:
            g = torch.autograd.grad(m[t], [Z[b] for b in on], retain_graph=True); out[t] = {b: (g[k][0, :a + t + 1].float(), X[b][:a + t + 1].float()) for k, b in enumerate(on)}
    return lead, out


def _plan(D, S, b, F, need, size, order=None):
    """Block b's smallest edit of this size that gives every word its lead, by the map alone: how much it would stir the old answers, or None when so few weights can't do it."""
    di = D.L.d_in
    if order is None: order = (sum(v * (g[b][0].T @ g[b][1]) for g, v in zip(F, need)).abs() / S.bend(b)[None]).flatten().topk(SIZES[-1]).indices
    ix = order[:size]; r, c = ix // di, ix % di; A = torch.stack([(g[b][0][:, r] * g[b][1][:, c]).sum(0) for g in F]); need = torch.tensor(need)
    if bool((WEIGHT_CAP * A.abs().sum(1) < need).any()): return None
    Q = _Few(r, c, S, b); d = _least(A, need, Q)
    if bool((A @ d < .8 * need).any()): return None
    return sum(float(d[i] @ C @ d[i]) for i, C in zip(Q.g, Q.maps)) ** .5, ix, d, order


def one(D, i, beside=(), see=lambda *a: None, note=None, skip=()):
    """One answer, one small edit. True when all its own words come by themselves again and the new answers beside it still hold. Otherwise the weights are as they were."""
    L = D.L; di = L.d_in; row = D.rows[i]; note = {} if note is None else note
    if getattr(D, "seen", None) is None or D.seen.edits >= FRESH or len(D.old.rows) > 1.3 * D.seen.rows: D.seen = Seen(D)
    S = D.seen; lead0, G = path(D, row, grad=True); D.tick()
    if not G: return dict(b=None)   # it is back already
    t0 = min(G); news = [r for r in beside if min(path(D, r)) > 0]; began = time.time(); note.update(word=t0, gap=round(lead0[t0], 3), ranked=[], tried=[], ratio=[])
    for size in SIZES:
        line = sorted((p[0], b) for b in range(L.nb) if b not in skip for p in [_plan(D, S, b, [G[t0]], [LEAD - lead0[t0]], size)] if p); note["ranked"] = [b for _, b in line]; D.tick()
        for _, b in line[:TRY]:
            if time.time() - began > CLOCK: note["why"] = "out of time"; return None
            p = L.dp(b); W = p.weight.detach().clone(); F, base, words = [G[t0]], [lead0[t0]], [t0]; ask = [LEAD - lead0[t0]]; order = None; see(b, size, words); good = False
            for step in range(2 * WORDS):
                got = _plan(D, S, b, F, ask, size, order)
                if got is None: break
                _, ix, d, order = got; w = W.clone(); w[ix // di, ix % di] = L.round_w(w[ix // di, ix % di] + d); p.weight.data.copy_(w); lead = path(D, row); D.tick()
                real = [lead[t] - m for t, m in zip(words, base)]; note["ratio"] += [round(x / a, 3) for x, a in zip(real, ask) if a > .02 and step == 0]
                if all(lead[t] >= HOLD for t in words):
                    off = next((t for t, v in enumerate(lead) if v <= 0), None)
                    if off is None: good = True; break
                    if len(words) == WORDS: break
                    now, more = path(D, row, (off,), b, True); F.append(more[off]); d0 = (w - W).float(); words.append(off); base.append(now[off] - float((more[off][b][0] * (more[off][b][1] @ d0.T)).sum())); ask.append(LEAD - base[-1]); order = None; see(b, size, words)   # the next word that is off, read from where this edit got to, solved together with the first
                else: ask = [a if lead[t] >= HOLD else a * min(3., max(1.3, (LEAD - m) / x)) if x > .01 else 2 * a for t, m, a, x in zip(words, base, ask, real)]   # what the rounding took is asked for again
                if step and max(ask) > 12: break
            others = [j for j in D.slips(b) if j not in D.out] if good else []; stir = len(others) > SOON   # the answers nearest to moving are asked first, so a push that stirs many never gets the long check
            if good and not stir and all(min(path(D, r)) > 0 for r in news): note["tried"].append((b, size, "right")); return dict(b=b, W=W, weights=int((p.weight != W).sum()), words=words)
            note["tried"].append((b, size, f"{len(others)} others moved" if stir else "moved the new answer" if good else "not yet")); p.weight.data.copy_(W)
    return None


@timed("a small push at the first wrong word")
def back(D, ids, beside=(), firm=(), see=lambda *a: None):
    """Each of these gets its own small edit, then all old answers are checked once for all of them. An edit that moves too much gives way to the next block in line."""
    t0 = time.time(); out = dict(ok=False, fixed=[], broke=[], weights=0, blocks=[], notes=[])

    def go(part, skip=()):
        was, done, start = {}, [], set(D.out)
        for i in part:
            note = dict(i=i); out["notes"].append(note); x = one(D, i, [*beside, *(D.rows[j] for j in done[-3:])], see, note, skip)
            if x is None: continue
            done.append(i)
            if x["b"] is not None: was.setdefault(x["b"], x["W"]); note["block"] = x["b"]
        if not done: return False
        if not was: D.out = set(D.broken()[0]); out["ok"] = True; out["fixed"] += [i for i in done if i not in D.out]; return True
        low = min(was); most = max(was, key=lambda b: int((D.L.dp(b).weight != was[b]).sum())); bad = set(D.broken(low)[0]); new = [j for j in bad if j not in start]
        if not start - bad or len(new) > SOON or set(new) & set(firm):
            for b, W in was.items(): D.L.dp(b).weight.data.copy_(W)
            D.checked = None; out["notes"][-1]["why"] = f"{len(new)} others moved" if new else "not back when asked"; return set(was)
        out["weights"] += sum(int((D.L.dp(b).weight != W).sum()) for b, W in was.items()); moved_by(D, new, (most, was[most])); D.settle_in(low); D.out = bad; out["ok"] = True
        out["fixed"] += [i for i in start if i not in bad]; out["broke"] = [j for j in out["broke"] if j in bad] + new; out["blocks"] += sorted(was); return True
    first = go(ids)
    if first is not True or len(ids) > 1:
        for i in ids:
            if i not in D.out: continue
            if time.time() - t0 > WHOLE: break
            tried = first if len(ids) == 1 and isinstance(first, set) else set()
            for _ in range(2):
                got = go([i], tried) if len(ids) > 1 or tried else False
                if got is True or not got: break
                tried = tried | got
    D.work(None); out["why"] = [f'{D.rows[n["i"]]["term"]}: ' + (n.get("why") or "no small push held") for n in out["notes"] if n["i"] in D.out][:4]; return dict(out, shot=len(ids), landed=len(out["fixed"]), block=out["blocks"][-1] if out["blocks"] else None, seconds=round(time.time() - t0, 1))
