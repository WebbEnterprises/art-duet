"""The model's words as they come. Every reply is generated here one word at a time, the same greedy words as the site's own engine,
and a small file always holds the questions being answered now and what has been said so far. The page reads it every second."""
import collections, contextlib, time
import torch
from .. import runs as RU

EVERY = .4   # seconds between writes


def looping(o):
    """The same few words three times in a row (one word six times): it will not stop by itself."""
    n = len(o)
    for g in range(1, 13):
        k = max(3, -(-6 // g))
        if n >= g * k and all(o[-g * (j + 1):n - g * j] == o[-g:] for j in range(1, k)): return True
    return False


class Voice:
    def __init__(s, L, path, tick=None):
        s.L, s.path, s.tick = L, path, tick or (lambda *_: None); s.d = dict(mode="", lines=[], recent=[], done=0, of=0, beat=time.time()); s.last = 0.; s.n = 0; s.wait = None; s.busy_with = None; s.how = ""; s.check = None
        L.reply_many = s.reply_many

    def due(s): return time.time() - s.last >= EVERY
    def write(s, now=False):
        s.d["beat"] = time.time(); w = s.busy_with; s.d["work"] = dict({k: x for k, x in w.items() if k != "since"}, seconds=round(time.time() - w["since"], 1)) if w else None
        if now or s.due(): s.last = time.time(); RU.write_json(s.path, s.d)
    def beat(s): s.write()
    def work(s, d): s.busy_with = d; s.write(True)   # a slow step between two answers: which block, size or old answer it is on
    def say(s, t): return s.L.tok.decode(t, skip_special_tokens=True)
    def put(s, lines, mode, now=False): s.d.update(mode=mode, lines=lines); s.write(now)
    def tell(s, x): s.n += 1; s.d["recent"] = (s.d["recent"] + [dict(x, n=s.n)])[-12:]
    def verdict(s, rows):
        """A single question's answer joins the finished ones together with its grade."""
        if s.wait is None: return
        r = next((r for r in rows if r["q"] == s.wait["q"]), None)
        s.tell(dict(s.wait, ok=None if r is None or r.get("open") else bool(r["hit"]), fair=bool(r and r.get("fair")))); s.wait = None; s.write(True)
    def clear(s): s.d.update(mode="", lines=[], done=0, of=0); s.write(True)

    @contextlib.contextmanager
    def asking(s, how, check=None):
        """What these questions are for, and how to tell a right reply (check(n, reply) gives True, False or None)."""
        old = s.how, s.check; s.how, s.check = how, check
        try: yield
        finally: s.how, s.check = old

    @torch.no_grad()
    def _gen(s, enc, qs, maxnew):
        L = s.L; x = torch.tensor(enc); outs = [[] for _ in enc]; done = [False] * len(enc); over = [False] * len(enc); past = None
        show = lambda: s.put([dict(q=q, text=s.say(o).strip()[:400], done=a or b) for q, o, a, b in zip(qs, outs, done, over)], s.how)
        s.put([dict(q=q, text="", done=False) for q in qs], s.how)
        for _ in range(maxnew):
            try:
                o = L.dec(input_ids=x if past is None else x[:, -1:], past_key_values=past, use_cache=True); past = o.past_key_values; h = o.last_hidden_state[:, -1]
            except Exception: past = None; h = L.hidden(x)[:, -1]
            nxt = L.logits_of(h).argmax(-1).tolist()
            for k, t in enumerate(nxt):
                if done[k] or over[k]: continue
                if t in L.stops: done[k] = True
                else: outs[k].append(t); over[k] = looping(outs[k])
            s.tick()
            if len(enc) == 1 or s.due(): show(); s.write(True)
            if all(a or b for a, b in zip(done, over)): break
            x = torch.cat([x, torch.tensor([[t] for t in nxt])], 1)
        return [dict(text=L.tok.decode(o), stop=d, tokens=o) for o, d in zip(outs, done)]

    def reply_many(s, qs, maxnew=None, bmax=16):
        L = s.L; maxnew = maxnew or L.maxnew; enc = [L.encode(q) for q in qs]; groups = collections.defaultdict(list); res = [None] * len(qs)
        for i, e in enumerate(enc): groups[len(e)].append(i)
        s.verdict([]); alone = len(qs) == 1 and s.how in ("lesson", "again", "easier")
        plain = lambda q: q.split("\nQuestion: ")[-1][:300]; s.d.update(done=0, of=len(qs))
        for idx in groups.values():
            for a in range(0, len(idx), bmax):
                ii = idx[a:a + bmax]
                for i, r in zip(ii, s._gen([enc[i] for i in ii], [plain(qs[i]) for i in ii], maxnew)):
                    res[i] = r; ok = s.check(i, r) if s.check else None; s.d["done"] += 1
                    x = dict(q=plain(qs[i]), text=s.say(r["tokens"]).strip()[:300], ok=ok, how=s.how)
                    if alone: s.wait = x
                    else: s.tell(x)
                s.write()
        return res

    def relay(s, path, off=0):
        """The clean process has its own file; its words are shown here while it answers."""
        d = RU.read_json(path)
        if d: s.d.update({k: d[k] for k in ("mode", "lines", "done", "of")}, recent=[dict(x, n=x["n"] + off) for x in d["recent"]]); s.n = max([s.n] + [x["n"] for x in s.d["recent"]])
        s.write(); return (d or {}).get("sit")
