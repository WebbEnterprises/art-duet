"""Duet Trainer v10: long answers on small made-up copies. No model, no keys. python tests/test_duet10_long.py"""
import contextlib, json, os, sys, tempfile, types
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import torch
from art_server.duet_trainer_v10 import chapter as C, method as M, agents as A, board as BO
NS, null = types.SimpleNamespace, lambda *a, **k: contextlib.nullcontext()
WORDS = {}   # the made-up learner's words, one number each
num = lambda t: [WORDS.setdefault(w, len(WORDS) + 1) for w in t.split()]; back = lambda ts, **k: " ".join(next((w for w, i in WORDS.items() if i == t), "") for t in ts)
say = lambda t: dict(text=t, tokens=num(t), stop=True)
idea = lambda i, name, *rivals: dict(id=i, term=name, forms=[name], rivals=list(rivals), statements=[f"A fact about {name}."] * 3, practice=[], teach=[], lessons=[], sealed=[], meaning=f"what {name} means")

class Grader:
    """Reads replies like the agent does: `false` holds the ones whose explanation is wrong."""
    available, called = True, "grader"
    def __init__(s, *false, limit=20): s.false, s.counter, s.seen = false, NS(limit=limit, used=0), []
    own = None
    def read(s, task, prompt=None):
        s.counter.used += 1; s.seen.append([x["reply"] for x in task["replies"]]); ok = lambda x: x["reply"] not in s.false and any(a in x["reply"] for a in x["accepted"])
        return dict(replies=[dict(n=x["n"], verdict="right" if ok(x) else "wrong", why="" if ok(x) else "the explanation is wrong", first_false="", corrected="", clearer="") for x in task["replies"]])

def desk(mind):
    """A desk without a model: `mind` is what the learner says to each question now."""
    class D:
        def __init__(d): d.rows, d.out, d.last, d.heard, d.near, d.deadline, d.limited, d.verdicts, d.spare, d.C = [], set(), (5, None), {}, None, None, False, {}, None, {}; d.asked = []; d.voice = NS(asking=null, verdict=lambda r: None); d.fast = null; d.family, d.trial, d.old = [0], [0], NS(rows=d.rows)
        guarded = property(lambda d: [i for i, r in enumerate(d.rows) if not r["quiet"]])
        now = property(lambda d: [1. if mind.get(r["q"]) == back(r["tokens"]) else -1. for r in d.rows])
        def ask(d, items, how="lesson", **k): d.asked += [x["q"] for x in items]; return [dict(x, **say(mind.get(x["q"], "wrong")), **M.score(say(mind.get(x["q"], "wrong")), x)) for x in items]
        def quiet(d, items): return [dict(x, **say(mind.get(x["q"], "wrong")), **M.score(say(mind.get(x["q"], "wrong")), x)) for x in items]
        def protect(d, rows):
            for r in rows:
                assert r["hit"]; i = next((i for i in d.guarded if d.rows[i]["q"] == r["q"]), None)
                if i is None: d.rows.append(dict(r, tg=r["tokens"], quiet=False))
                else: d.rows[i].update(text=r["text"], tokens=r["tokens"], tg=r["tokens"]); d.out.discard(i)
        def _really(d, ch): d.heard.update({i: say(mind.get(d.rows[i]["q"], "wrong")) for i in ch}); return [i for i in ch if not d.held(i, d.heard[i])]
        held = M.Desk.held
        def tick(d, *_): pass
        first = tick
        def work(d, *_): pass
        show = settle_in = note = log = tick
    d = D(); d.L = NS(tok=NS(decode=back)); return d

def chapter(mind, ideas, words, grader=None, folder=None, **ag):
    folder = folder or tempfile.mkdtemp(); d = desk(mind); d.L = NS(tok=NS(decode=back, encode=lambda t, **k: num(t)), encode=num, stop_tok=0, suffix="", stops=[], store_dtype=torch.float32, dp=lambda b: NS(weight=torch.zeros(1)), target_ids=lambda k, t: num(t), folder="", reply_many=lambda qs, **k: [say("no idea") for _ in qs])
    d.board = BO.Board(os.path.join(folder, "live.json"), d.L); off = NS(available=False, counter=NS(limit=20, used=0), called="agent")
    s = C.Chapter(d, dict(title="T", concepts=ideas), 1, dict(rounds=3, exam_questions=4, family_weights=10, step_minutes=5, reading_level="second grade", way="one", threads=0, short_lesson=True), folder, dict(teacher=off, reviewer=off, examiner=off, grader=grader or off, **{}) | ag, lambda *a, **k: None, lambda **k: None)
    s.checkpoint = lambda *a: (s.B.saved(1), s.save())
    if not s.R["words"]: s.R["words"] = {i: dict(fit=list(f), choose=list(c), old=[], spare=[]) for i, (f, c) in words.items()}; s.R["round"] = 1; s.R["stage"] = "teach"
    s.pull = lambda i: False; s.adjust = lambda part, *_: False; s.events = lambda: [json.loads(x) for x in open(os.path.join(folder, "events.jsonl"))]; s.folder = folder; return s

def edits(mind, plan, order):
    """Stands in for the tiny edit: plan[question] says what the learner says after it: {question: words}, or None when no edit works."""
    def tiny(D, rows, choose=(), hold=(), **k):
        q = rows[0]["q"]; order.append((q, k.get("old", False))); new = plan(q)
        if new is None: return dict(ok=False, trial=[dict(block=5, nudge=0, right=0, of=1, low=0)], seconds=1, broke=[], right=0, weights=0)
        mind.update(new); broke = D._really([i for i in D.guarded if D.rows[i]["q"] in new and D.rows[i]["q"] != q])
        return dict(ok=True, block=5, weights=8, right=len(rows), broke=broke, seconds=1, trial=[dict(block=5, nudge=1, right=1, of=1, low=1)], history=[], new_wordings=0, new_wordings_of=0, held=0)
    return tiny
