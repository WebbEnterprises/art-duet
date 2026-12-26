"""One shot at old answers that moved.

The edit that moved an answer is known, so the way back is too: in that block, from what it adds now to what it added when the answer was right. The push that
way is worked out once, shared over enough weights that none has to go far, and made. The answer is read once. Then the change is halved and solved again
for as long as the answer still holds, so only a few weights stay changed. No search, and one full check for all of them together at the end."""
import time

import torch

from .timing import timed
from .method import SOON, WEIGHT_CAP, _least_change, _Rows, hooked, moved_by, right_before

START, MOST, LEAST = 256, 512, 8     # few weights would each have to go far, and then the sums no longer say what the block really does
GOAL, HOLD, KEEP = 1., .1, .6        # the lead aimed at, the lead a cut must leave, and how far a new answer's lead must stay up


def _onward(D, seq, b):
    """The last states of one answer. Within a round nothing before block b changes, so the first reading keeps what enters it and the ones after go on from there."""
    L = D.L; kept = getattr(D, "entered", None); ids = torch.tensor([seq])
    if kept is None or b is None: return L.dec(input_ids=ids, use_cache=False).last_hidden_state
    if (b, *seq) in kept:
        for c, (h0, kw) in enumerate(kept[(b, *seq)], b): h = L.layers[c](h0 if c == b else h, **kw); h = h[0] if isinstance(h, tuple) else h
        return L.dec.norm(h)
    got = {}; take = lambda c: lambda m, a, k: got.__setitem__(c, (a[0].detach() if c == b else None, k))
    hs = [L.layers[c].register_forward_pre_hook(take(c), with_kwargs=True) for c in range(b, L.nb)]
    try: h = L.dec(input_ids=ids, use_cache=False).last_hidden_state
    finally: [x.remove() for x in hs]
    kept[(b, *seq)] = [got[c] for c in range(b, L.nb)]; return h


def read(D, row, b=None, at=None):
    """One pass over an answer: each word's lead.  Read in full, since a quick read can be off by a hair either way. With a block, also what enters it and what its output does to every close word's lead."""
    L = D.L; ids, tg = [int(t) for t in row["ids"]], [int(t) for t in row["tg"]]; a = len(ids) - 1; seen = {}

    def tap(m, i, o): seen["x"] = i[0].detach()[0]; seen["z"] = torch.zeros_like(o, requires_grad=True); return o + seen["z"]

    with torch.set_grad_enabled(b is not None), D.fast(False), hooked([(L.dp(b), tap)] if b is not None else []):
        h = _onward(D, ids + tg[:-1], b if at is None else at)[0, a:]; lg = L.logits_of(h).float(); y = torch.tensor(tg)[:, None]
        m = lg.gather(1, y) - lg.scatter(1, y, -1e9).topk(2, -1)[0]
        if b is None: return float(m[:, 0].min())
        close = [(t, k) for t in range(len(tg)) for k in range(2) if float(m[t, k]) < GOAL]
        lines = [(torch.autograd.grad(m[t, k], seen["z"], retain_graph=True)[0][0], seen["x"], float(m[t, k]), k == 0) for t, k in close]
    return dict(lead=float(m[:, 0].min()), lines=lines, x=seen["x"], a=a)


def solve(D, ix, lines, C, ridge):
    """The least change at these weights that gives every line its lead, with none past its cap."""
    r, c = ix // D.L.d_in, ix % D.L.d_in; A = torch.stack([(g[:, r] * x[:, c]).sum(0) for g, x, *_ in lines]).float(); need = torch.tensor([v for *_, v in lines]); Q = _Rows(r, c, C, ridge)
    for _ in range(8):
        d = _least_change(A, need, Q); over = d.abs() > WEIGHT_CAP
        if not bool(over.any()): break
        Q.pen[over] += ridge * 20 * (d.abs()[over] / WEIGHT_CAP) ** 2
    return d.clamp(-WEIGHT_CAP, WEIGHT_CAP), A


