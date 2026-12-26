"""A missed exam question is not done when its own answer is right. As soon as it is fixed, the same answer must come right by itself for at least one new
wording it has never seen. A missed wording is repaired like any other question, and another one follows, until one passes. Then the same answer is asked
once more at the end of a little story that leans on what the lesson already taught around it. Only then does the lesson go on to the next exam. Works for
short and for long answers."""
import time
from ..engine.learner import clean
from . import method as M, agents as A
from .fair import awkward
from .kinds import of_idea, per_kind

WRITTEN = 3                       # new wordings, and as many stories, the teacher writes for one missed exam question
WORDINGS = 8                      # the most new wordings asked for one missed exam question before the lesson goes on without a pass
TIME = 480                        # and the most seconds
ASKED = 2                         # the most stories asked: the second only when the first did not come right by itself
PART = 6                          # missed questions in one call
TALE = 65                         # the most words in a story of three or four sentences
SHAPE = A.R.S_obj(dict(items={"type": "array", "items": A.R.S_obj(dict(n=A.N, wordings=A.R.S_strs, stories={"type": "array", "items": A.R.S_obj(dict(story=A.R.S_str, answer=A.R.S_str))}))}))
ASK = """The learner missed each question in "missed" in an exam and was just put right on it. For every item write two things.
"wordings": {n} new plain questions with the same answer, each asked in other words than "missed", in one short sentence of at most {most} words.
"stories": {n} little stories that lead it to the same answer by another road.
{size} """
SIZE = dict(short="""Each story is one or two short plain sentences about one person, animal or place, then one short question at the end, and has at most {most} words in all.""",
            long="""Each story is three or four short plain sentences about one person, animal or place, then one short question at the end, and has 30 to {most} words in all. It must also show how this idea goes with one other idea from "around", told plainly by its own name.""")
SHORT = """The answer is always the idea's term: put it in "answer". Never use the term or any word of it in a wording or a story. Let the scene use one other true thing from "statements" as well, so that the
name is tied to what stands around it, and show it so plainly that no name in look_alikes fits as well."""
LONG = """The answer is the one fact that "missed" asked for: put it in "answer" as one plain sentence that stays close to the words in "statements". Let the scene use one other true thing from
"statements" as well, so that the fact is tied to what stands around it. The story may name the idea, but it must not already say the answer."""
AFTER = """ Ask for one thing only, never for a side of a picture or anything it can't know from the words. Use nobody and nothing that "missed" or "already" used, and word every question unlike them."""


def told(story, answer, missed):
    """Does the story already say its answer? Every word of the answer that matters stands in it."""
    w = {x for x in clean(answer).split() if x not in M.SMALL and len(x) > 2}; return len(w) > 1 and w <= set(clean(story).split())


