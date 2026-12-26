"""One chapter: fill in missing wordings, teach the misses, repair what broke, check everything, reload, sit a sealed exam, repeat.
Everything needed to carry on after a stop or a restart is in chNN/record.json, protected.json and the state folder it names."""
import collections, glob, hashlib, json, os, re, shutil, subprocess, sys, time
import torch
from safetensors.torch import save_file
from .. import runs as RU
from ..engine.learner import clean, grade
from ..engine.loop import Stop
from . import method as M, one_shot as OS, nudge as NU, agents as A, cpu, settings as SE
from .board import why
from .one import One, PER_IDEA, TRIES
from .reading import Reading, MOST, changed
from .fair import Fair, NEVER, awkward
from .kinds import Kinds, Switch, base, per_kind, of_idea
from .stories import Stories
from .echo import Echo
from .timing import timed

class Late(Exception):
    """One step took longer than its limit. Its edit is dropped and the lesson goes on."""


WORDINGS, MATCHING, CHECKING, HOLD_LIMIT, SPARE = 16, 6, 6, 2, A.SPARE
DETAILS = 4     # questions from the separate things an idea's statements say, asked in place of as many wordings of its definition
EXAM_LEAST, FOR_EXAM = 10, 3   # fewer questions than this show a score but never pass; calls an exam itself can need (writer, reviewer, grader)
PROBE = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "reasoning.json")))   # small everyday puzzles, never taught: asked before and after
KEEP = ("q", "forms", "rivals", "term", "cid", "tokens", "text", "long", "approved")
GO = 40   # seconds for adjusting several moved answers in one go
SMALL, SMALL_TIME = (128, 512), 120   # a detail beside a right answer: at most this many weights, and this many seconds
ONE_TRY, TOGETHER = 300, 600   # seconds: one repair, and one lesson taught together, before it keeps the best right edit it has and goes on
LONG_IDEA = (4, 2)   # an explanation covers more than a name does, so an idea needs fewer of them
IN_RAM, PROOF = "the exam in memory", "the clean reload that proves it"   # with the setting exam_in_ram: the two timers a lesson's record names


def fingerprint(q): return hashlib.sha256(clean(q).encode()).hexdigest()
def gives_away(q, forms): w = " " + clean(q) + " "; return any(" " + clean(f) + " " in w for f in forms if clean(f))
def near(a, b): a, b = set(clean(a).split()), set(clean(b).split()); return len(a & b) / max(1, len(a | b)) > .8


def groups(ideas):
    """2 to 4 ideas to a lesson, look-alikes together."""
    left = list(ideas); out = []
    look = lambda a, b: any(clean(b["term"]) == clean(r) for r in a["rivals"]) + any(clean(a["term"]) == clean(r) for r in b["rivals"]) + .5 * len(set(clean(a["term"]).split()) & set(clean(b["term"]).split()))
    while left:
        g = [left.pop(0)]; size = 3 if len(left) + 1 not in (2, 4) else 2 if len(left) + 1 == 2 else 2
        while left and len(g) < size: j = max(range(len(left)), key=lambda k: (sum(look(x, left[k]) for x in g), -k)); g.append(left.pop(j))
        out.append(g)
    if len(out) > 1 and len(out[-1]) == 1: out[-2] += out.pop()
    return out


