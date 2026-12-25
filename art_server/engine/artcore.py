"""ART maths, model-agnostic port of the Little Quinn runner's art.py, fastpush.py and meaningfold.py (method of Dec 20, v39).

scan: the push each case needs at every block. steer / fast_steer: the shift at the chosen block's MLP output that makes
the right word win. fold: dW = S^T X (X^T X + w Xa^T Xa + lam*meandiag*I)^-1 with every right answer held still (Xa).
meaning_basis / meaning_solve: the meaning-only fold for round 1 pass 1."""
import os, torch
from safetensors.torch import save_file, load_file


class Case:
    def __init__(self, L, item, rep_text, use_tokens=None):
        self.item = item; self.q = item["q"]
        self.prompt = L.encode(self.q)
        self.target = list(use_tokens) if use_tokens is not None else L.target_ids(rep_text, item["term"])
        self.stop_tok = L.stop_tok; self.want_stop = False

    def seq(self):
        return self.target + ([self.stop_tok] if self.want_stop else [])


@torch.no_grad()
def first_wrong(L, case):
    t = case.seq(); ids = case.prompt + t[:-1] if len(t) > 1 else case.prompt
    h = L.hidden(torch.tensor([ids]))[0]
    lg = L.logits_of(h[len(case.prompt) - 1:])
    for j, tk in enumerate(t):
        if int(lg[j].argmax()) != tk: return len(case.prompt) - 1 + j, tk, j
    return None


def site_of(L, c):
    s = first_wrong(L, c)
    if s is None and not c.want_stop:
        c.want_stop = True; s = first_wrong(L, c)
    return s


def margin(lg, tk):
    o = lg.clone(); o[tk] = -1e9
    return lg[tk] - o.max()


def site_ids(case, pos): return (case.prompt + case.seq())[:pos + 1]


def run_with(L, ids, pos, tk, shift_at=None, grads=False, keys=None):
    hs = []; zs = {}; ks = {}; outn = {}
    for b in range(L.nb):
        def hook(mod, inp, out, b=b):
            if keys is not None and b in keys: ks[b] = inp[0][0, pos].detach().clone()
            if grads:
                z = torch.zeros(out.shape[-1], requires_grad=True); zs[b] = z
                outn[b] = float(out[0, pos].norm())
                add = torch.zeros_like(out); add[0, pos] = 1.0; out = out + add * z
            if shift_at is not None and shift_at[0] == b:
                add = torch.zeros_like(out); add[0, pos] = 1.0; out = out + add * shift_at[1]
            return out
        hs.append(L.dp(b).register_forward_hook(hook))
    try:
        with torch.set_grad_enabled(grads or (shift_at is not None and shift_at[1].requires_grad)):
            h = L.hidden(torch.tensor([ids]))[0, pos]
            m = margin(L.logits_of(h), tk); g = None
            if grads:
                m.backward(); g = {b: zs[b].grad.detach().clone() for b in zs}
    finally:
        for x in hs: x.remove()
    return float(m), g, ks, outn


def scan(L, cases, sites, cap=()):
    rows = []
    for c, (pos, tk, j) in zip(cases, sites):
        m, g, _, outn = run_with(L, site_ids(c, pos), pos, tk, grads=True)
        rows.append([max(0.0, 2.0 - m) / (float(g[b].norm()) * outn[b] + 1e-9) for b in range(L.nb)])
    t = torch.tensor(rows)
    return t.median(0).values.tolist(), rows


def steer(L, case, site, b, tau=2.0, iters=5):
    pos, tk, j = site; ids = site_ids(case, pos)
    s = torch.zeros(L.d_out)
    for it in range(iters):
        sv = s.clone().requires_grad_(True)
        def hook(mod, inp, out):
            add = torch.zeros_like(out); add[0, pos] = 1.0
            return out + add * sv
        h = L.dp(b).register_forward_hook(hook)
        try:
            with torch.enable_grad():
                hh = L.hidden(torch.tensor([ids]))[0, pos]
                m = margin(L.logits_of(hh), tk); m.backward()
        finally: h.remove()
        if float(m) >= tau: break
        g = sv.grad; s = s + (tau + 0.5 - float(m)) * g / (g @ g)
    m2, _, ks, _ = run_with(L, ids, pos, tk, shift_at=(b, s), keys=[b])
    return s, m2, ks[b]


def _lin(m, g, tau): return max(0.0, tau + 0.5 - m) * g / (g @ g)