keep_row, keep_tiny = M.row_of, M.tiny_edit; M.row_of = lambda L, r, tg, **k: dict(r, tg=list(tg))


from art_server.duet_trainer_v10 import longer as LO, settings as SE
LONG = dict(max_calls=20, answers="long", longest=120)
def long_chapter(mind, words, grader, **ag):
    x = idea("rain", "precipitation"); x["statements"] = ["Rain, snow and hail are precipitation.", "Precipitation is water that falls from clouds."]
    keep = C.Chapter.__init__
    def init(s, D, ch, n, cfg, *a, **k): keep(s, D, ch, n, dict(cfg, **LONG), *a, **k)
    C.Chapter.__init__ = init
    try: return chapter(mind, [x], dict(rain=words), grader, **ag)
    finally: C.Chapter.__init__ = keep

# 1. an explanation is asked the long way, and nothing else changes
L = NS(suffix=" Answer in a few words."); L.encode = lambda q: q + L.suffix; LO.mark(L, [dict(q="Why?", long=120), dict(q="Name it?")])
assert L.encode("Why?") == "Why?" + LO.WAY and L.encode("Name it?") == "Name it? Answer in a few words." and L.suffix == " Answer in a few words."
assert LO.most([dict(q="a")], 16) == 16 and LO.most([dict(q="a"), dict(q="b", long=120)], 16) == 120
print("1. long questions are asked their own way, the others as before")

# 2. the key never marks an explanation: with the name in it and wrong, or right without the name, a reader decides
good, bad = "Water falls from clouds as rain.", "Precipitation is water that rises from the sea."
it = dict(q="What is precipitation?", forms=["precipitation"], rivals=[], long=120)
assert not M.score(say(bad), it)["hit"] and not M.score(say(good), it)["hit"] and M.score(say(good), dict(it, right=[good]))["exact"] and not M.score(dict(say(good), stop=False), dict(it, right=[good]))["hit"]
g = Grader(); g.read = lambda task, prompt=None: (g.seen.append(task), setattr(g.counter, "used", g.counter.used + 1), dict(replies=[dict(n=x["n"], verdict="right" if "falls" in x["reply"] else "part", why="", first_false="" if "falls" in x["reply"] else "rises", corrected="" if x["reply"] == good else "Precipitation is water that falls from clouds.", clearer="") for x in task["replies"]]))[-1]
mind = {"What is precipitation?": bad, "Explain rain and snow.": good}; s = long_chapter(mind, (["What is precipitation?", "Explain rain and snow."], []), g)
num("Precipitation is water that falls from clouds."); a, b = s.item("rain", "What is precipitation?"), s.item("rain", "Explain rain and snow.")
assert a["long"] == 120 and s.gives("What is precipitation?", ["precipitation"]) is False
rows = s.judge(s.D.ask([a, b]), whole=True); assert [r["hit"] for r in rows] == [False, True], rows
assert "an explanation" in g.seen[0]["replies"][0].get("wants", ""), g.seen[0]
print("2. an explanation counts only when it was read")

# 3. what it is taught keeps everything before the first false word
aim = back(s.said_or_aim("rain", rows[0])); assert aim.startswith("Precipitation is water that") and "rises" not in aim, aim
assert back(s.said_or_aim("rain", rows[1])) == good
assert len(g.seen) == 1, "what the grader wrote itself is not read by it again"
print("3. the repair starts at the first false word:", aim)

# 3b. an explanation that was read and approved once is taught again without another call, for that question alone
s.R["goods"]["Explain rain and snow."] = s.R["goods"]["What is precipitation?"]; row = rows[0]; g = s.R["goods"][row["q"]]
assert s.known(row, list(g["tokens"])) == list(g["tokens"]) and s.known(dict(row, q="Another one?"), list(g["tokens"])) is None and s.known(dict(row, long=0), list(g["tokens"])) is None
s.ag["grader"].counter.used = 0; keep_ = dict(g); g["tokens"] = list(reversed(g["tokens"])); assert s.known(row, list(row["tokens"])) is None; g.update(keep_)   # it shares no start with the reply, and calls are plenty: the new correction is read
print("3b. an approved explanation is used again")

# 3c. a chapter with only questions in it is taught from the teacher's own true sentences, never from a question
s.by["rain"]["statements"] = ["What falls from clouds?"]; assert s.true("rain") == [] and s.facts("rain", dict(rows[0], q="Another?")) == [] and s.facts("rain", rows[0]) == [g["tokens"]]
s.told([dict(id="rain", facts=["Rain falls from the clouds.", "What is rain?", ""]), dict(id="other", facts=["Nobody asked for this one."])], ["rain"])
assert s.true("rain") == ["Rain falls from the clouds."] and list(s.R["facts"]) == ["rain"] and back(s.facts("rain", dict(rows[0], q="Another?"))[0]) == "Rain falls from the clouds."
assert s.entry(dict(rows[0], cid="rain"))["meaning"] == "Rain falls from the clouds."
print("3c. true sentences, not questions, are what it learns from")

# 4. settings: short unless chosen, and old lessons without the setting still open
assert SE.DEFAULTS["answers"] == "short" and SE.DEFAULTS["longest"] == 120 and "answers" in SE.CHOICES
assert chapter({}, [idea("a", "apple")], {}).long == 0
print("4. short is the default"); print("all good")
