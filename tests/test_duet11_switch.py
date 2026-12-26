"""Duet Trainer v11: the Answers switch during a lesson, and short questions first with the long ones built on them. No model, no keys. python tests/test_duet11_switch.py"""
import os
src = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "test_duet11_long.py")).read().split("\n# 1. ")[0]; exec(compile(src, "long's stand-ins", "exec"))
from art_server.duet_trainer_v11 import kinds as K
SHORT = ["What do we call rain and snow?", "Which word covers hail?"]; EXPLAIN = ["Why does a puddle form after a storm?", "What happens when a cloud gets heavy?"]
class Reader(Grader):
    """Also keeps which kind each call was for."""
    def __init__(s, *a, **k): super().__init__(*a, **k); s.kinds = []
    def kind_of(s, long): s.long = long
    def read(s, task, prompt=None, long=None): s.kinds.append((long, [("wants" in x) for x in task["replies"]])); return super().read(task)

def lesson(answers, mind, words, folder=None, **ag):
    keep = C.Chapter.__init__
    def init(s, D, ch, n, cfg, *a, **k): keep(s, D, ch, n, dict(cfg, max_calls=50, answers=answers, longest=120), *a, **k); s.run = s.dir if hasattr(s, "dir") else s.folder if hasattr(s, "folder") else folder
    C.Chapter.__init__ = init; x = idea("rain", "precipitation"); x["statements"] = ["Rain, snow and hail are precipitation.", "Precipitation is water that falls from clouds."]
    try: return chapter(mind, [x], words, Reader(limit=50), folder, **ag)
    finally: C.Chapter.__init__ = keep

# 1. one kind: no halves, and the record says nothing about them
for a, n in (("short", 0), ("long", 120)):
    s = lesson(a, {}, dict(rain=(SHORT, []))); assert not s.mixed and list(s.by) == ["rain"] and s.long == n and "halves" not in s.R and s.half("rain") is None
print("1. a lesson of one kind is as it was")

# 2. both: every idea has a short half and a long one, the short one first
s = lesson("both", {}, {"rain": (SHORT, []), "rain#long": (EXPLAIN, [])}); assert s.mixed and [c["id"] for c in s.C] == ["rain", "rain#long"] and [bool(c["long"]) for c in s.C] == [False, True] and s.half("rain") == "rain#long" and s.long == 0
assert [(bool(k), v) for k, v in s.split(["rain#long", "rain"])] == [(False, ["rain"]), (True, ["rain#long"])] and s.kind("rain#long") == 120 and [bool(s.item(c, "Why?").get("long")) for c in ("rain", "rain#long")] == [False, True]
seen = []
with s.as_kind(120): seen.append((s.long, s.ag["grader"].long))
assert seen == [(120, True)] and s.long == 0 and s.ag["grader"].long is False
assert [(c, bool(s.long)) for c in s.each(["rain", "rain#long", "rain"])] == [("rain", False), ("rain#long", True), ("rain", False)] and s.long == 0
print("2. both: each idea by name, then the same idea explained")

# 3. one exam holds both kinds, and a long question is written from the short ones of its idea
asks = []
def writes(task, schema):
    asks.append(task); x = task["ideas"][0]; deep = x["id"].endswith("#long"); W = "red blue green tall small wet dry cold warm old new loud".split()
    return dict(ideas=[dict(id=x["id"], questions=[(f"Why would the {w} boots by the {W[-i - 1]} door need a wipe?" if deep else f"What falls on the {w} roof by the {W[-i - 1]} barn?") for i, w in enumerate(W)])])
s.D.L.reply_many = lambda qs, **k: [say("precipitation falls") for _ in qs]   # the model can answer them with the facts in front of it
s.ag["examiner"] = NS(available=True, called="exam writer", counter=NS(limit=50, used=0), call=writes); rows = s.exam(); at = [bool(r.get("long")) for r in rows]
assert at == sorted(at) and 0 < sum(at) < len(at) and len(at) >= 10, at
assert len(asks) == 2 and "short_questions" not in asks[0]["ideas"][0] and any("roof" in q for q in asks[1]["ideas"][0]["short_questions"]) and "one step deeper" in asks[1]["ask"], asks[1]
print(f"3. one exam: {at.count(False)} short questions, then {at.count(True)} built on them")

# 4. names and explanations are read in calls of their own, and every verdict comes back to its own answer
g = s.ag["grader"]; g.kinds.clear(); g.false = ("precipitation is hot",)
mind = {SHORT[0]: "precipitation", EXPLAIN[0]: "precipitation is hot", EXPLAIN[1]: "precipitation falls", SHORT[1]: "snow"}; s.D.ask([s.item("rain", q) for q in SHORT])
assert all(len({w for w in v}) == 1 and (k is None or bool(k) == v[0]) for k, v in g.kinds), g.kinds
print("4. each kind is read by its own rules")

