"""Is a question fit for the model that is being taught? A question is looked at before it is used, by a rule and by a helper who sees nothing but
the question. A missed exam question is looked at once more before any repair starts on it, and there the model itself is the evidence: the original
model, taught nothing, is asked the same question with the true sentences in front of it. A fair question is repaired. One that is too hard still
counts as a miss, is set aside with the reason, and the next exam gets another one."""
import re, threading
from ..engine.learner import clean
from . import method as M, agents as A, longer as LO

SIZES = ((1e9, 22), (4e9, 28), (float("inf"), 36))   # the most words a question may have, by the number of weights in the model
PART = 20   # questions a helper reads blind at a time
NEVER = re.compile(r"\b(not|never|no|cannot|without|neither|nor)\b|n[’']t\b", re.I)
EITHER = re.compile(r"^(is|are|was|were|do|does|did|will|would|can)\b[^?]*\bor\b|[:,] (is|are|was|were|do|does|did) (it|this|that|they)\b[^?]*\bor\b|\bor (not|is it|are they)\b", re.I)


def room(L):
    """How long a question this model can take."""
    n = sum(p.numel() for p in L.model.parameters()); return next(w for size, w in SIZES if n < size), n


def awkward(q, most):
    """What is wrong with a question for a model of this size, by rule alone."""
    n = len(q.split())
    if n > most: return f"it has {n} words, and {most} is the most this model takes in"
    if EITHER.search(q): return "it asks it to pick one of two"
    if q.count("?") > 1: return "it asks two things at once"
    return ""


