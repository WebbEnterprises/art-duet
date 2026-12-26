"""One question at a time. Ask it, grade it, and when it is missed repair it at once, before the next question is asked.
A question that two different edit tries can't get right is made shorter: a short question about the same idea is asked, repaired when it is missed, and the next
short one is asked, until one it has never seen comes right by itself. Only then does it go back to the first question. An old answer that moved is adjusted in the same place.
An idea is left only when a wording it had never seen came right by itself.
Nothing leaves the lesson while it is wrong and unseen: what is still not right goes on the review list, by name, before any exam."""
import collections, time
from ..engine.learner import clean
from . import method as M, agents as A
from .board import why as WHY_
from .kinds import of_idea, per_kind
from .reading import name_only
from .fair import awkward


def A_gives(q, forms): w = " " + clean(q) + " "; return any(" " + clean(f) + " " in w for f in forms if clean(f))

IDEA_TIME = 480                   # seconds of repairs one idea gets in a pass before its remaining misses go to its group lesson
TRIES = 2                         # different edit tries at one question before it is made shorter
ASKS = 6                          # times the teacher writes shorter questions for one idea
MATES = 7                         # other missed wordings of the same idea that go into one fix with the question; 0: the question alone
RUNGS = 6                         # short questions asked for one stuck question
LADDER_TIME = 420                 # seconds the short questions of one stuck question may take
STUCK = 2                         # questions of one idea that stay wrong after the short ones too, before the idea goes to its group lesson instead of down again
MORE = 12                         # repairs of one idea after its group lesson
PER_IDEA = (8, 4)                 # wordings of one idea asked in turn, and how many of those are kept back as new ones
PROOFS = 3                        # with prove above 1: the most never-seen wordings asked of one idea in a pass, for each one it must get right in a row


WIDE = set("phase change changes changing state states physical process matter transition event action kind type thing something cycle".split())   # words for a whole class of answers


def loose(r):
    """Only a wider word, or the question's own words given back ("Phase change")? Fair for a loosely put question, so it is asked once more before anything is changed."""
    w = [x for x in clean(r["text"]).split() if x not in M.SMALL]; return bool(w) and r["stop"] and name_only(r) and all(x in WIDE or x in clean(r["q"]).split() for x in w)


ASK_NAME = " Give its exact name."   # a clearer question when no agent worded one