# 5. the switch is moved in the middle: the lesson stops only at a safe point, keeps what it learned, and asks the new kind from the next question
folder = tempfile.mkdtemp(); mind = {SHORT[0]: "precipitation"}; s = lesson("short", mind, dict(rain=(list(SHORT), ["Which word names sleet?"])), folder); s.run = folder; s.switch_here()
row = s.item("rain", SHORT[0]); s.D.protect([dict(row, **say("precipitation"), hit=True)]); s.R.update(todo=["rain"], reason=[5, 5, 8]); s.save(); open(os.path.join(folder, K.FLAG), "w").write("long")
try: s.switch_here(); raise SystemExit("it went on")
except K.Switch: pass
os.remove(os.path.join(folder, K.FLAG)); D = s.D
t = lesson("long", mind, dict(rain=(SHORT, [])), folder); t.run = folder; t.D.rows = D.rows; made = []
def write(cids, *a, **k): made.extend(cids); [t.R["words"].__setitem__(c, dict(fit=list(EXPLAIN), choose=[], old=[], spare=[])) for c in cids]
t.write, t.look_ahead = write, lambda cids: None; assert t.mixed and [c["id"] for c in t.C] == ["rain#long"] and t.long == 120
t.changed(); assert made == ["rain#long"] and t.R["todo"] == ["rain#long"] and t.R["now"] == "long" and t.R["switches"][0]["to"] == "long", (made, t.R["todo"])
W = t.R["words"]["rain"]; assert W["later"] and not set(W["later"]) & set(W["fit"] + W["choose"]) and SHORT[0] not in W["later"] and [r["q"] for r in t.D.rows if not r["quiet"]] == [SHORT[0]] and not t.D.rows[0].get("long"), W
assert any("Answers are now Long" in e.get("text", "") for e in t.events()), t.events()[-1]
t.changed(); assert made == ["rain#long"] and len(t.R["switches"]) == 1; t.save()
print("5. Short to Long: the next question is long, the learned short answer is still held as a short one")

# 6. and on to both: the short questions that were waiting come back, nothing is written twice
u = lesson("both", mind, {}, folder); u.run = folder; u.D.rows = D.rows; made = []; u.write, u.look_ahead = (lambda cids, *a, **k: made.extend(cids)), lambda cids: None; late = list(W["later"]); u.changed()
assert not made and set(late) <= set(u.R["words"]["rain"]["fit"]) and "later" not in u.R["words"]["rain"] and u.R["todo"][0] == "rain" and "rain#long" in u.R["todo"], (made, u.R["todo"], u.R["words"]["rain"])
print("6. Long to Short, then Long: what was put aside is asked again, short first")

# 7. an older record, saved before the switch existed, goes on as it was
f2 = tempfile.mkdtemp(); v = lesson("short", {}, dict(rain=(SHORT, [])), f2); v.R.pop("now", None); v.save(); w = lesson("short", {}, {}, f2); before = json.dumps(w.R["words"]); w.changed(); assert not w.mixed and json.dumps(w.R["words"]) == before and "now" not in w.R
assert set(SE.CHOICES["answers"]) == {"short", "long", "both"} and SE.DEFAULTS["answers"] == "short" and SE.merge(dict(answers="both"), "art")["answers"] == "both"
print("7. older lessons go on as they were")

# 8. a missed exam question that waited while the other kind was on comes back when its kind does, and what was just chosen always goes first
s = lesson("both", {}, {"rain": ([], []), "rain#long": (list(EXPLAIN), [])}); s.R.update(stage="teach", now="both", todo=[], review=[]); s.R["words"]["rain"].update(fit=["Name the water that falls from clouds?"], old=["seen"]); s.R["exams"] = [dict(qs=["Name the water that falls from clouds?"], cids=["rain"], prints=[], hits=[False])]
s.cfg["answers"] = "short"; s.C = [s.by["rain"]]; s.write = lambda *a, **k: None; s.changed(); assert s.R["todo"] == ["rain"], s.R["todo"]
s.R["review"] = [dict(cid="rain", q="Name the water that falls from clouds?")]; s.cfg["answers"] = "long"; s.C = [s.by["rain#long"]]; s.changed(); assert s.R["todo"] == ["rain#long", "rain"], s.R["todo"]
print("8. a missed exam question keeps its place through the switch, behind the kind just chosen")

# 9. the little story after a missed exam question is of the kind the question was, in one lesson with both
class Teacher:
    available, called, down, missed = True, "agent", False, 0
    def __init__(t): t.long, t.asked, t.counter = False, [], NS(limit=10 ** 6, used=0)
    def kind_of(t, long): t.long = long
    def call(t, task, shape, kind="", **k): t.asked.append((kind, t.long, task["ask"])); return dict(items=[dict(n=x["n"], stories=[dict(story="Ann stood outside when a storm began. Why did her coat get wet?", answer="Rain fell from the clouds.") if t.long else dict(story="Tom saw rain and snow fall from a cloud. What is the one name for both?", answer="precipitation")]) for x in task["items"]])
T = Teacher(); s = lesson("both", {}, {"rain": (["Exam short?"], []), "rain#long": (["Exam long?"], [])}, teacher=T); s.way = "one"; s.R["exams"] = [dict(qs=["Exam short?", "Exam long?"], cids=["rain", "rain#long"], hits=[False, False], prints=[])]; s.reads_blind = lambda qs: {}
s.cfg["echo"] = True; s.echo_stories(["rain", "rain#long"]); assert [(k, bool(l)) for k, l, _ in T.asked] == [("Exam stories", False), ("Exam stories", True)] and "always the idea's term" in T.asked[0][2] and "one plain sentence" in T.asked[1][2], T.asked
assert [x["q"] for x in s.R["echo"]["Exam short?"]["stories"]] == ["Tom saw rain and snow fall from a cloud. What is the one name for both?"] and [x["q"] for x in s.R["echo"]["Exam long?"]["stories"]] == ["Ann stood outside when a storm began. Why did her coat get wet?"]
print("9. a missed short question gets a story that ends with the name, a missed long one a story that ends with the explanation")