class Echo:
    def exam_misses(s, cids=None):
        """The questions of the last exam that were missed and are fair for this model, with their ideas."""
        e = next((e for e in reversed(s.R["exams"]) if "hits" in e), None)
        return [] if e is None or s.way != "one" or not s.cfg.get("echo") else [(c, q) for q, c, h in zip(e["qs"], e["cids"], e["hits"]) if not h and q not in (e.get("aside") or {}) and c in s.by and (cids is None or c in cids)]

    @per_kind
    def echo_stories(s, cids):
        """The stories for every missed exam question of this pass, written in one go before the repairs start and read by the helper who sees only the question."""
        need = [(c, q) for c, q in s.exam_misses(cids) if q not in s.R.get("echo", {})]; T = s.ag["teacher"]
        if not need: return
        have = s.R.setdefault("echo", {})
        t0 = time.time(); got = {q: [] for _, q in need}; plain = {q: [] for _, q in need}; seen = {clean(q) for w in s.R["words"].values() for k in ("fit", "choose", "old", "spare") for q in w.get(k, ())} | {clean(q) for q in s.sat()} | {clean(x) for v in s.R.get("stories", {}).values() for x in v}
        for again in range(2):
            todo = [(c, q) for c, q in need if not got[q]]
            for a in range(0, len(todo) if T.available else 0, PART):
                part = todo[a:a + PART]; tale = s.cfg.get("echo_story") == "long"; size = TALE if tale else s.most; s.say("the teacher is writing new wordings and a little story for each missed exam question")
                items = [dict(n=i, missed=q, term=s.by[c]["term"], look_alikes=s.by[c]["rivals"], statements=s.true(c) if s.long else s.by[c]["statements"], already=(s.R["words"].get(c, {}).get("old") or [])[-8:], **(dict(around=[(s.by[o]["statements"] or [s.by[o]["term"]])[0] for o in s.by if o != c][:4]) if tale else {})) for i, (c, q) in enumerate(part)]
                try: d = T.call(dict(items=items, ask=ASK.format(n=WRITTEN, most=s.most, size=SIZE["long" if tale else "short"].format(most=size)) + (LONG if s.long else SHORT) + AFTER, reading_level=s.for_model()), SHAPE, kind="Exam stories")
                except A.R.RoleError as e: s.log(f"no stories for the missed exam questions: {e}"); break
                for x in d.get("items") or []:
                    if not isinstance(x, dict) or not isinstance(x.get("n"), int) or not 0 <= x["n"] < len(part): continue
                    c, q = part[x["n"]]
                    for t in x.get("wordings") or []:
                        t = " ".join(str(t or "").split())
                        if not 8 < len(t) < 300 or not t.endswith(("?", ".")) or clean(t) in seen or awkward(t, s.most) or s.gives(t, s.by[c]["forms"], c) or s.sealed_like(c, t): continue
                        seen.add(clean(t)); plain[q].append(t)
                    for y in x.get("stories") or []:
                        t, w = (" ".join(str(y.get(k) or "").split()) for k in ("story", "answer")) if isinstance(y, dict) else ("", "")
                        if not 15 < len(t) < (600 if tale else 300) or not t.endswith("?") or clean(t) in seen or awkward(t, size) or s.gives(t, s.by[c]["forms"], c) or s.sealed_like(c, t) or s.long and told(t, w, q): continue
                        seen.add(clean(t)); got[q].append(dict(q=t, answer=w))
            new = [t for t in [x["q"] for v in got.values() for x in v] + [t for v in plain.values() for t in v] if t not in s.blind]
            if new and s.calls() > s.spare(): s.say("the question checker reads the new wordings and stories"); s.blind.update(s.reads_blind(new))
            fine = lambda c, t: s.blind.get(t, {}).get("clear", True) and (s.long or t not in s.blind or not s.astray(c, t))
            for c, q in need: got[q] = [x for x in got[q] if fine(c, x["q"])]; plain[q] = [t for t in plain[q] if fine(c, t)]
            if not T.available or all(got.values()): break
        for c, q in need:
            W = s.R["words"].setdefault(c, dict(fit=[], choose=[], old=[], spare=[]))
            if not got[q]:   # nobody wrote one: a wording of the lesson it has never seen stands in, so no missed question goes back without one
                t = next((t for t in W.get("spare") or () if not s.sealed_like(c, t)), None)
                if t: W["spare"].remove(t); got[q] = [dict(q=t, answer="")]
            have[q] = dict(cid=c, need=s.cfg.get("echo_words", 1), wordings=plain[q][:WRITTEN], stories=got[q][:WRITTEN], tried=[], asked=[], passed=False, done=False)
            W["old"] = W.get("old", []) + have[q]["wordings"] + [x["q"] for x in have[q]["stories"]]   # what stands in `old` is never written again, for a lesson or an exam
        n = sum(bool(have[q]["stories"]) for _, q in need); s.R["echo_seconds"] = round(s.R.get("echo_seconds", 0) + time.time() - t0, 1); s.save()
        s.B.event("stage", f"{n} of the {len(need)} missed exam question{'' if len(need) == 1 else 's'} {'has' if n == 1 else 'have'} a new little story that ends with the same answer. After its question is fixed, a new wording must come right by itself, and then the story is asked")
        s.log(f"little stories for {n} of {len(need)} missed exam questions, {round(time.time() - t0)} s")

    @of_idea
    def echo(s, c, q):
        """This missed exam question is right now: its new wordings, until one comes right by itself, and then its little story. Returns the ones that stayed wrong."""
        x = s.R.get("echo", {}).get(q); left = []
        if not x or x["done"]: return left
        t0 = time.time(); s.began = t0; term = s.by[c]["term"]; on = [i for i in (s.stated(c, q),) if i is not None]; dry = set()
        while sum(h is True for _, h in x["tried"]) < x["need"] and len(x["tried"]) < WORDINGS and time.time() - t0 < TIME:
            t = next((t for t in x["wordings"] if t not in [a for a, _ in x["tried"]]), None)
            if t is None: t = s.unseen(c, on, dry); W = s.R["words"][c]; t and W.__setitem__("old", W.get("old", []) + [t])   # the ones written for it are used up: the lesson's own unused ones, or more from the teacher
            if t is None: break
            s.D.tick(); s.say(f"a new wording with the same answer: {term}"); s.B.event("try", "The missed exam question is right. Now a wording it has never seen, with the same answer", q=t)
            r = s.ask1(c, t, "lesson", "new"); x["tried"].append([t, None if r.get("open") else bool(r["hit"])]); s.save()
            if r.get("open"): continue
            if r["hit"]: s.keep(r); s.B.event("approved", "The new wording came right by itself", q=t)
            elif not s.single(c, r, "new", "new wording"): left.append(dict(r))
        x["passed"] = sum(h is True for _, h in x["tried"]) >= x["need"]
        if not x["passed"]: s.log(f"a missed exam question did not get {x['need']} new wording{'' if x['need'] == 1 else 's'} right by itself ({len(x['tried'])} asked): {q}")
        s.began = time.time()
        for y in x["stories"][len(x["asked"]):ASKED]:
            s.D.tick(); s.say(f"a little story that ends with the same answer: {term}"); s.B.event("try", "Now a little story it has never seen, with the same answer", q=y["q"])
            r = s.ask1(c, y["q"], "lesson", "new"); x["asked"].append([y["q"], None if r.get("open") else bool(r["hit"])]); s.save()
            if r.get("open"): continue
            if r["hit"]: s.keep(r); s.B.event("approved", "The little story came right by itself, so the idea holds in a new place too", q=y["q"]); break
            if not s.single(c, r, "new", "little story"): left.append(dict(r))
        x["done"] = True; x["seconds"] = round(time.time() - t0, 1); s.save(); return left

    def echo_rest(s, cids):
        """Before the next exam: the stories of missed questions that came right late, or along with another repair."""
        n = 0
        for c, q in s.exam_misses(cids):
            x = s.R.get("echo", {}).get(q)
            if x and not x["done"] and s.holds(q): n += 1; s.echo(c, q)
        if n: s.flush(); s.mend(); s.checkpoint()
        return n

    def holds(s, q): return q in {s.D.rows[i]["q"] for i in s.D.guarded if i not in s.D.out} or any(r["q"] == q for r in s.pend)

    def echo_line(s):
        """What the stories of the last exam's misses came to, for the lesson's log."""
        E = [s.R["echo"][q] for _, q in s.exam_misses() if q in s.R.get("echo", {})]
        if not E: return
        n = lambda k: (sum(h is True for x in E for _, h in x[k]), sum(len(x[k]) for x in E), sum(h is False for x in E for _, h in x[k]))
        a, b = n("tried"), n("asked"); s.log(f"after the exam: {sum(x['passed'] for x in E)} of {len(E)} missed questions passed their new wordings ({a[0]} of {a[1]} right by themselves, {a[2]} missed); {sum(bool(x['asked']) for x in E)} of {len(E)} had their story ({b[0]} of {b[1]} right by themselves, {b[2]} missed); {round(sum(x.get('seconds', 0) for x in E))} s")