class One:
    # ---------- the question at the front ----------
    def turn_say(s, n, of):
        s.D.tick(); s.D.deadline = time.time() + 60 * s.cfg["step_minutes"]; s.B.asking(f"question {n} of {of}")
        s.status(since=round(time.time()), limit=60 * s.cfg["step_minutes"], phase=f"question {n} of {of}", why=WHY_("going to the first question"), chapter=s.n, title=s.ch["title"], round=s.R["round"])

    @of_idea
    def ask1(s, c, q, how="lesson", kind="lesson", look=False):
        """`look`: a fair answer to a loose question gets the question once more in clearer words before anything is changed."""
        r = s.judge(s.D.ask([s.item(c, q)], how=how))[0]
        if look: r = s.checked(c, r)
        s.B.heard([r], kind); return r

    # ---------- before anything is changed: what did the reply mean, and is the answer it is about to be taught the right one? ----------
    def checked(s, c, r, again=True):
        """What was read of this reply, said on the page, and the reply to go on with."""
        v = s.reads.get(M.vkey(r)) if not r["exact"] else None
        if v is None:
            if not r["hit"] and not r.get("open") and loose(r): r["why"], r["by"] = "vague: a wider word, not the exact name", "the answer key"; return again and s.clearer(c, r) or r   # nobody reads in this lesson
            return r
        told = s.R.setdefault("told", {}); k = M.vkey(r); tale = {"right": "right in other words", "fair": "a fair answer to this question" + ("" if s.long else ", though not the name being taught"), "part": "right at the start, then not", "wrong": "not right"}[v["verdict"]]
        if k not in told: told[k] = 1; s.B.event("read", f"Read by {v['by']}: {tale}. {v['why']}", q=r["q"], reply=r["text"])
        return s.clearer(c, r, v["clearer"]) or r if v["verdict"] == "fair" and again and not s.long else r

    def clearer(s, c, r, q2=""):
        """A fair answer that wasn't the name: the question was loose, so it is asked once more in clearer words. The clearer wording takes the loose one's place."""
        q, W, done = r["q"], s.R["words"].get(c) or {}, s.R.setdefault("clearer", {}); key = next((k for k in ("fit", "choose") if q in W.get(k, ())), None)
        if key is None or q in done or q in done.values() or q in s.sat(): return None
        if len(q2) < 9 or s.gives(q2, s.by[c]["forms"]) or q2 in W["fit"] + W["choose"] + W["old"] + W["spare"]: q2 = q.rstrip() + ASK_NAME
        if r["hit"]: s.hold([r])
        done[q] = q2; W[key][W[key].index(q)] = q2; W["old"].append(q); s.B.reworded(q, q2, r); s.save()
        s.B.event("clearer", "The answer was fair, so the question is asked once more in clearer words", q=q2)
        return s.checked(c, s.judge(s.D.ask([s.item(c, q2)], how="again"))[0], again=False)

    def order(s, cids):
        """Every question of this pass, idea by idea: a missed exam question first, then the lesson's wordings, then the ones never taught."""
        out = []
        for c in cids: W = s.R["words"][c]; out += [(c, q, "lesson") for q in W["fit"]] + [(c, q, "new") for q in W["choose"]]
        return out

    @property
    def grouped(s): return s.cfg.get("fixing", "strategic") == "grouped"   # may several questions be fixed in one edit? Strategic: never, one question at a time

    @property
    def deep(s): return bool(s.cfg.get("deep")) or s.way != "one"   # after a missed exam: the whole lesson again, or only what was missed

    @property
    def prove(s): return int(s.cfg.get("prove", 1) or 1)   # never-seen wordings an idea must get right in a row after a repair. 1: one, before the first exam only

    def one_by_one(s, cids):
        R = s.R; R.get("stuck_round") == R["round"] or R.update(stuck={}, weak=[], stuck_round=R["round"]); line = s.order(cids); s.B.stage(5); known = {s.D.rows[i]["q"]: i for i in s.D.guarded}; s.pend = []; s.later = collections.defaultdict(list); s.front = [(c, q) for c, q, _ in line]
        s.B.line([dict(q=q, term=s.by[c]["term"]) for c, q, _ in line], known=[q for _, q, _ in line if q in known and known[q] not in s.D.out]); 
        if s.cfg.get("prerun"): s.prerun(line)
        s.echo_stories(cids)
        for c in s.each(cids):
            s.looked(); mine = [(q, k) for cc, q, k in line if cc == c]; left, began, proof = [], time.time(), None; s.began = began; run, met = 0, []   # an idea in `weak` had its single repairs before a stop, so it goes on to the group lesson. `run`, `met`: for prove above 1, the wordings right by themselves in a row since its last miss, and what it missed
            for n, (q, k) in enumerate(mine):
                s.looked(); s.switch_here()
                if q in s.R["words"][c].get("old", ()) and s.B.unasked(q) and q not in s.sat(): continue   # left out before it was asked: read blind, it was unclear or taken for something else
                if q in {s.D.rows[i]["q"] for i in s.D.guarded if i not in s.D.out}: left += s.echo(c, q); continue   # right already, and held (after a stop, or a repair of it further up)
                s.front = s.front[next((i for i, x in enumerate(s.front) if x[1] == q), 0):]; s.turn_say(*s.B.place(q)); r = s.ask1(c, q, look=True)
                if r["hit"]: r = s.side_slip(c, r) if r.get("side") else r
                if r["hit"]: s.keep(r); proof = proof is None or bool(proof) or q not in s.failed; run += q not in s.failed; left += s.echo(c, q); continue
                if r.get("open"): continue   # nobody could read it yet: no miss, and nothing is changed for it
                proof = False; run = 0; met.append(q)
                # a miss is repaired where it is met. When grouping is on, what stays wrong after its shorter questions, or an idea past its time, waits for the group lesson
                if s.grouped and (c in R.get("weak", ()) or time.time() - began > IDEA_TIME): left.append(r); time.time() - began > IDEA_TIME and s.B.event("notfixed", "This idea has had its time in this pass, so this one goes to its group lesson", q=q)
                elif not s.single(c, r): left.append(dict(r))
                else: left += s.echo(c, q)   # a missed exam question is right: now the little story that ends with the same answer
            if s.prove > 1 and met and run < s.prove: proof = False   # asked for more than one: so many in a row, after the repairs that follow an exam too
            if proof is False and not (s.grouped and c in R.get("weak", ())) and (s.deep or not s.sat() or s.prove > 1): left += s.proven(c, run, met) if s.prove > 1 else s.proven(c)   # after an exam only what it missed is worked on: the next exam is the new wording
            if left:   # a later fix of the same idea may have put it right
                now = [s.ask1(c, x["q"], "again") for x in left]; [s.keep(x) for x in now if x["hit"]]; now = [x for x in now if not x["hit"] and not x.get("open")]
                if len(now) > 1 and s.grouped: s.weak(c, now)   # otherwise each stays on the review list, which gets its own tries before the exam
            s.flush(); s.reread(c); s.step_down()
        s.front = ()
        s.together([c for c in cids if s.later.get(c)]); s.flush(); s.mend(); s.step_down(last=True); s.checkpoint(); s.listed(list(s.by) if s.sat() and s.cfg.get("deep") else cids); s.echo_rest(cids); s.echo_line()

    def prerun(s, line):
        """Only when it was asked for: every question once before the first repair. What is right is protected at once; each miss is asked again in its turn."""
        D = s.D; have = {D.rows[i]["q"] for i in D.guarded if i not in D.out}; rows = [s.item(c, q) for c, q, _ in line if q not in have]
        if not rows: return
        s.say("the pre-run: every question once"); rows = s.judge(D.ask(rows, how="lesson")); s.B.heard(rows); s.hold([r for r in rows if r["hit"]]); s.held(); n = sum(r["hit"] for r in rows)
        s.B.event("stage", f"Pre-run: {n} of {len(rows)} right before any repair. Now the misses, one at a time")

    def keep(s, r):
        s.pend.append(r)
        if len(s.pend) >= 6: s.flush()

    def flush(s):
        """Right answers join the ones it must keep."""
        if s.pend: s.hold(s.pend); s.pend = []; s.held()

    # ---------- one miss, from the wrong reply to saved ----------
    def aims(s, c, r, done=()):
        """What this question is to be taught: the answer that was read and approved, or the one that keeps most of what it already said right.
        `done`: the answers that were tried already on these very weights. None when there is no other one."""
        v = s.reads.get(M.vkey(r)) or {}; name = name_only(r)
        if v.get("verdict") in ("part", "wrong") and "fix" not in v and "tokens" in r: s.prepare([r], s.spare())   # a missed exam answer was graded without this step: what it should have said is worked out now
        fix = v.get("fix"); P = s.R.setdefault("plans", {})
        if fix and name and not M.score(dict(text=s.L.tok.decode(fix, skip_special_tokens=True), stop=True), s.item(c, r["q"]))["hit"]: fix = None   # a question for a name is taught an answer with the name in it
        if done and (not fix or tuple(fix) in done):
            other = next((a for a in s.answers(c, r) if tuple(a) not in done), None)
            if other is None: return None
            P[r["q"]] = dict(aim=other, by=s.R.get("goods", {}).get(r["q"], {}).get("by") or ("the lesson's own true sentences" if r.get("long") else "the answer key"), why=v.get("why", ""), whole=False, false=v.get("first_false", "")[:60]); return other
        P[r["q"]] = dict(aim=fix, by=v.get("fix_by") or v["by"], why=v["why"], whole=not name, false=v["first_false"][:60]) if fix else dict(aim=s.answers(c, r)[0], by="the lesson's own true sentences" if r.get("long") and not s.R.get("goods", {}).get(r["q"]) else "the answer key", why=v.get("why", ""), whole=False, false=v.get("first_false", "")[:60])
        return P[r["q"]]["aim"]

    def answers(s, c, r):
        """The answers it could be taught, best first: its own correct words for this very question, given the fact first, by how much they keep of what it already said right."""
        if r.get("long"): return s.facts(c, r)
        x = s.by[c]; out = []; near = M.right_start(s.L, r, r["forms"])
        if near: out.append(near)   # the right name was there and a wrong explanation followed: keep the name, stop there
        if r["forms"] != x["forms"]: return out + [s.L.target_ids("A", f) for f in r["forms"][:3]]   # a short question about one small fact has its own answer
        st = x["statements"][:3]; items = [dict(s.item(c, r["q"]), q=f"Fact: {f}\nQuestion: {r['q']}") for f in st]
        with s.D.fast(), s.D.voice.asking("fact", lambda i, y: bool(M.score(y, s.item(c, r["q"]))["sure"])): rep = s.L.reply_many([y["q"] for y in items], maxnew=16)
        pool = s.R.setdefault("aims", {}).setdefault(c, []); good = [t for t in (M.own_words(s.L, y, s.item(c, r["q"])) for y in rep) if t]
        cand = out + good + pool + [s.L.target_ids("A", x["term"])]; same = lambda t: next((i for i, (a, b) in enumerate(zip(t, r["tokens"])) if a != b), min(len(t), len(r["tokens"])))
        best = max(range(len(cand)), key=lambda i: (same(cand[i]), -i)); a = cand[best]
        if a not in pool: pool.append(a); del pool[:-6]
        line = [a]; [line.append(t) for t in cand if t not in line]
        return line

    def facts(s, c, r):
        """What an explanation is taught when no corrected reply could be read: the chapter's own true statements, the one that keeps most of the reply first."""
        said = clean(r["text"]).split(); same = lambda f: next((i for i, (a, b) in enumerate(zip(clean(f).split(), said)) if a != b), len(clean(f).split()))
        g = s.R.get("goods", {}).get(r["q"])   # its own approved explanation comes before any of them
        return ([list(g["tokens"])] if g else []) + [s.L.tok.encode(" ".join(f.split()), add_special_tokens=False) for f in sorted(s.true(c), key=lambda f: -same(f))]

    def twin(s, c, r):
        """The reply named a look-alike idea: that idea's own question goes into the same solve, so telling the two apart is what gets learned."""
        if r.get("long") or r["forms"] != s.by[c]["forms"]: return None   # an explanation may well name a neighbour
        t = " " + clean(r["text"]) + " "
        for c2, x in s.by.items():
            if c2 != c and s.kind(c2) == s.kind(c) and any(" " + clean(f) + " " in t for f in x["forms"] + [x["term"]] if clean(f)):
                q = (s.R["words"].get(c2) or dict(fit=[])).get("fit") or s.own(x)
                if q: a = s.judge(s.D.ask([s.item(c2, q[0])], how="lesson"))[0]; s.B.heard([a]); return None if a.get("open") or not a["hit"] and not s.grouped else (c2, a)   # not graded yet: nothing is taught from it
        return None

    def mates(s, c, r):
        """Other wordings of this idea, still to come in this pass, that it would miss too: asked quietly, then fixed in the same solve. Each is still asked in its turn. The wordings kept for later, to see whether it learned the idea, are never among them."""
        if not MATES or not s.grouped or r.get("long") or r["forms"] != s.by[c]["forms"]: return []
        W = set(s.R["words"][c]["fit"]); qs = [q for x, q in s.front if x == c and q != r["q"] and q in W]; V = s.R["verdicts"]
        return [x for x in (s.D.quiet([s.item(c, q) for q in qs]) if qs else []) if not x["hit"] and V.get(M.vkey(x)) is not True and (V.get(M.vkey(x)) is False or not s.unsure(x))][:MATES]

    @of_idea
    def single(s, c, r, k="lesson", why=None):
        """Repair this one now. Returns whether the question itself is right at the end."""
        if r.get("open"): return False   # not graded yet
        s.flush(); s.turned = r["q"]; s.B.since = s.B.at(); stuck = s.R.setdefault("stuck", {}); r = s.tries(c, r, k, why)
        if r["hit"]: return True
        if r.get("open"): return False
        down = stuck.get(c, 0) < STUCK
        if down:
            r = s.simpler(c, r, k)
            if r["hit"]: return True
            if r.get("open"): return False
        stuck[c] = stuck.get(c, 0) + 1
        s.B.event("notfixed", f"Still not right{' after its shorter questions' if down else ''}. It is asked again before the exam", q=r["q"]); return False

    @of_idea
    def side_slip(s, c, r):
        """What was asked is right, only a detail beside it is not. It counts as right whatever comes of this: the wrong words get one small push of their own, where
        they stand, and the rest of the sentence stays. No small push does it: the detail is only noted, and nothing was changed."""
        fix = (s.reads.get(M.vkey(r)) or {}).get("fix"); s.R.setdefault("sides", {})[r["q"]] = dict(said=r["side"], fixed=False)
        s.B.event("read", f"Right for what was asked. One detail beside it is not: {M.brief(r['side'])}", q=r["q"], reply=r["text"])
        if not fix or list(fix) == list(r["tokens"]) or not s.long: return r
        s.flush(); s.turned = r["q"]; s.B.since = s.B.at(); P = s.R.setdefault("plans", {}); v = s.reads[M.vkey(r)]; P[r["q"]] = dict(aim=list(fix), by=v.get("fix_by") or v["by"], why=v["why"], whole=True, false=v["first_false"][:60])
        row = M.row_of(s.L, r, fix)
        if not s.tiny([row], names=s.by[c]["term"], why="a detail", small=True): s.B.heard([r], "lesson"); return r   # still right, and marked so
        s.edits += 1; now = next((x for x in s.now if x["q"] == r["q"]), r)
        if now["hit"]: s.R["sides"][r["q"]]["fixed"] = not now.get("side")
        return s.settle(c, r, now)

    @of_idea
    def simpler(s, c, r, k="lesson"):
        """The same idea in shorter questions, then back up to the question itself, which gets its tries again once one came right. Returns its last reply."""
        up, was = s.repair, s.edits; won = s.shorter(c, r, up)
        if won or s.edits != was: r = s.ask1(c, r["q"], "again")   # back up to the question itself
        if r["hit"]: s.keep(r); return r
        return s.tries(c, r, k, None, after=up) if won and not r.get("open") else r

    def step_down(s, last=False):
        """An old answer that moved and had its tries goes to shorter questions of its idea too, like a missed question, then back up to itself. Once in a round.
        During the lesson that is one whose time or two rounds of tries are used up. `last`: at the end of the pass, any that is still out after its tries."""
        done = s.R.setdefault("stepped", {}); stuck = s.R.setdefault("stuck", {})
        for q, c in [(s.D.rows[i]["q"], s.D.rows[i]["cid"]) for i in sorted(s.D.out & (set(s.timed_out) | (s.gave_up if last else set()))) if s.D.rows[i]["cid"] in s.by]:
            if done.get(q) == s.R["round"] or stuck.get(c, 0) >= STUCK: continue
            done[q] = s.R["round"]; s.flush(); s.turned = q; s.B.since = s.B.at(); s.say(f"shorter questions for an old answer about {s.by[c]['term']}"); r = s.ask1(c, q, "again")
            if not r["hit"] and not r.get("open"): r = s.simpler(c, r)
            else: r["hit"] and s.keep(r)
            s.flush()
            if not r["hit"]: stuck[c] = stuck.get(c, 0) + 1; s.B.event("notfixed", "This old answer is still not right after its shorter questions. It is asked again before the exam", q=q)
            s.save()

    gave_up = frozenset()   # old answers that are still out after all their tries in this pass
    edits = 0    # edits kept so far: a search that failed is never run again on the same weights
    failed = {}  # question: what was tried on it, and at which count of edits. Never filled here: every lesson has its own

    def tries(s, c, r, k="lesson", why=None, after=None, parent=None):
        """Up to two different edit tries at one question. The second one is taught another right answer, or goes to another block. Returns its last reply."""
        if "failed" not in s.__dict__: s.failed = {}
        first = True
        for _ in range(TRIES):
            f = s.failed.get(r["q"])
            if f is None or f["at"] != s.edits: f = s.failed[r["q"]] = dict(at=s.edits, done=set(), skip=set())
            s.failed = {r["q"]: f} if len(s.failed) > 200 else s.failed
            aim, skip = s.aims(c, r, f["done"]), ()
            if aim is None:   # no other right answer to teach: the same one, at another block
                if not f["skip"] or f.get("moved"): return r
                f["moved"], skip = True, tuple(f["skip"]); aim = s.aims(c, r)
            row = M.row_of(s.L, r, aim); rows, hold, M_ = [row], [], []; two = s.twin(c, r) if first and k != "step" else None
            if two:
                c2, a = two; r2 = M.row_of(s.L, a, a["tokens"] if a["hit"] else s.aims(c2, a)); (hold if a["hit"] else rows).append(r2)
                s.B.event("try", f"It mixed up {s.by[c]['term']} and {s.by[c2]['term']}, so both names go into the same fix", q=r["q"])
            elif first and k != "step" and not f.get("alone"):
                M_ = s.mates(c, r); rows += [M.row_of(s.L, x, aim) for x in M_]   # one answer for all of them: that is the idea
                if M_: s.B.event("try", f"{len(M_)} other wording{'s' if len(M_) > 1 else ''} of {s.by[c]['term']} would miss too, so {'they go' if len(M_) > 1 else 'it goes'} into the same fix", q=r["q"])
            if not first: s.B.event("try", "Second try, " + (f"at another block than {', '.join(map(str, sorted(skip)))}" if skip else f"with another right answer: {M.brief(s.L.tok.decode(list(aim), skip_special_tokens=True).strip())}"), q=r["q"])
            s.grown = (); did = s.tiny(rows, (), hold, names=r["term"] if k == "step" else s.by[c]["term"], k=k, why=why, after=after, parent=parent, **(dict(skip=skip) if skip else {})); after = after or s.repair
            if did: s.edits += 1
            elif M_: f["alone"] = True; s.B.event("try", "Together they were too much for one small fix, so this one gets its own", q=r["q"]); first = False; continue
            else: f["done"].add(tuple(aim)); f["skip"] |= set(s.grown)
            now = next((x for x in s.now if x["q"] == r["q"]), r)
            if s.now and (any(x["hit"] for x in s.now) or now.get("open")): now = s.settle(c, r, now)   # a kept edit is settled even when this one answer waits for a reader
            if now["hit"] or now.get("open"): return now
            r, first, why = now, False, None
        return r

    def settle(s, c, r, now):
        """Right from the edited weights: protect it, adjust what the fix moved, save, and ask it once more if anything moved."""
        s.made = {x["q"] for x in s.now}; s.hold([x for x in s.now if x["hit"]]); s.held(); s.checkpoint()
        if s.D.out:
            s.mend(quick=True); s.checkpoint()
            if s.moved: s.edits += 1; now = s.ask1(c, r["q"], "again")
        s.held(); return now

    # ---------- the same idea in shorter questions ----------
    def shorter(s, c, r, up):
        """Two edit tries didn't get it, so the same idea is asked in short questions, one at a time. A missed one is repaired in a box inside this one, and then
        the next, which it has never seen, is asked. True once an unseen one comes right by itself."""
        E = s.R.setdefault("eased", {}).setdefault(c, []); t0, n = time.time(), 0
        s.B.event("try", f"{TRIES} edit tries didn't get it, so {s.by[c]['term']} is asked in shorter questions first", q=r["q"])
        while n < RUNGS and time.time() - t0 < LADDER_TIME:
            e = next((e for e in E if not e.get("asked")), None)
            if e is None:
                if not s.more_short(c, r): break
                continue
            e["asked"] = True; n += 1; s.save(); s.D.tick(); easy = s.ask1(c, e["q"], "easier", "step")
            if easy["hit"]:
                s.hold([easy]); s.held(); own = M.own_words(s.L, easy, easy) if not easy.get("long") and easy["forms"] == s.by[c]["forms"] else None
                if own: pool = s.R.setdefault("aims", {}).setdefault(c, []); pool.insert(0, own) if own not in pool else None   # what it says by itself is the next answer to teach
                s.B.event("approved", "A short wording it had never seen came right by itself. Back to the question", q=e["q"]); return True
            if not easy.get("open"): s.tries(c, easy, "step", "simpler step", parent=up)
        s.B.event("notfixed", "No short wording came right by itself yet", q=r["q"]) if n else None; return False

    def more_short(s, c, r):
        """More short questions of this idea: the chapter's own shortest ones first, then five from the teacher, each checked by the helper who sees only the question."""
        x = s.by[c]; E = s.R["eased"][c]; T = s.ag["teacher"]; had = {clean(e["q"]) for e in E} | {clean(q) for q in s.sat()} | {clean(q) for w in (s.R["words"].get(c) or {}).values() for q in w} | {clean(r["q"])}; n0 = len(E)
        ok = lambda q, forms: isinstance(q, str) and 8 < len(q) < 160 and clean(q) not in had and not A_gives(q, forms)
        for q in sorted(s.own(x), key=lambda q: len(q.split())):
            if len(E) - n0 < 3 and len(q.split()) <= 10 and ok(q, x["forms"]): had.add(clean(q)); E.append(dict(q=q))
        for q in (s.R.get("sheet", {}).get(c) or {}).get("easier", ()):   # the reviewer wrote these with its first look, so they cost no call now
            if ok(q, x["forms"]) and not s.loose(c, q): had.add(clean(q)); E.append(dict(q=q))
        calls = s.R.setdefault("short_calls", {})
        if len(E) - n0 < 2 and calls.get(c, 0) < ASKS and T.available and T.counter.limit - T.counter.used > s.spare():
            calls[c] = calls.get(c, 0) + 1; facts = s.true(c) if s.long else x["statements"]; known = set(clean(" ".join(facts + x["forms"])).split())
            try: o = T.call(dict(ideas=[dict(id=c, term=x["term"], accepted=x["forms"], look_alikes=x["rivals"], statements=facts, already=[r["q"]] + [e["q"] for e in E][-10:])], ask=A.SHORT_LONG if s.long else A.SHORT, reading_level="second grade", learner=s.for_model()), A.EASY, kind="Shorter questions")
            except A.R.RoleError as e: s.log(f"no shorter questions: {e}"); o = dict(ideas=[])
            for y in (y for i in o["ideas"] if i["id"] == c for y in i["short"]):
                forms = [a.strip().rstrip(".") for a in y.get("answers") or () if isinstance(a, str) and a.strip() and set(clean(a).split()) <= known][:4] if s.long else x["forms"]   # a small fact's answer must stand in the true sentences
                if forms and ok(y.get("question"), forms) and not awkward(y["question"], s.most): had.add(clean(y["question"])); E.append(dict(q=y["question"].strip(), **(dict(forms=forms) if s.long else {})))
            new = [e for e in E[n0:] if e["q"] not in s.blind]
            if new and s.chosen() and s.calls() > s.spare():   # a question that is off or too hard for this learner goes before it is asked, while a better one is left
                s.say("the question checker reads the shorter questions"); s.blind.update(s.reads_blind([e["q"] for e in new])); bad = [e for e in new if e["q"] in s.blind and (not s.blind[e["q"]]["clear"] or not e.get("forms") and s.astray(c, e["q"]))]
                if len(bad) < len(E) - n0: E[:] = [e for e in E if e not in bad]
        if len(E) == n0:   # nobody to write any: the chapter's plainest ones, whatever their length
            for q in sorted(s.own(x), key=lambda q: len(q.split())):
                if len(E) - n0 < 2 and ok(q, x["forms"]): had.add(clean(q)); E.append(dict(q=q))
        s.save(); return len(E) > n0

    @of_idea
    def proven(s, c, run=0, met=()):
        """An idea was repaired, and no wording since then came right by itself: wordings it has never seen are asked until one does. A missed one is repaired like any other.
        With prove above 1 it takes that many in a row, of which it has `run` already; `met` is what it missed in this pass."""
        W = s.R["words"][c]; left = []
        if not s.grouped or s.prove > 1: s.began = time.time()   # its repairs took what they needed; this check has its own time
        if s.prove > 1: return s.proven_more(c, run, met)
        while W.get("spare") and time.time() - s.began < IDEA_TIME:
            q = W["spare"].pop(0); W["old"] = W.get("old", []) + [q]; s.save(); s.say(f"a wording of {s.by[c]['term']} it has never seen"); r = s.ask1(c, q, "lesson", "new")
            if r["hit"]: s.keep(r); s.B.event("approved", f"A wording of {s.by[c]['term']} it had never seen came right by itself", q=q); return []
            if r.get("open"): continue
            if not s.single(c, r, "new", "new wording"): left.append(dict(r))
        s.R["unproven"] = sorted(set(s.R.get("unproven", [])) | {c}); return left

    def proven_more(s, c, run, met):
        """prove above 1: never-seen wordings of this idea are asked until so many in a row came right by themselves. The ones of a statement it just missed come
        first. A missed one is repaired where it is met, and the count starts again. It ends, and the lesson goes on as it does with 1, when no unseen wording is
        left and nobody writes one, after PROOFS wordings for each right one it needs, or when the idea's time in this pass is up. What happened is kept in the record."""
        W = s.R["words"][c]; x = s.by[c]; need = s.prove; left, t0, asked, why, dry = [], time.time(), [], "", set(); had = run
        on = sorted({i for i in (s.stated(c, q) for q in met) if i is not None})
        while run < need:
            if time.time() - s.began >= IDEA_TIME: why = "its time in this pass was up"; break
            if len(asked) >= PROOFS * need: why = f"{len(asked)} wordings were asked"; break
            q = s.unseen(c, on, dry)
            if q is None: why = "no wording it has never seen was left"; break
            W["old"] = W.get("old", []) + [q]; s.save(); s.say(f"a wording of {x['term']} it has never seen"); r = s.ask1(c, q, "lesson", "new"); asked.append([q, None if r.get("open") else bool(r["hit"])])
            if r.get("open"): continue   # nobody could read it: neither right nor a miss, and it still counts as asked, so this can't go round for ever
            if r["hit"]: run += 1; s.keep(r); s.B.event("approved", f"A wording of {x['term']} it had never seen came right by itself: {run} of the {need} in a row it takes", q=q); continue
            run = 0
            if not s.single(c, r, "new", "new wording"): left.append(dict(r))
        ok = run >= need; n, miss = len(asked), sum(h is False for _, h in asked); R = s.R; R["unproven"] = sorted(set(R.get("unproven", [])) - {c} | (set() if ok else {c}))
        R.setdefault("proofs", []).append(dict(idea=c, round=R["round"], exams=sum("hits" in e for e in R["exams"]), need=need, had=had, asked=n, right=sum(h is True for _, h in asked), missed=miss, proven=ok, why=why, on=on, seconds=round(time.time() - t0, 1), qs=asked)); s.save()
        s.log(f"proof ({x['term']}): {n} never-seen wording{'' if n == 1 else 's'} asked, {miss} missed and repaired; " + (f"{need} in a row came right by themselves" if ok else f"not proven yet, because {why}, so the lesson goes on"))
        if not ok: s.B.event("stage", f"{x['term']} has not yet got {need} never-seen wordings right in a row: {why}. The lesson goes on, and the exam asks it again")
        return left

    def unseen(s, c, on, dry):
        """The next wording of this idea it has never seen: one of a statement in `on` first. When there is none, the chapter's own unused wordings and then the
        teacher are asked for more, once for those statements and once for the whole idea (`dry`: what gave nothing). An exam question, or one too like it, is never taken."""
        sp = s.R["words"][c].setdefault("spare", [])
        for q in [q for q in sp if s.sealed_like(c, q)]: sp.remove(q)
        mine = lambda: next((q for q in sp if s.stated(c, q) in on), None) if on else None
        q = mine()
        if q is None and on and "on" not in dry:
            s.more_unseen(c, on); q = mine()
            if q is None: dry.add("on")
        if q is None and not sp and "all" not in dry and not s.more_unseen(c): dry.add("all")
        q = q if q is not None else sp[0] if sp else None
        if q is not None: sp.remove(q)
        return q

    def more_unseen(s, c, on=()):
        """More wordings of this idea it has never seen, for its proof: the chapter's own unused ones first, then three from the teacher, read by the reviewer like
        any new wording. `on`: only of these statements. True when at least one came."""
        x = s.by[c]; W = s.R["words"][c]; T = s.ag["teacher"]; st = list(x["statements"]); part = [st[i] for i in on if i < len(st)]; sp = W.setdefault("spare", [])
        had = {clean(q) for k in ("fit", "choose", "old", "spare", "later") for q in W.get(k, ())} | {clean(e["q"]) for e in s.R.get("eased", {}).get(c, ()) if isinstance(e, dict)}
        ok = lambda q: isinstance(q, str) and 8 < len(q) < 300 and clean(q) not in had and not s.gives(q, x["forms"]) and not awkward(q, s.most) and not s.sealed_like(c, q)
        new = [q for q in dict.fromkeys(s.own(x)) if ok(q) and (not on or s.stated(c, q) in on)][:3]; by = "the chapter's own"
        if not new and T.available and T.counter.limit - T.counter.used > s.spare():
            s.say("the teacher is writing new wordings"); by = "from the teacher"
            try: out = T.call(dict(ideas=[dict(id=c, term=x["term"], accepted=x["forms"], look_alikes=x["rivals"], statements=part or st, already=[q for k in ("fit", "choose", "old", "spare") for q in W.get(k, ())][-80:])], ask="For every idea: 3 ordinary, 0 matching, 0 checking.", reading_level=s.for_model()), A.WORDS_LONG if s.long else A.WORDS)
            except A.R.RoleError as e: s.log(f"no new wordings to prove {x['term']}: {e}"); out = dict(ideas=[])
            got = list(dict.fromkeys(q for i in out.get("ideas") or [] if i.get("id") == c for q in i.get("ordinary") or [] if ok(q)))
            bad = s.review([(c, q) for q in got]) if got else {}
            if got and s.was_read: s.R.setdefault("reviewed", []).extend(s.fresh.get(i, q) if i in bad else q for i, q in enumerate(got))
            new = [q2 for i, q in enumerate(got) for q2 in [s.fresh.get(i) if i in bad else q] if q2 is not None and (i not in bad or ok(q2))][:3]
            if new and s.chosen() and s.calls() > s.spare():   # one a helper who sees only the question takes for something else, or finds unclear, is not asked
                s.say("the question checker reads the new wordings"); s.blind.update(s.reads_blind(new)); new = [q for q in new if not (q in s.blind and (not s.blind[q]["clear"] or s.astray(c, q)))]
        sp += new; s.save()
        if new: s.log(f"{len(new)} more never-seen wording{'' if len(new) == 1 else 's'} of {x['term']} for its proof, {by}")
        return bool(new)

    def stated(s, c, q):
        """Which statement of its idea a question is a wording of: the one it shares most words with, that statement's own wordings counted in.
        None for an explanation, which has one thing to say, and when no statement stands out."""
        x = s.by[c]; st = x.get("statements") or []
        if s.kind(c) or len(st) < 2: return None
        own = x.get("teach") or []; sets = [set(clean(" ".join([t] + (list(own[i]) if len(own) == len(st) else []))).split()) - M.SMALL for i, t in enumerate(st)]
        every = set.intersection(*sets); w = set(clean(q).split()) - M.SMALL - every; n = [len(w & k) for k in sets]; best = max(range(len(st)), key=lambda i: n[i])
        return best if n[best] >= 2 and sorted(n)[-2] < n[best] else None

    # ---------- what single repairs didn't settle ----------
    def weak(s, c, miss):
        s.later[c] = miss; s.B.waiting([x["q"] for x in miss]); s.R["weak"] = sorted(set(s.R.get("weak", [])) | {c}); s.save()
        s.B.event("stage", f"{len(miss)} wordings of {s.by[c]['term']} still miss after its repairs, so this idea is taught in one lesson at the end")

    @per_kind
    def together(s, cids):
        """The skill's family lesson, for the ideas single repairs didn't settle. Then whatever is still missed goes through the same loop, one at a time."""
        if not cids: return
        s.write(cids, full=True)
        for g in s.group([s.by[c] for c in cids]):
            s.B.waiting([x["q"] for i in g for x in s.later.get(i["id"], ())], False); ids = [c["id"] for c in g]; fit = s.look(ids, "fit"); s.hold([r for r in fit if r["hit"]]); s.held()
            if any(not r["hit"] and not r.get("open") for r in fit): s.lesson(ids, fit)
        s.B.stage(5)
        for c in cids:
            miss = [r for r in s.look([c], "fit") + s.look([c], "choose") if not r["hit"] and not r.get("open")]
            for n, r in enumerate(miss[:MORE]):
                s.say(f"the last wordings of {s.by[c]['term']}"); r = s.ask1(c, r["q"])
                if r["hit"]: s.keep(r)
                else: s.single(c, r)
            s.flush()

    def reread(s, c):
        """Replies the answer key let through with extra words around the right name: the grader reads them in one call, and a false one comes back into the line."""
        if s.calls() <= s.spare() and not any(M.vkey(r) in s.R["verdicts"] for r in s.unread): return
        if s.unread: s.false(s.readall())

    def false(s, rows):
        """A right name with a wrong explanation. Asked again first, since a later repair may have changed it; still false, it is repaired like any miss."""
        for r in rows:
            s.B.heard([r]); now = s.ask1(r["cid"], r["q"], "again")
            s.keep(now) if now["hit"] else s.single(r["cid"], now)
        s.flush()

    def listed(s, cids):
        """Before the exam: everything of this pass once more, with whatever is still on the review list. What is still wrong is named on the page."""
        whole = [(c, q) for c in cids for q in s.R["words"][c].get("old", []) if not s.B.unasked(q) and q not in s.sat()] if s.sat() and s.cfg.get("deep") else []   # deep training: the whole lesson, not only this pass
        rows = [s.item(c, q) for c, q, _ in s.order(cids)] + [s.item(c, q) for c, q in whole] + [s.item(c, e["q"]) for c in cids for e in s.R.get("eased", {}).get(c, []) if e.get("asked")] + [s.item(x["cid"], x["q"]) for x in s.R.get("review") or [] if x.get("cid") in s.by]; seen = set(); rows = [r for r in rows if not (r["q"] in seen or seen.add(r["q"]))]
        if not rows: return
        def every():
            """All of them asked and marked, and the longer right answers read before anything counts as right."""
            nonlocal rows; rows = s.judge(s.D.ask(rows, how="again")); mine = {r["q"] for r in rows}; more = [r for r in s.readall() if r["q"] not in mine]; rows = s.judge(rows); s.B.heard(rows); s.false(more)
            return [r for r in rows if not r["hit"]]
        s.say("every lesson question once more"); wrong = every(); tried = s.R["last_try"] = []   # every pass tries them all again
        for n, r in enumerate([r for r in wrong if r["q"] not in tried and not r.get("open")][:MORE]):
            if s.switched(): s.flush(); s.unsettled(rows); s.switch_here()   # Short or Long was pressed: this question is done, and the next one is of the new kind
            tried.append(r["q"]); s.say(f"one more try at {s.by[r['cid']]['term']}"); r = s.ask1(r["cid"], r["q"], "again") if n else r   # an earlier try may have fixed it
            s.keep(r) if r["hit"] else s.single(r["cid"], r)
        s.flush(); s.moved = False
        if s.D.out: s.mend(quick=True)
        if wrong or s.moved: wrong = every()   # the last word on each of them is what it says after the last edit
        s.hold([r for r in rows if r["hit"]]); s.held()
        s.unsettled(rows); W = s.R["words"]; s.R["unseen"] = {c: [sum(r["hit"] for r in rows if r["cid"] == c and r["q"] in W[c]["choose"]), len(W[c]["choose"])] for c in cids}; s.R["same_score"] = f"{len(rows) - len(wrong)}/{len(rows)}"; s.save(); waits = sum(bool(r.get("open")) for r in wrong)
        s.B.event("review" if wrong else "approved", (f"{len(wrong) - waits} question{'' if len(wrong) - waits == 1 else 's'} still not right" + (f". {waits} not graded yet" if waits else "")) if wrong else f"All {len(rows)} lesson questions are right, asked with no help", items=[dict(q=r["q"], reply=r["text"].strip()[:200]) for r in wrong] or None); s.checkpoint()
