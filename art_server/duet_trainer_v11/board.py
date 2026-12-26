"""What the page shows while a lesson runs: every question, the model's own reply, what is being fixed, whether it is right now, and
how many old answers hold. One small file the worker writes and the page reads. It never holds a question from an exam not sat yet."""
import json, os, re, time
from .. import runs as RU

STAGES = ("Choose the ideas", "Ask what it knows", "Write new wordings", "Ask every question", "Teach", "Fix misses and repair", "Sealed exam")
# What a step does, in plain words, by how its name begins.
WHY = {"loading": "Reading a copy of the model into memory. The model you uploaded is never changed.", "building": "Making Tideline's own copy and checking that it is exactly right.",
       "choosing": "Every idea in the chapter gets a few questions. The ideas it misses most are the ones it is taught.",
       "asking what": "Everyday questions and questions from your other chapters. What it already gets right is protected from here on.", "recording": "Everyday questions and questions from your other chapters. What it already gets right is protected from here on.",
       "reading": "Measuring how firmly it holds each answer it must keep, so an edit that loosens one is noticed.",
       "the teacher": "The teacher writes the same idea in new words, and the reviewer throws out bad questions.", "going to the first question": "It goes straight to the questions. A right answer is protected at once, and a miss is fixed before the next question is asked.", "asking every question first": "Each question is asked before anything is taught. Right answers are approved and misses are sent to repair.",
       "family": "Related ideas are taught together. A live push finds the right words, the lesson is written into three blocks and then trimmed to the fewest weights that hold it.",
       "asking every question again": "The same questions again, from the changed weights alone, with no help.", "asking the same": "The very first questions once more, so before and after can be compared.",
       "tiny edit": "One missed answer at a time. A live nudge starts at the first wrong word and keeps the words already right, then the smallest edit that holds it is searched, from 8 weights up.",
       "repair": "A fix moved an old answer, so that spot gets its own tiny adjustment. The new answer stays.", "repairing": "Every protected answer is checked. Any that moved is adjusted.",
       "an easier": "Two tries at this one did not hold, so it first learns a shorter question about the same idea and then goes back.",
       "question": "One question at a time. Right: on to the next one. Missed: it is repaired now, before anything else is asked.",
       "exam question": "New questions it has never seen, answered from the saved weights with no help.", "the other wordings": "One repair often brings the other wordings with it, so they are asked again before more is changed.",
       "every lesson": "All the questions of this lesson once more, with no help. What is still wrong is listed for you by name.", "a wording": "A new exam comes only when a wording it has never seen is right too.",
       "one more": "This one was still wrong, so it gets another turn before the exam.", "the last wordings": "What the lesson didn't settle is repaired one at a time.",
       "new wordings": "Wordings it has not been taught, to see if it learned the idea and not just the sentence.",
       "the exam writer": "New questions written without seeing the lesson. They stay hidden until it sits the exam.",
       "reloading": "The saved weights are loaded fresh with no help at all. It sits the sealed exam and every protected answer is asked again.", "writing the taught": "Saving the taught model as a new version you can download."}


def why(phase): return next((v for k, v in sorted(WHY.items(), key=lambda x: -len(x[0])) if phase.startswith(k)), "")


