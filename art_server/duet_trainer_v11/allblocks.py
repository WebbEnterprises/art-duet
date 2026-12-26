"""Where a missed answer needs its change: the map of every block, then the real edit at the few it points to.

One way back through the model reads what every weight of every block does to the lead of each losing word over the words that beat it. From that each block gets
its own smallest solved edit, and the blocks are lined up by how little it would stir the old answers. The first few are tried for real, in one batched pass that answers the
question once with each block's edit in place. Blocks that get it right go down to 16 and 8. When none does, they get up to 128 weights, and then the
model is read again from the closest ones' own edits. When that isn't enough either, the closest block gets more weights. The word's place in line and its gap to the winner are read before and after."""
import time
import torch
from . import method as M

SEEN = 1200       # how many words of the old answers are kept for the map of each block's inputs
FRESH = 10        # edits kept before those words are read again
WIDE = 3.5          # a word this far behind the winner gets the most weights at once
ENOUGH = 3        # blocks that could get there at the very most, before the first size is large enough to start with
FEW = 4           # blocks whose edit is tried for real first, the ones the map says need the least movement
LATE, MORE = 2 / 3, 4   # and up to this many more from the last third, where a repair is quickest: every check starts at the edited block


class Seen:
    """What the old answers feed into every block, word by word, so how much any few weights disturb them is read off without another pass. Answer words count four times."""
    @torch.no_grad()
    def __init__(s, D):
        L, B = D.L, D.old; D.seen = None; got = {b: [] for b in range(L.nb)}; n = 0; at = None; g = torch.Generator().manual_seed(0); s.rows = len(B.rows)
        def take(b): return lambda m, a: got[b].append((a[0][at[0], at[1]].float() * at[2]).to(torch.bfloat16))
        hk = [L.dp(b).register_forward_pre_hook(take(b)) for b in range(L.nb)]; part = -(-SEEN // max(1, min(3, len(B.B))))   # a share from each batch, so short and long answers both count
        try:
            with D.fast():
                for j in torch.randperm(len(B.B), generator=g).tolist():
                    j = [i for i in B.B[j] if i is not None]; k0 = max(len(B.seqs[i]) for i in j); w = torch.zeros(len(j), k0)
                    for k, i in enumerate(j): w[k, :len(B.seqs[i])] = 1.; w[k, len(B.rows[i]["ids"]) - 1:len(B.seqs[i])] = 4.
                    ix = (w > 0).nonzero(); ix = ix[torch.randperm(len(ix), generator=g)[:min(part, SEEN - n)]]; at = (ix[:, 0], ix[:, 1], w[ix[:, 0], ix[:, 1]].sqrt()[:, None]); n += len(ix)
                    D.tick(); L.dec(input_ids=torch.tensor([B.seqs[i] + [B.seqs[i][-1]] * (k0 - len(B.seqs[i])) for i in j]), use_cache=False)
                    if n >= SEEN: break
        finally: [x.remove() for x in hk]
        s.X = {b: torch.cat(got.pop(b)) for b in range(L.nb)}; s.n = n; s.diag = {b: (x.float() ** 2).sum(0) / n for b, x in s.X.items()}; s.ridge = {b: .02 * float(v.mean()) for b, v in s.diag.items()}; s.edits = 0

    def bend(s, b): return (s.diag[b] + s.ridge[b]).sqrt()


class _Few(M._Rows):
    """The same map as an edit at one block uses, worked out for the chosen weights alone."""
    def __init__(s, rows, cols, seen, b):
        s.pen = torch.zeros(len(rows)); s.ridge = seen.ridge[b]; s.g = [(rows == r).nonzero().flatten() for r in rows.unique()]; X = [seen.X[b][:, cols[g]].float() for g in s.g]; s.maps = [x.T @ x / seen.n for x in X]
    def __call__(s, B):
        out = torch.empty_like(B)
        for g, C in zip(s.g, s.maps): out[g] = torch.cholesky_solve(B[g], M.chol(C + torch.diag(s.ridge + s.pen[g])))
        return out


def _least(A, need, Q):
    for _ in range(5):
        d = M._least_change(A, need, Q); over = d.abs() > M.WEIGHT_CAP
        if not bool(over.any()): break
        Q.pen[over] += Q.ridge * 20 * (d[over].abs() / M.WEIGHT_CAP) ** 2
    return d.clamp(-M.WEIGHT_CAP, M.WEIGHT_CAP)


class All:
    """The questions, once for every block, each copy with its own block's edit."""
    def __init__(s, D, rows, bank=None):
        s.D, s.L, s.rows, s.m = D, D.L, rows, len(rows); s.one = M.Bank(D.L, D.fast, rows, list(range(D.L.nb))); s.base = {}; s.ranks = {}; s.want = {}

    def _run(s, n, E, tap=None):
        """The questions of batch n answered with each block's edit in place: {block: its last states}. Nothing before an edit differs, so each copy joins at its own block. `tap(b, x, o)` sees and may change what that block writes."""
        L, act, di, m = s.L, sorted(E), s.L.d_in, len(s.one.B[n]); H = None; on = []
        def wide(v, k): return v.repeat(k, *[1] * (v.dim() - 1)) if torch.is_tensor(v) and v.dim() and v.shape[0] == m and m > 1 else tuple(wide(x, k) for x in v) if isinstance(v, tuple) else v
        for c in range(act[0], L.nb):
            h = s.one.h[n].get(c); hk = []
            if c in E:
                on.append(c); H = h if H is None else torch.cat([H, h]); ix, d = E[c]; r, q = ix // di, ix % di
                def f(mod, i, o, c=c, r=r, q=q, d=d):
                    x = i[0][-m:]; new = o[-m:].index_add(2, r, (x[:, :, q] * d).to(o.dtype)); new = tap(c, x, new) if tap else new; return torch.cat([o[:-m], new])
                hk = [(L.dp(c), f)]
            with M.hooked(hk): H = L.layers[c](H, **{q: wide(v, len(on)) for q, v in s.one.kw[n][c].items()})
            H = H[0] if isinstance(H, tuple) else H
        H = L.dec.norm(H); return {b: H[k * m:(k + 1) * m] for k, b in enumerate(on)}

    def read(s, rivals, lo=0):
        """Every block's lines before any edit, from block `lo` on: the slope at its output and its input for each word that loses, or nearly does, against each rival. Also each word's place in line and its gap."""
        L = s.L; out = []
        for n, j in enumerate(s.one.B):
            X, Z = {}, {}
            def tap(b):
                def f(m, i, o): X[b] = i[0].detach(); Z[b] = torch.zeros_like(o, requires_grad=True); return o + Z[b]
                return f
            with torch.enable_grad(), s.D.fast(), M.hooked([(L.dp(b), tap(b)) for b in range(lo, L.nb)]):
                h = s.one.run(n, lo); m, top = s.one.lead(h, n, rivals); P = s.one.pos[n]; lg = L.logits_of(h[P["k"], P["p"]].detach()).float(); low = m[:, 0].detach(); s.D.words(s.one, n, low, "edit")
                for a in range(len(low)): w = (j[int(P["k"][a])], int(P["t"][a])); s.ranks[w] = (int((lg[a] > lg[a, P["y"][a]]).sum()) + 1, float(low[a]))
                for t in range(int(P["t"].max()) + 1):
                    for r in range(rivals):
                        sel = ((P["t"] == t) & (m[:, r].detach() < 3.)).nonzero().flatten()
                        if not len(sel): continue
                        g = torch.autograd.grad(m[sel, r].sum(), [Z[b] for b in range(lo, L.nb)], retain_graph=True)
                        for a in sel.tolist(): k = int(P["k"][a]); e = len(s.one.seqs[j[k]]); out.append(([x[k, :e].float().clone() for x in g], [X[b][k, :e].float() for b in range(lo, L.nb)], float(m[a, r]), (j[k], t, int(top[a, r])))); s.want.setdefault((j[k], t), {int(P["y"][a])}).add(int(top[a, r]))
                for a in range(len(low)):   # only the scores of the right word and its rivals are kept
                    w = (j[int(P["k"][a])], int(P["t"][a])); s.base[w] = {v: float(lg[a, v]) for v in s.want.get(w, ())}
        return {b: [(g[b - lo], x[b - lo], m, w) for g, x, m, w in out] for b in range(lo, L.nb)}

    @torch.no_grad()
    def check(s, E):
        """The questions answered once with each block's edit in place. The weakest word's lead for every block, and each word's scores."""
        low = {b: 99. for b in E}; full = {}
        for n, j in enumerate(s.one.B if E else ()):
            with s.D.fast(): out = s._run(n, E)
            P = s.one.pos[n]
            for b, h in out.items():
                ld = s.one.lead(h, n)[0][:, 0]; lg = s.L.logits_of(h[P["k"], P["p"]]).float()
                for a in range(len(ld)): low[b] = min(low[b], float(ld[a])); w = (j[int(P["k"][a])], int(P["t"][a])); full[(b, *w)] = ({v: float(lg[a, v]) for v in s.want.get(w, ())}, int(P["y"][a]))
        return low, full

    def again(s, E, rivals):
        """The lines read once more, for each block from its own edit."""
        out = {b: [] for b in E}
        for n, j in enumerate(s.one.B):
            X, Z = {}, {}
            def tap(b, x, o): X[b] = x.detach(); Z[b] = torch.zeros_like(o, requires_grad=True); return o + Z[b]
            with torch.enable_grad(), s.D.fast():
                got = s._run(n, E, tap); P = s.one.pos[n]
                for b, h in got.items():
                    m, top = s.one.lead(h, n, rivals)
                    for t in range(int(P["t"].max()) + 1):
                        for r in range(rivals):
                            sel = ((P["t"] == t) & (m[:, r].detach() < 3.)).nonzero().flatten()
                            if not len(sel): continue
                            g = torch.autograd.grad(m[sel, r].sum(), Z[b], retain_graph=True)[0]
                            for a in sel.tolist(): k = int(P["k"][a]); e = len(s.one.seqs[j[k]]); out[b].append((g[k, :e].float().clone(), X[b][k, :e].float(), float(m[a, r]), (j[k], t, int(top[a, r]))))
        return out


@M.timed("trying the edit at every block")
def everywhere(D, rows, sizes=(8, 16, 32, 128), start=32, rivals=2, see=lambda *a: None, skip=(), lo=0):
    """{block: (weights, lead, which, by how much)} for the blocks whose own small edit gets every row right, and what was seen on the way. `lo`: the first block looked at."""
    L = D.L; t0 = time.time()
    if getattr(D, "seen", None) is None or D.seen.edits >= FRESH or len(D.old.rows) > 1.3 * D.seen.rows: D.seen = Seen(D)
    S, di = D.seen, L.d_in; t1 = time.time(); Q = All(D, rows); F = Q.read(rivals, lo); every = range(lo, L.nb); D.tick(); order, line, how = {}, [], {}; won, best = {}, {}
    for b in every if F[lo] else (): order[b] = (sum((max(0., 1 - m) + .1) * (g.T @ x) for g, x, m, _ in F[b]).abs() / S.bend(b)[None]).flatten().topk(sizes[-1]).indices
    t2 = time.time()

    def real(b, ix, d):
        """The move as the model can hold it, in its own number type."""
        w = L.dp(b).weight.data[ix // di, ix % di]; return ix, (L.round_w(w + d) - w).float()

    def go(size, act, tries):
        """One size at these blocks: solved, checked for real, and corrected by how far each word really came."""
        if not act: return act
        need = {b: [1 - m for *_, m, _ in F[b]] for b in act}
        for t in range(tries):
            see(size, won, act, sorted(best)); E, A = {}, {}
            for b in act:
                if b in won: j, d = won[b][2:]; ix = j[(d.abs() * S.bend(b)[j % di]).topk(size).indices]
                else: ix = order[b][:size]
                r, c = ix // di, ix % di; A[b] = torch.stack([(g[:, r] * x[:, c]).sum(0) for g, x, *_ in F[b]]); E[b] = real(b, ix, _least(A[b], torch.tensor(need[b]), _Few(r, c, S, b)))
            low, full = Q.check(E); D.tick(); rest = []
            for b in act:
                if b not in best or low[b] > best[b][1]: best[b] = (size, low[b], *E[b])
                if low[b] >= .3 or low[b] > .1 and t: won[b] = (size, low[b], *E[b]); continue
                new = []
                for (g, x, m, (i, w, tok)), p, old in zip(F[b], (A[b] @ E[b][1]).tolist(), need[b]):
                    lg, y = full[b, i, w]; l0 = Q.base[i, w]; m0 = float(l0[y] - l0[tok]); gain = float(lg[y] - lg[tok]) - m0
                    new.append(1 - m0 if m0 >= 1 else min(3., max(.5, (1 - m0) / gain)) * p if gain > .05 and p > 1e-3 else 1.5 * old)
                need[b] = new; rest.append(b)
            act = rest
            if not act or len(won) >= ENOUGH: break   # enough blocks to choose from
        see(size, won, act, sorted(best)); return act

    def further(left):
        """The map read once more from where the closest blocks' own edits got to, twice at the most."""
        for few in (6, 4):
            if won or not left: break
            left = sorted(left, key=lambda b: -best[b][1])[:few]; E = {b: best[b][2:] for b in left}; G = Q.again(E, rivals); T = {}
            for b in left:
                ix = order[b][:sizes[-1]]; d0 = torch.zeros(sizes[-1]); at = {int(v): k for k, v in enumerate(ix)}
                for v, e in zip(E[b][0].tolist(), E[b][1].tolist()):
                    if v in at: d0[at[v]] = e
                r, c = ix // di, ix % di
                if not G[b]: continue
                A = torch.stack([(g[:, r] * x[:, c]).sum(0) for g, x, *_ in G[b]]); T[b] = real(b, ix, _least(A, torch.tensor([1 - m for *_, m, _ in G[b]]) + A @ d0, _Few(r, c, S, b)))
            low, _ = Q.check(T); D.tick()
            for b in T:
                if low[b] > best[b][1]: best[b] = (sizes[-1], low[b], *T[b])
                if low[b] > .1: won[b] = (sizes[-1], low[b], *T[b])
            left = [b for b in left if b not in won]

    if F[lo]:
        def reach(b, size): ix = order[b][:size]; r, c = ix // di, ix % di; return min(m + M.WEIGHT_CAP * float((g[:, r] * x[:, c]).sum(0).abs().sum()) for g, x, m, _ in F[b])
        while start < sizes[-1] and sum(reach(b, start) >= .5 for b in every) < ENOUGH: start = next(x for x in sizes if x > start)   # the gap to the winner says how many weights are worth trying first
        if min(m for _, _, m, _ in F[lo]) < -WIDE: start = sizes[-1]
        def moves(b, size):
            """How much the edit this block needs would stir the old answers, solved on the map alone. Blocks whose weights can't close the gap come last, by what they leave open."""
            ix = order[b][:size]; r, c = ix // di, ix % di; A = torch.stack([(g[:, r] * x[:, c]).sum(0) for g, x, *_ in F[b]]); need = torch.tensor([1 - m for *_, m, _ in F[b]]); few = _Few(r, c, S, b); d = _least(A, need, few); left = max(0., float((need - A @ d).max()))
            return left > .5, left if left > .5 else sum(float(d[i] @ C @ d[i]) for i, C in zip(few.g, few.maps)) ** .5
        for size in dict.fromkeys((start, sizes[-1])):
            how = {b: moves(b, size) for b in every}; line = sorted(how, key=lambda b: (b in skip, how[b])); D.tick(); first = [*line[:FEW], *[b for b in line[FEW:] if b >= LATE * L.nb and b not in skip][:MORE]]; go(size, first, 2)   # once every block was tried, the ones that came closest go first
            if not won and size == sizes[-1]: further(first)   # the straight line was too short for the likeliest ones: read again from where each one's edit got to. When that isn't enough either, more weights at the closest one cost less time than this many at the blocks the map puts last
            if won: start = size; break
        if len(won) >= 1:
            for size in [x for x in reversed(sizes) if x < start]: go(size, [b for b in won if won[b][0] == sizes[sizes.index(size) + 1]], 1)
    return won, dict(line=line, how=how, ranks=Q.ranks, best=best, order=order, seconds=dict(old=round(t1 - t0, 1), read=round(t2 - t1, 1), tried=round(time.time() - t2, 1)))