@timed("the push itself")
def shoot(D, i, b, W0, beside, C, ridge):
    """One answer, one edit in block b, then the cut. True when it is back. Otherwise the weights are as they were."""
    L = D.L; p = L.dp(b); W = p.weight.detach().clone(); row = D.rows[i]; now = read(D, row, b)
    if now["lead"] > HOLD: return True   # another push already brought it back. A lead of nearly nothing still gets its push
    way = torch.zeros(now["x"].shape[0], W.shape[0]); way[now["a"]:] = W0() if callable(W0) else now["x"][now["a"]:].float() @ (W0 - W).float().T
    mine = [(g, x, m, GOAL - m) for g, x, m, first in now["lines"]]; low = [(g, x, m) for g, x, m, first in now["lines"] if first and m <= HOLD]
    news = [(r, n) for r in beside for n in [read(D, r, b)] if n["lead"] > 0]; lines = mine + [(g, x, m, KEEP - m) for _, n in news for g, x, m, _f in n["lines"]]; rows = [row] + [r for r, n in news if n["lines"]]
    S = sum((g * (g * way > 0)).T.float() @ x.float() * (1. - m) for g, x, m in low)
    if not bool((S != 0).any()): S = sum(g.T.float() @ x.float() * (1. - m) for g, x, m in low)
    order = (S.abs() / (C.diagonal() + ridge).sqrt()[None]).flatten().topk(MOST).indices; held = lambda: all(read(D, r, at=b) > HOLD for r in rows)

    def put(ix, d): w = W.clone(); w.view(-1)[ix] = L.round_w(w.view(-1)[ix] + d); p.weight.data.copy_(w)
    for n in (START, MOST):
        ix = order[:n]; d, A = solve(D, ix, [(g, x, v) for g, x, _, v in lines], C, ridge)
        if n == MOST or all(WEIGHT_CAP * float(a.abs().sum()) >= 2.5 * v for a, (*_, v) in zip(A, mine)): break
    put(ix, d); D.tick("one push back the way it came")
    if not held(): p.weight.data.copy_(W); return False
    while len(ix) > LEAST:
        few = ix[d.abs().topk(max(LEAST, len(ix) // 2)).indices]; e, _ = solve(D, few, [(g, x, min(v, KEEP - m) if k < len(mine) else v) for k, (g, x, m, v) in enumerate(lines)], C, ridge); before = p.weight.detach().clone(); put(few, e)
        if not held(): p.weight.data.copy_(before); break
        ix, d = few, e
    return True


def path_of(D, row, grad=False):
    """What every block hands on at each word of an answer (blocks, words, width). With grad, also what each block did to the words that are no longer ahead."""
    L = D.L; ids, tg = [int(t) for t in row["ids"]], [int(t) for t in row["tg"]]; a = len(ids) - 1; H, Z = {}, {}

    def keep(b): return lambda m, i, o: H.__setitem__(b, (o[0] if isinstance(o, tuple) else o).detach()[0, a:].float())

    def tap(b):
        def f(m, i, o): Z[b] = torch.zeros_like(o, requires_grad=True); return o + Z[b]
        return f
    hs = [L.layers[b].register_forward_hook(keep(b)) for b in range(L.nb)]
    try:
        with torch.set_grad_enabled(grad), D.fast(False), hooked([(L.dp(b), tap(b)) for b in range(L.nb)] if grad else []):
            lg = L.logits_of(L.dec(input_ids=torch.tensor([ids + tg[:-1]]), use_cache=False).last_hidden_state[0, a:]).float(); y = torch.tensor(tg)[:, None]; m = (lg.gather(1, y) - lg.scatter(1, y, -1e9).max(-1, keepdim=True)[0])[:, 0]
            G = [torch.autograd.grad(m[t], list(Z.values()), retain_graph=True) for t in range(len(tg)) if float(m[t]) <= HOLD] if grad else []
    finally: [h.remove() for h in hs]
    return torch.stack([H[b] for b in range(L.nb)]), [[g[0, a:].float() for g in q] for q in G]


def turned(D, i, saved):
    """For an answer found moved with no edit on record: its saved right path against its path now. The block whose own part of the change cost the words most is where it turned, and the change turned round is the way back."""
    now, G = path_of(D, D.rows[i], True)
    if not G or now.shape != saved.shape: return None
    d = now - saved.float(); put = d.clone(); put[1:] -= d[:-1]; cost = [sum(float((q[b] * put[b]).sum()) for q in G) for b in range(len(d))]; b = min(range(len(d)), key=lambda k: cost[k])
    return (b, lambda: -put[b]) if cost[b] < 0 else None


def right_path(D, i, b, W0):
    """The answer's path from when it was right, read again with the block that moved it as it was just before."""
    p = D.L.dp(b); W = p.weight.detach().clone(); p.weight.data.copy_(W0)
    try: return path_of(D, D.rows[i])[0]
    finally: p.weight.data.copy_(W)


def back(D, ids, beside=(), firm=(), saved=None):
    """Every moved answer gets one push, the quick cut, and that is it: back means saved, and on to the next. All old answers are checked once for all of them.
    The push goes where the edit that moved it was made, since that is known without looking. An answer with no edit on record goes where its path left the right one
    on file (`saved`), and so does the rare one that the first push did not bring back, once. What is still out is left for the longer way."""
    t0 = time.time(); saved = saved or {}; edit = {i: e for i in ids for e in [right_before(D, i)] if e is not None}; out = dict(ok=False, fixed=[], broke=[], weights=0, blocks=[], shot=0, landed=0)

    def by_path(which):
        at = {}
        for i in which:
            H = right_path(D, i, *edit[i]) if i in edit else saved.get(i); x = turned(D, i, H) if H is not None else None
            if x and (i not in edit or x[0] != edit[i][0]): at[i] = x
        return at
    first = {**edit, **by_path([i for i in ids if i not in edit])}; out["shot"] = len(first)
    if first: _round(D, first, beside, firm, out)
    if len(first) > 1 and not out["ok"]:   # together they got in each other's way, so each goes in by itself and what works stays
        for i, x in first.items():
            if i in D.out: _round(D, {i: x}, beside, set(firm) | set(out["fixed"]), out)
    again = by_path([i for i in first if i in edit and i in D.out])
    if again: _round(D, again, beside, firm, out)
    D.work(None); return dict(out, seconds=round(time.time() - t0, 1))


def _round(D, at, beside, firm, out):
    """One push for each, block by block, then one check of every old answer for all of them, from the first block that changed."""
    by, was, done, size = {}, {}, [], max(1., float(sum(len(q) for q in D.old.seqs))); n0 = set(D.out)
    for i, (b, _) in at.items(): by.setdefault(b, []).append(i)
    D.entered = {}
    for b, part in sorted(by.items()):
        p = D.L.dp(b); W = p.weight.detach().clone(); C = D.map(b) / size; ridge = .02 * float(C.diagonal().mean())
        done += [i for i in part if shoot(D, i, b, at[i][1], list(beside)[:4] + [D.rows[j] for j in done[-3:]], C, ridge)]
        if not torch.equal(p.weight, W): was[b] = W
    D.entered = None; out["landed"] += len(done)
    if not was: return
    low = min(was); t = time.time(); bad = set(D.broken(low)[0]); out["checking"] = round(out.get("checking", 0) + time.time() - t, 1); new = [j for j in bad if j not in n0]; most = max(was, key=lambda b: int((D.L.dp(b).weight != was[b]).sum()))
    held = [D.rows[j].get("term") or "an answer" for j in new if j in set(firm)]; why = "none came back" if not n0 - bad else f"{len(new)} others moved" if len(bad) > len(n0) or len(new) > SOON else f"it moved {', '.join(held[:3])}, which had to stay put" if held else None
    if why:
        for b, W in was.items(): D.L.dp(b).weight.data.copy_(W)
        D.checked = None; out.setdefault("why", []).append(f"{len(at)} together: {why}" if len(at) > 1 else why); return
    out["weights"] += sum(int((D.L.dp(b).weight != W).sum()) for b, W in was.items()); moved_by(D, new, (most, was[most])); D.settle_in(low); D.out = bad; out["ok"] = True
    out["fixed"] += [i for i in n0 if i not in bad]; out["broke"] = [j for j in out["broke"] if j in bad] + new; out["blocks"] += sorted(was)
