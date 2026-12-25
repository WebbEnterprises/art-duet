"""The reload check: python -m art_server.duet_trainer_v10.cold <original model> <saved blocks or -> <in.json> <out.json> <threads> <words.json>"""
import json, sys
from ..engine.learner import Learner
from ..engine import artcore
from . import cpu, method as M
from .voice import Voice

if __name__ == "__main__":
    base, state, a, b, n, words = sys.argv[1:7]
    L = Learner(base, nthreads=cpu.threads(int(n))); d = json.load(open(a)); rows, new = d["rows"], d["rows"][:d["exam"]]; V = Voice(L, words); M.mark(L, rows)
    good = lambda i, r: M.score(r, rows[i])["sure"] or None   # the key only approves; the rest is read afterwards
    def ask(x_, how):
        with V.asking(how, good): return [dict(x, text=r["text"], stop=r["stop"], tokens=r["tokens"], **M.score(r, x)) for x, r in zip(x_, L.reply_many([x["q"] for x in x_], maxnew=M.most(x_, M.LONGEST)))]
    def held(x_):
        """The protected answers. One pass shows which ones it would still give word for word; only the others have to be spoken again to be judged."""
        keep = [[t for t in x.get("tokens") or [] if t not in L.stops] for x in x_]; go = [i for i, k in enumerate(keep) if k]; got = [None] * len(x_)
        with V.asking("old", good): same = L.same_reply([x_[i]["q"] for i in go], [keep[i] for i in go]) if go else []
        for i, ok in zip(go, same):
            if ok: r = dict(text=L.tok.decode(keep[i], skip_special_tokens=True), stop=True, tokens=keep[i]); got[i] = dict(x_[i], **r, **M.score(r, x_[i]))
        rest = [i for i, g in enumerate(got) if g is None]
        for i, r in zip(rest, ask([x_[i] for i in rest], "old")): got[i] = r
        return got
    p = d.get("probe") or []; puzzle = lambda: sum(bool(M.score(r, x)["sure"]) for x, r in zip(p, L.reply_many([x["q"] for x in p], maxnew=24))) if p else 0
    with V.asking("before"): a_ = puzzle()
    was = ask(new, "before")   # the untouched model sits the same exam first
    book = None
    if d.get("book"):   # with the true sentences in front of it: what this model could answer if it knew
        with V.asking("before"): book = [dict(x, text=r["text"], stop=r["stop"], tokens=r["tokens"], **M.score(r, x)) for x, r in zip(new, L.reply_many(d["book"], maxnew=M.most(new, M.LONGEST)))]
    ed = artcore.load_state(L, state) if state != "-" else []; out = []
    for n, x in enumerate(new):   # the exam itself, one question at a time
        shown = n < len(new) - d.get("extra", 0)   # the last ones stand in for a question that turns out to have a second fair answer
        if shown: V.d["sit"] = [n + 1, len(new) - d.get("extra", 0)]
        with V.asking("exam" if shown else "before", lambda i, r: M.score(r, x)["sure"] or None): r = L.reply_many([x["q"]], maxnew=M.most([x], M.LONGEST))[0]
        out.append(dict(x, text=r["text"], stop=r["stop"], tokens=r["tokens"], **M.score(r, x)))
    V.d["sit"] = None; out += held(rows[len(new):])
    with V.asking("before"): b_ = puzzle()
    json.dump(dict(edited=ed, rows=out, before=was, book=book, probe=[a_, b_, len(p)]), open(b, "w"))