def fast_steer(L, cases, sites, b, tau, fold_from):
    """Two-pass quick push (reviewer, Dec 19): one gradient per miss, fold, one more gradient per miss with that fold applied."""
    first = []
    for c, s in zip(cases, sites):
        pos, tk, _ = s
        m, g, ks, _ = run_with(L, site_ids(c, pos), pos, tk, grads=True, keys=[b])
        first.append((_lin(m, g[b], tau), m, ks[b]))
    dW = fold_from(first); old = apply(L, b, dW)
    try:
        out = []
        for (s1, m0, x), c, s in zip(first, cases, sites):
            pos, tk, _ = s
            m2, g2, _, _ = run_with(L, site_ids(c, pos), pos, tk, grads=True, keys=[])
            out.append((s1 + _lin(m2, g2[b], tau), m2, x))
    finally:
        L.dp(b).weight.data.copy_(old)
    return out


@torch.no_grad()
def keys_multi(L, items, blocks):
    """Down-projection inputs at the answer positions (prompt end + first 3 reply tokens), for several blocks at once."""
    rows = {b: [] for b in blocks}
    for x in items:
        tk = list(x.get("tokens", []))[:3]; ids = L.encode(x["q"]) + tk; got = {}; hs = []
        for b in blocks:
            def grab(mod_, inp, out_, b=b): got[b] = inp[0][0].detach().clone()
            hs.append(L.dp(b).register_forward_hook(grab))
        try: L.hidden(torch.tensor([ids]))
        finally:
            for h in hs: h.remove()
        n0 = len(ids) - len(tk) - 1
        for b in blocks: rows[b].append((x.get("cid"), got[b][n0:]))
    return rows


def fold(X, S, Xa, w=1.0, lam=1e-3):
    X = X.double(); S = S.double(); Xa = Xa.double()
    A = X.T @ X + w * (Xa.T @ Xa)
    A = A + lam * A.diagonal().mean() * torch.eye(A.shape[0], dtype=torch.float64)
    return torch.linalg.solve(A, X.T @ S).T.float()


def meaning_basis(L, rows, b, r=64, ridge=1e-2):
    tk = [x for x in rows if x["set"].startswith(("teach", "ex"))]
    grp = {}
    for (cid, k_), x in zip(keys_multi(L, tk, [b])[b], tk):
        grp.setdefault((cid, x["set"].split(":")[1]), []).append(k_[0].double())
    d = L.d_in
    W = torch.zeros(d, d, dtype=torch.float64); mus = []
    for v in grp.values():
        K = torch.stack(v); mu = K.mean(0); mus.append(mu)
        if len(v) > 1: Z = K - mu; W += Z.T @ Z
    M = torch.stack(mus); M = M - M.mean(0); Bm = M.T @ M; W = W / len(grp)
    W = W + ridge * float(W.diagonal().mean()) * torch.eye(d, dtype=torch.float64)
    Li = torch.linalg.inv(torch.linalg.cholesky(W)); ev, U = torch.linalg.eigh(Li @ Bm @ Li.T)
    Qm, _ = torch.linalg.qr(Li.T @ U[:, -min(r, d):])
    return Qm


def meaning_solve(X, S, Xa, Qm, lam=1e-3):
    Xq = X.double() @ Qm; Xaq = Xa.double() @ Qm; A = Xq.T @ Xq + Xaq.T @ Xaq
    A = A + lam * float(A.diagonal().mean()) * torch.eye(A.shape[0], dtype=torch.float64)
    return (torch.linalg.solve(A, Xq.T @ S.double()).T @ Qm.T).float()


def apply(L, b, dW):
    w = L.dp(b).weight; old = w.detach().clone()
    w.data.copy_(L.round_w(old + dW))
    return old


def score(rows): return sum(bool(r["hit"]) for r in rows), len(rows)


def save_state(folder, L, edited, base):
    os.makedirs(folder, exist_ok=True); moved = {}
    for b in edited:
        save_file({"w": L.dp(b).weight.detach().to(L.store_dtype).clone()}, os.path.join(folder, f"down{b:03d}.safetensors"))
        d = L.dp(b).weight.detach() - base[b]
        moved[b] = dict(changed=int((d != 0).sum()), total=d.numel(), rel=float(d.norm() / base[b].norm()))
    return moved


def load_state(L, folder):
    ed = []
    if folder and os.path.isdir(folder):
        for f in sorted(os.listdir(folder)):
            if f.startswith("down") and f.endswith(".safetensors"):
                b = int(f[4:-12]); L.dp(b).weight.data.copy_(load_file(os.path.join(folder, f))["w"].float()); ed.append(b)
    return ed
