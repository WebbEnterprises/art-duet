"""The teaching maths of Duet's ART skill, for any model the site's Learner can load.

family lesson  2 to 4 related ideas, 16 wordings each, written into three blocks together, cut to about 10,000 weights
tiny edit      one block picked by trial, 8 to 4,096 weights, no weight moved by more than 0.08; for misses, look-alikes and broken answers
nudge          a live push at the first wrong word that keeps the words already right; it shows which blocks can carry the answer
full check     every protected answer, whole reply and stop, before anything is saved

An answer row is a dict: ids (the prompt), tg (the reply's tokens and its stop), and for grading q, forms, rivals, term, cid."""
import collections, contextlib, re, time
from itertools import zip_longest
import torch, torch.nn.functional as F
from ..engine.learner import clean, grade
from . import cpu
from .longer import mark, most
from .timing import timed
from . import recheck as RC, timing

FAMILY_AT = (18 / 24, 20 / 24, 21 / 24)                                    # where in the model a family lesson is written
TRIAL_AT = (6 / 24, 10 / 24, 14 / 24, 17 / 24, 20 / 24, 22 / 24)           # blocks the tiny edit tries
SIZES = (8, 32, 128, 512, 1024, 2048, 4096)
LONG_FROM = 128    # a whole sentence never fits in 8 or 32 weights, so an explanation starts here
PATIENT = 120  # seconds in which a part-right edit is passed over for the next size without the full check of old answers; after that the best one so far is kept to fall back on
LONG_TRIAL = 1024  # and a block is tried with as many as a sentence usually takes, so the first block that works can go straight on
WIN, STOP_AT, WEIGHT_CAP = 2.5, 0.0, 0.08
TOO_MANY = 15   # an edit that newly breaks more old answers than this is too broad and is never kept


FIRST = (20 / 24, 22 / 24, 17 / 24, 14 / 24, 10 / 24, 6 / 24)              # the order they are tried in. The first three nearly always hold the answer, disturb the fewest old ones and are the quickest to test
MAPS = 8   # how many blocks keep their map of what the old answers feed in
FINE = 2          # a block whose own edit moves this many old answers or fewer is taken without asking the next one
EASY_FROM, EASY = 128, 128   # the later block that most of the lesson's small repairs ended in gets one try at EASY_FROM weights, cut down to what carries it. When EASY or fewer do it and no old answer moves, the other blocks aren't looked at
LOOK, TOP, MOVED, EARLY, FARTHEST = 4, 8, 24, 4, 480   # of the blocks whose own edit gets the answer: how many are asked at the most what they move, how many stay in line, how many weights one moved old answer counts for, and how many the first block costs over the last for every protected answer, because each check of them runs through all the blocks after the edit (never more than FARTHEST in all)
def likely(L, blocks): return sorted(blocks, key=lambda b: min(range(len(FIRST)), key=lambda i: abs(FIRST[i] * L.nb - b)))
def at(L, places): return sorted({min(L.nb - 1, max(0, round(p * L.nb))) for p in places})


# ---------- fast multiplies ----------
def _no_waste(L):
    """Models with gated-delta layers pad every short prompt to 64 places before their maths. Same maths, only as long as the prompt."""
    import sys
    mod = sys.modules.get(type(L.layers[0]).__module__); old = getattr(mod, "torch_chunk_gated_delta_rule", None)
    if old is None or getattr(old, "_duet", 0): return
    def f(query, *a, **k):
        if not a[4:] and "chunk_size" not in k and query.shape[1] < 64: k["chunk_size"] = query.shape[1]
        return old(query, *a, **k)
    f._duet = 1; mod.torch_chunk_gated_delta_rule = f
    for m in L.dec.modules():
        if getattr(m, "chunk_gated_delta_rule", None) is old: m.chunk_gated_delta_rule = f


class Fast:
    """Runs big multiplies in 16-bit where this processor does that faster. Screens use it; decisions near zero are re-checked in full."""
    def __init__(s, L):
        s.on = False; s.better = False; edited = {id(m) for m in L._down}; few = sum(p.numel() for p in L.model.parameters()) < 2.5e9; _no_waste(L)
        for m in L.dec.modules():
            if isinstance(m, torch.nn.Linear): s._wrap(m, few and id(m) not in edited)   # weights that never change keep a ready 16-bit copy
        x = torch.randn(1024, L.d_in); w = torch.randn(L.d_out, L.d_in); t = []
        for dt in (torch.float32, torch.bfloat16):
            a, b = x.to(dt), w.to(dt); F.linear(a, b); t0 = time.perf_counter()
            for _ in range(6): F.linear(a, b)
            t.append(time.perf_counter() - t0)
        s.better = t[1] < .8 * t[0]

    def _wrap(s, m, ready):
        old = m.forward; w = []
        def f(x):
            if not s.on: return old(x)
            if ready and not w: w.append(m.weight.detach().to(torch.bfloat16))
            o = F.linear(x.to(torch.bfloat16), w[0] if ready else m.weight.to(torch.bfloat16)).float()
            return o if m.bias is None else o + m.bias
        m.forward = f

    @contextlib.contextmanager
    def __call__(s, want=True):
        a = s.on; s.on = bool(want and s.better)
        try: yield
        finally: s.on = a