class Board:
    def __init__(s, path, L=None, clock=None):
        s.path, s.L = path, L; s.d = RU.read_json(path) or dict(rows=[], now=None, old=None, began=round(clock or time.time())); s.ix = {(x["kind"], x["q"]): x for x in s.d["rows"]}; s.last = 0.; s.d.setdefault("events", []); s.d.setdefault("stage", None); s.dirty = False; s.seen = {}
        if clock and s.d["events"]: s.d["began"] = round(min(clock, time.time() - s.d["events"][-1]["at"]))   # after a stop the times go on from the time worked, and never run backwards

    def fresh(s):
        """The next subject of a set starts with an empty table. The events and the count of old answers go on."""
        s.d.update(rows=[], now=None, deep=[], done=[], sit=None, stage=None); s.ix, s.seen = {}, {}; s.write()

    def write(s, soon=False):
        if soon and time.time() - s.last < 1: s.dirty = True; return
        s.dirty = False; s.last = time.time(); RU.write_json(s.path, s.d)

    def flush(s):
        if s.dirty: s.write(soon=True)

    def line(s, rows, known=()):
        """The questions of this pass, in the order they are asked. The ones not asked yet are shown as waiting."""
        for r in rows:
            new = ("lesson", r["q"]) not in s.ix; x = s.row(r, "lesson")
            if new: x["state"] = "right" if r["q"] in known else "waiting"
        s.write()

    def waiting(s, qs, yes=True):
        """Questions put off to their idea's own lesson at the end. They are counted by that name, so nothing wrong goes unseen."""
        for q in qs:
            x = s.ix.get(("lesson", q))
            if x: x["later"] = yes and x["state"] == "missed"
        s.write()

    def reworded(s, q, q2, r):
        """The clearer question takes the place of the loose one in the line, and remembers what was asked and answered first."""
        x = s.ix.pop(("lesson", q), None) or s.row(dict(r), "lesson"); s.ix.pop(("lesson", q), None); x.update(q=q2, reply="", state="asked", first=None, wrong=None, asked_first=dict(q=q, reply=(r.get("text") or "").strip()[:300], why=r.get("why"), by=r.get("by"))); s.ix[("lesson", q2)] = x
        s.tale(x, "clearer", "Fair, but not the exact name. Asked again in clearer words", x["asked_first"]["reply"], r.get("by")); s.write()

    def place(s, q):
        """Where a question stands in the line, and how long the line is."""
        L = [x["q"] for x in s.d["rows"] if x["kind"] == "lesson"]; return L.index(q) + 1, len(L)

    def sat(s, n, of): s.d["sit"] = dict(on=n, of=of); s.write()

    def unasked(s, q): x = s.ix.get(("lesson", q)); return x is None or x["state"] == "waiting"

    def leave(s, qs):
        """These leave the line before they were ever asked."""
        gone = {id(s.ix.pop(("lesson", q))) for q in qs if ("lesson", q) in s.ix}; s.d["rows"] = [x for x in s.d["rows"] if id(x) not in gone]; s.write()

    def drop(s, i):
        """A first quick try that didn't hold: the full repair opens its own box."""
        s.d["repairs"] = [x for x in s.d.get("repairs", []) if x["id"] != i]
        if s.d.get("repair") == i: s.d["repair"] = None

    def rival(s, r):
        from ..engine.learner import clean
        t = " " + clean(r.get("text") or "") + " "; return next((v for v in r.get("rivals") or () if clean(v) and " " + clean(v) + " " in t), None)

    def stage(s, n):
        if n != s.d["stage"]: s.d.pop("sit", None)   # the last exam's count is not the next one's
        s.d["stage"] = n; s.write()

    def event(s, kind, text, q=None, reply=None, by=None, items=None):
        """One line of what just happened, with the answers it is about when there are several. The page shows the newest; events.jsonl keeps them all."""
        e = {k: v for k, v in dict(at=s.at(), kind=kind, text=text, q=q, reply=(reply or "").strip()[:300] or None, by=by, items=items).items() if v is not None}; s.d["events"] = (s.d["events"] + [e])[-120:]
        with open(os.path.join(os.path.dirname(s.path), "events.jsonl"), "a") as f: f.write(json.dumps(e) + "\n")
        s.write(soon=True)

    def at(s): return round(time.time() - s.d["began"])

    def slip(s, reply, want):
        """The words already right, the first wrong word, and the word that belongs there."""
        say = lambda t: s.L.tok.decode(t, skip_special_tokens=True)
        k = next((i for i, (a, b) in enumerate(zip(reply, want)) if a != b), min(len(reply), len(want))); full, right = say(reply), say(want); n = len(say(reply[:k]))
        while 0 < n < len(full) and full[n - 1].isalnum() and full[n].isalnum(): n -= 1   # never cut inside a word
        first = lambda t: (re.findall(r"\S+", t) or [""])[0]
        return dict(kept=full[:n].strip(), wrong=first(full[n:]) or "stopped too soon", want=first(right[n:]) or "stop here", token=k + 1, of=len(reply))

    def row(s, r, kind):
        k = (kind, r["q"])
        if k not in s.ix: s.ix[k] = dict(q=r["q"], kind=kind, idea=r.get("term", ""), first=None, reply="", state="asked", saved=False); s.d["rows"].append(s.ix[k])
        return s.ix[k]

    def tale(s, x, kind, text, reply=None, by=None):
        """One moment in the history of one question."""
        x["story"] = (x.get("story") or [])[-11:] + [{k: v for k, v in dict(at=s.at(), kind=kind, text=text, reply=reply, by=by).items() if v}]

    def heard(s, rows, kind="lesson"):
        """Replies just given from the weights alone. Several of one kind at once make one line that opens."""
        told = {}; tellall = lambda kind_, one, many_, **t: told.setdefault((kind_, many_), []).append((one, t))
        for r in rows:
            x = s.row(r, kind); was = x["state"]; x["reply"] = (r.get("text") or "").strip()[:300]; x.pop("live", None); x["by"] = r.get("by") or "the answer key"; x["why"] = None if r["hit"] else r.get("why") or s.reason(r); x["kindest"] = None if r["hit"] else r.get("kindest")
            if x["first"] is None: x["first"] = x["reply"]; x["knew"] = bool(r["hit"])
            x["fair"] = bool(r.get("fair"))
            if r["hit"]: s._right(x); x.pop("later", None)
            elif r.get("open"): x.update(state="open", saved=False, why="not graded yet")
            else: x.update(state="missed", saved=False); x["wrong"] = x.get("wrong") or x["reply"] or "no answer"
            if r.get("aside") and not r["hit"]: x.update(state="aside", why="too hard for this model: " + r["aside"]); s.tale(x, "missed", "Missed", x["reply"], x["by"]); s.tale(x, "aside", "Set aside as too hard for this model. It still counts as missed: " + r["aside"]); continue
            if was != x["state"] or was == "missed": s.tale(x, "right" if r["hit"] else "open" if r.get("open") else "missed", ("Fair answer" if r.get("fair") else "Right") if r["hit"] else "Not graded yet" if r.get("open") else "Missed" + (f": {x['why']}" if x["why"] else ""), x["reply"], x["by"])
            if was == x["state"]: continue
            tell = dict(q=x["q"], reply=x["reply"], by=x["by"])
            if r.get("open"): tellall("review", "Not graded yet: it isn't on the answer key, and no helper could read it", "answers not graded yet", **tell)
            elif kind == "exam": tellall("approved" if r["hit"] else "missed", "Exam answer right" if r["hit"] else "Exam answer missed", "exam answers right" if r["hit"] else "exam answers missed", **tell)
            elif not r["hit"]: tellall("repair", ("Still not right" if was == "fixing" else "Sent to repair") + (f": {x['why']}" if x["why"] else ""), "answers still not right" if was == "fixing" else "missed answers sent to repair", **tell)
            elif was in ("fixing", "missed"): tellall("fixed", "Old answer adjusted" if kind == "old" else "Repair approved", "old answers adjusted" if kind == "old" else "repairs approved", **tell)
            else: tellall("approved", "Fair answer, so it counts" if r.get("fair") else "Answer approved", "answers approved", **tell)
        for (k, many_), v in told.items():
            if len(v) > 3: s.event(k, f"{len(v)} {many_}", items=[dict({a: b for a, b in t.items() if a != "by"}, why=one.partition(": ")[2] or None) for one, t in v])
            else:
                for one, t in v: s.event(k, one, **t)
        s.write()

    def reason(s, r):
        """Why a reply was not accepted, in a few words."""
        from ..engine.learner import clean
        t = " " + clean(r.get("text") or "") + " "
        if not t.strip(): return "it gave no answer"
        rival = s.rival(r)
        if rival: return f"it said “{rival}”, a different idea"
        if not r.get("stop", True): return "it kept going and never finished"
        return f"the answer is “{r['term']}”" if r.get("term") else "it isn't one of the right answers"

    def _right(s, x):
        x["state"] = "right" if x.get("knew") or not x.get("wrong") else "fixed"   # an answer that only waited to be graded was never fixed
        if x["state"] == "fixed": x.setdefault("fixed_at", s.at())

    lesson = None   # the lesson this board belongs to: it knows what the reviewer said of a reply

    def fixing(s, rows, how, kind="lesson", replies=None):
        """These questions are being worked on now. The first one is shown large."""
        for n, r in enumerate(rows):
            x = s.row(r, kind); t = (replies or {}).get(n)
            if t is not None:
                x["reply"] = t["text"].strip()[:300]
                if s.L is not None: x["slip"] = s.slip(t["tokens"], [i for i in r["tg"] if i not in s.L.stops])
                if kind == "old": x["why"], x["kindest"] = s.lesson.reviewed(r, t["text"]) if s.lesson else (None, None); x["why"] = x["why"] or s.reason(dict(r, **t))   # the reviewer's own reason, or the plain one: never a repair with no reason beside it
            if x["first"] is None: x["first"] = x["reply"]; x["knew"] = False
            if x["state"] != "fixing": s.tale(x, "fixing", how[0].upper() + how[1:])
            x["state"] = "fixing"; x["wrong"] = x.get("wrong") or x["reply"] or "no answer"; x.pop("live", None)
        x = s.row(rows[0], kind); s.d["now"] = dict(how=how, why=(s.d["now"] or {}).get("why", ""), q=x["q"], reply=x["reply"], slip=x.get("slip"), idea=x["idea"], count=len(rows), kind=kind); s.write()

    def open(s, rows, why, parent=None, kind="lesson", after=None, ok=None):
        """A repair begins. It remembers what it is fixing, why, and which repair it grew out of, so the page can show one inside the other.
        why: lesson, missed, exam, new wording, simpler step, old answer. The place is the first wrong token, counted from the start of the reply."""
        L = s.d.setdefault("repairs", []); up = s.repair(parent); first = up or s.repair(after); x = s.row(rows[0], kind); n = s.d["repair_n"] = s.d.get("repair_n", 0) + 1
        r = dict(id=n, parent=up and up["id"], root=first["root"] if first else n, depth=up["depth"] + 1 if up else 0, path=(up["path"] if up else []) + [n], why=why, kind=kind, q=x["q"], idea=x["idea"], also=[y["q"] for y in rows[1:6]], count=len(rows), said=x["reply"], slip=x.get("slip"), reason=x.get("why"), kindest=x.get("kindest"), ok=ok, asked_first=x.get("asked_first"), began=s.since if s.since is not None else s.at(), state="open"); s.since = None
        s.d["repairs"] = [y for y in L if y["root"] == r["root"] or y["id"] in r["path"] or y in L[-40:]] + [r]; s.d["repair"] = n; s.told("repair opened", r, up); s.deep(); s.write(); return n

    def repair(s, i): return next((x for x in s.d.get("repairs", []) if x["id"] == i), None)

    def close(s, i, state, rows=(), **more):
        """How it ended: fixed, part (some of its questions) or not fixed. The old answers it changed go one level deeper."""
        r = s.repair(i)
        if r is None: return
        hit = next((y for y in rows if y["q"] == r["q"]), None) or {}; r.update(state=state, ended=s.at(), reply=(hit.get("text") or "").strip()[:300] or None, by=hit.get("by") or "the answer key" if hit.get("hit") else None, right=sum(bool(y["hit"]) for y in rows) if rows else None, **more)
        s.told("repair closed", r); s.deep(); s.write()

    def adjusted(s, i, n, weights):
        """The fix that moved these old answers says so on its card: how many, and the weights it took to adjust them."""
        r = s.repair(i)
        if r: r["adjusted"] = [r.get("adjusted", [0, 0])[0] + n, r.get("adjusted", [0, 0])[1] + weights]; s.told("old answers adjusted", r); s.deep(); s.write()

    def deep(s):
        """The repair at work and the ones it sits inside, from the main question down, then the deeper ones already closed under the same main question."""
        r = s.repair(s.d.get("repair")); WHY = {"simpler step": "easier", "old answer": "broke"}
        see = lambda x, closed: {k: v for k, v in dict(id=x["id"], q=x["q"], kind=x["kind"], why=WHY.get(x["why"], "main"), group=x["why"] == "lesson", many=x["count"], said=x["said"], slip=x["slip"], reason=x.get("reason"), kindest=x.get("kindest"), ok=x.get("ok"), first=x.get("asked_first"), reply=x.get("reply"), by=x.get("by"), weights=x.get("weights"), adjusted=x.get("adjusted"), block=x.get("block"), kept=f"{s.d['old'][0]} of {s.d['old'][1]}" if x["state"] in ("fixed", "part") and s.d.get("old") else None, saved=x.get("saved"), seconds=max(1, x["saved"] - x["began"]) if x.get("saved") else None, done=x["state"] in ("fixed", "part"), failed=x["state"] == "not fixed", closed=closed).items() if v is not None and v is not False}
        s.d["deep"] = [] if r is None else [see(s.repair(i), False) for i in r["path"] if s.repair(i)] + [see(x, True) for x in s.d["repairs"] if x["root"] == r["root"] and x["depth"] and x["id"] not in r["path"] and x["state"] == "fixed" and x["q"] != r["q"]][-6:]

    since = None   # when the work on the next repair began: finding its aim comes before the repair itself is opened

    def told(s, kind, r, up=None):
        """The whole record goes to the lesson's own log, not to the short list on the page."""
        with open(os.path.join(os.path.dirname(s.path), "events.jsonl"), "a") as f: f.write(json.dumps(dict(at=s.at(), kind=kind, repair=dict(r, parent_q=up["q"]) if up else r)) + "\n")

    def live(s, rows, wins, kind="lesson"):
        """Which of them come out right with the edit being tried at this moment. Nothing is saved yet."""
        for r, w in zip(rows, wins):
            x = s.ix.get((kind, r["q"])) or s.ix.get(("old", r["q"]))
            if x and x["state"] == "fixing": x["live"] = bool(w)
        s.write(soon=True)

    def trimmed(s, rows, kind, weights, block, path=None):
        for i, r in enumerate(rows):
            x = s.row(r, kind); s.tale(x, "trim", f"Smallest edit that holds: {weights:,} weights in block {block}"); x.pop("path", None)
            if path and path["row"] == i: x["path"] = path   # how the wrong answer and the right one part inside the model, at one word of one of these questions
        x = s.repair(s.d.get("repair"))
        if x: x.update(weights=weights, block=block); s.deep()

    def missed(s, rows, kind="lesson"):
        for r in rows:
            x = s.row(r, kind); x.pop("live", None)
            if x["state"] == "fixing": x["state"] = "missed"
        s.write()

    def asking(s, how, r=None, done=None, of=None):
        s.d["now"] = dict(how=how, why=why(how), q=(r or {}).get("q", ""), reply=(r or {}).get("text", "").strip()[:300], idea="", done=done, of=of, right=(r or {}).get("hit")); s.write()

    def old(s, held, of): s.d["old"] = [held, of]; s.write()

    def saved(s, weights=None):
        n = sum(x["state"] == "fixed" and not x["saved"] for x in s.d["rows"])
        for x in s.d["rows"]:
            if x["state"] in ("right", "fixed") and not x["saved"]:
                x["saved"] = True; x.setdefault("saved_at", s.at())
                if x["state"] == "fixed": s.tale(x, "saved", "Saved into the weights")
        for x in s.d.get("repairs", []):
            if x["state"] in ("fixed", "part") and "saved" not in x:   # one line of plain numbers for every repair, kept for the whole lesson
                x["saved"] = s.at(); s.d["done"] = (s.d.get("done") or [])[-199:] + [{k: v for k, v in dict(at=x["saved"], q=x["q"], kind=x["kind"], idea=x["idea"], many=x["count"], said=x["said"], reply=x.get("reply"), seconds=max(1, x["saved"] - x["began"]), weights=x.get("weights"), block=x.get("block"), old=list(s.d["old"]) if s.d.get("old") else None, why=x["why"], step=x["depth"], part=x["state"] == "part").items() if v not in (None, False)}]
                r = s.d["done"][-1]; s.event("numbers", f"{r['seconds']} seconds, {r.get('weights') or 0:,} weights" + (f", {r['old'][0]} of {r['old'][1]} old answers held" if r.get("old") else ""), q=r["q"])
        s.deep()
        if weights is not None and weights != s.d.get("weights"): s.d["weights"] = weights; s.event("saved", (f"{n} fixed answer{'' if n == 1 else 's'} saved" if n else "Saved") + f" into the weights. {weights:,} weights now differ from the original model")
        s.write()
