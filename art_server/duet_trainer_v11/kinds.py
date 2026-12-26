"""Short and long answers in one lesson. A lesson that asks both holds two halves of every idea, each with its own questions: the name first, then the
explanation built on it. The kind belongs to the half, so a question, its protected answer and its repair keep the kind they were asked in, whatever
the page is set to now. A lesson of one kind has no halves, and nothing here touches it."""
import functools, os
from contextlib import contextmanager

FLAG = "switch"   # this file in a run's folder: the Answers switch was moved while the lesson worked
def base(i): return str(i).split("#")[0]
def label(now): return dict(short="Short", long="Long", both="Short, then Long")[now]


class Switch(Exception):
    """The Answers switch was moved. Everything is saved, and the lesson goes on from here with the new kind."""


def per_kind(f):
    """For a step on several ideas: once for each kind, the short halves first."""
    @functools.wraps(f)
    def run(s, cids, *a, **k):
        if not s.mixed: return f(s, cids, *a, **k)
        for long, part in s.split(cids):
            with s.as_kind(long): f(s, part, *a, **k)
    return run


def of_idea(f):
    """For a step on one idea: everything in it, the helpers' instructions too, is of that half's kind."""
    @functools.wraps(f)
    def run(s, c, *a, **k):
        if not s.mixed: return f(s, c, *a, **k)
        with s.as_kind(s.kind(c[0] if isinstance(c, list) else c)): return f(s, c, *a, **k)
    return run


class Kinds:
    mixed = False

    def ideas(s, ch):
        """What this lesson asks now (`C`) and everything it ever asked (`by`)."""
        first, now, most = s.R.get("answers") or "short", s.cfg.get("answers", "short"), s.cfg.get("longest", 120); s.mixed = now != first or now == "both" or bool(s.R.get("halves"))
        if not s.mixed: s.long = most if now == "long" else 0; s.C = [dict(c) for c in ch["concepts"]]; s.by = {c["id"]: c for c in s.C}; return
        s.R["halves"] = True; own = "long" if first == "long" else "short"; s.by = {}
        for c in ch["concepts"]:   # the kind the lesson began with keeps the plain id, so everything already saved still belongs to it
            for k in ("short", "long"): i = c["id"] if k == own else f"{c['id']}#{k}"; s.by[i] = dict(c, id=i, long=most if k == "long" else 0)
        s.C = [c for c in s.by.values() if now == "both" or bool(c["long"]) == (now == "long")]; s.long = most if now == "long" else 0

    def kind(s, c): return ((getattr(s, "by", None) or {}).get(c) or {}).get("long", s.long)
    def half(s, c): return next((x for x in s.by if x != c and base(x) == base(c)), None) if s.mixed else None

    def split(s, cids): return [(k, part) for k in sorted({s.kind(c) for c in cids}) for part in [[c for c in cids if s.kind(c) == k]]]

    def tell(s):
        """Every helper gets the instructions of the kind being worked on."""
        for a in s.ag.values(): hasattr(a, "kind_of") and a.kind_of(bool(s.long))

    @contextmanager
    def as_kind(s, long):
        was = s.long
        if bool(was) == bool(long): yield; return
        s.long = long; s.tell()
        try: yield
        finally: s.long = was; s.tell()

    def turn(s, long):
        if bool(s.long) != bool(long): s.long = long; s.tell()

    def each(s, cids):
        """The ideas of a pass in their order, each with its own kind while it is worked on."""
        was = s.long
        for c in cids: s.turn(s.kind(c)); yield c
        s.turn(was)

    def switched(s): d = getattr(s, "run", None); return bool(d) and os.path.exists(os.path.join(str(d), FLAG))

    def switch_here(s):
        """A safe point: no edit is half done. If the Answers switch was moved, everything is saved and the lesson starts again from here with it."""
        if s.switched(): s.flush(); s.checkpoint(); raise Switch()

    def changed(s):
        """The first thing after the switch was moved: what is asked from now on. What was learned stays learned and held in the kind it was asked in."""
        R = s.R; now = s.cfg.get("answers", "short"); was = R.get("now") or R.get("answers") or "short"
        if was == now: return
        if R["stage"] == "write": R["now"] = now; s.save(); return   # nothing was asked yet
        on = [c["id"] for c in s.C]; W = R["words"]; held = {s.D.rows[i]["q"] for i in s.D.guarded}; fresh = lambda q: s.B.unasked(q) and q not in held and q not in s.sat(); out = []
        for c in W:
            if c not in s.by: continue
            if c in on: W[c]["fit"] += [q for q in W[c].pop("later", []) if q not in W[c]["fit"]]; continue
            wait = [q for k in ("fit", "choose") for q in W[c][k] if fresh(q)]; out += wait; W[c]["later"] = W[c].get("later", []) + wait
            for k in ("fit", "choose"): W[c][k] = [q for q in W[c][k] if q not in wait]
        s.B.leave(out); new = [c for c in on if c not in W or not W[c]["fit"] and not W[c].get("old")]
        if new: s.B.stage(2); s.write(new); s.look_ahead(new)
        wrong = {x.get("cid") for x in R.get("review") or []}; had = R.get("todo") or [] if R["stage"] == "teach" else []
        todo = [c for c in s.by if c in W and (c in new or c in on and (c in had or any(fresh(q) or q in s.sat() and q not in held for k in ("fit", "choose") for q in W[c][k])) or c not in on and c in wrong)]   # a missed exam question that waited while the other kind was on comes back too
        todo.sort(key=lambda c: c not in on)   # what was just chosen comes first; an answer of the other kind that is still to be put right follows it
        if R["stage"] == "exam" and todo: R["stage"], R["teaching"], R["fresh"] = "teach", False, False
        R.update(todo=todo, now=now, open_was=None, holding=0); R.setdefault("switches", []).append(dict(to=now, round=R["round"], waiting=len(out)))
        s.B.event("stage", f"Answers are now {label(now)}, from the next question. " + dict(short="New questions ask for the name of an idea.", long="New questions ask it to explain, in a sentence or two.", both="Each idea is asked by name first, then in a sentence or two, and the exam has both.")[now] + " Everything it learned so far stays held"); s.save()