class Chapter(Kinds, One, Reading, Fair, Stories, Echo):
    def group(s, ideas): return [g for _, part in s.split([c["id"] for c in ideas]) for g in groups([s.by[c] for c in part])] if s.mixed else groups(ideas)   # a lesson taught together is of one kind
    def gives(s, q, forms, c=None): return not (s.long if c is None else s.kind(c)) and gives_away(q, forms)   # a question that asks for an explanation may name the idea

    def __init__(s, D, ch, n, cfg, d, agents, log, status):
        s.B = D.board; D.board.lesson = s; s.D, s.L, s.ch, s.n, s.cfg, s.run, s.ag, s.log, s.status = D, D.L, ch, n, cfg, d, agents, log, status
        s.dir = os.path.join(d, f"ch{n:02d}"); os.makedirs(s.dir, exist_ok=True); s.path = os.path.join(s.dir, "record.json"); os.makedirs(os.path.join(d, "work"), exist_ok=True); s.vault = os.path.join(d, "work", f"sealed-{n:02d}.json")   # exam questions nobody has been asked yet: this folder is never shown or downloaded
        s.R = RU.read_json(s.path) or dict(title=ch["title"], number=n, status="running", stage="write", round=0, rounds_used=0, old_score=None, new_score=None,
                                           answers=cfg.get("answers", "short"), ideas=[], exams=[], steps=[], carried=[], state=None, held=0, words={}, verdicts={})
        s.ideas(ch); s.tell()
        s.level = cfg["reading_level"] if cfg["reading_level"] != "as the chapter says" else ch.get("level") or "second grade"
        s.R["ideas"] = [dict(id=c["id"], term=c["term"]) for c in ch["concepts"]]; s.way = cfg.get("way", "one"); s.D.verdicts = s.R["verdicts"]; s.pend, s.now, s.later, s.moved, s.repair = [], [], {}, False, None
        s.sat_known = list(cfg.get("sat") or []); s.sat_seen = {}   # exam questions sat in earlier lessons and by the other subjects of this one: never exam evidence again
        for f in sorted(glob.glob(os.path.join(d, "ch*", "record.json"))):
            if os.path.dirname(f) != s.dir: s.sat_known += [q for e in (RU.read_json(f) or {}).get("exams", []) for q in e.get("qs", [])]
        s.sat_prints = {fingerprint(q) for q in s.sat_known}
        s.about = {c["id"]: {w for t in [c["term"], c.get("meaning", "")] + list(c["forms"]) + list(c["statements"]) for w in clean(t).split() if len(w) > 3} for c in s.by.values()}

    late, timed_out, timed_at, missed = False, frozenset(), None, None   # whether the last try ran out of its time, and the old answers that did in this round
    # ---------- bookkeeping ----------
    @property
    def unread(s): return s.R.setdefault("unread", [])   # right names with more words around them, waiting for the grader; saved with the record
    @unread.setter
    def unread(s, v): s.R["unread"] = v

    def unsettled(s, rows):
        """The review list: a question stays on it, by name, until it is asked again and right."""
        L = {x["q"]: x for x in s.R.get("review") or []}
        for r in rows:
            L.pop(r["q"], None)
            if not r["hit"]: L[r["q"]] = dict(q=r["q"], reply=(r.get("text") or "").strip()[:200], idea=r["term"], cid=r["cid"], why=r.get("why") or s.B.reason(r), **(dict(open=True, state="open") if r.get("open") else {}))
        s.R["review"] = list(L.values())
    def save(s): RU.write_json(s.path, s.R)
    def say(s, phase, **kw):
        """A new step starts: the page shows its name and its clock, and its time limit starts over."""
        s.D.tick(); s.B.asking(phase); s.D.deadline = time.time() + 60 * s.cfg["step_minutes"]; s.status(since=round(time.time()), limit=60 * s.cfg["step_minutes"], phase=f"chapter {s.n}: {phase}", why=why(phase), chapter=s.n, title=s.ch["title"], round=s.R["round"], **kw)
    def step(s, kind, **kw):
        s.R["steps"] = (s.R["steps"] + [dict(kind=kind, round=s.R["round"], at=time.strftime("%H:%M:%S"), **kw)])[-200:]; s.save()

    def limited(s, what, run, seconds=ONE_TRY):
        """Run one editing step with its own clock. When the time is up the best right edit so far is kept and what it shifted is repaired next. Without one
        the weights go back to how they were, and an easier question or another way comes next."""
        at = sorted(set(s.D.family) | set(s.D.trial)); snap = {b: s.L.dp(b).weight.detach().to(s.L.store_dtype, copy=True) for b in at}; outer, t0 = getattr(s.D, "deadline", None), time.time()
        s.D.limited = True; s.late = False; s.D.deadline = min(x for x in (outer, t0 + seconds) if x)
        try: return run()
        except Late:
            for b in at: s.L.dp(b).weight.data.copy_(snap[b])
            s.D.deadline = None; took = round((time.time() - t0) / 60, 1); s.late = not s.D.spare
            if s.D.spare:   # it already had a right edit: that one is kept
                s.B.event("try", f"{took:g} minutes on this one, so its best right edit is kept and what it moved is adjusted next"); s.log(f"{what} reached its limit after {took:g} min, so its best edit so far is kept"); return s.D.spare["keep"]()
            s.B.event("notfixed", f"No right edit in {took:g} minutes, so it goes on another way"); s.D.C = {}; s.log(f"{what} reached its limit after {took:g} min with no right edit. It was dropped, everything saved stays, and the lesson goes on"); s.step(what, names="", ok=False, seconds=round(time.time() - t0), of=0, fixed=0, late=True); return None
        finally: s.D.limited = False; s.D.deadline = outer; s.D.work(None)

    def checkpoint(s):
        """Edited blocks, protected answers and the record go down together: the record names the finished state folder last."""
        old = s.R["state"]; name = f"state/{int(time.time() * 1000)}"; f = os.path.join(s.run, name); os.makedirs(f)
        changed, moved = 0, []   # moved: how far each changed weight is from where the lesson found it, over every edit so far
        for b in sorted(set(s.D.family) | set(s.D.trial)):
            w = s.L.dp(b).weight.detach(); at = w != s.D.base[b]; k = int(at.sum()); changed += k
            if k: moved.append((w[at].float() - s.D.base[b][at].float()).abs())
            if k: save_file({"w": w.to(s.L.store_dtype).clone()}, os.path.join(f, f"down{b:03d}.safetensors"))
        RU.write_json(os.path.join(f, "protected.json"), dict(rows=M.approve([{k: r[k] for k in KEEP if k in r} for r in s.D.rows if not r["quiet"]], s.R["verdicts"]), out=[s.D.rows[i]["q"] for i in s.D.out], sat=list(dict.fromkeys(s.sat_known + sorted(s.sat())))))
        s.B.saved(changed); s.R["state"] = name; s.R["changed_weights"] = changed; m = torch.cat(moved) if moved else None; s.R["moved"] = dict(mean=round(float(m.mean()), 4), median=round(float(m.median()), 4), most=round(float(m.max()), 4)) if moved else None; s.save(); RU.write_json(os.path.join(s.run, "latest.json"), dict(state=name, chapter=s.n))
        for x in os.listdir(os.path.join(s.run, "state")):
            if "state/" + x not in (name, (s.R.get("passed") or {}).get("state")): shutil.rmtree(os.path.join(s.run, "state", x), ignore_errors=True)

    def item(s, cid, q):
        c = s.by[cid]; e = next((e for e in s.R.get("eased", {}).get(cid, ()) if isinstance(e, dict) and e["q"] == q and e.get("forms")), None)
        if e: return dict(q=q, forms=list(e["forms"]), rivals=[], term=e["forms"][0], cid=cid, meaning=" ".join(s.true(cid)))   # a short question about one small fact has its own answer
        return dict(q=q, forms=c["forms"], rivals=c["rivals"], term=c["term"], cid=cid, meaning=c.get("meaning", ""), **(dict(long=s.kind(cid)) if s.kind(cid) else {}))

    # ---------- questions ----------
    def own(s, c): return [] if c.get("long", s.long) else [q for k in ("teach", "lessons") for w in c[k] for q in w] + list(c["practice"])

    @per_kind
    def write(s, cids, why="", full=False, few=False, only=0):
        """Give each idea its wordings. The chapter's own come first; the teacher writes what's missing. One at a time needs 8 and 4 new ones for an idea,
        a lesson that teaches ideas together needs 16 and 6. Up to three more stay unused, for the check before a new exam. `few`: only those are needed.
        `only`: that many simpler questions and nothing else, in place of exam questions that were too hard."""
        used = {fingerprint(q) for e in s.R["exams"] for q in e["qs"]} if not why else set(); need = []; one = s.way == "one"; WORDINGS, CHECKING = (0, 0) if few else (LONG_IDEA[0], 0 if one and full else LONG_IDEA[1]) if s.long else PER_IDEA if one and not full else (globals()["WORDINGS"], globals()["CHECKING"])
        if only: WORDINGS, CHECKING = only + max(len(s.R["words"][c]["fit"]) for c in cids), 0
        for cid in cids:
            c = s.by[cid]; W = s.R["words"].setdefault(cid, dict(fit=[], choose=[])); W.setdefault("old", []); W.setdefault("spare", []); pool = []
            if one and full: W["fit"] += W["choose"]; W["choose"] = []   # those were asked and repaired already, so they are no longer new
            have = {clean(q) for q in W["fit"] + W["choose"] + W["old"] + W["spare"]}
            for q in [] if only else s.own(c):
                if clean(q) not in have and not s.gives(q, c["forms"]) and fingerprint(q) not in used: have.add(clean(q)); pool.append(q)
            # the chapter's own wordings, spread over its statements; every fourth is kept back for choosing
            for i, q in enumerate(pool):
                if len(W["choose"]) < CHECKING and i % 4 == 3: W["choose"].append(q)
                elif len(W["fit"]) < WORDINGS: W["fit"].append(q)
                elif len(W["spare"]) < 3: W["spare"].append(q)
            if len(W["fit"]) < WORDINGS or len(W["choose"]) < CHECKING or few and not W["spare"]: need.append(cid)
        T = s.ag["teacher"]; seen = s.R.setdefault("reviewed", []); own = [(c, q) for c in cids for k in ("fit", "choose", "spare") for q in s.R["words"][c][k] if q not in seen and q not in s.sat()]; near = [c for c in cids if c not in s.R.setdefault("near", [])] if s.cfg.get("protect", "asked") == "wide" else []   # everyday neighbours are held only when the wide list is chosen
        for a in range(0, len(need) if T.available else 0, 4):
            part = need[a:a + 4]; short = 1 if few else max(WORDINGS - len(s.R["words"][c]["fit"]) for c in part); mt = min(MATCHING, short) if len(part) > 1 else 0
            s.say("the teacher is writing new wordings"); ideas = [dict(id=c, term=s.by[c]["term"], accepted=s.by[c]["forms"], look_alikes=s.by[c]["rivals"], statements=s.by[c]["statements"], already=(s.R["words"][c]["fit"] + s.R["words"][c]["old"])[:16], **(dict(too_hard=s.R["too_hard"][c]) if (s.R.get("too_hard") or {}).get(c) else {}), **(dict(learned=s.simple(c)) if s.long and s.simple(c) else {})) for c in part]; hard = any("too_hard" in x for x in ideas)
            try: out = T.call(dict(ideas=ideas, ask=f"For every idea: {max(0, short - mt) + 2} ordinary, {0 if few else mt} matching, {0 if few else CHECKING + 1} checking." + (" And its three facts." if s.long else "") + (" The learner gave the name of each idea in the questions in learned. Build on them: the same small things, now asked so that it has to explain them." if any("learned" in x for x in ideas) else "") + (" The questions in too_hard were missed in an exam and are not fair to this learner. Begin \"ordinary\" with one simpler question for each of them, on the same small thing, with that thing said plainly as its one clue." if hard else ""), reading_level=s.for_model()), A.WORDS_LONG if s.long else A.WORDS)
            except A.R.RoleError as e: s.log(f"no new wordings: {e}"); break
            if s.long: s.told(out["ideas"], part)
            for c in part: (s.R.get("too_hard") or {}).pop(c, None)
            got = [(x["id"], k, q) for x in out["ideas"] if x["id"] in part for k in (("ordinary", "matching", "checking") if hard else ("matching", "ordinary", "checking")) for q in x[k]]
            got = [(c, k, q) for c, k, q in got if isinstance(q, str) and 8 < len(q) < 300 and not s.gives(q, s.by[c]["forms"]) and not awkward(q, s.most)]; m = len(got); bad = s.review([(c, q) for c, _, q in got] + own, near=near); s.clearer_own(own, bad, m); own, near = [], []   # the chapter's own wordings are read in the same call
            if s.was_read: seen += [s.fresh.get(i, q) if i in bad else q for i, (_, _, q) in enumerate(got)]   # read once is enough
            for i, (c, k, q) in enumerate(got):
                W = s.R["words"][c]
                if i in bad: q = s.fresh.get(i)
                if q is None or clean(q) in {clean(x) for x in W["fit"] + W["choose"] + W["old"] + W["spare"]}: continue
                if k == "checking" and len(W["choose"]) < CHECKING: W["choose"].append(q)
                elif len(W["fit"]) < WORDINGS: W["fit"].append(q)
                elif len(W["spare"]) < 3: W["spare"].append(q)
            s.log(f"teacher wrote {len(got)} wordings for {', '.join(s.by[c]['term'] for c in part)}; the reviewer changed or dropped {len(bad)} in all")
        if own and s.ag["reviewer"].available and s.ag["reviewer"].counter.limit - s.ag["reviewer"].counter.used > SPARE: s.say("the reviewer reads the questions"); s.clearer_own(own, s.review(own, near=near), 0)
        s.save(); thin = [s.by[c]["term"] for c in cids if len(s.R["words"][c]["fit"]) < (3 if s.long else 4)]
        bare = [s.by[c]["term"] for c in cids if s.long and not s.true(c)]
        if bare and not why: raise RuntimeError(f"There is no true sentence yet to teach {', '.join(bare[:4])} from. Long answers need a teacher agent, or a chapter with statements in it.")
        if thin and not why and not full: raise RuntimeError(f"Too few questions to teach {', '.join(thin[:4])}. Choose a teacher agent, allow more calls, or add wordings to the chapter.")

    def told(s, ideas, part):
        """The teacher's own true sentences about each idea. A chapter often holds only questions, and nobody can learn to explain from those."""
        for x in ideas:
            if x.get("id") in part:
                new = [" ".join(f.split()) for f in x.get("facts") or [] if isinstance(f, str) and 12 < len(f) < 240 and not f.strip().endswith("?")][:4]
                if new: s.R.setdefault("facts", {})[x["id"]] = new

    def true(s, c): F = s.R.get("facts", {}); return F.get(c) or F.get(s.half(c)) or [f for f in s.by[c]["statements"] if not f.strip().endswith("?")]

    def simple(s, c):
        """The short questions an idea's long ones are built on."""
        h = s.half(c); W = s.R["words"].get(h) if h and not s.kind(h) else None; return [q for q in W["fit"] + W["choose"] + W.get("old", []) if not s.gives(q, s.by[h]["forms"], h)][:8] if W else []

    fresh = {}

    def clearer_own(s, own, bad, at):
        """A loose wording of the chapter itself is asked in the reviewer's clearer words. One it could not save is left out while enough others remain."""
        for i, (c, q) in enumerate(own, at):
            if not s.was_read: return   # nobody read them, so they wait for the next time a reviewer answers
            s.R["reviewed"].append(q); W = s.R["words"][c]; k = next((k for k in ("fit", "choose", "spare") if q in W[k]), None); q2 = s.fresh.get(i)
            if i not in bad or k is None: continue
            if q2 and clean(q2) not in {clean(x) for x in W["fit"] + W["choose"] + W["old"] + W["spare"]}: W[k][W[k].index(q)] = q2; W["old"].append(q); s.R["reviewed"].append(q2)
            elif len(W["fit"]) + len(W["choose"]) > 6: W[k].remove(q); W["old"].append(q)

    def review(s, qs, exam=False, near=()):
        """Which of these questions must not be used as they are, and why. A loose one comes back reworded when it can be saved. `near`: ideas that also get
        plain questions with a common word as their answer, to be held while the name is learned."""
        s.fresh = {}; s.was_read = False
        if not qs or not s.ag["reviewer"].available: return {}
        task = dict(questions=[dict(n=i, question=q, answer=" ".join(s.true(c)[:3]) or s.by[c]["term"] if s.long else s.by[c]["term"], also_accepted=s.by[c]["forms"]) for i, (c, q) in enumerate(qs)]); task.update(dict(everyday_for=[s.by[c]["term"] for c in near]) if near else {}); bad = {}; new = [] if s.long or exam else [c for c in dict.fromkeys(c for c, _ in qs) if c not in s.R.setdefault("sheet", {})]
        if new: task["sheet_for"] = [dict(id=c, term=s.by[c]["term"], accepted=s.by[c]["forms"], look_alikes=s.by[c]["rivals"], statements=s.true(c)[:4]) for c in new]
        first = s.ag["reviewer"]; d = s.ask_any([first] + s.others(first), lambda h: (h if h is first else h.standing_in("reviewer")).call(task, A.DROP), "the questions were not reviewed")
        if d is None: return {}
        s.was_read = True; new and s.sheeted(d.get("sheet") or [], new)
        for x in d.get("drop") or []:
            if not isinstance(x, dict) or not isinstance(x.get("n"), int) or not 0 <= x["n"] < len(qs): continue
            c, q = qs[x["n"]]; q2 = " ".join(str(x.get("reworded") or "").split()); bad[x["n"]] = " ".join(str(x.get("why") or "").split())[:120]
            if 8 < len(q2) < 300 and clean(q2) != clean(q) and not s.gives(q2, s.by[c]["forms"]): s.fresh[x["n"]] = q2
        n = len(s.fresh); gone = len(bad) - n
        s.B.event("reviewed", f"The reviewer read {len(qs)} questions and approved {len(qs) - len(bad)}" + ("" if exam or not n else f". It made {n} clearer") + ("" if exam or not gone else f". It turned down {gone}"), items=None if exam or not bad else [dict(q=qs[i][1], why=w + (f" Now: {s.fresh[i]}" if i in s.fresh else "")) for i, w in bad.items()])
        if near: s.everyday(d.get("everyday") or [])
        return bad

    def sheeted(s, sheet, cids):
        """What the reviewer wrote beside the questions, in the same call: other ways to say an idea's name, answers that aren't it, and easier questions for
        when it gets stuck. With these at hand most replies need no call of their own."""
        for x in sheet:
            if not isinstance(x, dict) or x.get("id") not in cids: continue
            c = s.by[x["id"]]; short = lambda k: [t for t in {clean(str(v)): None for v in x.get(k) or [] if isinstance(v, str)} if t and len(t.split()) < 6]; names = {clean(f) for f in c["forms"]}; other = {clean(r) for r in c["rivals"]}
            no = [t for t in short("not_right") if t not in names]; yes = [t for t in short("also_right") if t not in other and t not in no]
            easy = [" ".join(q.split()) for q in x.get("easier") or [] if isinstance(q, str) and 8 < len(q) and len(q.split()) <= 12 and not s.gives(q, c["forms"])]; s.R.setdefault("sheet", {})[x["id"]] = dict(also_right=yes, not_right=no, easier=easy[:4])
            W = s.R["words"].get(x["id"])   # a question from each separate thing the statements say takes the place of one more wording of the plain definition
            if not W or s.way != "one": continue
            have = {clean(q) for k in ("fit", "choose", "old", "spare") for q in W.get(k, ())}; det = []
            for q in x.get("details") or []:
                if isinstance(q, str) and len(q.split()) > 3 and not s.gives(q, c["forms"]) and clean(q) not in have: have.add(clean(q)); det.append(" ".join(q.split()))
            det = det[:DETAILS]
            for n, q in enumerate(det):
                if len(W["fit"]) > 4: (W["spare"] if len(W.setdefault("spare", [])) < 3 else W.setdefault("old", [])).append(W["fit"].pop())
                W["fit"].insert(min(2 * n + 1, len(W["fit"])), q); s.R["reviewed"].append(q)

    def sat_once(s, q):
        """Whether an earlier lesson or another subject already used this as an exam question, or one very like it."""
        if q not in s.sat_seen: s.sat_seen[q] = fingerprint(q) in s.sat_prints or any(near(q, t) for t in s.sat_known)
        return s.sat_seen[q]

    def sealed_like(s, c, q):
        """Is this an exam question, sat or still sealed, or too like one? With prove above 1, such a wording is never asked in the lesson as a new wording."""
        pool = [t for S in s.by[c].get("sealed") or () for t in S] + [t for v in (RU.read_json(s.vault, {}) or {}).values() for t in v or ()] + list(s.sat_known) + list(s.sat()); f = fingerprint(q)
        return any(f == fingerprint(t) or near(q, t) for t in pool)

    def marks(s, n): return max(1, -(-n // MOST))   # calls it takes to read this many answers

    def left(s): n = getattr(s.ag["grader"], "counter", None); return n.limit - n.used if n is not None and n.limit else 10 ** 6

    def sealed(s):
        """The questions of the next exam that are already written, the ones left over for the exam after it, how many an idea needs, and what may be used.
        Nothing taught, asked before or too like either is let through."""
        k = len(s.R["exams"]); per = max(-(-s.cfg["exam_questions"] // len({bool(s.kind(c["id"])) for c in s.C} or {0})), -(-EXAM_LEAST // max(1, len(s.C)))); asked = [q for e in s.R["exams"] for q in e["qs"]]
        taught = [q for W in s.R["words"].values() for q in W["fit"] + W["choose"] + W.get("old", []) + W.get("spare", [])] + [q for v in s.R.get("eased", {}).values() for q in (e["q"] if isinstance(e, dict) else e for e in v)] + [q for c in s.C for q in s.own(c)] + [r["q"] for r in s.D.rows if not r["quiet"] and base(r.get("cid")) in {base(c) for c in s.by}] + asked   # what it is held to from an earlier lesson, a sat exam question too, is never exam evidence
        used = {fingerprint(q) for q in taught} | {f for e in s.R["exams"] for f in e["prints"]}; ok = lambda c, q: fingerprint(q) not in used and not s.sat_once(q) and not s.gives(q, s.by[c]["forms"], c) and not any(near(q, t) for t in taught)
        # a sealed set that an earlier lesson used up is passed over for the next one
        got = {c["id"]: list({clean(q): q for S in ([] if s.kind(c["id"]) else c["sealed"][k:]) for q in S if ok(c["id"], q)}.values())[:per] for c in s.C}; had = {clean(q) for v in got.values() for q in v}; old = RU.read_json(s.vault, {}) or {}; bank = {}
        for c in got:
            fresh = [q for q in old.get(c) or [] if ok(c, q) and clean(q) not in had]; n = max(0, per - len(got[c])); got[c] += fresh[:n]; bank[c] = fresh[n:]
        return got, bank, per, ok

    def new_exam(s, part, per, under, ok, hard={}):
        """Up to eight ideas of one kind for the exam writer. Questions that were taught, asked before or are awkward are left out."""
        try: out = s.ag["examiner"].call(dict(ideas=[dict(id=c["id"], term=c["term"], accepted=c["forms"], meaning=" ".join(s.true(c["id"])) or c["meaning"] if s.long else c["meaning"], **(dict(short_questions=under[c["id"]]) if under.get(c["id"]) else {}), **(dict(too_hard=hard[c["id"]]) if hard.get(c["id"]) else {})) for c in part], already=(s.sat_known[-60:] + [q for e in s.R["exams"] for q in e["qs"]])[-120:], ask=f"Write {per * 2 + 2 if len(part) * per <= 16 else per + 2} questions for every idea, each about something different." + (" Every question goes one step deeper than one of its short_questions: the same small thing, now asked so that the student has to explain it. Do not give away the answer of the short one." if any(under.values()) else "") + (" The student could not answer the ones in too_hard even with the facts in front of it. Write simpler ones: say plainly in the question what happened and who knew of it, use one person or one thing, and ask for the one reason that is in the meaning." if hard else ""), reading_level=s.for_model()), A.EXAM)
        except A.R.RoleError as e: s.log(f"no new exam: {e}"); return None
        new = [(x["id"], q) for x in out["ideas"] if x["id"] in {c["id"] for c in part} for q in x["questions"] if isinstance(q, str) and 8 < len(q) < 300 and ok(x["id"], q) and not awkward(q, s.most)]; return new, {} if s.chosen() else s.review(new, exam=True)

    def exam(s):
        """The next sealed set. It is fingerprinted, refused if it matches anything taught or already used, and sat once."""
        got, bank, per, ok = s.sealed()
        short = [c for c in s.C if len(got[c["id"]]) < per]
        size = lambda: sum(len(v) for v in got.values())
        if short and s.left() < s.exam_calls() and all(got.values()) and size() + sum(len(v) for v in bank.values()) >= EXAM_LEAST:
            while size() < EXAM_LEAST: i = max(bank, key=lambda i: len(bank[i])); got[i].append(bank[i].pop(0))
            short = []   # the last calls are for reading this exam, not for more questions: another idea lends the ones it is short of
        if short and s.ag["examiner"].available:
            s.say("the exam writer is writing a sealed exam")
            for long, part in [(k, ids[a:a + 8]) for k, ids in s.split([c["id"] for c in short]) for a in range(0, len(ids), 8)]:   # the short ones first: a long one goes a step deeper than one of them
                part = [s.by[c] for c in part]; under = {c["id"]: (got.get(s.half(c["id"])) or [])[:per] + s.simple(c["id"])[:4] for c in part} if long and s.mixed else {}
                with s.as_kind(long): got_out = s.new_exam(part, per, under, ok)
                if got_out is None: break
                new, bad = got_out
                for i, (c, q) in enumerate(new):
                    if c in got and ok(c, q) and i not in bad and clean(q) not in {clean(x) for x in got[c] + bank[c]}: (got[c] if len(got[c]) < per else bank[c]).append(q)
        s.sift(got, bank, per)
        low = {c: [q for q in got[c] if s.beyond(q)] for c in got if s.kind(c)}; low = {c: v for c, v in low.items() if v}
        if low and s.ag["examiner"].available and s.left() > s.exam_calls() + 2:   # too few within reach of this model: simpler ones are written once, and tried the same way
            s.say("the exam writer is writing simpler questions")
            for a in range(0, len(low), 8):
                part = [s.by[c] for c in list(low)[a:a + 8]]
                with s.as_kind(True): out = s.new_exam(part, per, {}, ok, {c["id"]: low[c["id"]] for c in part})
                for c, q in (out or ([], {}))[0]:
                    if c in low and ok(c, q) and clean(q) not in {clean(x) for x in got[c] + bank[c]}: bank[c].append(q)
            for c, v in low.items(): got[c] = [q for q in got[c] if q not in v]; bank[c] += v
            s.sift(got, bank, per)
        if any(not v for v in got.values()) or not got or s.chosen() and s.left() < s.marks(size()): RU.write_json(s.vault, {c: got[c] + bank[c] for c in got}); return None   # kept for when the missing ones can be written, or when a call is left to mark them: a helper that needed a second try can use up the last one
        RU.write_json(s.vault, bank); return [s.item(c, q) for c, v in got.items() for q in v]

    def sift(s, got, bank, per):
        """Before a set is sealed: a helper who sees nothing but the questions answers them. One it takes for something else, or finds unclear, is not used.
        Of the rest, one whose clue is only what the answer is not comes last."""
        qs = [q for d in (got, bank) for v in d.values() for q in v]
        if s.chosen() and s.left() > s.marks(sum(map(len, got.values()))): s.say("a helper who sees only the questions tries the exam"); [s.blind.update(s.reads_blind([q for d in (got, bank) for c in cs for q in d.get(c, [])], *([k] if s.mixed else []))) for k, cs in s.split(list(got))]
        s.try_open([(c, q) for d in (got, bank) for c in d for q in d[c]]); out = []
        for c in got:
            all_ = got[c] + bank.get(c, []); why = {q: s.astray(c, q) or awkward(q, s.most) or s.beyond(q) or (s.blind[q]["why"] or "unclear" if q in s.blind and not s.blind[q]["clear"] else "") for q in all_}
            good = sorted((q for q in all_ if not why[q]), key=lambda q: bool(NEVER.search(q))); n = min(len(all_), max(per, len(got[c]))); rest = [q for q in all_ if why[q]]
            if len(good) < n: more = [q for q in rest if not s.astray(c, q)][:n - len(good)] or ([] if good else rest[:1]); good += more; rest = [q for q in rest if q not in more]   # too few are left: the best of the doubtful ones fill the gap, and a miss on one is judged before any repair
            out += rest; got[c], bank[c] = good[:n], good[n:]
        if out: s.B.event("reviewed", f"{len(out)} new exam question{' was' if len(out) == 1 else 's were'} not used: unclear, or too hard for this model"); s.log(f"{len(out)} of {len(qs)} exam questions were not fit for this model")
        s.save()

    def exam_calls(s):
        """Helper calls the next exam takes: the grader alone when its questions are already written, else the writer and the reviewer too."""
        got, _, per, _ = s.sealed(); short = [c for c, v in got.items() if len(v) < per]; return s.marks(per * len(s.C)) + 2 * sum(-(-len(p) // 8) for _, p in s.split(short))

    def too_few_calls(s):
        """An exam nobody can mark would only use its questions up, so it isn't given."""
        if not s.chosen(): return False
        got, bank, _, _ = s.sealed(); lend = all(got.values()) and sum(len(got[c]) + len(bank[c]) for c in got) >= EXAM_LEAST
        return s.left() < (s.marks(max(EXAM_LEAST, sum(map(len, got.values())))) if lend else s.exam_calls())

    def no_exam(s):
        """Why there is no new exam, and what Resume does about it."""
        n = getattr(s.ag["examiner"], "counter", None)
        if n is not None and (n.used >= n.limit or s.too_few_calls()): most = n.limit - getattr(n, "base", 0); left = max(0, n.limit - n.used); return (f"{most - left} of its {most} helper calls are used, and a new exam takes more than the {left} left." if left else f"All {most} helper calls of this lesson are used, so nobody could write a new exam.") + (" The misses of the last one were repaired and saved." if s.R["exams"] else "") + " Resume gives it more calls and a new exam."
        return "There are no unused exam questions left. Choose an exam writer or add sealed questions to the chapter."

    # ---------- teaching ----------
    def target(s, cids):
        """Aim at the model's own correct words: it is asked with the true statement in front. Otherwise the plain term."""
        rows = [s.item(c, q) for c in cids for q in s.R["words"][c]["fit"]]; n = collections.Counter(); st = []
        for r in rows: v = s.by[r["cid"]]["statements"]; st.append(v[n[r["cid"]] % len(v)]); n[r["cid"]] += 1
        with s.D.fast(), s.D.voice.asking("fact", lambda i, x: bool(M.score(x, rows[i])["sure"])): rep = s.L.reply_many([f"Fact: {a}\nQuestion: {r['q']}" for a, r in zip(st, rows)], maxnew=16)
        aim = {}
        for c in cids:
            ct = collections.Counter(tuple(t) for r, x in zip(rows, rep) if r["cid"] == c for t in [M.own_words(s.L, x, r)] if t).most_common(1)
            aim[c] = list(ct[0][0]) if ct and ct[0][1] >= 3 else s.L.target_ids("A", s.by[c]["term"])
        return aim

    def look(s, cids, key):
        rows = s.judge(s.D.ask([s.item(c, q) for c in cids for q in s.R["words"][c][key]]))
        if key == "fit": s.B.heard(rows)
        return rows

    def tiny(s, rows, choose=(), hold=(), kind="tiny edit", names="", ids=None, k="lesson", why=None, parent=None, after=None, skip=(), firm=None, small=False):
        """One tiny edit for these questions. Afterwards s.wrong holds the ones still not right, as the model answers them by itself.
        `small`: for a detail beside a right answer. A small push and a short clock, or none at all."""
        s.D.first()
        old = kind == "repair"; k = "old" if old else k; said = {n: s.D.heard.get(i) for n, i in enumerate(ids or ())} if old else {n: r for n, r in enumerate(rows) if "tokens" in r}; s.wrong = list(rows); s.now = []
        s.B.stage(5); s.say(f"{kind}: {names}"); s.B.fixing(rows, "adjusting an old answer that moved" if old else "fixing a missed answer with a tiny edit", k, said)
        s.B.event("try", ("Adjusting " if old else "Repair started on ") + (f"{len(rows)} questions about {names}" if len(rows) > 1 else names), q=rows[0]["q"]); cause = s.R.setdefault("cause", {})
        if old: why, parent = "old answer", cause.get(rows[0]["q"])
        plan = None if old else (s.R.get("plans") or {}).get(rows[0]["q"]); plan = plan if plan and list(plan["aim"]) == [t for t in rows[0]["tg"] if t not in s.L.stops] else None; said_ = s.L.tok.decode(rows[0]["tg"], skip_special_tokens=True).strip()
        ok = dict(text=said_, by=(plan or {}).get("by") or "the answer key", why=(plan or {}).get("why") or "")
        if plan and rows[0].get("long") and rows[0].get("text"):   # the reviewer's ideal version beside the reply: the words it is really after
            was_, now_, lead = changed(rows[0]["text"], said_); ok["change"] = [was_[:120], now_[:120]] if lead and len(was_.split()) <= 12 and len(now_.split()) <= 12 and (was_ or now_) else None
        s.repair = rid = s.B.open(rows, why or ("new wording" if k == "new" else "exam" if rows[0]["q"] in s.sat() else "missed"), parent, k, after, ok); s.B.event("word", f"Right answer from {ok['by']}: {M.brief(said_)} Now it is made to stick", q=rows[0]["q"]); r = s.limited(kind, lambda: M.tiny_edit(s.D, rows, choose, hold, skip=skip, old=old, firm=firm, **(dict(sizes=SMALL) if small else {})), *([SMALL_TIME] if small else []))
        if r is None: s.B.missed(rows, k); s.B.close(rid, "not fixed"); return False
        s.grown = {h["block"] for h in r.get("history") or ()}
        if r["ok"]:
            s.B.event("trim", f"The smallest edit that holds: {r['weights']:,} weights in block {r['block']}"); s.B.trimmed(rows, k, r["weights"], r["block"], r.get("path")); s.D.tick("asking again with no help"); now = s.now = s.judge(s.D.ask(rows, how="again"), whole=bool(plan and plan.get("whole"))); s.B.heard(now, k); s.wrong = [x for x in now if not x["hit"]]; lost = [s.D.rows[i]["q"] for i in r.get("broke", ())]; cause.update({q: rid for q in lost})
            s.B.close(rid, "fixed" if not s.wrong else "part" if len(s.wrong) < len(rows) else "not fixed", now, weights=r["weights"], block=r["block"], broke=lost[:12])
            for i in r.get("broke", ()): s.B.event("broke", "This fix moved an old answer, so that one is adjusted next", q=s.D.rows[i]["q"])
        else: s.B.missed(rows, k); s.B.close(rid, "not fixed"); s.B.event("notfixed", f"No small edit worked for {names} this time, so nothing was changed", q=rows[0]["q"])
        s.step(kind, names=names, ok=r["ok"], block=r.get("block"), weights=r.get("weights", 0), fixed=len(rows) - len(s.wrong) if r["ok"] else 0, of=len(rows), broke=len(r.get("broke", ())), nudge=max(t["nudge"] for t in r["trial"]), unused=f"{r['new_wordings']}/{r['new_wordings_of']}" if r.get("new_wordings_of") else None, seconds=r["seconds"])
        t = r["trial"][0]; s.log(f"{kind} ({names}): " + (f"{r['right']} of {len(rows)} right with {r['weights']} weights in block {r['block']}, {r['seconds']} s" + (f"; {M.many(len(r['broke']))} to adjust next" if r["broke"] else "") if r["ok"] else f"not solved in {r['seconds']} s; best trial block {t['block']}, {t['right']} of {t['of']}") + f"; live nudge got {max(x['nudge'] for x in r['trial'])} of {len(rows)} right")
        if r["ok"] and not old: s.taught_n = getattr(s, "taught_n", 0) + 1
        if r["ok"] and not old: s.D.taught = [x for x in rows if x["q"] not in {y["q"] for y in s.wrong}][:6]   # held while what this edit changed is brought back
        s.D.out |= set(r.get("broke", ())); return r["ok"]

    def sat(s): return {q for e in s.R["exams"] for q in e["qs"]}

    @of_idea
    def fix(s, c, miss, choose, k="lesson", **o):
        """Missed wordings of one idea, six at a time. A group that won't go is split in two once. Each fix is saved as soon as it is found.
        Returns what is still missed."""
        aim = None if s.long else s.target([c])[c]; cut = lambda m: [(m[a:a + 6], 0) for a in range(0, len(m), 6)]; line = cut(miss); stuck = []
        while line:
            part, deep = line.pop(0); done = s.tiny([M.row_of(s.L, r, aim or s.said_or_aim(c, r)) for r in part], choose, names=s.by[c]["term"], k=k, **o); left = [r for r in s.wrong if not r.get("open")]; stuck += [r for r in s.wrong if r.get("open")]   # one not graded yet waits, and is not repaired again
            if done:
                s.checkpoint()
                if line:   # one edit often brings others right with it, so the rest are asked again before anything else is edited
                    rest = s.judge(s.D.ask([r for g, _ in line for r in g], how="again")); s.B.heard(rest, k); n = {r["q"] for r in rest if r["hit"]}
                    if n: s.B.event("fixed", f"That edit also put {len(n)} more right, so {'it needs' if len(n) == 1 else 'they need'} no repair of {'its' if len(n) == 1 else 'their'} own"); s.checkpoint()
                    line = [(g, d) for g, d in (([r for r in g if r["q"] not in n], d) for g, d in line) if g]
            if left and not deep and len(part) > 1: h = (len(left) + 1) // 2; line = [(g, 1) for g in (left[:h], left[h:]) if g] + line
            else: stuck += left
        return stuck

    @of_idea
    def easier(s, c, stuck):
        """Stuck: learn a plainer question about the same idea first, then try the hard one again. Once for each idea."""
        T = s.ag["teacher"]; x = s.by[c]
        if c in s.R.setdefault("eased", {}) or not T.available or T.counter.limit - T.counter.used <= SPARE: return stuck
        s.say(f"an easier question about {x['term']}"); s.B.event("try", f"Stuck on {x['term']}, so it gets easier questions first", q=stuck[0]["q"])
        try: out = T.call(dict(ideas=[dict(id=c, term=x["term"], accepted=x["forms"], look_alikes=x["rivals"], statements=x["statements"], already=[r["q"] for r in stuck[:6]])], ask="Write 4 ordinary questions that are much easier than the ones in already. 0 matching, 0 checking.", reading_level="second grade"), A.WORDS, kind="Shorter questions")
        except A.R.RoleError as e: s.log(f"no easier questions: {e}"); return stuck
        qs = [q for i in out["ideas"] if i["id"] == c for q in i["ordinary"] if isinstance(q, str) and 8 < len(q) < 300 and not s.gives(q, x["forms"])][:4]; s.R["eased"][c] = qs; s.save()
        if not qs: return stuck
        up = s.repair; easy = s.judge(s.D.ask([s.item(c, q) for q in qs])); s.B.heard(easy); miss = [r for r in easy if not r["hit"] and not r.get("open")]
        if miss: s.fix(c, miss, [], why="simpler step", parent=up)
        return s.fix(c, stuck, [], after=up)

    def kept(s, r):
        i = next((i for i in s.D.guarded if s.D.rows[i]["q"] == r["q"]), None); return r["hit"] if i is None else s.D.held(i, r)

    def held(s): s.B.old(len(s.D.guarded) - len(s.D.out), len(s.D.guarded))

    def recheck(s):
        """Which protected answers are wrong now. The leads are those of the weights on the desk, so only the ones that lost are asked again."""
        look = [i for i in s.D.guarded if s.D.now[i] <= 0]; bad = set(s.D._really(look))
        for i in look:   # still right, in other words than before: those words get read too
            if i not in bad and not M.score(s.D.heard[i], s.D.rows[i])["exact"]: s.wait(dict(s.D.rows[i], text=s.D.heard[i]["text"], stop=s.D.heard[i]["stop"], tokens=s.D.heard[i]["tokens"]))
        return bad

    def pull(s, i, firm=None):
        """One broken old answer: a quarter, half, then all the way back to its own last right state, at its first wrong word."""
        r = s.D.rows[i]; said = s.D.heard.get(i); s.B.stage(5); s.say(f"repair: {r['term']}"); s.B.fixing([r], "adjusting an old answer that moved", "old", {0: said} if said else {})
        rid = s.B.open([r], "old answer", s.R.setdefault("cause", {}).get(r["q"]), "old"); x = s.limited("repair", lambda: M.pull_back(s.D, i, firm=firm))
        if not x or not x["ok"]: s.B.missed([r], "old"); s.B.drop(rid); return False
        s.repair = rid; s.B.trimmed([r], "old", x["weights"], x["block"]); s.B.event("trim", f"Pulled {int(x['part'] * 100)}% of the way back with {x['weights']:,} weights in block {x['block']}", q=r["q"])
        now = s.judge(s.D.ask([r], how="again")); s.B.heard(now, "old"); s.B.close(rid, "fixed" if now[0]["hit"] else "not fixed", now, weights=x["weights"], block=x["block"]); s.log(f"pulled back ({r['term']}): {int(x['part'] * 100)}% with {x['weights']} weights in block {x['block']}, {x['seconds']} s")
        s.step("repair", names=r["term"], ok=True, block=x["block"], weights=x["weights"], fixed=1, of=1, broke=len(x.get("broke") or ()), seconds=x["seconds"]); s.next_up(rid, x); s.checkpoint(); return True

    def reviewed(s, r, text):
        """What the reviewer said of this reply to this question: why it needs changing, and the kindest way to take it. The page shows both beside the repair."""
        k = M.vkey(dict(r, text=text)); return tuple(s.R.get(x, {}).get(k) or None for x in ("whys", "kindest"))

    def meant(s):
        """An old answer in other words may still be a right one, and that is worth as much as knowing a question in other words. So changed ones, short
        and long, are read, all in one call, before any of them counts as moved. One that was cut off is heard to its end first."""
        D = s.D; cut = [i for i in sorted(D.out) if (h := D.heard.get(i)) and not h["stop"] and clean(h["text"])]
        if cut:
            for i, r in zip(cut, D.ask([D.rows[i] for i in cut], how="old")): D.heard[i] = r
        rows = {i: dict(D.rows[i], text=h["text"], stop=h["stop"], tokens=h["tokens"], exact=False) for i in sorted(D.out) for h in [D.heard.get(i)] if h}
        for r in rows.values(): s.by_sheet(r)
        if any(s.unsure(r) for r in rows.values()) and s.calls() > SPARE: s.say("the reviewer reads old answers that came out in other words"); s.read(list(rows.values()), fix=False)
        D.out -= {i for i in rows if D.held(i, D.heard[i])}

    def adjust(s, part, clock=None, name="", firm=None):
        """What the last edit moved is the next place to adjust: the fewest weights that do it, from 8 up, with the new answers held in the same solve."""
        D = s.D; rows = [D.rows[i] for i in part]; q = rows[0]["q"]; said = {n: D.heard.get(i) for n, i in enumerate(part)}; s.B.stage(5); s.say(f"adjusting: {', '.join(r['term'] for r in rows[:4])}")
        s.B.fixing(rows, "adjusting an old answer that moved", "old", {n: h for n, h in said.items() if h}); up = s.R.setdefault("cause", {}).get(q); rid = s.B.open(rows, "old answer", up, "old")
        x = s.limited("repair", lambda: M.adjust(D, part, s.beside(part), clock=clock, name=name, firm=firm))
        if not x or not x["ok"]: s.B.missed(rows, "old"); s.B.drop(rid); return False
        s.repair = rid; n = len(rows); s.B.trimmed(rows, "old", x["weights"], x["block"]); s.B.event("trim", f"{M.many(n)} moved, adjusted with {x['weights']:,} weights in block {x['block']}", q=q)
        now = s.judge(D.ask(rows, how="again")); s.B.heard(now, "old"); right = sum(bool(y["hit"]) for y in now); s.B.close(rid, "fixed" if right == n else "part" if right else "not fixed", now, weights=x["weights"], block=x["block"]); s.B.adjusted(up, n, x["weights"]); s.next_up(rid, x)
        s.log(f"adjusted ({', '.join(r['term'] for r in rows[:4])}): {right} of {n} with {x['weights']} weights in block {x['block']}, {x['seconds']} s"); s.step("repair", names=rows[0]["term"], ok=True, block=x["block"], weights=x["weights"], fixed=right, of=n, broke=len(x.get("broke") or ()), seconds=x["seconds"]); s.checkpoint(); return True

    def one_shot(s, part, firm, small=False):
        """Old answers that moved, each brought back by one push along its own way back, then one check for all of them. What does not come back takes the longer way.
        small: a small push at only the first word where it left its own right answer, in the block the map ranks first for that word."""
        D = s.D; rows = [D.rows[i] for i in part]; said = {n: D.heard.get(i) for n, i in enumerate(part)}; s.B.stage(5); how = "a small push at the first wrong word" if small else "one push"; s.say(f"{how}: {', '.join(r['term'] for r in rows[:4])}")
        s.B.fixing(rows, "bringing back an old answer that moved", "old", {n: h for n, h in said.items() if h}); up = s.R.setdefault("cause", {}).get(rows[0]["q"]); rid = s.B.open(rows, "old answer", up, "old")
        x = s.limited("repair", lambda: NU.back(D, part, s.beside(part), firm, lambda b, size, words: D.tick(f"a small push at the first wrong word: trying {size} weights in block {b}")) if small else OS.back(D, part, s.beside(part), firm))
        if not x or not x["ok"]: s.B.missed(rows, "old"); s.B.drop(rid); s.log(f"{how} ({', '.join(r['term'] for r in rows[:4])}): not back, {x and x['seconds']} s ({'; '.join(x.get('why') or ['no push landed']) if x else 'out of time'})"); return False
        s.repair = rid; mine = [i for i in part if i in x["fixed"]]; b = x["blocks"][-1]; s.B.trimmed(rows, "old", x["weights"], b); s.B.event("trim", f"{len(mine)} of {len(part)} moved back with {x['weights']:,} weights in {how}, block {b}", q=rows[0]["q"])
        now = s.judge(D.ask(rows, how="again")); s.B.heard(now, "old"); right = sum(bool(y["hit"]) for y in now); s.B.close(rid, "fixed" if right == len(part) else "part" if right else "not fixed", now, weights=x["weights"], block=b); s.B.adjusted(up, right, x["weights"]); s.next_up(rid, x)
        s.log(f"{how} ({', '.join(r['term'] for r in rows[:4])}): {right} of {len(part)} back with {x['weights']} weights in block {b}, {x['seconds']} s with {x.get('checking', 0)} s of it the check of all {len(D.guarded)}, {len(x['broke'])} others moved{' (first: ' + '; '.join(x['why']) + ')' if x.get('why') else ''}")
        s.step("repair", names=rows[0]["term"], ok=True, block=b, weights=x["weights"], fixed=right, of=len(part), broke=len(x["broke"]), seconds=x["seconds"]); s.checkpoint(); return True

    def next_up(s, rid, x):
        """The few others a small adjustment moved: they come next, in a box under it."""
        for i in x.get("broke") or (): s.R["cause"][s.D.rows[i]["q"]] = rid; s.B.event("broke", "This small edit moved another old answer, so that one is adjusted next", q=s.D.rows[i]["q"])

    def beside(s, part):
        """The new answers held while an old one is adjusted: what the last edit taught, never the ones being adjusted."""
        D = s.D; return [r for r in list(getattr(D, "taught", ())) + s.just_taught()[:8] if all(r is not D.rows[i] and r["q"] != D.rows[i]["q"] for i in part)][:12]

    def mend(s, limit=6, quick=False):
        """Old answers that moved are adjusted next, together, with the fewest weights that do it. One that needs more is pulled toward its own last right
        state, and what is left gets one joint edit of any size, then one each. An edit that brings one back may move a few others: those come next. No try is made twice.
        One that used up a whole try's time by itself waits for the next round: the next way of adjusting it would mostly spend the same minutes again."""
        D = s.D; D.out = s.recheck(); s.meant(); s.moved = False; flat = 0; solo = False; shot, nudged = set(), set()   # one push each, and never a second one here
        if getattr(s, "firm_at", None) != getattr(s, "taught_n", 0): s.firm_at, s.firm, s.gave_up = getattr(s, "taught_n", 0), set(), set()   # a new answer was taught since: every old one may be adjusted again
        if s.timed_at != s.R["round"]: s.timed_at, s.timed_out, s.missed = s.R["round"], set(), collections.Counter()
        def spend(i):
            """Its try ran out of time with nothing to show for it, so it waits. The others go on."""
            if s.late and i in D.out: s.timed_out.add(i); s.late = False; s.B.event("notfixed", "This old answer used up its time, so it waits for the next round", q=D.rows[i]["q"]); s.log(f"{D.rows[i]['term']}: its try used up its time, so it waits for the next round: {D.rows[i]['q']}")
        def back(n0):
            """After an adjustment: which are still out. The ones that came back stay put from here on."""
            s.moved = True; D.out = s.recheck(); s.meant(); s.firm |= n0 - D.out
        def stay(part): new = {r["q"] for r in s.beside(part)}; return s.firm | {i for i in D.guarded if D.rows[i]["q"] in new}   # what an adjustment may not move: the new answer, and what came back already
        for k in range(12):   # an adjustment may move a few others, which come next. None comes back twice, so this ends by itself
            todo = D.out - s.gave_up - s.timed_out
            if not todo or flat >= (2 if quick else 3) or not quick and k >= 2 * limit: break
            fresh = [i for i in sorted(todo) if i not in shot and M.right_before(D, i) is not None and not D.rows[i].get("long")][:12] if s.cfg.get("shot", True) else []
            if fresh:
                shot |= set(fresh); n0 = set(D.out)
                if s.one_shot(fresh, stay(fresh)): back(n0)
                if not D.out - s.gave_up - s.timed_out: continue
                todo = D.out - s.gave_up - s.timed_out
            small = [i for i in sorted(todo) if i not in nudged][:6] if s.cfg.get("nudge", False) else []
            if small:   # it is known where it was right, so the first wrong word is known too: a small push there, in the block the map ranks first, before any bigger edit
                nudged |= set(small); n0 = set(D.out)
                if s.one_shot(small, stay(small), True): back(n0)
                if not D.out - s.gave_up - s.timed_out: continue
                todo = D.out - s.gave_up - s.timed_out
            n0 = set(D.out); first = sorted(todo)[:6]
            for m, part in enumerate([first] + ([[i] for i in first] if len(first) > 1 else [])):   # together first, for a short while, then each by itself
                name = f"adjusting {M.many(len(first))} together" if len(part) > 1 else f"adjusting old answer {max(m, 1)} of {len(first)}"
                if D.last is not None and not solo and all(i in D.out and i not in s.timed_out for i in part):
                    if s.adjust(part, GO if len(part) > 1 else None, name, stay(part)): back(n0)   # one that says it in other words now may be right as it is
                    elif len(part) == 1: spend(part[0])
            for i in first:
                if i in D.out and i not in s.timed_out and D.last is not None and not solo:
                    if s.pull(i, stay([i])): back(n0)
                    else: spend(i)
            part = [i for i in first if i in D.out and i not in s.timed_out][:1 if solo else 6]
            if part:
                if s.tiny([D.rows[i] for i in part], hold=s.beside(part), kind="repair", names=", ".join(D.rows[i]["term"] for i in part[:4]), ids=part, firm=stay(part)): back(n0); s.checkpoint(); solo = False   # saved as soon as it is back
                elif len(part) > 1: solo = True   # together it didn't go, so next each gets its own
                elif len(part) == 1: spend(part[0])
                if len(part) == 1 and part[0] in D.out:
                    s.missed[part[0]] += 1
                    if s.missed[part[0]] >= TRIES: s.timed_out.add(part[0])   # two rounds of tries and still out: shorter questions of its idea come before any other try (`step_down`)
                    s.gave_up.add(part[0])   # the same try again would end the same way. It waits for another right answer or the next lesson step
            flat = 0 if n0 - D.out or solo else flat + 1
        D.was_right = {i: x for i, x in getattr(D, "was_right", {}).items() if i in D.out}
        if D.out: s.log(f"{M.many(len(D.out))} still to adjust after this repair, carried over and named on the page: " + ", ".join(D.rows[i]["term"] for i in sorted(D.out)[:6]))
        s.tally()

    def just_taught(s):
        """What the last edit taught, the questions it was made for first: a repair of an old answer must not take those away again."""
        mine = getattr(s, "made", ()); return sorted(getattr(s.D, "recent", ()), key=lambda r: r["q"] not in mine)

    def tally(s):
        s.held(); s.R["carried"] = [s.D.rows[i]["q"] for i in sorted(s.D.out)]; s.R["held"] = len(s.D.guarded) - len(s.D.out); s.R["protected"] = len(s.D.guarded)
        D, V = s.D, s.R["verdicts"]; N = s.R.setdefault("new_words", {})   # old answers now said in other words that were read and are right
        for i in D.guarded:
            h, r = D.heard.get(i), D.rows[i]
            if not h: continue
            was = s.L.tok.decode(r["tokens"], skip_special_tokens=True).strip()
            if i not in D.out and h["stop"] and V.get(M.vkey(dict(r, text=h["text"]))) is True and M.reworded(h["text"], was, r): N[r["q"]] = dict(was=was[:300], now=h["text"].strip()[:300])
            else: N.pop(r["q"], None)
        if s.R.get("was_out"): s.R["was_out"] = [q for q in s.R["was_out"] if q in s.R["carried"]]   # once it is back, losing it again is this subject's own
        ev = [i for i in s.D.guarded if s.D.rows[i]["cid"] == "everyday"]; s.R["everyday"] = [len([i for i in ev if i not in s.D.out]), len(ev)]

    def second_look(s, got, rows):
        """The finished file gave some old answers in words nobody has read. They are read before they count: right ones count, and are named as said in
        new words; what nobody could read is "not graded yet", never wrong."""
        by = {r["q"]: r for r in rows}; look = {x["q"]: dict(by[x["q"]], text=x["text"], stop=x["stop"], tokens=[], exact=False) for x in got["wrong"] if x["q"] in by and x.get("stop") and clean(x.get("text") or "")}
        for r in look.values(): s.by_sheet(r)
        if any(s.unsure(r) for r in look.values()): s.read(list(look.values()), fix=False)
        said = {q: s.R["verdicts"].get(M.vkey(r)) for q, r in look.items()}; ok = [x for x in got["wrong"] if said.get(x["q"]) is True]; un = [x for x in got["wrong"] if x["q"] in look and said[x["q"]] is None]
        return dict(got, right=got["right"] + len(ok), wrong=[x for x in got["wrong"] if x not in ok and x not in un], unread=un, new=(got.get("new") or []) + [dict(q=x["q"], was=x.get("was", ""), said=x["said"]) for x in ok])

    def said_or_aim(s, c, r):
        """In a long lesson every question has its own answer: what it already said right, or its corrected reply."""
        return r["tokens"] if r.get("hit") and r.get("tokens") else s.aims(c, dict(r, tokens=r.get("tokens") or [], text=r.get("text") or ""))

    @of_idea
    def lesson(s, ids, seen):
        """2 to 4 related ideas taught in one edit, then every question again, then the old answers it changed."""
        s.D.first()
        names = [s.by[c]["term"] for c in ids]; s.B.stage(4); s.say("family lesson: " + ", ".join(names)); aim = {} if s.long else s.target(ids); told = {x["q"]: x for x in seen}; to = lambda c, q: aim[c] if c in aim else s.said_or_aim(c, told.get(q) or s.item(c, q))
        s.B.event("try", "Teaching " + ", ".join(names) + " together"); rows = [M.row_of(s.L, s.item(c, q), to(c, q)) for c in ids for q in s.R["words"][c]["fit"]]; choose = [] if s.long else [s.item(c, q) for c in ids for q in s.R["words"][c]["choose"]]   # an explanation can only be marked by a reader, so none is asked at every size
        miss = [x for x in rows if not told.get(x["q"], {}).get("hit")]; s.B.fixing(miss, "teaching " + ", ".join(names) + " together", replies={n: told[x["q"]] for n, x in enumerate(miss) if x["q"] in told})
        rid = s.B.open(miss or rows, "lesson"); last = [s.D.rows[i] for i in sorted(s.D.out)][:12]; n0 = len(rows)   # what an earlier lesson broke is a target in this one, each with its own push
        full = rows + last; r = s.limited("family lesson", lambda: M.family_lesson(s.D, full, list(range(len(full))) if s.long else [ids.index(x["cid"]) if n < n0 else len(ids) + n - n0 for n, x in enumerate(full)], [x["term"] for x in full] if s.long else names + [x["term"] for x in last], choose, full=2 * s.cfg["family_weights"], small=s.cfg["family_weights"], was=n0 - len(miss), taught=n0, **(dict(own=True) if s.long else {})), TOGETHER)
        if r is None or not r["ok"]: s.B.missed(miss); s.B.close(rid, "not fixed")
        if r is None: return
        s.B.event("trim" if r["ok"] else "notfixed", f"Lesson written with {r['weights']:,} weights in blocks {', '.join(map(str, r['blocks']))}. New wordings right: {r['new_wordings']} of {len(choose)}" if r["ok"] else "The lesson was not kept: " + r.get("why", "not solved")); r.pop("before", None)
        s.step("family lesson", names=", ".join(names), ok=r["ok"], block=r.get("blocks"), weights=r.get("weights", 0), fixed=r.get("taught_right", 0), of=len(rows), unused=f"{r.get('new_wordings', 0)}/{len(choose)}", broke=len(r.get("broke", [])), seconds=r["seconds"])
        s.log(f"family lesson ({', '.join(names)}): " + (f"{r['taught_right']} of {len(rows)} taught wordings and {r['new_wordings']} of {len(choose)} unused ones right with {r['weights']} weights in blocks {r['blocks']}; {M.many(len(r['broke']))} to repair; {r['seconds']} s" if r["ok"] else r.get("why", "not solved")))
        s.say("asking every question again"); lost = [s.D.rows[i]["q"] for i in r.get("broke", ())]; s.R.setdefault("cause", {}).update({q: rid for q in lost}); s.D.out |= set(r.get("broke", ())); fit = s.look(ids, "fit")
        if r["ok"]: s.B.close(rid, "fixed" if all(x["hit"] for x in fit) else "part", fit, weights=r["weights"], block=r["blocks"], broke=lost[:12])
        s.hold([x for x in fit + s.look(ids, "choose") if x["hit"]]); s.tally(); s.checkpoint()   # saved at once, with whatever it broke on the list
        s.say("repairing old answers"); s.mend(); s.checkpoint()

    def teach(s, cids):
        s.story_time(cids)
        if s.way == "one": return s.one_by_one(cids)
        s.B.stage(3); seen = s.look(cids, "fit"); right = collections.Counter(r["cid"] for r in seen if r["hit"]); size = {c: len(s.R["words"][c]["fit"]) for c in cids}
        if s.R["old_score"] is None: s.R["old_score"] = f"{sum(right.values())}/{len(seen)}"; s.R["first"] = [[r["cid"], r["q"]] for r in seen]; s.save()
        s.log(f"round {s.R['round']}: before teaching, " + ", ".join(f"{s.by[c]['term']} {right[c]}/{size[c]}" for c in cids)); s.D.tick("measuring how firmly it holds each old answer"); s.hold([r for r in seen if r["hit"]]); s.held()
        new = [s.by[c] for c in cids if right[c] < .75 * size[c]]
        for g in s.group(new): s.lesson([c["id"] for c in g], seen)
        for c in s.each(cids):   # what is still missed gets the tiny edit, a few wordings at a time
            miss = [r for r in s.look([c], "fit") if not r["hit"] and not r.get("open")]; old = bool(miss)
            if miss:
                stuck = s.fix(c, miss, [s.item(c, q) for q in s.R["words"][c]["choose"]])
                if stuck: stuck = s.easier(c, stuck)
            s.say(f"new wordings of {s.by[c]['term']}"); new = s.look([c], "choose"); s.B.event("approved" if all(x["hit"] for x in new) else "repair", f"On {len(new)} wordings of {s.by[c]['term']} it was never taught, it got {sum(x['hit'] for x in new)} right"); s.B.heard(new, "new"); miss = [x for x in new if not x["hit"] and not x.get("open")]; s.R.setdefault("unseen", {})[c] = [sum(x["hit"] for x in new), len(new)]
            if miss: s.fix(c, miss, [], "new")   # learned the sentence, not yet the idea: these join the repair
            if not old and not miss: s.save(); continue
            s.hold([x for x in s.look([c], "fit") + s.look([c], "choose") if x["hit"]]); s.say("repairing old answers"); s.mend(); s.checkpoint()

    def sitting(s, rows, old, proof=False):
        """The exam in its own process. When that breaks off nobody has seen an answer, so the questions go back and Resume gives the very same exam.
        With the setting exam_in_ram it is sat on the weights in memory, and `proof` is the saved file sitting it once more in a clean process."""
        try: return s.reload(rows + old, len(rows), proof=True) if proof else s.in_ram(rows, old) if s.cfg.get("exam_in_ram") else s.reload(rows + old, len(rows))
        except BaseException:
            s.R["exams"].pop(); bank = RU.read_json(s.vault, {}) or {}
            for r in reversed(rows): bank[r["cid"]] = [r["q"]] + [q for q in bank.get(r["cid"]) or [] if q != r["q"]]
            RU.write_json(s.vault, bank); s.save(); raise

    def reload(s, rows, exam=0, proof=False):
        """A new process loads the original model, puts the saved blocks in and answers with nothing else helping it.
        `proof`: it answers for the saved weights only (the exam and every protected answer), to be compared with what memory said."""
        s.say("reloading the saved weights in a clean process"); a, b = os.path.join(s.dir, "reload-in.json"), os.path.join(s.dir, "reload-out.json"); w = os.path.join(s.dir, "reload-words.json"); RU.write_json(a, dict(rows=rows, exam=exam, book=s.open_book(rows[:exam]) if exam else None, probe=PROBE if s.cfg.get("general", True) else [], **(dict(proof=True) if proof else {}))); V = s.D.voice; off, at = V.n, None
        s.D.near = None; cpu.give_back()   # the clean process loads the model once more
        p = subprocess.Popen([sys.executable, "-m", "art_server.duet_trainer_v11.cold", s.L.folder, os.path.join(s.run, s.R["state"]) if s.R["state"] else "-", a, b, str(cpu.threads(s.cfg["threads"])), w], stdout=subprocess.DEVNULL, stderr=open(os.path.join(s.dir, "reload.err"), "w"))
        try:
            while p.poll() is None:
                time.sleep(.3); now = V.relay(w, off); s.D.tick()
                if now and now != at and s.way == "one": at = now; s.B.sat(*now); s.status(phase=f"exam question {now[0]} of {now[1]}")
        except Late: p.kill(); raise Late(f"The reload check took longer than {s.cfg['step_minutes']} minutes. What it learned is saved: press Resume and it gets more time.") from None
        except BaseException: p.kill(); raise
        if p.returncode: raise RuntimeError("The saved weights could not be reloaded for the check.")
        V.relay(w, off); d = RU.read_json(b)
        if proof: return d["rows"], d["before"]   # what the untouched model said was heard in memory, and stays
        s.R["reason"] = d["probe"] if s.cfg.get("general", True) else None; s.book = d.get("book") or []; return d["rows"], d["before"]

    # ---------- the setting exam_in_ram: the exam on the weights in memory, and the clean reload as its proof ----------
    @timed(IN_RAM)
    def in_ram(s, rows, old, phase="sitting the exam in memory, with no help"):
        """The exam on the weights as they are in memory, by the very lines the clean process runs (cold.sit): full precision, nothing helping,
        one question at a time. The weights were saved just before, and they are the saved ones bit for bit, because every edit is rounded to the
        number type they are stored in. The untouched model answers first, as in the clean process: for that the blocks this lesson changed are set
        back to the model it started from and then put on the desk again exactly as they were. Nothing is edited and nothing is undone. The
        protected answers are not asked again one by one: the desk has read each of them on these weights, so one whose lead holds is given as it
        stands, and only the others are spoken."""
        from . import cold
        D, L, V = s.D, s.L, s.D.voice; s.say(phase); D.near = None
        mine = {b: L.dp(b).weight.detach().clone() for b in sorted(set(D.family) | set(D.trial)) if not torch.equal(L.dp(b).weight.detach(), D.base[b].to(L.dp(b).weight.dtype))} if rows else {}
        def taught():
            for b, w in mine.items(): L.dp(b).weight.data.copy_(w)
            return sorted(mine)
        d = dict(rows=rows + old, exam=len(rows), book=s.open_book(rows) if rows else None, probe=PROBE if rows and s.cfg.get("general", True) else [], **({} if rows else dict(proof=True)))   # no exam: only the protected answers, nothing for the untouched model
        try:
            for b in mine: L.dp(b).weight.data.copy_(D.base[b])   # the model the lesson started from, for its own answers only
            with M.as_clean(L), D.fast(False): out = cold.sit(L, V, d, taught, s.known_old, (lambda n, of: (s.B.sat(n, of), s.status(phase=f"exam question {n} of {of}"))) if s.way == "one" else None)
        finally: taught(); V.d.pop("sit", None)   # whatever happens, the lesson's own weights are on the desk again
        if rows: s.R["reason"] = out["probe"] if s.cfg.get("general", True) else None; s.book = out.get("book") or []
        return out["rows"], out["before"]

    def known_old(s, rows):
        """What the desk already knows of these protected answers, by their place in the list: the words of every one whose lead holds on the
        weights as they are. One that was not read since an edit was kept, or whose lead is gone, is left out and gets spoken."""
        D, L = s.D, s.L; at = {D.rows[i]["q"]: i for i in D.guarded}; stale = set(); out = {}   # here every protected answer is read again after each edit that is kept, so none is behind
        for n, x in enumerate(rows):
            i = at.get(x["q"])
            if i is None or i in stale or not D.now[i] > 0: continue
            t = [int(t) for t in D.rows[i]["tg"] if t not in L.stops]
            if t: out[n] = dict(text=L.tok.decode(t, skip_special_tokens=True), stop=True, tokens=t)
        return out

    def sig(s):
        """A short mark of every block's weights as they are, to tell whether anything was edited since a clean reload proved them."""
        mark = lambda b: (lambda w: [int(b), float(w.sum()), float(w.abs().sum())])(s.L.dp(b).weight.detach().double()); return [mark(b) for b in range(s.L.nb)]   # every block, since the little stories may edit one that no repair would pick

    def differ(s, ram, file, n):
        """Where the saved file, in a clean process, answers otherwise than memory did. The first n are exam questions, the rest protected answers."""
        same = lambda x, y: bool(x["stop"]) == bool(y["stop"]) and [int(t) for t in x["tokens"]] == [int(t) for t in y["tokens"]]
        out = [dict(q=x["q"], part="exam" if i < n else "old", memory=x["text"].strip()[:200], file=y["text"].strip()[:200]) for i, (x, y) in enumerate(zip(ram, file)) if not same(x, y)]
        return out + ([dict(q="", part="count", memory=f"{len(ram)} answers", file=f"{len(file)} answers")] if len(ram) != len(file) else [])

    def loud(s, where, diff):
        """Memory and the saved file disagree. It is said in the log, on the page and in the record, and the file's answers are the ones that count."""
        n = len(diff); text = f"MEMORY AND THE SAVED FILE DISAGREE at {where}: the clean reload answered {n} question{'' if n == 1 else 's'} differently from memory. The clean reload's answers are the ones that count"
        s.log("WARNING: " + text + ". " + " | ".join(f"[{x['part']}] {x['q'][:80]} -> memory: {x['memory'][:60]!r}, file: {x['file'][:60]!r}" for x in diff[:6]))
        s.B.event("stage", text, items=[dict(q=x["q"], why=f"memory: {x['memory'][:80]} / file: {x['file'][:80]}") for x in diff[:12]])
        s.R.setdefault("ram_mismatch", []).append(dict(at=where, n=n, differ=diff[:40], when=time.strftime("%H:%M:%S"))); s.save()

    def proof(s, E, rows, old, back, ex):
        """An exam sat in memory that reaches the pass mark is sat once more by the saved file in a clean process, protected answers and all, before
        it counts. None when it does not reach the mark (its misses go to repair either way), or when the file answers word for word as memory
        did. Otherwise that is said loudly and the file's answers are returned: they are judged again, and they are the ones that count."""
        n = len(rows); bar = SE.reach(n, min(90, s.cfg.get("finish", 100)))   # the same rule as the pass itself, further down
        why = "too few questions for a full exam" if n < EXAM_LEAST else "an answer could not be graded" if any(r.get("open") for r in ex[:n]) else "below the pass mark" if sum(bool(r["hit"]) for r in ex[:n]) < bar else "a protected answer has moved, so it is no pass yet" if any(not s.kept(r) and r["q"] not in s.R["was_out"] for r in back[n:]) else None
        if why: E["sat"]["why"] = why; return None
        t0 = time.time(); file, _ = timed(PROOF)(s.sitting)(rows, old, True); diff = s.differ(back, file, n); s.R["proved"] = s.sig()
        E["sat"]["proof"] = dict(seconds=round(time.time() - t0, 1), same=not diff, differ=diff[:40]); s.save()
        if not diff: s.log(f"exam {len(s.R['exams'])} reached the pass mark in memory, and the clean reload of the saved weights gave the same {n} exam answers and the same {len(old)} protected answers, word for word, {E['sat']['proof']['seconds']} s"); return None
        s.loud(f"exam {len(s.R['exams'])}", diff); return file

    def proof_at_end(s):
        """The very end of a lesson with the setting exam_in_ram: the last saved weights are loaded by a clean process and asked every protected
        answer, the lesson's own and every exam question it has right among them. Not again when the last clean reload proved these very weights.
        An answer the file does not give joins the ones to adjust, by name, and that is saved: the file's answers count."""
        R_, D = s.R, s.D; old = [{k: r[k] for k in KEEP if k in r} for r in D.rows if not r["quiet"]]
        if not old or not R_.get("state"): return
        if R_.get("proved") == s.sig(): R_["end_proof"] = dict(ran=False, why="the last clean reload proved these very weights"); s.log("the end of the lesson: the last clean reload proved these very weights, so they are not reloaded again"); return
        t0 = time.time()
        try: ram, _ = s.in_ram([], old, "the end of the lesson: what memory answers"); file, _ = timed(PROOF)(s.reload)(old, proof=True)
        except Stop: R_["end_proof"] = dict(ran=False, failed="stopped before it was done"); s.save(); raise
        except Exception as e: R_["end_proof"] = dict(ran=False, failed=f"{type(e).__name__}: {e}"[:300]); s.log(f"WARNING: THE CLEAN RELOAD AT THE END OF THE LESSON COULD NOT BE RUN ({R_['end_proof']['failed']}). What it learned is saved, and the finished file is still asked every old answer"); return
        diff = s.differ(ram, file, 0); s.read([dict(r, exact=False) for r in file if not s.kept(r) and s.unsure(dict(r, exact=False))], fix=False); lost = [r for r in file if not s.kept(r)]; gone = {r["q"] for r in lost}; new = {i for i in D.guarded if D.rows[i]["q"] in gone} - set(D.out)   # other words are read before they count
        R_["end_proof"] = dict(ran=True, seconds=round(time.time() - t0, 1), asked=len(old), same=not diff, differ=diff[:40], held=len(old) - len(lost), newly_out=[D.rows[i]["q"] for i in sorted(new)])
        if diff: s.loud("the end of the lesson", diff)
        s.log(f"the end of the lesson, saved weights reloaded in a clean process: {len(old) - len(lost)}/{len(old)} protected answers right, {len(old) - len([x for x in diff if x['part'] == 'old'])} word for word as in memory, {R_['end_proof']['seconds']} s")
        if new:
            D.out |= new; s.tally(); s.checkpoint(); k = len(new)
            if R_["status"] == "passed": R_["more_to_do"] = True   # the pass stands, and there is something left to adjust
            R_["note"] = ((R_.get("note") or "") + f" At the very end the saved file, reloaded in a clean process, did not give {k} protected answer{'' if k == 1 else 's'} that memory gave. {'It is' if k == 1 else 'They are'} named on the page and {'is' if k == 1 else 'are'} adjusted when the lesson goes on.").strip()
        R_["proved"] = s.sig(); s.save()

    # ---------- the chapter ----------
    def run_all(s):
        R_ = s.R; s.failed, s.edits = {}, 0   # a new start may search again
        if "was_out" not in R_: R_["was_out"] = [s.D.rows[i]["q"] for i in sorted(s.D.out)] if s.n > 1 and R_["stage"] == "write" else []   # an old answer an earlier subject couldn't bring back is still worked on and counted, but doesn't hold this subject back
        if (R_["status"] == "open" or R_["status"] == "passed" and R_.get("more_to_do")) and s.cfg.get("more", 0) > R_.get("more", 0): mine = R_.get("left_out", R_["carried"]); R_.pop("last_pass", None); R_.pop("end", None); R_["was_out"] = [q for q in (s.D.rows[i]["q"] for i in sorted(s.D.out)) if q in R_["was_out"] or q not in mine]; R_.update(status="running", more=s.cfg["more"], note=None, holding=0, lost_was=None, more_to_do=False); s.save()   # Resume was pressed after a lesson that hadn't passed
        if R_["status"] in ("passed", "open"):
            if s.cfg.get("exam_in_ram") and (R_.get("end_proof") or {}).get("failed") == "stopped before it was done": s.proof_at_end(); R_["left_out"] = [s.D.rows[i]["q"] for i in sorted(s.D.out)]; s.save()   # the end proof a stop cut short is done now
            return R_
        s.changed()
        if s.cfg.get("more", 0) > R_.get("more", 0): R_["more"] = s.cfg["more"]; s.save()   # held with its calls used up: this press allowed more, and it counts once
        if R_["stage"] == "write":
            s.B.stage(2); s.write([c["id"] for c in s.C]); s.look_ahead([c["id"] for c in s.C]); R_["stage"] = "teach"; R_["todo"] = [c["id"] for c in s.C]; s.save()
        while True:
            s.switch_here()
            if R_["stage"] == "teach":
                if not R_.get("teaching"): R_["round"] += 1; R_["teaching"] = True   # carrying on after a stop stays in the same round
                R_["rounds_used"] = R_["round"]; s.save(); s.say("going to the first question")
                if R_.get("fresh"): s.write(R_["todo"], why="missed"); R_["fresh"] = False; s.save()
                for c in [c for c in R_["todo"] if (R_.get("too_hard") or {}).get(c)]: s.write([c], why="missed", only=len(R_["too_hard"][c])); s.save()   # a question that was too hard is not repaired: a simpler one takes its place
                if s.D.out: s.mend()
                s.teach(R_["todo"]); s.checkpoint()
                if s.way != "one": s.listed(R_["todo"]); s.again()
                R_["stage"] = "exam"; R_["teaching"] = False; s.save()
            sat = lambda: sum("hits" in e for e in R_["exams"]); open_ = s.gate(); open_ += [x for x in s.not_yet() if x["q"] not in {y["q"] for y in open_}]; few = R_.get("open_was"); R_["holding"] = 0 if few is None or len(open_) < few else R_.get("holding", 0); R_["open_was"] = len(open_) or None
            if open_ and R_["round"] < 3 * s.cfg["rounds"] and R_.get("holding", 0) < HOLD_LIMIT:   # a missed exam question must be right before a new exam
                R_["holding"] = R_.get("holding", 0) + 1; R_["todo"] = [c for c in dict.fromkeys(r["cid"] for r in open_) if c in s.by]; R_["stage"] = "teach"
                for r in open_:   # each of them is in the next pass itself, not only its idea
                    if r["cid"] in s.by and r["q"] in s.sat() | set(s.R["words"][r["cid"]].get("old", [])) and r["q"] not in s.R["words"][r["cid"]]["fit"]: s.R["words"][r["cid"]]["fit"].insert(0, r["q"])
                s.log(f"{len(open_)} answers still wrong, so no new exam yet"); s.B.event("stage", f"No new exam yet: {len(open_)} answer{'' if len(open_) == 1 else 's'} must be right first"); s.save(); continue
            if open_ and sat(): R_["status"] = "open"; R_["end"] = "stuck"; s.tally(); R_["note"] = f"{len(open_)} answer{'' if len(open_) == 1 else 's'} would not hold yet, so no new exam was given. They are listed on the page, and what it learned is saved. Resume works on them again."; s.save(); break
            if R_.pop("last_pass", None): R_["status"] = "open"; R_["end"] = "rounds"; e = R_["exams"][-1]; R_["note"] = f"The last exam got {e['score']} of {e['of']}. Every question it missed has been fixed since and is saved, but this lesson's {s.cfg['rounds']} rounds are used, so no new exam has checked them. Resume gives a new exam."; s.save(); break
            if s.unread_gate: R_["status"] = "open"; R_["end"] = "unread"; n = s.unread_gate; R_["note"] = f"{n} repaired exam answer{'' if n == 1 else 's'} could not be graded yet, because no helper answered or the calls are used up. So no new exam was given. What it learned is saved. Resume goes on from here."; s.save(); break
            if R_.get("closing"):   # the exam reached the mark this lesson finishes at, and what it missed is right again
                R_["closing"] = False; e = R_["exams"][-1]; n = e["of"] - e["score"]
                if s.switched(): R_["stage"], R_["teaching"], R_["fresh"], R_["todo"] = "teach", False, False, []; s.save(); s.switch_here(); continue
                k = len(e.get("aside") or {}); R_["status"], R_["more_to_do"], R_["closed"] = "passed", False, True; R_.pop("end", None); R_["note"] = f"It finished at {e['score']} of {e['of']}, because this lesson's finish mark is {R_['mark']}%. " + (f"{'The question it missed was' if n == 1 else f'The {n} questions it missed were'} fixed after that exam." if not k else f"Of the {n} it missed, {n - k} {'was' if n - k == 1 else 'were'} fixed after that exam and {k} {'was' if k == 1 else 'were'} too hard for this model."); s.save(); break
            if s.too_few_calls(): R_["status"] = "open"; R_["end"] = "calls"; R_["note"] = s.no_exam(); s.save(); break
            s.switch_here(); s.B.stage(6); rows = s.exam()
            if rows is None: R_["status"] = "open"; R_["note"] = s.no_exam(); break
            E = dict(qs=[r["q"] for r in rows], cids=[r["cid"] for r in rows], prints=[fingerprint(r["q"]) for r in rows]); R_["exams"].append(E); s.save()
            old = [{k: r[k] for k in KEEP if k in r} for i, r in enumerate(s.D.rows) if not r["quiet"]]; old_tokens = {r["q"]: r["tokens"] for r in old}; s.checkpoint()
            def read(back, was):
                now = [r for r in back[len(rows):] if s.kept(r) or s.unsure(r)]; longer = [r for r in now if not r["exact"] and clean(r["text"]) != clean(s.L.tok.decode(old_tokens[r["q"]], skip_special_tokens=True))]   # old answers in other words are read in the same call
                bk = [dict(x, q=r["q"]) for x, r in zip(getattr(s, "book", None) or [], rows) if not r.get("long")]; ex = s.judge(back[:len(rows)] + was + bk + longer, exam=True); R_["open_was"] = None
                if any(r.get("open") for r in ex[:2 * len(rows)]): ex = s.judge(ex, exam=True)   # asked once more, of whoever still answers
                return ex, bk
            ram = bool(s.cfg.get("exam_in_ram")); t0 = time.time(); back, was = s.sitting(rows, old)
            if ram: E["sat"] = dict(where="memory", seconds=round(time.time() - t0, 1), proof=None)
            ex, bk = read(back, was)
            if ram:   # one that reaches the pass mark is sat once more by the saved file in a clean process. If that answers differently, its answers count
                file = s.proof(E, rows, old, back, ex)
                if file: back = file; ex, bk = read(back, was)
            wait = sum(bool(r.get("open")) for r in ex[:len(rows)]); mine = {M.vkey(r) for r in ex[:len(rows)]}; asked = {r["q"] for r in rows}
            s.unread = [r for r in s.unread if r["q"] not in asked or not wait and M.vkey(r) in mine]   # what the untouched model said is never held against the taught one, and an exam with no score leaves nothing behind
            if wait:   # an answer nobody could read is not a miss, so this exam gets no score
                E["unread"] = [dict(q=r["q"], reply=r["text"].strip()[:300], open=bool(r.get("open"))) for r in ex[:len(rows)]]; R_["status"] = "open"; R_["end"] = "unread"; R_["note"] = f"{wait} of the {len(rows)} exam answers could not be graded, because no helper answered. So this exam has no score, and nothing counts as missed. What it learned is saved. Resume gives a new exam."; s.B.heard(ex[:len(rows)], "exam"); s.B.event("stage", f"{wait} exam answer{'' if wait == 1 else 's'} not graded yet, so there is no score"); s.save(); break
            wrongly = s.readall(10 ** 6); s.unsettled(wrongly); s.book = {r["q"]: r for r in ex[2 * len(rows):2 * len(rows) + len(bk)] if not r.get("open")}; ex, was = ex[:len(rows)], ex[len(rows):2 * len(rows)]; aside = s.set_aside(E, ex); s.B.heard(ex, "exam"); lost = [r for r in back[len(rows):] if not s.kept(r)]; s.unsettled([r for r in ex if r["q"] not in aside])
            mark = s.cfg.get("finish", 100); R_["mark"] = mark; bar, end = SE.reach(len(ex), min(90, mark)), SE.reach(len(ex), mark)   # what passes, and what finishes the lesson
            good = sum(r["hit"] for r in ex); left = sat() + 1 < s.cfg["rounds"]; blank = sum(bool(r.get("open")) for r in was); E.update(before=sum(r["hit"] for r in was), before_unread=blank, was=[r["text"] for r in was], score=good, of=len(ex), round=R_["round"], replies=[r["text"] for r in ex], hits=[bool(r["hit"]) for r in ex], old_kept=len(old) - len(lost), old_of=len(old)); E["own_words"] = sum(bool(r["hit"] and r.get("by_meaning")) for r in ex); R_["new_score"] = f"{good}/{len(ex)}" if len(ex) >= EXAM_LEAST or not R_.get("new_score") else R_["new_score"]; R_["holding"] = 0; R_["old_score"] = R_["old_score"] or f"{E['before']}/{len(ex)}"; s.B.event("stage", f"Before the lesson it got {E['before']} of these {len(ex)} exam questions right{f' ({blank} of its answers could not be graded)' if blank else ''}, now {good}." + (f" Everyday puzzles, never taught: {R_['reason'][0]} of {R_['reason'][2]} before, {R_['reason'][1]} now" if R_.get("reason") else ""))
            if s.mixed: K = {k: [r["hit"] for r in ex if bool(r.get("long")) == (k == "long")] for k in ("short", "long")}; E["by_kind"] = {k: [sum(v), len(v)] for k, v in K.items() if v}; len(E["by_kind"]) > 1 and s.B.event("stage", f"By name it got {sum(K['short'])} of {len(K['short'])} right, and explained {sum(K['long'])} of {len(K['long'])}")
            how = "saved weights reloaded in a clean process" if not ram else "sat in memory on the saved weights, then proved by a clean reload of them" if E["sat"]["proof"] else f"sat in memory on the saved weights (no clean reload: {E['sat'].get('why')})"
            s.log(f"sealed exam {len(R_['exams'])}, {how}, help off: {good}/{len(ex)}, and the untouched model got {E['before']}/{len(ex)}; protected answers right{'' if ram else ' after the reload'}: {len(old) - len(lost)}/{len(old)}; right in words that are not on the key: {E['own_words']}"); s.hold([r for r in ex if r["hit"]])
            gone = {r["q"] for r in lost}; s.D.out |= {i for i in s.D.guarded if s.D.rows[i]["q"] in gone}; s.tally(); R_["carried"] = sorted(gone); s.checkpoint(); lost = [r for r in lost if r["q"] not in R_["was_out"]]
            if good >= bar and not lost and not wrongly and len(ex) >= EXAM_LEAST:
                if not R_.get("passed"): R_["passed"] = dict(exam=len(R_["exams"]), score=good, of=len(ex), state=R_["state"]); s.save()   # this score stands, whatever comes after
                owed = [x["q"] for x in R_.get("review") or [] if x.get("cid") in s.by]
                if good == len(ex) and owed: R_["status"] = "open"; R_["end"] = "stuck"; R_["note"] = f"Every exam question was right, but {len(owed)} lesson question{' is' if len(owed) == 1 else 's are'} still open: {M.brief('; '.join(owed[:3]))}. Resume goes on with {'it' if len(owed) == 1 else 'them'}."; break   # it isn't finished while one of its own questions is wrong or not graded
                if good == len(ex) and s.switched(): R_["stage"], R_["teaching"], R_["fresh"], R_["todo"] = "teach", False, False, []; s.save(); s.switch_here()   # it passed, and the switch asks for more: the same lesson goes on with it
                if good == len(ex): R_["status"] = "passed"; R_["note"] = None; R_.pop("end", None); break
                closing = good >= end; n = len(ex) - good; closing and s.B.event("stage", f"Passed with {good} of {len(ex)}, which reaches the {mark}% this lesson finishes at. The {'one it' if n == 1 else f'{n} it'} missed get{'s' if n == 1 else ''} fixed now, and then it is done"); R_["closing"] = closing or R_.get("closing", False)
                closing or s.B.event("stage", f"Passed with {good} of {len(ex)}. " + (f"The {'one it' if len(ex) - good == 1 else f'{len(ex) - good} it'} missed get{'s' if len(ex) - good == 1 else ''} fixed now, and then comes a brand new exam" if left else f"The {'one it' if len(ex) - good == 1 else f'{len(ex) - good} it'} missed get{'s' if len(ex) - good == 1 else ''} fixed now, and then this lesson has used its exams"))
            if good >= bar and not lost and not wrongly and len(ex) < EXAM_LEAST: R_["status"] = "open"; R_["note"] = f"The exam after that had only {len(ex)} question{'' if len(ex) == 1 else 's'}, and it got {good} right. That is too few for a full exam, so the lesson ends here and the pass stands." if R_.get("passed") else f"It got {good} of {len(ex)}, but {len(ex)} questions are too few to call it passed: it takes at least {EXAM_LEAST}. Choose an exam writer, or allow more calls."; break
            if good >= bar and R_.get("lost_was") is not None and not wrongly and len(lost) >= R_["lost_was"]:   # one more pass didn't bring them back: say so and end, never go round again
                R_["status"] = "open"; R_["note"] = f"The exam passed, but {M.many(len(lost))} still missing after a second try. The learning so far is saved, and the questions are listed here."; break
            R_["lost_was"] = len(lost) or None if good >= bar else None
            bad = list(dict.fromkeys(r["cid"] for r in ex + wrongly if not r["hit"]))
            for r in ex:   # a sat exam is retired; its misses become lessons
                if not r["hit"] and s.way != "one" and r["q"] not in aside: W = s.R["words"][r["cid"]]; W["fit"] = [r["q"]] + W["fit"][-(WORDINGS - 1):]
            for c in bad:
                W = R_["words"][c]
                if s.way == "one": W["old"] = W.get("old", []) + W["fit"] + W["choose"]; W["fit"], W["choose"] = list(dict.fromkeys(r["q"] for r in ex + wrongly if r["cid"] == c and not r["hit"] and r["q"] not in aside)), []   # the missed ones first, then new wordings
                else: W["fit"] = W["fit"][:WORDINGS - 5]   # room for new wordings of the missed idea
            R_["todo"] = bad; R_["stage"] = "teach"; R_["fresh"] = bool(bad) and s.deep; s.save()   # new wordings of the missed ideas only in deep training
            if not left and not R_.get("closing"): R_["last_pass"] = True; s.save()   # the last exam's misses are still fixed before the lesson ends
            fixing = len(ex) - good - len(aside)
            if fixing > 0: s.B.event("repair", f"{fixing} missed exam question{'' if fixing == 1 else 's'} sent to repair." + (" A new exam comes after" if left and not R_.get("closing") else ""))
        if R_["status"] == "open" and R_.get("passed"):   # a pass is never taken back; what came after it is told as it is
            p = R_["passed"]; last = next((e for e in reversed(R_["exams"]) if "score" in e), None); low = last and last["score"] < SE.reach(last["of"], min(90, R_.get("mark", 100)))
            R_["status"], R_["more_to_do"] = "passed", True; R_["note"] = f"It passed exam {p['exam']} with {p['score']} of {p['of']}." + (f" A later exam came out lower, {last['score']} of {last['of']}." if low else "") + " " + (R_["note"] or "")
        if s.cfg.get("exam_in_ram"): s.proof_at_end()   # the last saved weights, asked once more in a clean process
        R_["left_out"] = [s.D.rows[i]["q"] for i in sorted(s.D.out)]; s.save(); s.log(f"chapter {s.n} {'passed' if R_['status'] == 'passed' else 'is still open'}: exam {R_['new_score']}, {R_.get('changed_weights', 0)} weights differ from the original model"); return R_

    def again(s):
        """The very first questions, asked once more: before and after on the same ones."""
        if not s.R.get("first"): return
        s.say("asking the same questions as at the start"); rows = s.judge(s.D.ask([s.item(c, q) for c, q in s.R["first"]], how="same")); s.R["same_score"] = f"{sum(r['hit'] for r in rows)}/{len(rows)}"; s.save()
        s.B.event("approved", f"The same questions as at the start: {s.R['old_score']} right before, {s.R['same_score']} now")

    unread_gate = 0   # answers of the last gate that nobody could read

    def gate(s):
        """What must be right before another exam: every missed exam question and every old answer. In deep training, one wording of its idea never used before as well."""
        if not any("hits" in e for e in s.R["exams"]): return []
        rows = s.retired(); new = []
        for c in dict.fromkeys([r["cid"] for r in rows] + [c for e in s.R["exams"] for q, c in zip(e["qs"], e["cids"]) if q in e.get("aside", {})]):
            W = s.R["words"][c]
            if W.get("spare") and s.deep: q = W["spare"].pop(0); W["old"] = W.get("old", []) + [q]; new.append(s.item(c, q))
        if new:
            s.say("a wording it has never seen, before a new exam"); new = s.judge(s.D.ask(new)); s.B.heard(new, "new")
            for r in new:
                if not r["hit"]: s.R["words"][r["cid"]]["fit"].insert(0, r["q"])
        s.D.out = s.recheck(); keep = s.exam_calls()   # reading here must leave enough for the exam itself
        if s.readall(keep) or any(r.get("open") for r in rows + new): rows, new = s.judge(rows, keep=keep) if rows else rows, s.judge(new, keep=keep) if new else new
        s.unsettled(rows + new); s.unread_gate = sum(bool(r.get("open")) for r in rows + new)
        return [r for r in rows + new if not r["hit"] and not r.get("open")] + [dict(s.D.rows[i], text=(s.D.heard.get(i) or {}).get("text", "")) for i in sorted(s.D.out) if s.D.rows[i]["q"] not in s.R.get("was_out", ())]

    def not_yet(s):
        """The questions on the review list that are still wrong get another pass before any exam, the first one or a later one."""
        return [dict(q=x["q"], cid=x["cid"]) for x in s.R.get("review") or [] if x.get("cid") in s.by and not x.get("open")]

    def retired(s):
        rows = [s.item(c, q) for e in s.R["exams"] if "hits" in e for q, c, h in zip(e["qs"], e["cids"], e["hits"]) if not h and q not in e.get("aside", {})]
        rows = s.judge(s.D.ask(rows)) if rows else []; s.unsettled(rows); return rows