# ---------- answers carried through the model block by block ----------
class Bank:
    """A set of answers, batched, with the states entering the blocks in `keep` stored, so an edit at block b only re-runs b onward."""
    work = None   # when someone wants to know: for each kind of work, how many rows went through how many blocks, and how many rows were read
    lazy = False  # the targeted check leaves batches unread when an edit is kept. With this on, such a batch is brought up to date once, as far as the next read needs, and that is stored
    def __init__(s, L, fast, rows, keep, bs=32, exact=False, label=None, spots=None):
        s.label = label; s.spots, s.whole = spots, None   # spots: with caching off, the blocks a smaller set is read at. whole: where that set's batches were cut from
        s.L, s.fast, s.rows, s.exact = L, fast, rows, exact; s.seqs = [list(r["ids"]) + list(r["tg"][:-1]) for r in rows]; s.keep = sorted(set(keep)); s.bs = bs
        s.B = s._share(range(len(rows)))
        s.h, s.kw, s.pos, s.top, s.nx, s.first = [], [], [], [], {}, [0.] * len(rows)   # first: every lead, from the same pass that stores the states. nx: states of the edit on trial. top: states past this block were taken during a trial edit and can't be reused
        for n, j in enumerate(s.B): s._enter(j); s._pulse("reading", n)

    def _share(s, ix):
        """Batches of about the same length. The quiet text gets its own, because only the protected answers are read on every check."""
        out = []
        for q in (False, True):
            od = sorted((i for i in ix if bool(s.rows[i].get("quiet")) == q), key=lambda i: len(s.seqs[i])); out += [od[k:k + s.bs] for k in range(0, len(od), s.bs)]
        return out

    def tidy(s):
        """Answers join a few at a time, and many tiny batches are slow to read. Once there are enough of them they become one. Only with nothing on trial in the weights."""
        small = [n for n, j in enumerate(s.B) if sum(i is not None for i in j) <= s.bs // 3]
        if len(small) < 5: return
        ix = [i for n in small for i in s.B[n] if i is not None]
        for n in reversed(small): [x.pop(n) for x in (s.B, s.h, s.kw, s.pos, s.top)]
        s.nx = {}
        for j in s._share(ix): s.B.append(j); s._enter(j)

    def ready(s, n, b):
        """The stored states of batch n up to block b, brought up to date first when an edit was kept without reading them."""
        if s.top[n] is not None and s.top[n] < b:
            if s.lazy: s.reach(n, b); return s.h[n]   # only as far as it is asked for
            with torch.no_grad(), s.fast(not s.exact): s.run(n, s.top[n], store=True)
        return s.h[n]

    def count(s, n, blocks, read=True):
        """When the work is being counted: batch n went through this many blocks, under whatever kind of work is going on."""
        if s.work is not None: w = s.work.setdefault(timing._open[-1][0] if timing._open else "untimed", [0, 0]); w[0] += len(s.B[n]) * blocks; w[1] += len(s.B[n]) * bool(read)

    def reach(s, n, b):
        """Batch n's stored states brought up to date as far as block b, and no further. An edit was kept without reading this batch, so what it
        stored past that edit's block is out of date. Only the blocks from there to b are run, with nothing on trial in them, and what enters each
        stored block on the way is stored. A read from block b on a batch like this would otherwise run those same blocks again every time."""
        t = s.top[n]; c1 = max(c for c in s.keep if c <= b)
        if t is None or t >= c1: return
        c0 = max(c for c in s.keep if c <= t); h = s.h[n][c0]; s.count(n, c1 - c0, read=False)
        with torch.no_grad(), s.fast(not s.exact):
            for c in range(c0, c1):
                if c > c0 and c in s.keep: s.h[n][c] = h.detach().clone()
                h = s.L.layers[c](h, **s.kw[n][c]); h = h[0] if isinstance(h, tuple) else h
        s.h[n][c1] = h.detach().clone(); s.top[n] = c1

    def _pulse(s, what, n):
        """Long passes over the old answers say how far they are."""
        if s.label: PULSE(f"{what} {min((n + 1) * s.bs, len(s.rows))} of {len(s.rows)} {s.label}")

    def extend(s, rows, top=None):
        a = len(s.rows); s.rows = s.rows + list(rows); s.first += [0.] * len(rows); s.seqs += [list(r["ids"]) + list(r["tg"][:-1]) for r in rows]; 
        for j in s._share(range(a, len(s.rows))): s.B.append(j); s._enter(j, top)

    def _enter(s, j, top=None):
        L = s.L; k = max(len(s.seqs[i]) for i in j); kw, h, hs = {}, {}, []
        for c in range(s.keep[0], L.nb):
            def f(mod, a, kws, c=c):
                kw[c] = {q: v for q, v in kws.items() if q != "hidden_states"}
                if c in s.keep: h[c] = (a[0] if a else kws["hidden_states"]).detach().clone()
            hs.append(L.layers[c].register_forward_pre_hook(f, with_kwargs=True))
        try:   # nothing in the model looks ahead, so padding on the right never reaches a real position
            with torch.no_grad(), s.fast(not s.exact): o = L.dec(input_ids=torch.tensor([s.seqs[i] + [s.seqs[i][-1]] * (k - len(s.seqs[i])) for i in j]), use_cache=False)
        finally:
            for x in hs: x.remove()
        s.h.append(h); s.kw.append(kw); s.top.append(top); s.pos.append(s._spots(j))
        with torch.no_grad(), s.fast(not s.exact):
            for i, v in zip(j, s._weakest(o.last_hidden_state, len(s.pos) - 1, j)): s.first[i] = v

    def part(s, ix):
        """A smaller set for these answers alone, cut out of the states already stored here. Nothing is run again."""
        P = object.__new__(Bank); P.label = None; P.spots, P.whole = s.spots, [] if s.spots else None; P.L, P.fast, P.exact, P.keep, P.bs = s.L, s.fast, s.exact, s.keep, s.bs; P.rows, P.seqs, P.first = [s.rows[i] for i in ix], [s.seqs[i] for i in ix], [s.first[i] for i in ix]; P.lazy = s.lazy
        P.B, P.h, P.kw, P.pos, P.top, P.nx = [], [], [], [], [], {}; at = {i: k for k, i in enumerate(ix)}
        for n, j in enumerate(s.B):
            mine = [k for k, i in enumerate(j) if i in at]
            if not mine: continue
            t = torch.tensor(mine); full = len(j); cut = lambda v: v[t] if torch.is_tensor(v) and v.dim() and v.shape[0] == full and full > 1 else tuple(cut(x) for x in v) if isinstance(v, tuple) else v
            J = [at[j[k]] for k in mine]; P.B.append(J); P.h.append({c: h[t] for c, h in s.h[n].items()}); P.kw.append({c: {q: cut(v) for q, v in kw.items()} for c, kw in s.kw[n].items()}); P.top.append(s.top[n]); P.pos.append(P._spots(J))
            if s.spots: P.whole.append(dict(h=s.h[n][0], kw=s.kw[n], t=t, at={}))
        return P

    def _entering(s, n, c):
        """Caching off: what enters block c for a set cut out of a bigger batch, read in that whole batch. A 16-bit pass rounds a little differently in a
        batch of another size, so this is what makes a repair come out the same with caching on and off. It stays only as long as the small set does."""
        W = s.whole[n]
        if c not in W["at"]:
            with torch.no_grad(), s.fast(not s.exact):
                h = W["h"]
                for k in range(c): h = s.L.layers[k](h, **W["kw"][k]); h = h[0] if isinstance(h, tuple) else h
            W["at"][c] = h[W["t"]].clone()
        return W["at"][c]

    def _spots(s, j):
        """Where each answer word of a batch sits, and which word it is."""
        R = s.rows
        return dict(k=torch.tensor([a for a, i in enumerate(j) for _ in R[i]["tg"]]), p=torch.tensor([len(R[i]["ids"]) - 1 + c for i in j for c in range(len(R[i]["tg"]))]),
                    y=torch.tensor([t for i in j for t in R[i]["tg"]]), t=torch.tensor([c for i in j for c in range(len(R[i]["tg"]))]))

    def reseat(s, ix):
        """These answers are now given in other words that are just as right, so they are stored again with the words they have."""
        ix = set(ix); s.nx = {}
        for n in reversed(range(len(s.B))):
            j = [None if i in ix else i for i in s.B[n]]
            if j.count(None) == s.B[n].count(None): continue
            if any(i is not None for i in j): s.B[n] = j; continue   # its place stays empty. The rest of the batch keeps its states and its size, so nothing in it is read again or rounds differently
            for x in (s.B, s.h, s.kw, s.pos, s.top): x.pop(n)
        for i in ix: s.seqs[i] = list(s.rows[i]["ids"]) + list(s.rows[i]["tg"][:-1])
        for j in s._share(ix): s.B.append(j); s._enter(j)

    def _weakest(s, h, n, j): return torch.full((len(j),), 99.).scatter_reduce(0, s.pos[n]["k"], s.lead(h, n)[0][:, 0], "amin").tolist()

    def accept(s, b):
        """The edit just checked is kept: its states become the stored ones, with no second pass."""
        if not s.nx or any(n not in s.nx and any(i is not None and not s.rows[i].get("quiet") for i in j) for n, j in enumerate(s.B)): return False
        s.follow(b); return True   # quiet text: what enters this block still holds, later ones are read when they're needed

    def follow(s, b):
        """The same for a set that was only partly read: a batch the check didn't need is read on from block b when it's next asked for."""
        for n in range(len(s.B)):
            if n in s.nx: s.h[n].update(s.nx[n]); s.top[n] = None
            else: s.top[n] = b if s.top[n] is None else min(b, s.top[n])
        s.nx = {}

    def run(s, n, b, store=False, taps=None):
        """Final states of batch n, run from block b. taps[c](layer output) may replace a layer's output."""
        if s.lazy and taps is None and s.top[n] is not None and s.top[n] < b: s.reach(n, b)
        if s.top[n] is not None: b = min(b, s.top[n])
        c0 = max(c for c in s.keep if c <= b); L = s.L; c1 = max((c for c in s.spots or () if c <= b), default=0) if s.whole else 0
        if c1: c0, h = c1, s._entering(n, c1)
        else: h = s.h[n][c0]
        s.count(n, L.nb - c0)
        for c in range(c0, L.nb):
            if store and c in s.keep: (s.nx.setdefault(n, {}) if store == "next" else s.h[n])[c] = h.detach().clone()
            h = L.layers[c](h, **s.kw[n][c]); h = h[0] if isinstance(h, tuple) else h
            if taps and c in taps: h = taps[c](h)
        if store is True: s.top[n] = None
        return L.dec.norm(h)

    def lead(s, h, n, rivals=1):
        """How far each answer word is ahead of the strongest other word (a different way of stopping doesn't count as other)."""
        P = s.pos[n]; x = h[P["k"], P["p"]]; lg = s.L.logits_of(x.detach()); y = P["y"][:, None]; st = torch.tensor(sorted(s.L.stops)); stop = (y == st[None]).any(1)
        o = lg.topk(rivals + len(st) + 1, 1); own = (o.indices == y) | (stop[:, None] & (o.indices[:, :, None] == st[None, None]).any(2))
        top = o.indices.gather(1, own.long().sort(dim=1, stable=True).indices[:, :rivals])   # strongest first, the answer's own word skipped
        if not torch.is_grad_enabled(): return lg.gather(1, y) - lg.gather(1, top), top
        L = s.L; ix = torch.cat([y, top], 1); v = (L.head_w[ix] @ x[:, :, None])[:, :, 0]
        if L.head_b is not None: v = v + L.head_b[ix]
        if L.softcap: v = torch.tanh(v / L.softcap) * L.softcap
        d = v[:, :1] - v[:, 1:]; return d + (lg.gather(1, y) - lg.gather(1, top) - d).detach(), top   # the table's own numbers, the short way back

    @torch.no_grad()
    def leads(s, b=None, store=False, exact=False, only=None, see=None):
        """The weakest word's lead for every answer. Above zero in every word means the model gives exactly this reply."""
        out = [0.] * len(s.rows); b = s.keep[0] if b is None else b
        if store == "next": s.nx = {}
        with s.fast(not (exact or s.exact)):
            for n, j in enumerate(s.B):
                if only is not None and not only.intersection(j): continue
                for i, v in zip(j, s._weakest(s.run(n, b, store), n, j)):
                    if i is not None: out[i] = v
                s._pulse("checking", n)
                if see: see(j, out)
        return out


LONGEST = 64   # words of a reply before it is cut; a reply that goes round in circles is cut sooner
PULSE = lambda text: None   # the worker points this at the page


SMALL = set("""the a an it its s is are was called name named answer and or this that these those which what who how when because means mean measures measure
shows show tells tell counts count adds of in on for by from to you we they i think would be known as term word idea has have all total value one""".split())
def plain(text, forms, q=""):
    """The accepted answer stands by itself in the reply. "GDP per capita" and "GDP growth" are other ideas, so only a small everyday word
    may come right after it, and before it only one of those or a word of the question. Anything else is for the grader to read."""
    w = clean(text).split(); fs = sorted({tuple(clean(f + e).split()) for f in forms for e in ("", "s") if clean(f)}, key=len, reverse=True); before = SMALL | set(clean(q).split()); i = 0; hit = False; mark = []
    while i < len(w):
        f = next((f for f in fs if tuple(w[i:i + len(f)]) == f), None); mark.append(None if f else w[i]); i += len(f) if f else 1
    for k, x in enumerate(mark):
        if x is None and all(y is None or y in before for y in mark[max(0, k - 1):k]) and all(y is None or y in SMALL for y in mark[k + 1:k + 2]): hit = True
    return hit


def score(rep, item):
    """The answer key's mark, stricter than the engine's: `sure` is false when a right name is in the reply but may mean something else.
    An explanation is never right by the key: only the very words that were read and approved are."""
    if item.get("long"): ok = bool(rep["stop"] and clean(rep["text"]) and clean(rep["text"]) in {clean(t) for t in item.get("right") or ()}); return dict(hit=ok, exact=ok, sure=ok)
    g = grade(rep, item["forms"], item.get("rivals", ())); g["sure"] = bool(g["exact"] or g["hit"] and plain(rep["text"], item["forms"], item["q"])); return g


def vkey(r):
    """What a verdict of the grader is filed under: the question and the reply, since the same words can be right for one question and not for another."""
    return f"{r['q']}|{clean(r.get('text') or '')}"


def row_of(L, item, tokens, **kw):
    mark(L, [item]); r = dict(item, ids=L.encode(item["q"]), tg=[int(t) for t in tokens] + [L.stop_tok], **kw)
    if item.get("long"): r["right"] = [L.tok.decode(list(tokens), skip_special_tokens=True).strip()]
    return r


TOLD, TOLD_FIRST = "The answer to this question is {}. {}", True   # how the answer is put in front of the question to see the path to it, and whether that path is tried before every block is mapped
ROOM = 2   # how many bigger sizes the same block may try at once when the new answer and the old ones don't fit together
SOON, PATIENCE = 3, 1.0   # a right edit that shifts at most SOON old answers is kept, and they are realigned next, once holding them in the solve has cost PATIENCE times what the answer itself took (after twice that, up to TOO_MANY)
GLUE = set("the a an is are was it its this that these those of".split())   # little words whose coming or going doesn't change what a sentence says ("not", "no", "and", "or" are not among them)


def same_said(a, b):
    """Two replies that say the same words in the same order, little words aside. "Births minus deaths" and "deaths minus births" are not the same."""
    f = lambda t: [w for w in clean(t).split() if w not in GLUE]; return bool(f(a)) and f(a) == f(b)


# ---------- the state of one lesson ----------
class Desk:
    """The model on the desk: its weights in memory, the protected answers, and quiet text that should stay as it is.
    With `cache` the old answers' halfway results stay in RAM and a check starts at the edited block. Without it every check reads them from the first block. The numbers are the same."""
    def __init__(s, L, protected, quiet, log=print, tick=lambda *_: None, family_at=FAMILY_AT, trial_at=TRIAL_AT, cache=True, pick="map", recheck="full", once=False):
        s.L, s.log, s.tick = L, log, tick; s.fast = Fast(L) if not hasattr(L, "_duet_fast") else L._duet_fast; L._duet_fast = s.fast
        s.family, s.trial = at(L, family_at), at(L, trial_at); s.pick = pick; listed = set(s.family) | set(s.trial)
        if pick == "map": s.trial = list(range(L.nb)); listed |= {0, *range(3, L.nb, 4)}   # every block may be picked. States are stored at some of them, and a check starts at the nearest one before the edit
        s.scale = min(8., max(.25, L.d_in * L.d_out / (3584 * 1024)))
        rows = [row_of(L, r, r["tokens"], quiet=False) for r in protected] + [row_of(L, r, r["tokens"], quiet=True) for r in quiet]
        s.voice = None; s.note = lambda *a, **k: None; s.cache = cache; s.old = Bank(L, s.fast, rows, listed if cache else {0}, label="answers it must keep", spots=None if cache else sorted(listed)); s.out = set(); s.fine = None; s.at = {}; s.C = {}; s.near = None; s.last = None; s.verdicts = {}; s.checked = None; s.just = None; s.added = 0; s.recent = []; s.work = lambda d: None; s.seen, s.can = None, []; s.now = s._now(list(s.old.first)); s.spare = None; s.heard = {}; s.first = lambda: None; s.team = None; s.show = lambda rows, wins: None   # out: protected answers known to be broken, waiting for repair
        s.recheck = RC.mode(recheck) if cache else "full"; s.once = bool(once); s.asked = None; s.told = None; s.checks = 0; s.began = time.time()   # recheck: which old answers are asked again after an edit (full, targeted or shadow: see recheck.py). once: the ones most at risk are read once per set of weights. told: where each check is written down, when someone wants to know
        s.partly = None; s.X = {}; s.unread = set(); s.owed = {}; s.blame = {}; s.known = set(); s.taught_q = set(); s.had = len(rows); s.sigs = {}; s.settles = 0; s.late = int(LATER * L.nb); s.strict = False; s.old.lazy = s.recheck != "full"   # for the targeted check. partly: its result on the weights just checked. X: what the old answers feed into a block's down matrix. unread: answers not read since an edit was kept. owed: the lead that may have cost them. blame: the kept edit that pushed each hardest. known: in shadow mode, moved answers only the silent full check has seen. taught_q, had: what was taught, and how many answers there were when the lesson started. late: the first block where it is used
        if s.recheck != RC.mode(recheck): log("The targeted check starts from the old answers' halfway results. They are not kept in memory in this lesson, so every old answer is asked after every edit, as before")

    def _now(s, l, b=None, among=None, store=False):
        """Full-precision leads for every protected answer the quick pass puts near zero, re-run from the edited block b onward."""
        if s.fine: s.fine.nx = {}
        low = [i for i in s.guarded if l[i] <= .5 and (among is None or i in among)]; new = [i for i in low if i not in s.at]
        if new:
            k = len(s.at); s.at.update({i: k + a for a, i in enumerate(new)}); rows = [s.rows[i] for i in new]
            if s.fine is None: s.fine = Bank(s.L, s.fast, [], s.old.keep, exact=True)
            s.fine.extend(rows, b)
            for i in new: l[i] = s.fine.first[s.at[i]]
        rest = [i for i in low if i not in set(new)]
        if rest:
            v = s.fine.leads(b, store=store, only={s.at[i] for i in rest})
            for i in rest: l[i] = v[s.at[i]]
        return l

    def reseat(s, b):
        """An old answer that now says something else, and is plainly right, is followed by its new words from here on. It would be asked again at every check otherwise. What it was approved for stays on its record."""
        if s.just is None or s.just[0] != b or not torch.equal(s.just[1], s.L.dp(b).weight): return
        ix = [i for i, r in s.just[2].items() if s.now[i] <= 0 and r["stop"] and not s.rows[i].get("long") and score(r, s.rows[i])["sure"]]
        if not ix: return
        for i in ix: s.rows[i]["tg"] = [int(t) for t in s.just[2][i]["tokens"] if t not in s.L.stops] + [s.L.stop_tok]
        s.old.reseat(ix); s.fine and s.fine.reseat([s.at[i] for i in ix if i in s.at])
        for i in ix: s.now[i] = s.fine.first[s.at[i]] if i in s.at else s.old.first[i]

    def tidy(s):
        """Between edits, never during one."""
        s.old.tidy(); s.fine and s.fine.tidy(); cpu.give_back(7e8)

    @property
    def rows(s): return s.old.rows
    @property
    def guarded(s): return [i for i, r in enumerate(s.old.rows) if not r["quiet"]]

    @timed("storing right answers")
    def protect(s, items):
        """Answers just taught and right (with the tokens the model gave) join the protected list."""
        have = {r["q"] for r in s.old.rows if not r["quiet"]}; new = []
        for r in items:
            if r["q"] not in have: have.add(r["q"]); new.append(row_of(s.L, r, r["tokens"], quiet=False))
        if new:
            a = len(s.old.rows); s.recent = new; s.old.extend(new); s.now = s._now(s.now + s.old.first[a:], among=set(range(a, len(s.old.rows)))); s.near = None; s.added += len(new)
            if s.added >= 12: s.C = {}; s.added = 0   # a few more answers hardly move the maps of how the old ones use a block
        return new

    @timed("storing right answers")
    def watch(s, items):
        """Other replies that should stay as they are. They steer an edit but are never graded."""
        s.old.extend([row_of(s.L, r, r["tokens"], quiet=True) for r in items]); s.near = None; s.C = {}; s.now = s._now(list(s.old.first))

    def handy(s, blocks):
        """The later block that most of the last small repairs ended in (a try there is quickest). Before there are any, the likeliest."""
        n = collections.Counter(b for b in getattr(s, "served", []) if b in blocks and b >= 2 / 3 * s.L.nb); return max(n, key=lambda b: (n[b], b)) if n else likely(s.L, [b for b in at(s.L, TRIAL_AT) if b in blocks] or blocks)[0]

    @timed("storing right answers")
    def settle_in(s, b):
        """An edit at block b (or later) was kept: carry the stored states forward."""
        if s.seen is not None: s.seen.edits += 1   # the word-by-word inputs kept for the block search are read again after a few of these
        c = s.checked; same = c is not None and c[0] == b and torch.equal(c[1], s.L.dp(b).weight) and s.old.accept(b)   # the full check just ran on these very weights
        p = s.partly; part = not same and p is not None and p[0] == b and p[5] == s.settles and torch.equal(p[1], s.L.dp(b).weight)   # or the targeted check did: the answers it read have their leads, and the rest are read later
        if part: s.old.nx = {}; s.old.follow(b); l = p[2]
        elif not same: l = s._now(s.old.leads(b, store=True), b, store="next")
        else: l = c[2]
        if s.fine: s.fine.follow(b)
        s.now = l; s.C = {k: m for k, m in s.C.items() if k <= b}; s.reseat(b); s.near = s.checked = s.just = s.asked = None; s.tidy()   # what enters block b and the ones before it hasn't moved
        if s.recheck != "full" or s.told: s.settled(b, part)

    @timed("mapping how old answers use a block")
    @torch.no_grad()
    def map(s, b):
        """How the protected answers and the quiet text use block b's inputs. Answer words count four times."""
        if b not in s.C:
            C = torch.zeros(s.L.d_in, s.L.d_in); got = {}; hk = s.L.dp(b).register_forward_pre_hook(lambda m, a: got.__setitem__("x", a[0]))
            try:
                with s.fast():
                    for n, j in enumerate(s.old.B):
                        c0 = max(c for c in s.old.keep if c <= b); h = s.old.ready(n, c0)[c0]
                        for c in range(c0, b + 1): h = s.L.layers[c](h, **s.old.kw[n][c]); h = h[0] if isinstance(h, tuple) else h
                        w = torch.zeros(got["x"].shape[:2])
                        for k, i in enumerate(j):
                            if i is None: continue
                            w[k, :len(s.old.seqs[i])] = 1.; w[k, len(s.old.rows[i]["ids"]) - 1:len(s.old.seqs[i])] = 4.
                        x = got["x"][w > 0]; C += x.T @ (x * w[w > 0][:, None])
                        if s.recheck != "full" and b >= s.late and any(i is not None and not s.old.rows[i]["quiet"] for i in j): s.kept_inputs(b, n, j, got["x"])   # the targeted check needs these same inputs
            finally: hk.remove()
            while len(s.C) >= MAPS: s.C.pop(next(iter(s.C)))   # each is some 50 MB, so only the blocks used last keep theirs
            s.C[b] = C
        return s.C[b]

    TEAM = ("Learning them together", "Trimming", "Trying smaller sizes", "Checking old answers")

    def together(s, at=None, line="", **more):
        """Where a group lesson is, for the page, and the seconds each part took. at=None ends it."""
        now = time.time(); T = s.team
        if T: T["took"][T["at"]] += now - T["from"]; T["from"] = now
        if at is None: s.team = None; s.work(None); return [round(x) for x in T["took"]] if T else None
        if T is None: T = s.team = dict(took=[0.] * len(s.TEAM), at=at, since=now); T["from"] = now
        if T["at"] != at: T["since"] = now
        T.update(at=at, **more); s.work(dict(step="together", parts=list(s.TEAM), at=at, line=line, names=T.get("names"), many=T.get("many"), since=T["since"]))

    @timed("checking every old answer")
    def broken(s, b=None):
        """The full check: every protected answer. A reply that changed is asked again in full and graded by its meaning-bearing words."""
        t = time.time(); own = set(s.guarded); of = len(own); done = [0, 0]
        if b is not None: s.checked = None   # stopped halfway, this check says nothing about these weights
        def see(j, out):
            mine = [i for i in j if i in own]; done[0] += len(mine); done[1] += sum(out[i] > 0 for i in mine); on = next((s.rows[i] for i in mine if out[i] > 0), None)
            s.work(dict(step="old", done=done[0], of=of, right=done[1], on=[on["q"], s.L.tok.decode(on["tg"], skip_special_tokens=True).strip()] if on else None, since=t, **(dict(parts=list(s.TEAM), at=3, names=s.team.get("names"), many=s.team.get("many")) if s.team else {})))
        raw = s.old.leads(b, store="next" if b is not None else False, see=see, only=own); raw = [v if i in own else s.now[i] for i, v in enumerate(raw)]; l = s._now(list(raw), b, store="next" if b is not None else False); ch = [i for i in s.guarded if l[i] <= 0]   # exact maths decides anything close
        if b is not None: s.checked = (b, s.L.dp(b).weight.detach().clone(), list(l))
        same = b is not None and s.just is not None and s.just[0] == b and torch.equal(s.just[1], s.L.dp(b).weight); 
        if b is not None and not same: s.just = (b, s.checked[1], {})
        return s._really(ch, s.just[2] if b is not None else None), l

    @timed("storing right answers")
    def risky(s, k=40):
        """The old answers nearest to losing. An edit is tried on these first; one that passes still gets the full check."""
        if s.near is None: ix = sorted((i for i in s.guarded if i not in s.out), key=lambda i: s.now[i])[:k]; s.near = (ix, s.old.part(ix))
        return s.near

    def near_leads(s, b, bank):
        """The leads of the answers most at risk, with block b's weights as they are now. With `once`, what these very weights already gave for this
        very set is not read again: a repair that goes the easy way asks for them three times on the same weights. The memo holds the weights it
        was read on and the set itself, and every kept edit makes a new set, so it can only ever give back what a new read would give."""
        w = s.L.dp(b).weight; a = s.asked
        if s.once and a is not None and a[0] == b and a[2] is bank and torch.equal(a[1], w): return a[3]
        l = bank.leads(b)
        if s.once or s.recheck != "full": s.asked = (b, w.detach().clone(), bank, l)   # the targeted check starts from what was just read
        return l

    @timed("checking the old answers most at risk")
    def slips(s, b):
        """The quick look: which of the ones at risk would really give another answer now."""
        ix, bank = s.risky(); l = s.near_leads(b, bank); w = s.L.dp(b).weight
        if s.just is None or s.just[0] != b or not torch.equal(s.just[1], w): s.just = (b, w.detach().clone(), {})   # what these very weights already said isn't asked again
        return s._really([i for i, v in zip(ix, l) if v <= 0], s.just[2])

    def _really(s, all_, seen=None):
        """A reply that changed is asked again in full: it is only broken when the answer itself is wrong. `seen` holds the replies these very weights already gave."""
        seen = {} if seen is None else seen; ch = [i for i in all_ if i not in seen]
        if not ch: return [i for i in all_ if not s.held(i, seen[i])]
        with s.asking("old", [s.rows[i] for i in ch]): rep = s.L.reply_many([s.rows[i]["q"] for i in ch], maxnew=max(24, *(2 * len(s.rows[i]["tg"]) for i in ch)))
        s.heard.update(zip(ch, rep)); seen.update(zip(ch, rep))
        return [i for i in all_ if not s.held(i, seen[i])]

    def held(s, i, r):
        """An old answer still counts when it is plainly right. A looser one counts only if it was already that loose when it was first approved."""
        v = s.verdicts.get(vkey(dict(s.rows[i], text=r["text"]))) if r["stop"] else None
        if v is not None and not score(r, s.rows[i])["exact"]: return v   # the grader read these very words
        if r["stop"] and clean(r["text"]) == clean(s.L.tok.decode(s.rows[i]["tokens"], skip_special_tokens=True)): return True   # the very answer it was held for
        if s.rows[i].get("long"): return bool(r["stop"]) and same_said(r["text"], s.L.tok.decode(s.rows[i]["tokens"], skip_special_tokens=True))   # the same with other little words is not a break
        g = score(r, s.rows[i]); return g["sure"] or g["hit"] and not plain(s.L.tok.decode(s.rows[i]["tokens"], skip_special_tokens=True), s.rows[i]["forms"], s.rows[i]["q"])

    # ---------- the targeted check: only the old answers an edit could have moved. The reasoning is in recheck.py ----------
    GUARD = (RuntimeError, KeyError, IndexError, TypeError, AttributeError, ValueError, ZeroDivisionError, AssertionError)   # what a slip in the targeted check's own working would raise. A stop, a step's time limit and a switch of ways are none of these, and go on up

    def check(s, b, old=False, was=None):
        """The check an edit must pass before it is kept, once it gets its rows right. `was`: the block's weights before the edit.
        In full mode it is the full check and nothing else. In the other modes the targeted check goes first, and the full check still runs
        whenever that one says it must. Returns what `broken` returns: the moved answers it found, and every lead as far as it is known."""
        if old or was is None or s.recheck == "full" and s.told is None: return s.broken(b)
        s.checks += 1; n = s.checks; t0 = time.time(); rec = dict(path="full", near=0, asked=0, why={}, gain=None, drift=0., found=[], late=[]); got = None; s.partly = None
        if s.recheck != "full":
            try: got = s.targeted(b, was, rec)
            except s.GUARD as e:
                if s.strict: raise
                rec.update(path="error", error=f"{type(e).__name__}: {e}"[:300], where=RC.where(e)); s.partly = None; s.log(f"The targeted check could not be worked out ({rec['error']}, at {' < '.join(rec['where'][::-1][:3])}), so every old answer is asked")
        t1 = time.time(); sec = dict(targeted=t1 - t0) if s.recheck != "full" else {}; full = None; more = {}
        if got is None: got = s.broken(b); rec["late"] = rec["late"] + s.before(b, was, got[0]); full = [i for i in got[0] if i not in s.out]; sec["full"] = time.time() - t1   # one that was already wrong before this edit is not laid at its door
        elif s.recheck == "shadow":
            try: full, more = s.shadow(b, got, rec)
            except s.GUARD as e:
                if s.strict: raise
                rec["error"] = f"{type(e).__name__}: {e}"[:300]; rec["where"] = RC.where(e); s.log(f"The silent full check could not be worked out ({rec['error']}, at {' < '.join(rec['where'][::-1][:3])}). The lesson goes on from the targeted check")
            sec["silent"] = time.time() - t1
            if getattr(s, "deadline", None): s.deadline += sec["silent"]   # the step's time limit does not pay for a check that is only there to be compared with
        s.sigs[s._sig(b)] = n
        if s.told: s.told(RC.record(n, s.recheck, b, int((s.L.dp(b).weight != was).sum()), rec["path"], len(s.guarded), len(s.out), rec["near"], rec["asked"], rec["why"], rec["gain"], rec["drift"], rec["found"], sec, full=full, lost=more.get("lost"), rows=more.get("rows"), error=rec.get("error"), at=round(time.time() - s.began, 1), late=[int(i) for i in rec["late"]], still=more.get("still"), where=rec.get("where")))
        return got

    @timed("checking the old answers an edit pushes")
    def targeted(s, b, was, rec):
        """After an edit that got its rows right: the old answers it could have moved, and no others. The ones most at risk were asked just now.
        Of the rest it reads the ones the edit pushes hardest for the lead they have, the ones taught last and the ones with no lead to speak of.
        Then it measures, on everything read so far, how far a lead went for each unit of push, and reads whoever that scale, doubled, could bring
        to zero, and once more after that. Exact maths decides anything close and a changed reply is asked in full, as in the full check.
        None when the full check has to run instead: in an early block, while an old answer waits to be adjusted, when a moved answer is found, or
        when reading the chosen ones would cost nearly as much. Otherwise what `broken` returns, with the unread answers' leads as last read."""
        W = s.L.dp(b).weight
        if b < s.late: rec["path"] = "early"; return None
        if s.out: rec["path"] = "waiting"; return None
        ix, bank = s.risky(); a = s.asked; near = a[3] if a is not None and a[0] == b and a[2] is bank and torch.equal(a[1], W) else s.near_leads(b, bank)
        if s.just is None or s.just[0] != b or not torch.equal(s.just[1], W): s.just = (b, W.detach().clone(), {})
        heard = s.just[2]; after = dict(zip(ix, near)); rec["near"] = len(ix); rec["ix"] = list(ix); bad = s._really([i for i in ix if after[i] <= 0], heard)
        if bad: rec.update(path="near", found=[int(i) for i in bad]); return None
        own = list(s.guarded); few = len([i for i in own if i not in after]) <= RC.LEAST; st = s.starts(b); whole = RC.cost([(1, st[i]) for i in own], s.L.nb); spent = 0.; push, g, dr, why, top, fresh = {}, None, 0., {}, 0., []
        if not few: push = s.pushes(b, was); push = {i: push.get(i, 0.) for i in set(own) | set(after)}; top = max(push.values(), default=0.); fresh = s.taught_ix()[-RC.FRESH:]
        for turn in range(RC.ROUNDS + 2):
            if few: pick, w = [i for i in own if i not in after], {}
            else: r = list(after); g, dr = RC.scale([push[i] for i in r], [s.now[i] for i in r], [after[i] for i in r], most=top); pick, w = RC.choose(own, s.now, push, after, fresh, s.owed, g, dr, first=not turn)
            if not pick: break
            spent += RC.cost([(1, st[i]) for i in pick], s.L.nb)
            if turn > RC.ROUNDS or not few and not RC.worth(spent, whole): rec.update(path="costly", asked=len(after) - len(ix), why=why, gain=g, drift=dr); return None   # the full check is exact and stores what it reads
            after.update(zip(pick, s.old.part(pick).leads(b))); why.update(w); s.tick()
        rec.update(path="all" if few else "targeted", asked=len(after) - len(ix), why=why, gain=g, drift=dr); l = list(s.now)
        for i, v in after.items(): l[i] = v
        l = s._now(l, b, among=set(after), store="next"); moved = s._really([i for i in after if l[i] <= 0], heard); rec["late"] = s.before(b, was, moved); new = [i for i in moved if i not in s.out]
        if new: rec.update(path="found", found=[int(i) for i in new]); return None   # it moved one: every answer is asked, so that all it moved are known before it is kept
        s.partly = (b, W.detach().clone(), l, set(after), dict(n=s.checks, push=push, gain=g, drift=dr), s.settles); return moved, l

    @timed("the silent full check")
    @torch.no_grad()
    def silent(s, b):
        """Shadow mode: today's full check on the weights as they are, for the record alone. Every protected answer is read from block b, exact
        maths decides anything close, and a reply that changed is asked in full, by the same rules as `broken`. Nothing of it is stored, shown
        or said: no states, no leads and no replies, so the lesson goes on exactly as it would have without it. Returns what `broken` returns."""
        B = s.old; own = set(s.guarded); was = B.label, B.lazy; B.label, B.lazy = None, False   # no word to the page, and no state brought up to date on the way
        try: raw = B.leads(b, only=own)
        finally: B.label, B.lazy = was
        l = [v if i in own else s.now[i] for i, v in enumerate(raw)]; low = [i for i in s.guarded if l[i] <= .5]; mine = [i for i in low if i in s.at]; rest = [i for i in low if i not in s.at]
        if mine:   # exact maths, read off the exact set without storing
            v = s.fine.leads(b, only={s.at[i] for i in mine})
            for i in mine: l[i] = v[s.at[i]]
        if rest:   # the full check would add these to the exact set. Here they are read once in a set of their own, which is then let go
            for i, v in zip(rest, Bank(s.L, s.fast, [s.rows[i] for i in rest], [0], exact=True).first): l[i] = v
        ch = [i for i in s.guarded if l[i] <= 0]; seen = dict(s.just[2]) if s.just is not None and s.just[0] == b and torch.equal(s.just[1], s.L.dp(b).weight) else {}; ask = [i for i in ch if i not in seen]
        if ask: seen.update(zip(ask, s.unseen(ask)))   # off the page
        return [i for i in ch if not s.held(i, seen[i])], l

    def unseen(s, ids):
        """The whole replies of these old answers, asked off the page: nothing is shown and nothing is kept. They are the words the full check
        would hear. When the page's voice speaks for this model it stops a reply that goes round in circles, and a reply that was stopped has
        not stopped by itself, so it does not count as held. The same reply is stopped at the same word here."""
        import sys
        rep = type(s.L).reply_many(s.L, [s.rows[i]["q"] for i in ids], maxnew=max([24] + [2 * len(s.rows[i]["tg"]) for i in ids]))
        v = getattr(getattr(s.L, "__dict__", {}).get("reply_many"), "__self__", None); loop = getattr(sys.modules.get(type(v).__module__), "looping", None) if v is not None else None   # with no page the model's own replies are the ones the full check reads too
        for a, r in enumerate(rep if loop else ()):
            k = RC.cut_short(r["tokens"], loop)
            if k is not None: rep[a] = dict(text=s.L.tok.decode(r["tokens"][:k]), stop=False, tokens=r["tokens"][:k])
        return rep

    def shadow(s, b, got, rec):
        """Shadow mode, after a targeted check that passed: the full check is run silently on the same weights, and what it found that the
        targeted check did not is worked out for the log. The lesson goes on from the targeted check alone. Returns the moved answers the full
        check found that the lesson does not know of, and the rest of the log line: the misses, each with where it stood, and every answer's
        lead and push, so that the same check can be decided again later with other numbers (recheck.replay)."""
        p = s.partly; read, info = p[3], p[4]; own = list(s.guarded); push = info["push"]; ix = rec.get("ix") or []; moved, l = s.silent(b)
        new, still, carry = RC.fresh_moves(moved, s.out, s.known); info["carry"] = carry   # one it found at an earlier kept edit is counted there, not again
        lost = RC.missed(new, got[0], read, own, s.now, push, l, s.taught_ix(True), ix, {i: str(s.rows[i].get("term") or s.rows[i]["q"])[:60] for i in new}, rec["why"], joined=[i for i in own if i >= s.had])
        rows = dict(i=[int(i) for i in own], lead=[RC._r(s.now[i]) for i in own], push=[RC._r(push.get(i, 0.), 6) for i in own], after=[RC._r(l[i]) for i in own], near=[int(i) for i in ix], fresh=[int(i) for i in s.taught_ix()], owed={str(i): RC._r(v) for i, v in s.owed.items()})
        return [int(i) for i in new], dict(lost=lost, still=[int(i) for i in still], rows=rows)

    def taught_ix(s, edited=False):
        """The protected answers of this lesson, the latest last: the ones that joined the list since it started, and any older one an edit was
        made for. With `edited`, only the ones an edit was made for."""
        return [i for i in s.guarded if s.rows[i]["q"] in s.taught_q or not edited and i >= s.had]

    def starts(s, b):
        """For each answer, the block a read from block b would start at: the nearest stored state before the edit, or before the first edit that was kept without reading its batch."""
        B = s.old; out = {}
        for n, j in enumerate(B.B):
            t = B.top[n]; c = max(c for c in B.keep if c <= (b if t is None else min(b, t)))
            for i in j:
                if i is not None: out[i] = c
        return out

    def kept_inputs(s, b, n, j, x):
        """What block b's down matrix is fed for batch n, kept in 16-bit for the targeted check. Only the blocks used last keep theirs."""
        s.X.setdefault(b, {})[n] = (j, x.detach().to(torch.bfloat16))
        while len(s.X) > RC.KEPT: s.X.pop(next(k for k in s.X if k != b))

    @torch.no_grad()
    def inputs(s, b):
        """What block b's down matrix is fed at every word position of the protected answers, batch by batch. It does not depend on that block's
        own down matrix or on any later block, so it is read once and stays good until an edit before this block is kept."""
        B = s.old; X = s.X.setdefault(b, {}); todo = [n for n, j in enumerate(B.B) if (n not in X or X[n][0] is not j) and any(i is not None and not B.rows[i]["quiet"] for i in j)]
        if todo:
            got = {}; hk = s.L.dp(b).register_forward_pre_hook(lambda m, a: got.__setitem__("x", a[0])); c0 = max(c for c in B.keep if c <= b)
            try:
                with s.fast():
                    for n in todo:
                        h = B.ready(n, c0)[c0]; B.count(n, b + 1 - c0, read=False)
                        for c in range(c0, b + 1): h = s.L.layers[c](h, **B.kw[n][c]); h = h[0] if isinstance(h, tuple) else h
                        s.kept_inputs(b, n, B.B[n], got["x"])
            finally: hk.remove()
        X = s.X.get(b, {}); return {n: X[n][1] for n, j in enumerate(B.B) if n in X and X[n][0] is j}

    @torch.no_grad()
    def pushes(s, b, was):
        """How hard the edit now in block b pushes on each protected answer. At every word position the block's output changes by exactly
        (the change in the weights) times (what the down matrix is fed there), and the length of that change is the push. No block is run for it
        once the inputs are at hand. An answer is ranked by the hardest push on its own words, and before the last block by the hardest anywhere
        in its row after the words every row starts with."""
        W = s.L.dp(b).weight.detach(); at = (W != was).nonzero(); r, q = at[:, 0], at[:, 1]; d = (W - was)[r, q].float(); B = s.old; out = {}
        skip = RC.shared([B.seqs[i] for i in s.guarded]); last = b == s.L.nb - 1
        for n, x in s.inputs(b).items():
            j = B.B[n]; v = torch.zeros(x.shape[0], x.shape[1], s.L.d_out).index_add_(2, r, x[:, :, q].float() * d).norm(dim=2)
            spans = [None if i is None or B.rows[i]["quiet"] else (len(B.rows[i]["ids"]) - 1, len(B.seqs[i])) for i in j]; own, rest = RC.per_row(v.numpy(), spans, skip)
            for k, i in enumerate(j):
                if spans[k] is not None: out[i] = RC.push_of(own[k], rest[k], last)
        return out

    @torch.no_grad()
    def before(s, b, was, ids):
        """Of these moved answers, the ones this edit did not move. An answer that was not read after an earlier edit was kept may have moved then.
        So each of those is asked once more with this block as it was before this edit. One that is already wrong there joins the answers waiting
        to be adjusted, traced to the kept edit that pushed it hardest, and is not laid at this edit's door. Returns those."""
        ids = [i for i in ids if i in s.unread and i not in s.out]
        if not ids: return []
        p = s.L.dp(b).weight; now = p.detach().clone(); p.data.copy_(was)
        try: rep = s.unseen(ids)
        finally: p.data.copy_(now)
        late = [i for i, r in zip(ids, rep) if not s.held(i, r)]; s.out |= set(late); s.traced(late); s.found_late(late); return late

    def traced(s, ids):
        """An answer that may have moved under an edit kept without reading it is traced to the kept edit that pushed it hardest: that block, with
        its weights from just before, is the nearest thing there is to its own right path."""
        for i in ids:
            if i in s.blame: moved_by(s, [i], s.blame[i][1])

    def found_late(s, ids):
        """These had moved under an edit that was kept without reading them. It is said, in the log and for the record."""
        if ids: s.log(f"{many(len(ids))} had moved under an edit that was kept without reading {'it' if len(ids) == 1 else 'them'}. Found now, and adjusted next: " + ", ".join(str(s.rows[i].get("term") or s.rows[i]["q"])[:40] for i in ids[:6]))
        if ids and s.told: s.told(dict(kind="late", late=[int(i) for i in ids], at=round(time.time() - s.began, 1)))

    def behind(s):
        """Whether any protected answer has not been read since an edit was kept."""
        return bool(s.unread)

    @timed("reading old answers an edit was kept without")
    def catch_up(s, ask=True):
        """Every protected answer that was not read after an edit was kept is read now, in one pass from the first block an unread edit touched,
        and what is read is stored. Before an exam, and before any old answer is adjusted, nothing is left unread. With `ask`, one whose lead is
        gone is asked in full here and joins the answers waiting to be adjusted when its reply is wrong. Without it the caller asks.
        Returns the ones that may have moved: the wrong ones with `ask`, and without it every one whose lead is gone."""
        if not s.unread: return []
        t0 = time.time(); s.partly = None; B = s.old; own = set(s.guarded); last = s.L.nb - 1
        want = {i for n, j in enumerate(B.B) if B.top[n] is not None or s.unread.intersection(j) for i in j if i in own}; raw = B.leads(last, store=True, only=want); l = list(s.now)
        for i in want: l[i] = raw[i]
        l = s._now(l, last, among=want, store=True); s.now = l; s.near = None; low = [i for i in sorted(want) if l[i] <= 0 and i not in s.out]; late = s._really(low) if ask and low else []
        if ask: s.out |= set(late); s.found_late(late)
        s.traced(late if ask else low); n = len(s.unread); s.unread, s.owed, s.blame, s.known = set(), {}, {}, set()
        if s.told: s.told(dict(kind="catch_up", read=len(want), unread=n, low=[int(i) for i in low], asked=bool(ask), seconds=round(time.time() - t0, 3), at=round(time.time() - s.began, 1)))
        return late if ask else low

    def _sig(s, b):
        """A short mark of block b's weights as they are, to tell later which check an edit that is kept went through."""
        w = s.L.dp(b).weight.detach().double(); return int(b), float(w.sum()), float(w.abs().sum())

    def settled(s, b, part):
        """The books after an edit is kept. `part`: it was kept on the targeted check, so some answers were not read. Those are noted, with the
        lead this edit may have cost each by what was measured, and the edit itself in case one of them turns out to have moved."""
        s.settles += 1; s.asked = None; p = s.partly; s.partly = None; s.X = {k: v for k, v in s.X.items() if k <= b}   # what enters this block and the ones before it hasn't moved
        if part:
            read, info = p[3], p[4]; own = set(s.guarded); s.unread = {i for i in own if i not in read}
            s.owed = RC.owed_after(s.owed, own, read, info["push"], info["gain"], info["drift"]); s.blame = RC.blamed({i: e for i, e in s.blame.items() if i not in read}, s.unread, info["push"], s.last, info["n"]); s.known = set(info.get("carry") or ())
        else: s.unread, s.owed, s.blame, s.known = set(), {}, {}, set()   # every answer was read on these weights
        if s.told: s.told(dict(kind="kept", n=s.settles, check=s.sigs.get(s._sig(b)), block=int(b), part=bool(part), unread=len(s.unread), at=round(time.time() - s.began, 1)))
        s.sigs = {}

    def asking(s, how, items):
        """Names what the questions are for, so the page can show the words as they come."""
        return s.voice.asking(how, lambda i, r: score(r, items[i])["sure"] or None) if s.voice else contextlib.nullcontext()

    def words(s, bank, n, lead, how):
        """While an edit is being worked out: how much of each answer already comes out right, up to its first wrong word."""
        if s.voice is None or not s.voice.due(): return
        P = bank.pos[n]; upto = {}
        for k, t, v in zip(P["k"].tolist(), P["t"].tolist(), lead.tolist()):
            if v <= 0: upto[k] = min(t, upto.get(k, t))
        say = lambda t: s.voice.say([x for x in t if x not in s.L.stops]).strip(); out = []
        for k, i in enumerate(bank.B[n]):
            r = bank.rows[i]; c = upto.get(k, len(r["tg"])); out.append(dict(q=r["q"], text=say(r["tg"][:c]), next=say(r["tg"][:c + 1])[len(say(r["tg"][:c])):] if k in upto else None, done=k not in upto))
        s.voice.put(sorted(out, key=lambda x: x["done"])[:16], how)

    @timed("asking questions")
    def ask(s, items, maxnew=None, how="lesson"):
        out = []; maxnew = maxnew or most(items, LONGEST); mark(s.L, items)
        with s.fast(), s.asking(how, items):
            for x, r in zip(items, s.L.reply_many([x["q"] for x in items], maxnew=maxnew)): out.append(dict(x, text=r["text"], stop=r["stop"], tokens=r["tokens"], **score(r, x)))
        return s.alone(items, out, maxnew, how)

    def alone(s, items, out, maxnew, how=None):
        """Questions read side by side can come out a hair different from one read by itself, enough to tip a thin right answer.
        So a miss met in a group is asked once more alone, the way it will be used, and that reply counts."""
        for i, x in enumerate(items if len(items) > 1 else ()):
            if out[i]["sure"]: continue
            with s.fast():
                if how is None: r = type(s.L).reply_many(s.L, [x["q"]], maxnew=maxnew)[0]
                else:
                    with s.asking(how, [x]): r = s.L.reply_many([x["q"]], maxnew=maxnew)[0]
            out[i] = dict(x, text=r["text"], stop=r["stop"], tokens=r["tokens"], **score(r, x))
        return out

    @timed("asking questions")
    def quiet(s, items):
        """The same as ask, without a word on the page: a look ahead, so that one call can read many replies."""
        mark(s.L, items)
        with s.fast(): rep = type(s.L).reply_many(s.L, [x["q"] for x in items], maxnew=most(items, LONGEST))
        return s.alone(items, [dict(x, text=r["text"], stop=r["stop"], tokens=r["tokens"], **score(r, x)) for x, r in zip(items, rep)], most(items, LONGEST))

    @timed("trying the answer with no help")
    def said(s, row, upto=12):
        """What the model says to this question by itself right now, with the change being tried and no help. Asked quietly: it is a test, not an answer."""
        L = s.L; tg = [t for t in row["tg"] if t not in L.stops]
        with s.fast():
            if row.get("long") and len(tg) > upto:   # a long answer is read in one pass up to where it leaves the right one, and only a few words are written from there
                e = L.encode(row["q"]); top = L.logits_of(L.hidden(torch.tensor([e + tg])))[0, len(e) - 1:-1].argmax(-1).tolist(); k = next((i for i, (x, y) in enumerate(zip(top, tg)) if x != y), len(tg))
                r = L._gen([e + tg[:k]], 6)[0]; r = dict(text=L.tok.decode(tg[:k] + list(r["tokens"]), skip_special_tokens=True), stop=r["stop"])
            else: r = type(L).reply_many(L, [row["q"]], maxnew=len(row["tg"]) + 4 if row.get("long") else upto)[0]
        return " ".join(r["text"].split())[:300 if row.get("long") else 80] + ("" if r["stop"] else " …")


@contextlib.contextmanager
def hooked(pairs):
    hs = [m.register_forward_hook(f) for m, f in pairs]
    try: yield
    finally:
        for h in hs: h.remove()


# ---------- the family lesson ----------
def find_push(D, fit, idea, n_ideas, sites, iters=30):
    """One shared push per idea, at the last word of the question, until every word of the answer and the stop lead by WIN in every wording."""
    L = D.L; b0 = sites[0]; z = {b: torch.zeros(n_ideas, L.d_out) for b in sites}; best = {b: v.clone() for b, v in z.items()}; low = [-99.] * n_ideas; steps = 0
    rowsof = [[(k, i) for k, i in enumerate(j)] for j in fit.B]; wins = [False] * len(fit.rows)
    for it in range(iters + 1):
        worst = [99.] * n_ideas; G = {b: torch.zeros_like(z[b]) for b in sites}; nr = {b: torch.zeros(n_ideas) for b in sites}; cnt = torch.zeros(n_ideas)
        for n, rk in enumerate(rowsof):
            v = {b: z[b].clone().requires_grad_(True) for b in sites}; kk = torch.tensor([k for k, _ in rk]); g = torch.tensor([idea[i] for _, i in rk]); pp = torch.tensor([len(fit.rows[i]["ids"]) - 1 for _, i in rk])
            cnt.index_add_(0, g, torch.ones(len(g)))
            def push(b): return lambda m, i, o: o + torch.zeros_like(o).index_put((kk, pp), v[b][g])
            def seen(b):
                def f(h): nr[b].index_add_(0, g, h[kk, pp].detach().norm(dim=-1)); return h
                return f
            with torch.enable_grad(), D.fast(), hooked([(L.dp(b), push(b)) for b in sites]):
                m = fit.lead(fit.run(n, b0, taps={b: seen(b) for b in sites}), n)[0][:, 0]
                D.words(fit, n, m.detach(), "push")
                for k, i in rk: v_ = float(m.detach()[fit.pos[n]["k"] == k].min()); wins[i] = v_ > 0; worst[idea[i]] = min(worst[idea[i]], v_)
                if it < iters:
                    loss = (WIN - m).clamp(min=0).sum()
                    if float(loss.detach()) > 0:
                        loss.backward()
                        for b in sites: G[b] += v[b].grad
        for q in range(n_ideas):
            if worst[q] > low[q]:
                low[q] = worst[q]
                for b in sites: best[b][q] = z[b][q]
        steps = it; D.show(fit.rows, wins); D.tick(f"finding the push, try {it + 1}: {sum(v > 0 for v in low)} of {n_ideas} {"answers are" if n_ideas == len(fit.rows) else "ideas answer"} right live")
        if it == iters or min(low) >= WIN: break
        for q in range(n_ideas):
            if low[q] >= WIN: continue
            for b in sites:
                gr = G[b][q]; z[b][q] -= .6 * .3 * nr[b][q] / cnt[q] * len(sites) ** -.5 * gr / (gr.norm() + 1e-9)
    return best, low, steps


def chol(A):
    """Cholesky that can't end a lesson: near-repeated wordings can leave A a rounding error short of positive, so the ridge grows until it holds."""
    F, bad = torch.linalg.cholesky_ex(A); r = 1e-9 if A.dtype == torch.float64 else 1e-6
    while int(bad):
        if r > 1.: raise ValueError("these weights can't be solved for")
        F, bad = torch.linalg.cholesky_ex(A + r * A.diagonal().abs().mean().clamp(min=1e-12) * torch.eye(len(A), dtype=A.dtype)); r *= 10
    return F


def _solve_rows(H, B, l, mask, out):
    """Best values for the kept places only, one weight row at a time (one matrix per solve, never a stack)."""
    for r in range(out.shape[0]):
        J = mask[r].nonzero().flatten()
        if len(J):
            A = H[J][:, J] + l * torch.eye(len(J), dtype=H.dtype); out[r, J] = torch.cholesky_solve(B[J, r][:, None], chol(A))[:, 0].float()
    return out


@torch.no_grad()
def write_push(D, fit, held, idea, z, sites, keep, cap=.2):
    """Write the pushes into the blocks, lowest first, while the held answers' states are put back to what they were."""
    L = D.L; b0 = sites[0]; W0 = {b: L.dp(b).weight.detach().clone() for b in sites}; per = max(1, keep // len(sites))
    def step(bank, H, c, grab=False):
        X = []; got = {}; hk = L.dp(c).register_forward_pre_hook(lambda m, a: got.__setitem__("x", a[0]))
        try:
            new = []
            for n, h in enumerate(H):
                o = L.layers[c](h, **bank.kw[n][c]); o = o[0] if isinstance(o, tuple) else o; new.append(o)
                if grab: X.append((got["x"], o))
        finally: hk.remove()
        return new, X
    def weights(bank, n, first):
        w = torch.zeros(bank.h[n][b0].shape[:2])
        for k, i in enumerate(bank.B[n]): a = len(bank.rows[i]["ids"]) - 1; w[k, :len(bank.seqs[i])] = 1.; w[k, a:len(bank.seqs[i])] = 4.; w[k, a] = first
        return w
    with D.fast():
        H = [x[b0] for x in held.h]; keepO = {}
        for c in range(b0, sites[-1] + 1):
            H, X = step(held, H, c, c in sites)
            if c in sites: keepO[c] = [o for _, o in X]
        Ht = [x[b0] for x in fit.h]; Hh = [x[b0] for x in held.h]
        for c in range(b0, sites[-1] + 1):
            if c in sites:
                _, Xt = step(fit, Ht, c, True); _, Xh = step(held, Hh, c, True); W = L.dp(c).weight
                HH = torch.zeros(L.d_in, L.d_in); BB = torch.zeros(L.d_in, L.d_out); tot = 0.
                for bank, XX in ((fit, Xt), (held, Xh)):
                    for n, (x, o) in enumerate(XX):
                        w = weights(bank, n, 8. if bank is fit else 4.); d = torch.zeros_like(o)
                        if bank is fit:
                            for k, i in enumerate(bank.B[n]): d[k, len(bank.rows[i]["ids"]) - 1] = z[c][idea[i]]
                        else: d = keepO[c][n] - o
                        ok = w > 0; x_, d_, w_ = x[ok], d[ok], w[ok][:, None]; HH += x_.T @ (w_ * x_); BB += x_.T @ (w_ * d_); tot += float(w_.sum())
                HH, BB = HH.double(), BB.double(); mean = float(HH.diagonal().mean()); rms = (HH.diagonal() / tot).sqrt().float().clamp(min=1e-3)
                room = cap / len(sites) ** .5 * float(W.norm()); eye = torch.eye(L.d_in, dtype=torch.float64)
                def solve(l): return torch.cholesky_solve(BB, chol(HH + l * eye))
                lo, hi = 1e-6 * mean, 1e6 * mean; x = solve(lo); l = lo
                if float(x.norm()) > room:
                    for _ in range(14):
                        mid = (lo * hi) ** .5
                        if float(solve(mid).norm()) > room: lo = mid
                        else: hi = mid
                    l = hi; x = solve(l)
                cur = x.T.float(); k = min(cur.numel(), per * 16)
                while True:   # halve, solve again on what is left, halve again
                    ix = (cur.abs() * rms[None] ** .38).flatten().topk(k).indices; mk = torch.zeros(cur.numel(), dtype=torch.bool); mk[ix] = True
                    cur = _solve_rows(HH, BB, l, mk.view_as(cur), torch.zeros_like(cur)); D.tick(f"writing the lesson into block {c}, cutting it to {k:,} weights")
                    if k <= per: break
                    k = max(per, k // 2)
                W.data.copy_(L.round_w(W + cur))
            Ht, _ = step(fit, Ht, c); Hh, _ = step(held, Hh, c)
    out = {b: L.dp(b).weight.detach() - W0[b] for b in sites}
    for b in sites: L.dp(b).weight.data.copy_(W0[b])
    return out


def solve_outcome(D, fit, first, sites, target, iters=40, lam_=.02):
    """Change the weights themselves until every answer word wins, holding the protected answers nearest to losing, and keep only
    the strongest places at every step until `target` weights are left."""
    L = D.L; W0 = {b: L.dp(b).weight.detach().clone() for b in sites}; wn = sum(float(w.norm()) ** 2 for w in W0.values()) ** .5; b0 = sites[0]
    E = {b: first[b].clone() for b in sites}; C = {b: D.map(b) for b in sites}; lam = {b: lam_ * float(C[b].diagonal().mean()) for b in sites}
    cs = {b: (C[b].diagonal() / C[b].diagonal().mean()).sqrt().clamp(min=1e-3)[None] ** .38 for b in sites}; base = D.now; watch = []; parts = []

    def add(ix):
        ix = [i for i in ix if i not in watch]; watch.extend(ix)
        if ix:
            bank = Bank(L, D.fast, [D.rows[i] for i in ix], [b0], bs=12); fl = [(min(.5, base[i]) if base[i] > 0 else base[i]) + .15 for i in ix]
            parts.append((bank, [torch.tensor([fl[j[k]] for k in bank.pos[n]["k"].tolist()]) for n, j in enumerate(bank.B)]))

    def put(on):
        for b in sites: L.dp(b).weight.data.copy_(L.round_w(W0[b] + E[b]) if on else W0[b])

    def screen():
        put(True)
        try: l = D.old.leads(b0)
        finally: put(False)
        bad = [i for i, v in enumerate(l) if v <= .1 and base[i] > .1]
        near = [i for i in sorted(range(len(l)), key=lambda i: l[i]) if base[i] > 0 and l[i] < .4][:96]; new = [i for i in near if i not in watch]; add(near)
        return bad, new

    def cut(k):
        a = torch.cat([(E[b].abs() * cs[b]).flatten() for b in sites])
        if int((a > 0).sum()) > k:
            th = torch.topk(a, k).values[-1]
            for b in sites: E[b][E[b].abs() * cs[b] < th] = 0

    def shape(b, G, sup):   # turn each row's step away from directions the protected answers use
        S = torch.zeros_like(G)
        for r in sup.any(1).nonzero().flatten().tolist():
            J = sup[r].nonzero().flatten(); A = C[b][J][:, J] + lam[b] * torch.eye(len(J)); S[r, J] = torch.cholesky_solve(G[r, J][:, None], chol(A))[:, 0]
        return S

    screen(); it = since = 0; k = sum(int((E[b] != 0).sum()) for b in sites); hist = []; ok = False; wins = [False] * len(fit.rows); best = None
    while it < iters:
        P = {b: E[b].clone().requires_grad_(True) for b in sites}; new = lost = 0.; low = 99.
        def extra(b): return lambda m, i, o: o + (F.linear(i[0].to(torch.bfloat16), P[b].to(torch.bfloat16)).float() if D.fast.on else F.linear(i[0], P[b]))
        with torch.enable_grad(), D.fast(), hooked([(L.dp(b), extra(b)) for b in sites]):
            for n in range(len(fit.B)):
                m = fit.lead(fit.run(n, b0), n)[0][:, 0]; D.words(fit, n, m.detach(), "solve"); loss = (WIN - m).clamp(min=0).sum(); new += float(loss.detach()); low = min(low, float(m.detach().min()))
                for a, i in enumerate(fit.B[n]): wins[i] = float(m.detach()[fit.pos[n]["k"] == a].min()) > 0
                if float(loss.detach()) > 0: loss.backward()
            for bank, floor in parts:
                for n in range(len(bank.B)):
                    m = bank.lead(bank.run(n, b0), n)[0][:, 0]; loss = (floor[n] - m).clamp(min=0).sum(); lost += float(loss.detach())
                    if float(loss.detach()) > 0: loss.backward()
        if D.team: D.together(0 if k > target and not hist else 1, f"{sum(wins)} of {len(wins)} right with {k:,} weights")
        since += 1; hist.append((it, k, round(low, 2), round(new, 1), round(lost, 2))); D.show(fit.rows, wins); D.tick(f"solving the lesson at {k:,} weights, pass {it + 1}: {sum(wins)} of {len(wins)} questions right so far")
        if k <= target and (best is None or new + lost < best[0] - .05): best = (new + lost, it, {b: E[b].clone() for b in sites})   # the best pass is kept: a later step can overshoot
        ok = new + lost < .3 or (new < .1 and lost < 1.5 and k <= target and since >= 3)   # what is left is a few old answers a hair under their floor; the full check decides those
        if ok or since >= 5:
            if k > target: k = max(target, int(k * .6)); cut(k); since = 0; it += 1; D.note("trim", f"Lesson trimmed to {k:,} weights, {sum(wins)} of {len(wins)} questions right in this pass"); continue
            if ok:
                bad, _ = screen()
                if not bad: best = None; break
        if best and it - best[1] >= 8: break   # eight passes with nothing better
        G = {b: P[b].grad if P[b].grad is not None else torch.zeros_like(E[b]) for b in sites}
        a = torch.cat([(G[b].abs() / cs[b]).flatten() for b in sites]); th = torch.topk(a, max(k // 10, 200)).values[-1]
        S = {b: shape(b, G[b], (E[b] != 0) | ((G[b].abs() / cs[b] >= th) & (G[b] != 0))) for b in sites}; gs = sum(float((G[b] * S[b]).sum()) for b in sites)
        if gs <= 0: it += 1; continue
        st = min((new + lost) / gs, .04 * wn / sum(float(S[b].pow(2).sum()) for b in sites) ** .5)
        for b in sites: E[b] -= st * S[b]
        cut(k); it += 1
    if best: E = best[2]
    return E, dict(steps=it, watched=len(watch), low=round(low, 2), settled=bool(ok), trail=hist[-3:])


@torch.no_grad()
def refit(D, fit, E, sites, keep):
    """Keep the strongest `keep` changes and solve them again to stand in for the full edit."""
    L = D.L; b0 = sites[0]; X = {b: [] for b in sites}
    with hooked([(L.dp(b), lambda m, i, o, b=b: X[b].append(i[0].reshape(-1, L.d_in))) for b in sites]), D.fast():
        for n in range(len(fit.B)): fit.run(n, b0)
    X = {b: torch.cat(v) for b, v in X.items()}; rk = {b: E[b].abs() * X[b].pow(2).mean(0).sqrt()[None] for b in sites}
    th = torch.topk(torch.cat([v.flatten() for v in rk.values()]), keep).values[-1]; out = {}
    for b in sites:
        G1 = X[b].T @ X[b]; G2 = D.map(b); G = (G1 / G1.diagonal().mean() + G2 / G2.diagonal().mean() + 1e-3 * torch.eye(L.d_in)).double()
        out[b] = _solve_rows(G, (E[b].double() @ G).T, 0., (rk[b] >= th) & (E[b] != 0), torch.zeros_like(E[b]))
    return out


def gradual(D, fit, E, sites, put, marks, broke, ref, step=.10, swap=.05, most=3, budget=240):
    """The gradual cut: go back to the full edit, take out the tenth whose loss costs the fit least, let the best 5% from anywhere in
    the same rows come in, fit every row again, and repeat. Each size is scored on the taught and the choosing wordings; the smallest
    ones that match are asked every old answer. Returns the smallest that equals ref on all three, or None (ref stays)."""
    t0 = time.time(); L = D.L; X = {b: [] for b in sites}; G, RowA = {}, {}
    put(E)
    with hooked([(L.dp(b), lambda m, i, o, b=b: X[b].append(i[0].reshape(-1, L.d_in))) for b in sites]), D.fast():
        for n in range(len(fit.B)): fit.run(n, sites[0])
    for b in sites:
        x = torch.cat(X[b]).float(); a = x.T @ x; c = D.map(b).float(); g = a / a.diagonal().mean() + c / c.diagonal().mean(); G[b] = g + 1e-3 * float(g.diagonal().mean()) * torch.eye(L.d_in)
        for r in (E[b] != 0).any(1).nonzero().flatten().tolist(): J = E[b][r].nonzero().flatten(); RowA[(b, r)] = (J, E[b][r, J].float())

    def solve(k, S):   # one row at a time, by Cholesky: what is left, fitted to stand in for the full row
        A, f = RowA[k]; g = G[k[0]]; S = torch.as_tensor(S); inv = torch.cholesky_inverse(chol(g[S][:, S])); return S, inv @ (g[S][:, A] @ f), inv

    def costs(sets, add):
        out, come = [], []
        for k, S in sets.items():
            A, f = RowA[k]; g = G[k[0]]
            if S:
                J, d, inv = solve(k, S); v = d.pow(2) / inv.diagonal(); out += [(c, k, j) for c, j in zip(v.tolist(), J.tolist())]
            if not add: continue
            if S: M = g[:, J]; res = M @ d - g[:, A] @ f; gain = res.pow(2) / (g.diagonal() - ((M @ inv) * M).sum(1)).clamp_min(1e-9); gain[J] = -1
            else: gain = (g[:, A] @ f).pow(2) / g.diagonal()
            v, j = gain.max(0); come.append((float(v), k, int(j)))
        return out, come

    def drop(sets, m):
        out, _ = costs(sets, False); gone = collections.defaultdict(set)
        for _, k, j in sorted(out)[:m]: gone[k].add(j)
        for k, js in gone.items(): sets[k] = [j for j in sets[k] if j not in js]

    size = lambda sets: sum(map(len, sets.values())); sets = {k: A.tolist() for k, (A, _) in RowA.items()}; good = []
    miss = 0
    while size(sets) > .15 * size({k: A for k, (A, _) in RowA.items()}) and time.time() - t0 < budget:
        D.tick(); drop(sets, max(1, int(step * size(sets)))); _, come = costs(sets, True); come = sorted(come, reverse=True)[:int(swap * size(sets))]
        for v, k, j in come:
            if v > 0: sets[k] = sets[k] + [j]
        drop(sets, len(come)); n = size(sets)
        if n > 1.05 * ref["weights"]: continue
        e = {b: torch.zeros_like(E[b]) for b in sites}
        for k, S in sets.items():
            if S: J, d, _ = solve(k, S); e[k[0]][k[1], J] = d.to(e[k[0]].dtype)
        if D.team: D.together(2, f"Trying {n:,} weights")
        put(e); a, c = marks(); D.log(f"gradual cut: {n} weights, {a} taught and {c} new wordings right ({ref['taught']} and {ref['new']} to match), {time.time() - t0:.0f} s")
        if a >= ref["taught"] and c >= ref["new"]: good.append((n, e)); del good[:-most]; miss = 0
        else: miss += 1
        if miss == 3 or a < ref["taught"] - 3: break   # three sizes in a row that lose an answer: smaller ones won't bring it back
    for n, e in reversed(good):
        put(e); D.tick(); lost = broke()
        if len(lost) <= len(ref["broke"]): return dict(e=e, weights=n, taught=ref["taught"], new=ref["new"], broke=lost, seconds=round(time.time() - t0))
    return None


# ---------- the nudge ----------
@timed("the live nudge")
def nudge(D, rows, b, tries=12, bank=None):
    """Live push at the first wrong word of each reply: keep the words already right, raise the one that belongs next, go on to the
    next wrong word until the whole reply is right. Nothing is saved. Returns how many replies come out whole."""
    L = D.L; bank = bank or Bank(L, D.fast, rows, [b]); whole = 0
    for n, j in enumerate(bank.B):
        P = bank.pos[n]; z = torch.zeros(len(P["y"]), L.d_out); kp = (P["k"], P["p"])
        for t in range(tries + 1):
            v = z.clone().requires_grad_(True)
            with torch.enable_grad(), D.fast(), hooked([(L.dp(b), lambda m, i, o: o + torch.zeros_like(o).index_put(kp, v))]):
                m = bank.lead(bank.run(n, b), n)[0][:, 0]; md = m.detach(); first = {}; D.words(bank, n, md, "nudge")
                for a, (k, x) in enumerate(zip(P["k"].tolist(), md.tolist())):
                    if x <= 0 and k not in first: first[k] = a
                if not first or t == tries: break
                ix = torch.tensor(sorted(first.values())); m[ix].sum().backward()
            g = v.grad[ix]; z[ix] += (1.5 - md[ix]).clamp(min=0)[:, None] * g / (g.pow(2).sum(1, keepdim=True) + 1e-9)
        whole += len(j) - len(first)
    return whole


# ---------- the tiny capped edit ----------
def _least_change(A, c, Q, sweeps=400):
    """Smallest change (measured by Q) with A d >= c."""
    X = Q(A.T); H = (A @ X).double(); H.diagonal().add_(1e-9 * float(H.diagonal().mean()) + 1e-12); H = H.numpy(); c_ = c.double().numpy(); lam = H[0] * 0; r = -c_.copy()
    for _ in range(sweeps):
        big = 0.
        for i in range(len(c_)):
            new = max(0., lam[i] - r[i] / H[i, i]); dl = new - lam[i]
            if dl: lam[i] = new; r += dl * H[i]; big = max(big, abs(dl) * H[i, i])
        if big < 1e-4: break
    return X @ torch.from_numpy(lam).float()


class _Rows:
    """Old-answer map over the chosen weights: weights in different rows don't share it, so it is solved row by row."""
    def __init__(s, rows, cols, C, ridge): s.g = [(rows == r).nonzero().flatten() for r in rows.unique()]; s.cols, s.C, s.ridge = cols, C, ridge; s.pen = torch.zeros(len(rows))
    def __call__(s, B):
        out = torch.empty_like(B)
        for g in s.g: c = s.cols[g]; out[g] = torch.cholesky_solve(B[g], chol(s.C[c][:, c] + torch.diag(s.ridge + s.pen[g])))
        return out


class Tiny:
    """One small edit at one block. The rows taught must all win; `hold` rows (protected answers that broke) must keep a floor."""
    @timed("choosing which weights")
    def __init__(s, D, rows, b, top=SIZES[-1], bank=None):
        s.D, s.L, s.b, s.rows = D, D.L, b, rows; s.fit = bank or Bank(D.L, D.fast, rows, [b]); s.held = None; s.first = {}; s.told = False; s.p = D.L.dp(b); s.snap = s.p.weight.detach().clone()
        s.C = D.map(b); d = s.C.diagonal(); s.C = s.C / max(1., float(sum(len(q) for q in D.old.seqs))); s.ridge = .02 * float(s.C.diagonal().mean()); W = s.p.weight
        W.requires_grad_(True)
        try:
            with torch.enable_grad(), D.fast():
                for n in range(len(s.fit.B)): m, _ = s.fit.lead(s.fit.run(n, b), n, 2); ((1. - m[:, :1].detach()).clamp(min=0) + .1).mul(m).sum().backward()
            S = W.grad
        finally: W.requires_grad_(False); W.grad = None
        s.order = torch.topk((S.abs() / (s.C.diagonal()[None] + s.ridge).sqrt()).flatten(), top).indices

    @timed("choosing which weights")
    def right_path(s, W0):
        """The original way, for an old answer that moved: its right path is known, it is what this block gave before the edit. At each word that now loses, every output of the
        block is held against where it was, and the weights are taken from the outputs whose way back lifts that word, the hardest driven first."""
        W1 = s.p.weight.detach(); bend = (s.C.diagonal() + s.ridge).sqrt(); lists = []
        for n in range(len(s.fit.B)):
            got = {}
            def tap(m, i, o): got["x"] = i[0].detach(); got["z"] = torch.zeros_like(o, requires_grad=True); return o + got["z"]
            with torch.enable_grad(), s.D.fast(), hooked([(s.p, tap)]):
                m, _ = s.fit.lead(s.fit.run(n, s.b), n, 1); P = s.fit.pos[n]; low = m[:, 0].detach(); G = [(a, torch.autograd.grad(m[a, 0], got["z"], retain_graph=True)[0]) for a in (low <= .1).nonzero().flatten().tolist()]
            for a, g in G:
                k, q = int(P["k"][a]), int(P["p"][a]); x = got["x"][k, q].float(); back = (W0 - W1) @ x; lift = g[k, q].float(); v, ix = ((lift.abs() * (lift * back > 0))[:, None] * (x.abs() / bend)[None]).flatten().topk(len(s.order)); lists.append(ix[v > 0].tolist())
        if any(lists): s.order = torch.tensor(list(dict.fromkeys([v for few in zip_longest(*lists) for v in few if v is not None] + s.order.tolist()))[:len(s.order)])   # where no output leads back, the strongest weights fill up the list

    @timed("choosing which weights")
    def told_path(s):
        """The original way for a brand-new fact. It has no right path of its own yet, so the model is told the answer and asked again: what this block gives then is the path to
        hold its unaided answer against. At each word that loses, the weights are taken from the outputs whose way there lifts that word, the hardest driven first.
        Says whether that gave a new choice of weights."""
        L, bend, lists = s.L, (s.C.diagonal() + s.ridge).sqrt(), []
        for n, j in enumerate(s.fit.B):
            got = {}
            def tap(m, i, o): got["x"] = i[0].detach(); got["y"] = o.detach(); got["z"] = torch.zeros_like(o, requires_grad=True); return o + got["z"]
            with torch.enable_grad(), s.D.fast(), hooked([(s.p, tap)]):
                m, _ = s.fit.lead(s.fit.run(n, s.b), n, 1); P = s.fit.pos[n]; low = m[:, 0].detach(); G = [(a, torch.autograd.grad(m[a, 0], got["z"], retain_graph=True)[0]) for a in (low <= .1).nonzero().flatten().tolist()]
            told = {}
            for k in {int(P["k"][a]) for a, _ in G}:
                r = s.fit.rows[j[k]]; tg = list(r["tg"]); ids = L.encode(TOLD.format(L.tok.decode(tg[:-1], skip_special_tokens=True).strip().rstrip("."), r["q"])) + tg[:-1]; y = {}
                with torch.no_grad(), hooked([(s.p, lambda m, i, o: y.__setitem__("y", o[0, -len(tg):].float().clone()))]): L.dec(input_ids=torch.tensor([ids]), use_cache=False)
                told[k] = y["y"]
            for a, g in G:
                k, q, t = int(P["k"][a]), int(P["p"][a]), int(P["t"][a]); x = got["x"][k, q].float(); way = told[k][t] - got["y"][k, q].float(); lift = g[k, q].float()
                v, ix = ((lift.abs() * (lift * way > 0))[:, None] * (x.abs() / bend)[None]).flatten().topk(len(s.order)); lists.append(ix[v > 0].tolist())
        if not any(lists): return False
        s.order = torch.tensor(list(dict.fromkeys([v for few in zip_longest(*lists) for v in few if v is not None] + s.order.tolist()))[:len(s.order)]); s.told = True; return True

    def _lines(s, bank, want, slack=2., rivals=2, need=None, done=None):
        """One line per answer word and rival: what the weights do to that word's lead, and how far ahead it is now. Kept as two factors, so that it can be read
        off for any choice of weights in the block without another pass. Each line: slope at the
        block's output, the block's input, the lead now, and which word of which batch against which rival. `need`: words that get a line however far ahead
        they are. `done(low)`: asked with the weakest lead before the way back is worked out; when it says yes there are no lines (None)."""
        out = []
        for n, j in enumerate(bank.B):
            got = {}
            def tap(m, i, o): got["x"] = i[0].detach(); got["z"] = torch.zeros_like(o, requires_grad=True); return o + got["z"]
            with torch.enable_grad(), s.D.fast(), hooked([(s.p, tap)]):
                m, top = bank.lead(bank.run(n, s.b), n, rivals); P = bank.pos[n]; s.D.words(bank, n, m[:, 0].detach(), "edit"); at_x, at_z = got["x"], got["z"]   # `done` may run the model again on the held answers, through this same tap
                if done and len(bank.B) == 1 and done(float(m[:, 0].detach().min())): return None
                for t in range(int(P["t"].max()) + 1):
                    for r in range(rivals):
                        close = m[:, r].detach() < want + slack
                        if need is not None and r == 0: close = close | need[n]
                        sel = ((P["t"] == t) & close).nonzero().flatten()
                        if not len(sel): continue
                        g, = torch.autograd.grad(m[sel, r].sum(), at_z, retain_graph=True)
                        for a in sel.tolist(): k = int(P["k"][a]); e = len(bank.seqs[j[k]]); out.append((g[k, :e].clone(), at_x[k, :e], float(m[a, r]), (n, a, int(top[a, r]))))
        return out

    def _start(s, rivals=2, held=None):
        """The lines before any change. Every size starts from them, so they are read once and kept."""
        k = held is None; got = s.first.get(k)
        if got is None or got[0] is not held: s.undo(); got = s.first[k] = (held, s._lines(s.fit, 1., rivals=rivals) if k else s._lines(held, .3, .7))
        return got[1]

    def reaches(s, sizes, cap=WEIGHT_CAP):
        """How far each number of weights could bring the weakest word at the very most, on a straight line. A size that can't get there needn't be tried."""
        F = s._start(); D_ = s.L.d_in; far = {n: 9. for n in sizes}
        for g, x, m, _ in F:
            a = (g[:, s.order // D_] * x[:, s.order % D_]).sum(0).abs().cumsum(0)
            for n in sizes: far[n] = min(far[n], m + cap * float(a[min(n, len(a)) - 1]))
        return far

    def set(s, ix, d): s.p.weight.data.copy_(s.snap); s.p.weight.data[ix // s.L.d_in, ix % s.L.d_in] = s.L.round_w(s.snap[ix // s.L.d_in, ix % s.L.d_in] + d)
    def undo(s): s.p.weight.data.copy_(s.snap)

    @timed("working out the edit")
    def solve(s, size, hold=(), relin=4, cap=WEIGHT_CAP, rivals=2):
        ix = s.order[:size]; rows, cols = ix // s.L.d_in, ix % s.L.d_in; Q = _Rows(rows, cols, s.C, s.ridge); d = torch.zeros(len(ix)); hb = s._hold(list(hold)) if hold else None
        for it in range(relin):
            s.set(ix, d); fine = lambda low: bool(it) and low >= .5 and (hb is None or min(hb.leads(s.b)) >= .15)
            if len(s.fit.B) > 1 and fine(min(s.fit.leads(s.b))): break
            F = s._lines(s.fit, 1., rivals=rivals, done=fine) if it else s._start(rivals)   # the pass that finds the leads is the one that is read
            if F is None: break
            A, c = [(g[:, rows] * x[:, cols]).sum(0) for g, x, *_ in F], [1. - f[2] for f in F]
            if not it and F: s.reach = min(f[2] + cap * float(a.abs().sum()) for f, a in zip(F, A))   # the furthest any change of these weights could bring the weakest word, on a straight line
            if hb:
                H = s._lines(hb, .3, .7) if it else s._start(2, hb); A += [(g[:, rows] * x[:, cols]).sum(0) for g, x, *_ in H]; c += [.3 - f[2] for f in H]
            if not A: break
            A, c = torch.stack(A), torch.tensor(c); Q.pen.zero_()
            for _ in range(8):
                st = _least_change(A, c, Q); tot = (d + st).abs(); over = tot > cap
                if not bool(over.any()): break
                Q.pen[over] += s.ridge * 20 * (tot[over] / cap) ** 2
            d = (d + st).clamp(-cap, cap)
        s.set(ix, d); s.now = (ix, d); return s.fit.leads(s.b, exact=True)

    @timed("cutting weights away")
    def cut(s, hold=(), least=8, rivals=2, see=lambda n: None, plain_size=False):
        """From an edit that works to the smallest one that does. The weights that matter least go first, half of them at a time, and what is left is
        fitted again. One reading of the model (which weight moves which word) serves many cuts, and every cut is tried for real, on the answer and on
        the held old ones. When a cut fails, the model is read once more from the last good edit, then a smaller cut is tried. A word's line runs through
        two points that are known exactly, its lead without any edit and with this one, because a lead bends on the way."""
        ix, d = s.now; s.solved = max(getattr(s, "solved", 0), len(ix)); hb = s._hold(list(hold)) if hold else None; D_ = s.L.d_in; bent = s.C.diagonal() + s.ridge; F = None; part = .5; path = []; fresh = False
        d = (s.p.weight - s.snap)[ix // D_, ix % D_]; good = (ix, d); s.undo(); base, need = [], []
        for n in range(len(s.fit.B)):
            P = s.fit.pos[n]
            with torch.no_grad(), s.D.fast(): h = s.fit.run(n, s.b); lg = s.L.logits_of(h[P["k"], P["p"]]).float(); need.append(s.fit.lead(h, n)[0][:, 0] < 1.); base.append((lg, P["y"]))
        def works(j, e):
            s.set(j, e)
            if min(s.fit.leads(s.b)) < .3 or min(s.fit.leads(s.b, exact=True)) <= 0: return False
            low = min(hb.leads(s.b)) if hb else 9.; return low >= .1 and (low >= .5 or min(hb.leads(s.b, exact=True)) > 0)
        def read(j, e):
            s.set(j, e); r, c = j // D_, j % D_; out = []
            for g, x, m, (n, a, tok) in s._lines(s.fit, 1., 2., rivals, need=need):
                lg, y = base[n]; push = float((g[:, r] * x[:, c]).sum(0) @ e); m0 = float(lg[a, y[a]] - lg[a, tok]); gain = m - m0
                out.append((g, x, min(1.2, (1. - m0) / gain) * push if m0 < 1. and gain > .05 and push > 1e-6 else 1. - m + push))
            for g, x, m, _ in s._lines(hb, .3, .7, rivals) if hb else (): out.append((g, x, .3 - m + float((g[:, r] * x[:, c]).sum(0) @ e)))
            return out
        def fitted(j):
            r, c = j // D_, j % D_; Q = _Rows(r, c, s.C, s.ridge); A = torch.stack([(g[:, r] * x[:, c]).sum(0) for g, x, _ in F]); q = torch.tensor([v for *_, v in F])
            for _ in range(8):
                e = _least_change(A, q, Q); over = e.abs() > WEIGHT_CAP
                if not bool(over.any()): break
                Q.pen[over] += s.ridge * 20 * (e[over].abs() / WEIGHT_CAP) ** 2
            return e.clamp(-WEIGHT_CAP, WEIGHT_CAP)
        try:
            while len(good[0]) > least:
                if F is None: F = read(*good); fresh = True
                if not F: break
                ix, d = good; n = max(least, int(len(ix) * part)); j = ix[(d.abs() if plain_size else d.abs() * bent[ix % D_].sqrt()).topk(n).indices]; e = fitted(j); ok = works(j, e); path.append((n, ok)); s.D.tick()
                if ok: good = (j, e); fresh = False; see(n)
                elif not fresh: F = None
                elif part < .7: part = .75
                else: break
        finally: s.set(*good); s.now = good   # whatever stops it, the last edit that worked is the one in the weights
        return path

    def _hold(s, rows):
        if s.held is None or [id(r) for r in s.held.rows] != [id(r) for r in rows]: at = {id(r): i for i, r in enumerate(s.D.rows)}; mine = [at.get(id(r)) for r in rows]; s.held = s.D.old.part(mine) if None not in mine else Bank(s.L, s.D.fast, rows, [s.b])   # the old answers' states are at hand
        return s.held


def brief(x, n=130):
    """A long answer cut at a word, for one line of the list."""
    x = " ".join(x.split()); return x.rstrip(".!?") + "." if len(x) <= n else x[:n].rsplit(" ", 1)[0].rstrip(",;:.") + " …"


def many(n): return f"{n} old answer" + ("" if n == 1 else "s")
def nth(n): return "first" if n == 1 else f"{n}" + ("th" if n % 100 in (11, 12, 13) else {1: "st", 2: "nd", 3: "rd"}.get(n % 10, "th"))


@torch.no_grad()
def road(bank, spot, taps=None):
    """The path of one answer word through the model: what enters every block at that word, then what leaves the last one."""
    i, t = map(int, spot.split(".")); L = bank.L
    for n, j in enumerate(bank.B):
        P = bank.pos[n]
        for a in range(len(P["k"])):
            if j[int(P["k"][a])] != i or int(P["t"][a]) != t: continue
            k, p = int(P["k"][a]), int(P["p"][a])
            if taps is not None: return [taps[n][c][k, p].float() for c in sorted(taps[n])]
            with torch.no_grad(), bank.fast(not bank.exact): h = L.layers[L.nb - 1](bank.h[n][L.nb - 1], **bank.kw[n][L.nb - 1]); h = h[0] if isinstance(h, tuple) else h
            return [bank.h[n][c][k, p].float().clone() for c in range(L.nb)] + [h[k, p].float().clone()]


def apart(A, B):
    """Two paths of the same word drawn on one line: the way they differ at the end is the axis, and each point is half the gap along it (the other
    path is the same distance on the other side of the middle). `far` is the whole distance between them, whatever its direction."""
    d = [y - x for x, y in zip(A, B)]; end = next((v for v in reversed(d) if float(v.norm()) > 0), None)
    if end is None: return None
    a = end / end.norm(); return dict(line=[round(float(v @ a) / 2, 3) for v in d], far=[round(float(v.norm()), 3) for v in d])


def places(D, bank, b, seen=None):
    """Where each answer word stands with the weights as they are now: its place in line, and how far it leads or trails the strongest other word."""
    out = {}
    with D.fast():
        for n, j in enumerate(bank.B):
            taps = None
            if seen is not None: seen[n] = {}; taps = {c: (lambda x, c=c, n=n: seen[n].__setitem__(c, x) or x) for c in range(b, D.L.nb)}
            h = bank.run(n, b, taps=taps); P = bank.pos[n]; m = bank.lead(h, n)[0][:, 0]; lg = D.L.logits_of(h[P["k"], P["p"]]).float(); r = (lg > lg.gather(1, P["y"][:, None])).sum(1) + 1
            for a in range(len(m)): out[f"{j[int(P['k'][a])]}.{int(P['t'][a])}"] = (int(r[a]), round(float(m[a]), 2))
    return out


@timed("the rest of a repair")
def tiny_edit(D, rows, choose=(), hold=(), sizes=SIZES, rounds=4, blocks=None, skip=(), old=False, quick=True, swap=True, easy_first=True, late_first=True, began=None, firm=None):
    """The skill's repair: nudge live, pick the block by trial, grow the edit, hold what broke, let unused wordings pick the size.
    An edit that fixes every row and breaks nothing is best. Without one, a new answer that is right is never given up for an old one it
    changed: the edit that gets every row right and breaks the fewest (15 at most) is kept, and what it broke is returned in `broke`, to be
    brought back next. When the rows are old answers themselves (`old`), the smallest edit that brings them back is kept too, if it moves at most SOON others and none of `firm`:
    the answers brought back already since the last new one was taught, and that new one. So each comes back once and the work always ends.
    Where a trial change already gets the answer, its weights are cut away until only those that carry it are left, and that is what is checked against the
    old answers. Growing from the smallest size up is for the rest: when more weights than a trial's are needed, or unused wordings pick the size (`choose`).
    `quick`: the likeliest block is tested first, and the first block whose trial gets every row right goes on to its sizes there and then, with the
    same full check. When none of the three likeliest can do it with a trial's weights, the likeliest gets more at once, before the
    unlikely ones are tested. A clean edit ends the search. Without one the other blocks are tested too, so nothing is lost."""
    long_ = any(r.get("long") for r in rows)
    if long_ and sizes[-1] > LONG_FROM: sizes = tuple(x for x in sizes if x >= LONG_FROM)
    if getattr(D, "recheck", "full") != "full":   # the targeted check: what is taught is noted, and an old answer is only adjusted once every answer has been read
        if old: D.spare = None; D.catch_up()
        else: D.taught_q.update(r.get("q") for r in rows)
    t0 = began or time.time(); L = D.L; tried = []; D.spare = None; D.can = None; T0 = None; spots = list(blocks or D.trial); mapped = quick and len(spots) > TOP and D.pick == "map" and bool(D.old.rows); bank = Bank(L, D.fast, rows, spots); near, nb = D.risky(); was = [D.now[i] for i in near]
    lo = int(LATER * L.nb) if mapped and late_first else 0; lo = lo if any(b >= lo and b not in skip for b in spots) else 0   # the later blocks are mapped first: every check there runs through a few blocks. The earlier ones are mapped when none of those can do it
    easy = first_try = pre_cut = None; near_miss = False   # pre_cut: the block whose edit was already cut down to what carries it
    if easy_first and EASY and mapped and len(rows) == 1 and not (long_ or skip or choose or hold or old):
        """The block that has served this lesson best is tried first. When a small edit there does it and moves nothing, a look at all the others would cost more time than the few weights it could save."""
        b0 = D.handy(spots); stand = places(D, bank, b0); T0 = Tiny(D, rows, b0, bank=bank); D.tick(f"trying block {b0}"); D.work(dict(step="map", size=min(EASY_FROM, sizes[-1]), blocks=L.nb, done=[], tried=[], now=[b0], since=time.time()))
        try:
            right = min(T0.solve(min(EASY_FROM, sizes[-1]), relin=3)) > 0
            near_miss = not right
            if near_miss and TOLD_FIRST:   # the same block once more, along the path it takes when it is told the answer
                D.tick(f"trying block {b0} again, along the path it takes when told the answer"); T0.undo()
                if T0.told_path(): right = min(T0.solve(min(EASY_FROM, sizes[-1]), relin=3)) > 0; near_miss = not right; D.log(f"told the answer, block {b0}: {'right' if right else 'not right'} with up to {min(EASY_FROM, sizes[-1])} weights")
            if right:
                easy_path = T0.cut(least=min(sizes[0], 8)); first_try = (len(T0.now[0]), min(T0.fit.leads(b0, exact=True)), *T0.now)
                if first_try[1] > 0 and len(T0.now[0]) <= EASY and all(i in D.out for i in D.slips(b0)): easy = b0   # a reply that changed is asked in full: other words can be just as right
        except ValueError: first_try = None   # it couldn't be worked out here, so every block is looked at
        finally: T0.undo()
        if first_try and first_try[1] <= 0: first_try = None
    if easy is not None: pre_cut = b0; won = {b0: first_try}; info = dict(line=[b0], how={}, ranks={tuple(map(int, k.split("."))): v for k, v in stand.items()}, best=won, seconds={})
    elif mapped:
        D.tick("trying the edit at every block" if not lo else f"trying the edit at blocks {lo} to {L.nb - 1}"); from .allblocks import everywhere; won, info = everywhere(D, rows, sizes=(64, 256, 1024) if long_ else (8, 16, 32, 128), start=1024 if long_ else 128 if near_miss else 32, rivals=1 if long_ else 2, skip=skip, lo=lo, see=lambda size, won, act, done: D.work(dict(step="map", size=size, blocks=L.nb, done=done, tried=[[b, True, won[b][0]] for b in sorted(won)], now=list(act), since=time.time())))
        if first_try and info["best"] and (b0 not in won or first_try[0] < won[b0][0]): won[b0] = first_try; info["best"][b0] = first_try; pre_cut = b0
        mapped = bool(info["best"])
    if mapped:
        rep_rank = {f"{i}.{t}": (r, round(g, 2)) for (i, t), (r, g) in info["ranks"].items()}; before = road(bank, min(rep_rank, key=lambda k: rep_rank[k][1])) if rep_rank else None; D.can = [[b, won[b][0]] for b in sorted(won)]; best = info["best"]; spots = sorted((b for b in spots if b in best), key=lambda b: (b in skip, b not in won, won[b][0] if b in won else 0, info["how"].get(b, (True, 0.)) if b in won else (False, -best[b][1])))[:TOP]
    line = spots if mapped or not quick else likely(L, spots); known = {}; rep = dict(trial=tried, history=[], **(dict(rank=rep_rank) if mapped else {})); at = {}   # at: how far each block has got
    rank_of = lambda x: (x["block"] in skip, -x["right"], x["moved"], -x["nudge"], -x.get("near", x["low"]))

    first = []   # seconds from the start to the first full check that found every row right
    def enough():
        """A good edit is kept and what it shifted is realigned. The clean edit is looked for first, but not for longer than the answer itself took."""
        S = D.spare
        if old or not S or S["rank"] < 0 or not first: return False
        waited = time.time() - t0 - first[0]; p = max(45., PATIENCE * first[0]); return waited > p and S["rank"] <= (SOON if waited < 2 * p else TOO_MANY)

    def desk(b):
        """What is known about this block: its edit, the sizes done, and the old answers held there."""
        if b not in at:
            at[b] = dict(T=Tiny(D, rows, b, bank=bank), done=set(), held=list(hold), seen=[])
            if T0 is not None and T0.b == b and T0.told and first_try: at[b]["T"].order = T0.order   # more tries there go on along the path that worked
            if mapped and b in known and known[b].get("weights") and not choose and not hold: n = next((x for x in sizes if x >= won[b][0]), sizes[-1]); at[b].update(seed=won[b][2:], seed_size=n, done={x for x in sizes if x < n})   # the edit that already worked here
            elif mapped and b in known and not known[b]["right"]: at[b]["done"] = {x for x in sizes if x <= best[b][0] and x != sizes[-1]}   # what more weights couldn't do, fewer won't
        return at[b]

    far = lambda b: min(EARLY * len(D.guarded), FARTHEST) * (L.nb - b) / L.nb
    cost = {}; W = {}; failed = set()   # failed: worked on the map, but not when put in for real
    def look(b):
        """The small edit found on the map, put in for a moment: does it hold, and which old answers does it move?"""
        size, low, ix, d = won[b]; p = L.dp(b).weight; r, c = ix // L.d_in, ix % L.d_in; was_w = p.data[r, c].clone(); p.data[r, c] = L.round_w(was_w + d)
        try: ok = min(bank.leads(b, exact=True)) > 0; after = D.near_leads(b, nb) if ok else []; moved = sum(v <= 0 < w for v, w in zip(after, was)); close = sum(0 < v <= .1 < w for v, w in zip(after, was))
        finally: p.data[r, c] = was_w
        D.tick()
        if not ok: failed.add(b); D.can = [x for x in D.can or () if x[0] != b]
        if ok: cost[b] = size + MOVED * moved + MOVED / 6 * close + far(b); W[b] = (size, moved); known[b] = dict(block=b, nudge=len(rows), right=len(rows), of=len(rows), moved=moved, low=round(low, 2), reach=0., weights=size); tried.append(known[b])
        return ok

    def trial(b):
        """A small trial change at this block: does it move the answer, and how many old ones move with it?"""
        if b in known or mapped and b in won and b not in failed and look(b): return known[b]
        so_far = [[x["block"], x["right"] == len(rows)] for x in tried]; D.tick(f"trying block {b}"); D.work(dict(step="block", tried=so_far, best=min(tried, key=rank_of)["block"] if any(x["right"] for x in tried) else None, now=b, all=line, since=time.time()))
        T = desk(b)["T"]; size = min(LONG_TRIAL if long_ else 128, sizes[-1]); T.solve(size, hold, relin=3, rivals=1 if long_ else 2); lead = T.fit.leads(b)
        if min(lead) > 0 and not choose: desk(b).update(seed=T.now, seed_size=size); desk(b)["done"].update(x for x in sizes if x < size)
        live = len(rows) if min(lead) > 0 else 0 if long_ else nudge(D, rows, b, bank=bank)   # a push word by word says nothing new once the edit itself gets every word
        if quick and min(lead) <= 0: desk(b)["done"].update(x for x in sizes if x <= (LONG_TRIAL if long_ else 128) and x != sizes[-1])   # what more weights couldn't do, fewer won't
        after = nb.leads(b); moved = sum(1 for v, w in zip(after, was) if v <= .1 < w); T.undo(); D.tick()
        tried.append(dict(block=b, nudge=live, right=sum(v > 0 for v in lead), of=len(rows), moved=moved, low=round(min(lead), 2), reach=round(T.reach, 2))); known[b] = tried[-1]; return tried[-1]

    def keep(b, w, size, right, bad, score=0, held=0):
        if size <= 128 and not old: D.served = [*getattr(D, "served", []), b][-8:]
        D.last = (b, L.dp(b).weight.detach().clone() if D.spare is None or "snap" not in D.spare else D.spare["snap"]); moved_by(D, bad, D.last); L.dp(b).weight.data.copy_(w); seen = {}; after = places(D, bank, b, seen) if mapped else None
        if after: low_ = min(rep["rank"], key=lambda k: rep["rank"][k][1]); row_, t_ = map(int, low_.split(".")); tok = rows[row_]["tg"][t_]   # settling in can rewrite an old answer's own words
        D.settle_in(b); D.spare = None; D.work(None)
        if after:
            rep["rank_after"] = after
            if before and low_ in after:   # the wrong path and the right one, for the page: they are the same up to the block of the edit
                two = apart(before, before[:b + 1] + road(bank, low_, seen))
                if two: rep["path"] = dict(two, block=b, row=row_, word=None if tok in L.stops else L.tok.decode([tok]).strip(), was=rep["rank"][low_], now=after[low_], tried=max(size, *(getattr(T, "solved", 0) for T in (at.get(b, {}).get("T"), T0 if T0 is not None and T0.b == b else None))), weights=size)
            if low_ in after: D.note("try", f"Before this edit the right word was {nth(rep['rank'][low_][0])} in line, {abs(rep['rank'][low_][1]):.1f} {'ahead' if rep['rank'][low_][1] > 0 else 'behind'}. Now it's {nth(after[low_][0])}, {abs(after[low_][1]):.1f} {'ahead' if after[low_][1] > 0 else 'behind'}")
        tried.sort(key=lambda x: x["block"] != b); return dict(rep, ok=True, block=b, weights=size, right=right, broke=list(bad), new_wordings=score, new_wordings_of=len(choose), held=held, seconds=round(time.time() - t0))

    may_move = lambda bad, most=SOON: firm is not None and len(bad) <= most and not set(bad) & set(firm)   # what adjusting an old answer may move

    def grow(b, only=None, wall=False):
        """From the smallest size up at this block, until an edit gets every row right and breaks nothing. None when no size does. With `wall` it stops,
        and gives the size back, where holding the old answers cost the new one: another block may manage that same size."""
        G = desk(b); T = G["T"]; held = G["held"]; best = None; after_best = 0; single = len(rows) == 1   # what one size broke is held from the start at the next
        def put(n, ok, said, lost): G["seen"] = [x for x in G["seen"] if x[0] != n] + [[n, ok, said, lost]]
        def roomy(size):
            """The new answer and the old ones it shifted, in one solve. When they don't fit into this many weights, the same block gets more at once:
            a solve takes a second or two, and a whole search in another block a minute. What isn't needed is cut away again after."""
            fits = lambda lead: min(lead) > 0 and min(T._hold(held).leads(b, exact=True)) > 0
            lead = T.solve(size, held, rivals=1 if long_ else 2); G["more"] = None
            if not held or old or fits(lead): return lead
            for more in [x for x in sizes if x > size][:ROOM]:
                bigger = T.solve(more, held, rivals=1 if long_ else 2)
                if fits(bigger): G["more"] = more; D.note("try", f"The new answer and the old ones need more room, so block {b} gets {more:,} weights to share out"); return bigger
            return T.solve(size, held, rivals=1 if long_ else 2)
        def made(size, r, look):
            """The edit at this size. Where the trial already worked, it is cut down to the weights that carry it."""
            if size != G.get("seed_size"):
                lead = roomy(size)
                if G["more"]: T.cut(held, least=min(sizes[0], 8), rivals=1 if long_ else 2); lead = T.fit.leads(b, exact=True)
                return lead
            G["more"] = None
            if r or held != list(hold): lead = roomy(size)
            else: T.set(*G["seed"]); T.now = G["seed"]; lead = T.fit.leads(b, exact=True)
            if min(lead) <= 0: return lead
            put(size, True, aloud(size, True) if single else None, None); look()   # None: the old answers have not all been asked yet
            def see(n): put(n, True, G["seen"][-1][2], None); D.note("try", f"Still right with {n:,} weights in block {b}"); look()
            if pre_cut == b: G["path"] = list(easy_path); return lead   # it was cut down already
            G["path"] = T.cut(held, least=min(sizes[0], 8), rivals=1 if long_ else 2, see=see)
            if mapped and b in won and b not in failed and size > sizes[0] and len(T.now[0]) == len(G["seed"][0]) and not held:   # not one weight could go. The edit from the map may lean on all of its weights, so this block's own solve gets one try at fewer
                mine, small = T.now, False; T.undo(); more = []
                try:
                    if min(T.solve(size, held, rivals=1 if long_ else 2)) > 0: more = T.cut(held, least=min(sizes[0], 8), rivals=1 if long_ else 2); small = len(T.now[0]) < len(mine[0])
                except ValueError: pass   # the edit in hand works, so a try that can't be worked out changes nothing
                if small: G["path"] += more; see(len(T.now[0]))
                else: T.set(*mine); T.now = mine
            return T.fit.leads(b, exact=True)
        for size in sizes:
            if size in G["done"] or only is not None and size != only: continue
            if easy == b and size > G.get("seed_size", EASY_FROM): break   # more weights here only once the other blocks have been looked at
            G["done"].add(size); state = None; lost = 0; look = lambda: D.work(dict(step="size", tried=G["seen"], now=size, block=b, works=known.get(b, {}).get("right", len(rows)) == len(rows), all=list(sizes), since=time.time())); look()
            for r in range(rounds + 1):
                ts = time.time(); lead = made(size, r, look); t1 = time.time(); right = sum(v > 0 for v in lead); bad = []; full = False
                new_ones = lambda bad: [D.rows[i] for i in bad if all(D.rows[i] is not h for h in held)]
                short = right < len(rows) and not old and size != sizes[-1] and time.time() - t0 < PATIENT   # more weights are still to come, so an edit that only does part of it isn't worth checking on every old answer
                if short: pass
                elif right and (right == len(rows) or D.spare is None or len(rows) - right < D.spare["wrong"]):
                    bad = [i for i in D.slips(b) if i not in D.out]
                    if not bad or right == len(rows) and len(bad) <= TOO_MANY and not old and not choose or r == rounds or right < len(rows) or not new_ones(bad) or r and not first and len(bad) <= TOO_MANY: bad = [i for i in (D.check(b, old, T.snap) if hasattr(D, "check") else D.broken(b))[0] if i not in D.out]; full = True   # nothing is kept without the full check (or, when it is asked for, the targeted one: see Desk.check)
                    look()
                elif not right: bad = None
                if old and right == len(rows) and bad and not full and may_move(bad): bad = [i for i in D.broken(b)[0] if i not in D.out]; full = True
                trade = bool(old and full and right == len(rows) and bad and may_move(bad, 2 * SOON))   # moves a few others, and none that came back already
                wrong = len(rows) - right + len(bad or ()); n = int((T.p.weight != T.snap).sum()); wide = len(bad or ()) > TOO_MANY
                rank = wrong if old else (len(rows) - right) * 100 + len(bad or ())   # new answers first, then the fewest old ones to bring back
                if full and not wide and right and (wrong < len(rows) or right == len(rows) and (not old or trade)) and (right < len(rows) or bad) and (D.spare is None or rank < D.spare["rank"]):
                    D.spare = dict(wrong=wrong, rank=rank, snap=T.snap.clone(), args=(b, T.p.weight.detach().clone(), n, right, bad)); D.spare["keep"] = lambda: keep(*D.spare["args"])
                rep["history"].append(dict(block=b, size=size, round=r, right=right, cut=G.pop("path", None), broke=len(bad or ()), full=full, at=round(time.time() - t0, 1), solve=round(t1 - ts, 1), check=round(time.time() - t1, 1))); D.show(rows, [v > 0 for v in lead]); D.tick(f"block {b}, {size:,} weights: {right} of {len(rows)} right" + (f", {many(len(bad))} to hold" if bad else ""))
                D.note("try", f"Tried {n:,} weights in block {b}: " + ("right" if single and right else "not right yet" if single else f"{right} of {len(rows)} right") + (f", and {many(len(bad))} moved" + (", which is too many to adjust, so another edit is looked for" if wide else "") if bad else ", and every old answer held" if right == len(rows) and full else ""))
                if full and right == len(rows) and not first: first.append(time.time() - t0)
                if right == len(rows) and bad: put(n, (trade or not old) and not wide, aloud(n, True) if single else None, len(bad)); look()
                if right == len(rows) and bad and full and not wide and (not old or may_move(bad)) and not choose:
                    """The smallest edit that carries the new answer is the one that stays. What it moved is the next place to adjust."""
                    D.note("try", f"Kept at {n:,} weights in block {b}. {many(len(bad))} moved, so {'that one is' if len(bad) == 1 else 'those are'} adjusted next"); D.spare = dict(wrong=wrong, rank=rank, snap=T.snap.clone(), args=(b, T.p.weight.detach().clone(), n, right, bad)); D.spare["keep"] = lambda: keep(*D.spare["args"]); T.undo(); return D.spare["keep"]()
                clean = right == len(rows) and not bad   # the edit looked for: nothing kept earlier is better than this one
                if not clean and enough(): D.note("try", f"Right, with {many(len(D.spare['args'][4]))} to adjust. Holding them here has taken as long as the answer did, so it is kept and they are adjusted next"); T.undo(); return D.spare["keep"]()
                if right == len(rows) and bad: lost = lost or len(bad)
                if right < len(rows) or wide:
                    if enough(): D.note("try", f"An edit that got it right is kept, with {many(len(D.spare['args'][4]))} to adjust next"); T.undo(); return D.spare["keep"]()
                    break
                if clean: state = "clean"; break
                add = new_ones(bad)
                if not add: break   # held already and still changed: a bigger size may manage it
                held += add
            said = aloud(size, right == len(rows)) if single else None; n = int((T.p.weight != T.snap).sum()) if size == G.get("seed_size") or G.get("more") else size; put(n, state == "clean", said, 0 if state == "clean" else lost); look()
            if state != "clean":
                if wall and lost and right < len(rows) and size != sizes[-1]: T.undo(); return size
                continue
            sc = sum(x["hit"] for x in D.ask(choose, how="choose")) if choose else 0
            if best is None or sc > best["score"]: best = dict(score=sc, size=n, w=T.p.weight.detach().clone(), held=len(held)); after_best = 0; D.spare = dict(wrong=0, rank=-1, snap=T.snap.clone(), args=(b, best["w"], n, len(rows), [], sc, len(held))); D.spare["keep"] = lambda: keep(*D.spare["args"])
            else: after_best += 1
            if not choose or sc == len(choose) or after_best >= 2: break   # one question at a time has nothing to choose by: the first clean size is the last
        if best: return D.spare["keep"]()
        T.undo(); D.work(dict(step="size", tried=G["seen"], block=b, all=list(sizes), none=True, since=time.time())); return None

    def aloud(size, right):
        """What the model says by itself with this many weights changed. When every word leads, that is the answer itself, so only a wrong one is asked for."""
        if right: return L.tok.decode([t for t in rows[0]["tg"] if t not in L.stops], skip_special_tokens=True).strip()
        return D.said(rows[0])

    def climb(b, others):
        """The sizes at one block. Where holding the old answers costs the new one, the next block that works gets the same size first."""
        while True:
            got = grow(b, wall=swap)
            if not isinstance(got, int): return got
            c = others()
            if c is None: continue
            D.note("try", f"In block {b} the new answer and the old ones don't fit into {got:,} weights, so block {c} gets the same size"); x = grow(c, only=got)
            if x: return x

    if mapped:
        """The blocks whose own edit gets every row right with the fewest weights are asked what else they move, cheapest first, until no block left could cost less. The one that costs least gets the repair, starting from that edit."""
        least = lambda b: won[b][0] + far(b)   # what it costs if it moves nothing
        for b in sorted([b for b in won if b not in skip], key=least)[:LOOK]:
            if cost and (min(cost.values()) <= least(b) or min(m for _, m in W.values()) <= FINE and min(cost.values()) <= least(b) + MOVED * FINE): break   # it couldn't cost less even if it moved nothing, or not by enough to be worth the look
            look(b)
        near = lambda b: best[b][1] - (L.nb - b) / L.nb   # how close a block's own edit came. A repair in an early block runs every later one again at each check, so it has to come clearly closer
        if not won: line = sorted(line, key=lambda b: -near(b) if b in best else 99)
        for b in ([] if len(rows) > 1 else [b for b in line if b not in won]):   # its own 128 weights were already tried, from two readings of the model
            known[b] = dict(block=b, nudge=0, right=0, of=1, moved=0, low=round(best[b][1], 2), near=round(near(b), 2), reach=0.); tried.append(known[b])
        where = (f"blocks {lo} to {L.nb - 1}" + (f" and block {pre_cut}" if pre_cut is not None and pre_cut < lo else "")) if lo else f"all {L.nb} blocks"; rep["map"] = dict(info["seconds"], lo=lo, looked=round(time.time() - t0, 1), won={b: (w[0], round(w[1], 2)) for b, w in won.items()}, cost=W)
        if cost and easy is not None: D.note("try", f"Block {b0} needs only {won[b0][0]} weights and none of the old answers most at risk moves, so no other block is needed")
        elif cost: line = sorted(cost, key=lambda b: (cost[b], -won[b][1])) + [b for b in line if b not in cost]; D.note("try", f"Mapped {where} and tried a small edit at the {len(best)} that need the least. {sum(b not in failed for b in won)} can turn this answer, and block {line[0]} is the best place: {W[line[0]][0]} weights" + (f", with {many(W[line[0]][1])} to adjust" if W[line[0]][1] else ""))
        elif not won: D.note("try", f"Mapped {where} and tried a small edit at {len(best)}. None turns this answer with {best[line[0]][0]} weights, and block {line[0]} comes closest, so it gets more")
    if len(spots) > 1:
        rest = list(line); works = lambda x: x["right"] == len(rows) and x["block"] not in skip; early = None
        def another():
            """The next block whose trial gets every row right, tested only now that it is needed."""
            while rest:
                x = trial(rest.pop(0))
                if works(x): return x["block"]
            left = [x["block"] for x in sorted(tried, key=rank_of) if works(x) and x["block"] not in used]; return left[0] if left else None
        used = set()
        def next_one(): c = another(); used.add(c); return c
        while rest:
            x = trial(rest.pop(0))
            near3 = [y for y in tried if y["block"] not in skip] if quick and len(tried) == 3 and not works(x) else []   # none of the three likeliest can do it with a trial's weights
            more = near3[0]["block"] if near3 else None
            if not quick or early is not None or not works(x) and more is None or not rest: continue
            early = x["block"] if more is None else more; used.add(early); D.note("try", f"Block {early} needs more weights than a trial has, so it gets more" if more is not None else f"Block {early} works, so the repair goes there"); got = climb(early, next_one)
            if got: return got
            if rest: D.note("try", f"No clean edit in block {early}, so the other places are tested too")
        tried.sort(key=rank_of); D.work(dict(step="block", tried=[[x["block"], x["right"] == len(rows)] for x in tried], all=line, pick=tried[0]["block"], since=time.time()))
        if tried[0]["block"] != early: D.note("try", f"Tested {len(tried)} blocks. Block {tried[0]['block']} works best, so the repair goes there")
    else:
        if not tried: tried.append(dict(block=spots[0], nudge=len(rows), right=0, of=len(rows), moved=0, low=0.))
        used = set(); next_one = lambda: None
    for pick in tried[:2]:
        used.add(pick["block"]); got = climb(pick["block"], next_one)   # sizes tried already are not tried again
        if got: return got
        if D.spare: return D.spare["keep"]()   # kept, and what it broke is brought back next
    if easy is not None: D.checked = D.just = None; D.note("try", f"The small edit in block {b0} didn't hold up in the full check, so the other blocks are looked at"); return tiny_edit(D, rows, sizes=sizes, rounds=rounds, blocks=blocks, quick=quick, swap=swap, easy_first=False, began=t0, firm=firm)
    if mapped and lo: D.checked = D.just = None; D.note("try", f"No edit in blocks {lo} to {L.nb - 1} holds, so the earlier blocks are mapped too"); return tiny_edit(D, rows, choose=choose, hold=hold, sizes=sizes, rounds=rounds, blocks=blocks, skip=skip, old=old, quick=quick, swap=swap, easy_first=False, late_first=False, began=t0, firm=firm)
    D.work(None); return dict(rep, ok=False, seconds=round(time.time() - t0))


ADJUST = (8, 32, 128, 512)
LATER = 2 / 3   # the part of the model whose blocks are mapped first


@timed("adjusting what moved")
def moved_by(D, ids, edit):
    """An edit moved these old answers: the block and its weights from just before are kept, because that is their own right path."""
    D.__dict__.setdefault("was_right", {}).update({i: edit for i in ids})


def right_before(D, i): return getattr(D, "was_right", {}).get(i, D.last)


def adjust(D, ids, hold=(), blocks=(), sizes=ADJUST, see=lambda *a: None, clock=None, name="", firm=None):
    """What an edit moved, put right with the fewest weights that do it. It starts at 8, at the weights that push hardest on the moved answer's own words for
    the least change to every other answer, in the block the edit was made in. A size that couldn't reach is passed over, and from the first one that works
    weights are cut away again. The new answers are held in the same solve. What the smallest one that works would
    move is held once in the same solve. When that doesn't fit, it is kept as it is if it moves at most SOON others and none of `firm`, and those come next (`broke`).
    `clock`: seconds after which it gives up."""
    if D.last is None: return None
    if getattr(D, "recheck", "full") != "full": D.catch_up()
    t0 = time.time(); rows = [D.rows[i] for i in ids]; out0 = set(D.out); hist = []; name = name or f"adjusting {many(len(ids))}"; seen = {}
    def show(b, size, text=""): D.tick(f"{name}: " + (text or f"trying {size} weights in block {b}")); D.work(dict(step="adjust", tried=[[n, v] for n, v in seen.items()], now=size, block=b, all=list(sizes), line=name[0].upper() + name[1:], cut=text, since=time.time()))
    refs = [right_before(D, i) for i in ids]; at = [x[0] for x in refs]
    for b in dict.fromkeys([max(at, key=at.count), *blocks]):   # the block of the edit that moved them, which may not be the last one made
        if b not in D.trial: continue
        T = Tiny(D, rows, b, top=sizes[-1]); held = list(hold); kept = False
        if len(ids) == 1 and at[0] == b and getattr(D, "pick", None) == "map": T.right_path(refs[0][1])   # the first try is along its own way back: where it was right, against where it is now
        far = T.reaches(sizes); small = None   # the smallest edit that worked, and the few others it moves
        def done(n, bad):
            nonlocal kept
            kept = True; see(n, b); moved_by(D, bad, (b, T.snap.clone())); D.last = (b, D.last[1] if D.last[0] == b else T.snap.clone()); D.settle_in(b)   # another one the same edit moved was last right before that edit, not before this one
            D.work(None); D.out = out0 - set(ids) | set(bad)
            return dict(ok=True, block=b, weights=n, seconds=round(time.time() - t0, 1), history=hist, broke=sorted(bad))
        def take():
            T.p.weight.data.copy_(small[0]); D.checked = D.just = None; hist.append((b, small[1], "kept", len(small[2]))); return done(*small[1:])
        def moved(quick):
            bad = [i for i in D.slips(b) if i not in out0]
            return bad if bad or quick else [i for i in D.broken(b)[0] if i not in out0 or i in ids]
        try:
            for size in sizes:
                if far[size] <= 0: seen[size] = False; hist.append((b, size, round(far[size], 2), "out of reach")); continue
                for again in range(4):
                    if clock and time.time() - t0 > clock: raise TimeoutError
                    show(b, size); lead = T.solve(size, held, relin=4); ok = min(lead) > 0 and (not held or min(T._hold(held).leads(b, exact=True)) > 0)
                    if not ok:
                        if small: return take()
                        seen[size] = False; hist.append((b, size, round(min(lead), 2), None)); break
                    bad = moved(True)
                    if not bad:
                        if size > sizes[0]: seen[size] = True; show(b, size, f"{size} weights work, so it takes some away"); T.cut(held, see=lambda n: show(b, size, f"down to {n} weights"))
                        bad = moved(False)
                    hist.append((b, size, round(min(lead), 2), len(bad)))
                    if not bad:
                        return done(int((T.p.weight != T.snap).sum()), [])
                    if small: return take()   # held once, and it still moves some
                    if firm is not None and len(bad) <= SOON and not set(bad) & (set(firm) | set(ids)):
                        some = moved(False)
                        if len(some) <= SOON and not set(some) & (set(firm) | set(ids)): small = (T.p.weight.detach().clone(), int((T.p.weight != T.snap).sum()), some); bad = some
                    add = [D.rows[i] for i in bad if i not in ids and all(D.rows[i] is not h for h in held)]
                    if not add or len(add) > TOO_MANY: break
                    held += add   # it would move another one: that one is held in the same solve
        except TimeoutError:
            hist.append((b, "clock"))
            if small: return take()
        finally:
            if not kept: T.undo(); D.checked = None
    D.work(None); return dict(ok=False, seconds=round(time.time() - t0, 1), history=hist)


@timed("pulling an old answer back")
@torch.no_grad()
def pull_back(D, i, widths=(64, 256, 1024), firm=None):
    """The quickest repair of one broken old answer. The edit that broke it is known, so its last right state is too: at its first wrong word it is pulled
    a quarter of the way back, then half, then all of it, with the fewest weights that carry the pull. Kept when it comes back and nothing else moves,
    or at most SOON others and none of `firm`: those come next (`broke`)."""
    if D.last is None: return None
    if getattr(D, "recheck", "full") != "full": D.catch_up()
    L = D.L; b, W0 = right_before(D, i); t0 = time.time(); p = L.dp(b); W = p.weight.detach().clone(); row = D.rows[i]; back = W0 - W
    if not bool((back != 0).any()): return None
    bank = Bank(L, D.fast, [row], [b]); got = {}; hk = p.register_forward_pre_hook(lambda m, a: got.__setitem__("x", a[0][0].clone()))
    try: m = bank.lead(bank.run(0, b), 0)[0][:, 0]
    finally: hk.remove()
    off = (m <= 0).nonzero().flatten()
    if not len(off): return None
    at_ = len(row["ids"]) - 1 + int(off[0]); x = got["x"][at_]; d = back @ x; R = (d.abs() > 1e-6 * d.abs().max()).nonzero().flatten(); C = D.map(b) / max(1., float(sum(len(q) for q in D.old.seqs))); ridge = .02 * float(C.diagonal().mean())
    n0 = len(D.out); use = x.abs() / (C.diagonal() + ridge).sqrt()
    for part in (.25, .5, 1.):
        for per in dict.fromkeys(max(1, k // max(1, len(R))) for k in widths):
            k = per * len(R); J = torch.topk(use, min(per, L.d_in)).indices; A = C[J][:, J] + ridge * torch.eye(len(J)); u = torch.cholesky_solve(x[J][:, None], chol(A))[:, 0]; u = u / float(u @ x[J])
            dW = (part * d[R])[:, None] * u[None]
            if float(dW.abs().max()) > WEIGHT_CAP: continue
            p.weight.data.copy_(W); p.weight.data[R[:, None], J[None]] += dW; p.weight.data.copy_(L.round_w(p.weight.data)); D.tick(f"pulling an old answer back, {int(part * 100)}% of the way")
            if bank.leads(b, exact=True)[0] <= 0: continue
            fine = lambda bad: not bad or firm is not None and len(bad) <= SOON and not set(bad) & set(firm)
            if not fine([j for j in D.slips(b) if j not in D.out]): break   # it disturbs others: a wider pull won't be gentler, a longer one neither
            bad = D.broken(b)[0]
            new = [j for j in bad if j not in D.out]
            if i in bad or len(set(bad) - set(new)) >= n0 or not fine(new): continue
            moved_by(D, new, (b, W)); D.settle_in(b); D.work(None); D.out = set(bad); n = int((p.weight != W).sum())
            return dict(ok=True, block=b, weights=n, part=part, seconds=round(time.time() - t0, 1), broke=new)
    p.weight.data.copy_(W); D.checked = None; D.work(None); return dict(ok=False, seconds=round(time.time() - t0, 1))


def right_start(L, r, forms):
    """A right name followed by a wrong explanation: the shortest start of the reply that is exactly right by itself. The repair keeps it and stops there."""
    for k in range(1, len(r["tokens"])):
        t = clean(L.tok.decode(r["tokens"][:k], skip_special_tokens=True))
        if t and any(t == clean(f) for f in forms):
            rest = L.tok.decode(r["tokens"][:k + 1], skip_special_tokens=True)
            if clean(rest) != t and rest[len(L.tok.decode(r["tokens"][:k], skip_special_tokens=True)):][:1].isalnum(): continue   # still inside a word
            return list(r["tokens"][:k])
    return None


def found(text, words):
    """Where these words begin in the reply. None unless they are there exactly once, as whole words."""
    w = words.strip().lower(); at = [m.start() for m in re.finditer(r"(?<!\w)" + re.escape(w) + r"(?!\w)", text.lower())] if w else []
    return at[0] if len(at) == 1 else None


def mended(L, r, false, corrected):
    """The corrected reply in tokens: everything before the first false words stays exactly as the model said it. None when the two don't fit together."""
    say = lambda t: L.tok.decode(t, skip_special_tokens=True); full = say(r["tokens"]); at = found(full, false) if false.strip() else len(full)
    if at is None or not corrected.strip(): return None
    k = 0
    while k < len(r["tokens"]) and len(say(r["tokens"][:k + 1]).rstrip()) <= at: k += 1
    while k:
        a = say(r["tokens"][:k]); inside = full[len(a):len(a) + 1].isalnum() and a[-1:].isalnum()
        if not inside and corrected.strip().startswith(a.strip()): break
        k -= 1   # the correction changed an earlier word too, so less is kept
    lead = say(r["tokens"][:k]); rest = corrected.strip()[len(lead.strip()):]
    more = L.tok.encode(rest if k else corrected.strip(), add_special_tokens=False); t = list(r["tokens"][:k]) + [int(x) for x in more]
    return t if t and len(t) <= most([r], LONGEST) else None


def own_words(L, r, item, most=10):
    """The model's own right words from a reply it gave with help: exactly the answer, or the reply cut where the answer ends. Never an explanation nobody read."""
    if not r["stop"] or not score(r, item)["sure"]: return None
    if score(r, item)["exact"]: return list(r["tokens"]) if len(r["tokens"]) <= most else None
    return right_start(L, r, item["forms"])


@timed("group lesson")
def family_lesson(D, *a, **k):
    """The group lesson, with its parts shown while it runs and timed when it ends."""
    if getattr(D, "recheck", "full") != "full": D.catch_up(); D.taught_q.update(x.get("q") for x in (a[0] if a else k.get("items") or ()))
    try: r = _family_lesson(D, *a, **k)
    finally: took = D.together()
    if took: r["parts"] = took; D.log("group lesson by part: " + ", ".join(f"{n.lower()} {x} s" for n, x in zip(D.TEAM, took)))
    return r


def _family_lesson(D, items, idea, names, choose, others=(), full=20000, small=10000, iters=40, was=0, taught=None, own=False):
    """Teach 2 to 4 related ideas together. items: rows with ids and tg; idea[i] says which push row i shares. Rows after the first `taught` are
    broken old answers, each with a push of its own (`own`: every row has one, because an explanation shares its idea with others but not its words); one that no push can bring back is left out here and repaired by itself afterwards."""
    t0 = time.time(); L = D.L; D.spare = None; D.together(0, "Looking for one change that makes every wording right", names=list(dict.fromkeys(names)), many=len(items)); sites = D.family; full, small, first_k = (int(v * D.scale) for v in (full, small, 60000))
    fit = Bank(L, D.fast, items, [sites[0]], bs=24); near = sorted(range(len(D.old.rows)), key=lambda i: D.now[i])[:400]
    held = Bank(L, D.fast, [D.rows[i] for i in near] + list(others), [sites[0]])
    z, low, steps = find_push(D, fit, idea, len(names), sites); D.log(f"family lesson {', '.join(dict.fromkeys(names))}: push found in {steps} steps, weakest word ahead by {min(low):.2f} (aim {WIN})")
    core = 0 if own else max(idea[:taught or len(items)]) + 1; lost = {q for q in range(core, len(low)) if low[q] <= 0}
    if lost and len(lost) < len(low) and min(low[:core], default=1) > 0:
        taught = taught if taught is None else taught - sum(q in lost for q in idea[:taught])
        keep = [i for i, q in enumerate(idea) if q not in lost]; order = [q for q in range(len(low)) if q not in lost]; items, idea = [items[i] for i in keep], [order.index(idea[i]) for i in keep]; z = {b: v[order] for b, v in z.items()}; low = [low[q] for q in order]
        fit = Bank(L, D.fast, items, [sites[0]], bs=24); D.log(f"{many(len(lost))} left out of this lesson, repaired by {'itself' if len(lost) == 1 else 'themselves'} next")
    if min(low) <= 0: return dict(ok=False, why="no shared push makes every wording right", low=[round(v, 2) for v in low], seconds=round(time.time() - t0))
    first = write_push(D, fit, held, idea, z, sites, first_k); D.log(f"written into blocks {sites} with the old answers held: {sum(int((v != 0).sum()) for v in first.values())} weights; solving it down")
    E, info = solve_outcome(D, fit, first, sites, full, iters); W0 = {b: L.dp(b).weight.detach().clone() for b in sites}

    def put(e):
        for b in sites: L.dp(b).weight.data.copy_(L.round_w(W0[b] + e[b]))
        D.just = None   # several blocks can change at once here, so nothing already said counts for the next check
    def marks(): D.tick(); return sum(v > 0 for v in fit.leads()), sum(x["hit"] for x in D.ask(choose)) if choose else 0
    D.together(2, "Asking the lesson's questions with the trimmed change"); put(E); a = marks(); fit2 = Bank(L, D.fast, items, [sites[0]], bs=24); half = refit(D, fit2, E, sites, small) if sum(int((v != 0).sum()) for v in E.values()) > small else E
    put(half); h = marks(); use, got = (half, h) if sum(h) >= sum(a) - 2 else (E, a); put(use)
    n = sum(int((L.dp(b).weight != W0[b]).sum()) for b in sites); before = W0; D.together(3, "Making sure the old answers still hold"); broke, _ = D.broken(sites[0]); D.together(2, f"Works with {n:,} weights. Trying fewer")
    m = len(items) if taught is None else taught
    def finish(e, broke):
        """This change stays: what it shifted is a list to repair next, not a reason to undo what was learned."""
        D.checked = None; put(e); n = sum(int((L.dp(b).weight != W0[b]).sum()) for b in sites); D.spare = None; D.seen = None; D.settle_in(sites[0]); D.last = (sites[-1], W0[sites[-1]]); right = got[0] if m == len(items) else sum(v > 0 for v in fit.leads()[:m])
        return dict(ok=got[0] > 0, blocks=sites, weights=n, taught_right=right, taught_of=m, new_wordings=got[1], new_wordings_of=len(choose), full=dict(taught=a[0], new=a[1]), half=dict(taught=h[0], new=h[1]),
                    broke=broke, solve=info, before=before, seconds=round(time.time() - t0))
    fresh = [i for i in broke if i not in D.out]
    if len(fresh) > TOO_MANY or got[0] <= was:   # too broad, or no better than before
        for b in sites: L.dp(b).weight.data.copy_(W0[b])
        return dict(ok=False, why=f"the lesson got {got[0]} of {len(items)} right, " + (f"but moved {many(len(fresh))}, more than the limit of {TOO_MANY}" if len(fresh) > TOO_MANY else "no more than before") + ", so it was put back", taught_right=got[0], seconds=round(time.time() - t0))
    D.spare = dict(keep=lambda broke=broke: finish(use, broke))   # it works from here on: when the clock runs out while it is trimmed, this one is kept
    less = gradual(D, fit2, E, sites, put, marks, lambda: (D.together(3, "Making sure the old answers still hold"), D.broken(sites[0])[0])[1], dict(taught=got[0], new=got[1], weights=n, broke=broke))
    if less: info["gradual"] = [n, less["weights"], less["seconds"]]; D.log(f"gradual cut: {n} weights down to {less['weights']}, just as good, {less['seconds']} s"); return finish(less["e"], less["broke"])
    return finish(use, broke)