class Fair:
    @property
    def most(s):
        if not getattr(s, "_room", None):
            try: s._room = room(s.L)
            except AttributeError: s._room = (SIZES[0][1], 0)   # a made-up learner in a test
        return s._room[0]

    def for_model(s, who=False):
        """What every helper who writes questions is told about the learner. `who`: the checker is told which model it is too, and no rules."""
        n = (s.most and s._room[1]) or 0; size = f", with {n / 1e9:.1f} billion weights" if n else ""
        if who: kind = getattr(getattr(s.L.model, "config", None), "model_type", "") if n else ""; return f"a very small language model{size}{f' ({kind})' if kind else ''}. Level: {s.level}"
        return f"{s.level}. The learner is a very small model{size}, so each question holds one idea and one clear clue in a full sentence, mostly 10 to 14 words and never more than {s.most}. Say what the answer is or does, not only what it is not. No either-or, and nothing it must work out in steps"

    # ---------- the reader who sees only the question ----------
    def reads_blind(s, qs, long=None):
        """Asks a helper who sees the questions and nothing else what each one is asking for. Returns what it said, by question; {} when nobody answered."""
        T = s.ag.get("checker"); T = T if T is not None and T.available else s.reader(); qs = sorted({q for q in qs if q not in s.blind}, key=lambda q: clean(q)[::-1])   # mixed up, so that neighbours don't give each other away
        if not hasattr(T, 'check') or not qs: return {}
        got = []
        for a in range(0, len(qs), PART):   # a few at a time, so that each one gets a proper look
            part = qs[a:a + PART]
            d = s.ask_any([T] + s.others(T), lambda h: h.check(dict(learner=s.for_model(who=True), questions=[dict(n=i, question=q) for i, q in enumerate(part)]), **({} if long is None else dict(long=long))), f"{len(part)} questions were not read blind")
            if d is None: continue
            got += [dict(x, n=x["n"] + a) for x in d.get("questions") or [] if isinstance(x, dict) and isinstance(x.get("n"), int) and 0 <= x["n"] < len(part)]
        return {qs[x["n"]]: dict(said=" ".join(str(x.get("answer") or "").split())[:80], clear=bool(x.get("clear")) and x.get("fits") is not False, why=" ".join(str(x.get("why") or "").split())[:120]) for x in got}

    def others(s, first):
        """The other helpers that can be asked the same thing when the first one declines or doesn't answer."""
        who = lambda h: (h.cfg.get("provider"), h.cfg.get("model"), h.cfg.get("base_url")) if getattr(h, "cfg", None) else id(h)
        return [h for h in (s.ag.get(k) for k in ("grader", "teacher", "reviewer")) if h is not None and h is not first and h.available and hasattr(h, "check") and who(h) != who(first)]

    def ask_any(s, helpers, ask, what):
        """The first helper that answers. A helper that declines a question about the body, say, must not leave it unchecked."""
        for n, h in enumerate(helpers):
            try: d = ask(h)
            except A.NoCalls as e: s.log(f"{what}: {e}"); return None
            except A.R.RoleError as e: s.log(f"{what} by the {getattr(h, 'called', 'helper')}: {e}" + (" Another helper is asked." if n + 1 < len(helpers) else "")); continue
            return d
        return None

    @property
    def blind(s): return s.R.setdefault("blind", {})

    def astray(s, c, q):
        """The helper who saw only the question took it for something else."""
        b = s.blind.get(q)
        if not b or s.kind(c): return ""
        x = s.item(c, q); r = dict(text=b["said"], stop=True); names = {clean(f) for f in list(x["forms"]) + ((s.R.get("sheet", {}).get(c) or {}).get("also_right") or [])}
        return "" if not b["said"] or clean(b["said"]) in names or M.score(r, x)["hit"] else f"a helper who saw only the question answered “{b['said']}”"

    def loose(s, c, q): return s.astray(c, q) or awkward(q, s.most)

    def look_ahead(s, cids):
        """The lesson's own questions, and the shorter ones kept ready, are read blind while the first ones are being asked: nobody waits for it."""
        cids = [c for c in cids if not s.kind(c)]
        if not cids or not s.chosen() or s.calls() <= s.spare() + 1 or getattr(s, "ahead_", None): return
        W = s.R["words"]; qs = [q for c in cids for q in [q for k in ("fit", "choose", "spare") for q in W[c].get(k, ())] + list((s.R.get("sheet", {}).get(c) or {}).get("easier") or ()) if q not in s.blind and q not in s.sat()]
        if len(qs) < 4: return
        box = {}; t = threading.Thread(target=lambda: box.update(got=s.reads_blind(qs, *([0] if s.mixed else []))), daemon=True); s.ahead_ = (t, box); t.start()

    def looked(s):
        """Whatever came back by now. A question that was taken for something else, and hasn't been asked yet, leaves the lesson."""
        t = getattr(s, "ahead_", None)
        if not t or t[0].is_alive(): return
        s.ahead_ = None; got = t[1].get("got") or {}; s.blind.update(got); out = []
        for c, W in s.R["words"].items():
            for k in ("fit", "choose", "spare"):
                for q in list(W.get(k, ())):
                    why = s.astray(c, q) or ("" if s.blind[q]["clear"] else s.blind[q]["why"] or "unclear") if q in got else ""
                    if why and q not in s.sat() and s.B.unasked(q) and (k == "spare" or len(W["fit"]) + len(W["choose"]) > 5): W[k].remove(q); W["old"].append(q); out.append(dict(q=q, why=why))
        if out: s.B.leave([x["q"] for x in out]); s.B.event("reviewed", f"{len(out)} question{' was' if len(out) == 1 else 's were'} left out before being asked: not clear enough, or too hard for this model", items=out)
        s.save()

    # ---------- a long question, before it goes into an exam ----------
    @property
    def reach(s): return s.R.setdefault("reach", {})

    def try_open(s, pairs):
        """Long questions are tried on the model itself before they are sealed: it answers each with its idea's facts in front of it, among one fact of
        every other idea, and the grader reads what it said. One it can't answer that way asks for more than knowing the idea."""
        rows = [s.item(c, q) for c, q in pairs if s.kind(c) and q not in s.reach and s.true(c)]
        if not rows or not s.chosen() or s.left() <= s.marks(len(rows)) + s.marks(s.cfg["exam_questions"]): return
        asks = [s.with_facts(r, n) for n, r in enumerate(rows)]; LO.mark(s.L, [dict(q=a, long=True) for a in asks]); s.say("the model tries the long questions with the facts in front of it")
        with s.D.voice.asking("before"): got = s.L.reply_many(asks, maxnew=M.most(rows, M.LONGEST))
        rows = s.judge([dict(x, text=r["text"], stop=r["stop"], tokens=r["tokens"], **M.score(r, x)) for x, r in zip(rows, got)], exam=True)
        s.reach.update({r["q"]: dict(ok=bool(r["hit"]), said=r["text"][:200], why=str(r.get("why") or "")[:160]) for r in rows if not r.get("open")}); s.save()
        n = sum(not r["hit"] for r in rows if not r.get("open")); s.log(f"{len(rows) - n} of {len(rows)} long exam questions are within reach with the facts in front of it")

    def beyond(s, q): x = s.reach.get(q); return "the model could not answer it even with the facts in front of it" if x and not x["ok"] else ""

    def with_facts(s, r, n):
        own = s.true(r["cid"])[:4]; more = [s.true(c["id"])[0] for c in s.C if c["id"] not in (r["cid"], s.half(r["cid"])) and s.kind(c["id"]) == s.kind(r["cid"]) and s.true(c["id"])][:4]
        if not own: return None
        facts = more[:]; at = n % (len(more) + 1); facts[at:at] = own; return "Facts:\n" + "\n".join(facts) + f"\nQuestion: {r['q']}"

    # ---------- a missed exam question, before its repair ----------
    def open_book(s, rows):
        """Each exam question with the true sentences in front of it: this idea's own, among those of the others."""
        if all(s.kind(r["cid"]) for r in rows): return None
        out = []
        for n, r in enumerate(rows):
            if s.kind(r["cid"]): out.append(r["q"]); continue   # an explanation is judged as it is
            x = s.with_facts(r, n)
            if x is None: return None
            out.append(x)
        return out

    def too_hard(s, ex):
        """The missed questions of this exam that no repair should start on, and why. The model's own answer with the facts in front of it decides: what it
        can do with the book open is a fair question. When it can't, there must also be something wrong with the question itself."""
        miss = [r for r in ex if not r["hit"] and not r.get("open")]; book = getattr(s, "book", None) or {}
        if not miss: return {}
        s.ahead_ = None
        if any(r["q"] not in s.blind for r in miss) and s.chosen() and s.calls() > s.spare(): [s.blind.update(s.reads_blind([r["q"] for r in miss if r["cid"] in cs], *([k] if s.mixed else []))) for k, cs in s.split(list(dict.fromkeys(r["cid"] for r in miss)))]
        out = {}
        for r in miss:
            q, b = r["q"], s.blind.get(r["q"]); other = s.astray(r["cid"], q)
            if other: out[q] = other; continue
            if s.beyond(q): out[q] = s.beyond(q); continue   # a long one, tried before the exam was sealed
            if q not in book or book[q]["hit"]: continue
            why = awkward(q, s.most) or ("its clue is what the answer is not" if NEVER.search(q) else "") or (b and not b["clear"] and (b["why"] or "more than one answer could fit") or "")
            if why: out[q] = f"{why}, and the model could not answer it even with the facts in front of it"
        return out

    def set_aside(s, E, ex):
        """Judges the misses, tells the page, and keeps the score as it is."""
        E["aside"] = s.too_hard(ex); n = len(E["aside"])
        for r in ex:
            if r["q"] in E["aside"]: r["aside"] = E["aside"][r["q"]]; s.R.setdefault("too_hard", {}).setdefault(r["cid"], []).append(dict(question=r["q"], why=r["aside"]))
        if n: s.B.event("aside", f"{n} missed exam question{' was' if n == 1 else 's were'} too hard for this model. {'It still counts' if n == 1 else 'They still count'} as missed, but {'it is' if n == 1 else 'they are'} not repaired: a simpler question on the same thing is taught instead", items=[dict(q=q, why=w) for q, w in E["aside"].items()])
        return E["aside"]
