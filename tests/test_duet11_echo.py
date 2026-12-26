"""A missed exam question that was put right is followed by a new little story with the same answer, before the next exam. Short and Long. No model."""
import contextlib, io, os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__)))); sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from types import SimpleNamespace as NS
with contextlib.redirect_stdout(io.StringIO()): import test_duet11_hard_cases as H   # its stand-ins, after its own checks pass
M = H.M; M.row_of = lambda L, r, tg, **k: dict(r, tg=list(tg))
from art_server.duet_trainer_v11 import echo as EC, settings as SE

W = {}   # the new wordings the stand-in teacher writes for a missed question
class Teacher:
    called, down, missed = "agent", False, 0
    def __init__(t, write, on=True): t.write, t.available, t.asked, t.counter = write, on, [], NS(limit=10 ** 6, used=0)
    def call(t, task, shape, kind="", **k):
        if kind != "Exam stories": raise H.C.A.R.RoleError("only stories here")
        t.counter.used += 1; t.asked.append((kind, task)); return dict(items=[dict(n=x["n"], wordings=list(W.get(x["missed"], ())), stories=[dict(story=a, answer=b) for a, b in t.write(x)]) for x in task["items"]])

def lesson(mind, plan, write, missed=("Exam 1?",), on=True, echo=True, aside=(), spare=(), **cfg):
    order = []; T = Teacher(write, on); s = H.chapter(mind, [H.idea("a", "apple")], dict(a=(list(missed), [])), teacher=T); s.cfg.update(cfg, echo=echo); s.way = "one"
    s.R["words"]["a"]["spare"] = list(spare); s.R["exams"] = [dict(qs=list(missed) + ["Exam ok?"], cids=["a"] * (len(missed) + 1), hits=[False] * len(missed) + [True], aside={q: "too hard" for q in aside}, prints=[])]
    M.tiny_edit = H.edits(mind, plan, order); s.listed = lambda cids: None; heard = []; ask = s.ask1
    s.ask1 = lambda c, q, *a, **k: (heard.append(q), ask(c, q, *a, **k))[1]; s.one_by_one(["a"]); return s, T, order, heard

two = lambda x: [("Tom has a red round fruit in his lunch box. What fruit is it?", "apple"), ("Ann picks a crisp fruit from a tree. What fruit is it?", "apple"), ("Sam eats an apple. What did he eat?", "apple")]
S1, S2 = two(0)[0][0], two(0)[1][0]
fix = lambda q: {q: "apple"}

# 1. fixed, then the story: right by itself, so one story is enough and it is held from now on
s, T, order, heard = lesson({"Exam 1?": "wrong", S1: "apple", S2: "apple"}, fix, two)
assert [q for q, _ in order] == ["Exam 1?"] and heard.count(S1) == 1 and S2 not in heard and heard.index("Exam 1?") < heard.index(S1), (order, heard)
assert len(T.asked) == 1 and T.asked[0][0] == "Exam stories" and s.holds(S1), T.asked
assert "Sam eats an apple. What did he eat?" not in [x["q"] for x in s.R["echo"]["Exam 1?"]["stories"]], "a story that says its own answer got through"
print("1. the miss was fixed, and its story came right by itself and is held")

# 2. a story it misses is repaired too, and a second one it never saw follows
s, T, order, heard = lesson({"Exam 1?": "wrong", S1: "wrong", S2: "apple"}, fix, two)
assert [q for q, _ in order] == ["Exam 1?", S1] and heard.index(S1) < heard.index(S2) and s.R["echo"]["Exam 1?"]["asked"] == [[S1, False], [S2, True]], (order, heard)
print("2. a missed story was repaired, and the next new story came right")

# 3. every missed question has its own, one call for all, and one set aside as too hard has none
s, T, order, heard = lesson({"Exam 1?": "wrong", "Exam 2?": "wrong", "Exam 3?": "wrong", S1: "apple", "Kim bites a crunchy fruit at noon. What fruit is it?": "apple"}, fix, lambda x: [(S1, "apple")] if x["missed"] == "Exam 1?" else [("Kim bites a crunchy fruit at noon. What fruit is it?", "apple")], missed=("Exam 1?", "Exam 2?", "Exam 3?"), aside=("Exam 3?",))
assert len(T.asked) == 1 and len(T.asked[0][1]["items"]) == 2 and set(s.R["echo"]) == {"Exam 1?", "Exam 2?"} and all(x["done"] and x["asked"] for x in s.R["echo"].values()), s.R["echo"]
print("3. two missed questions, one call, a story each; the one set aside had none")

# 4. a miss that no edit fixed has no story yet: it waits until its answer is right
s, T, order, heard = lesson({"Exam 1?": "wrong", S1: "apple"}, lambda q: None, two); assert S1 not in heard and not s.R["echo"]["Exam 1?"]["done"]
s.hold([dict(s.ask1("a", S1), q="Exam 1?")]); s.echo_rest(["a"]); assert s.R["echo"]["Exam 1?"]["done"] and S1 in heard; n = len(heard); s.echo_rest(["a"]); assert len(heard) == n
print("4. a question that came right late had its story before the exam, and only once")

# 5. no teacher: an unused wording of the lesson stands in. Off: nothing is asked
s, T, order, heard = lesson({"Exam 1?": "wrong", "Spare one?": "apple"}, fix, two, on=False, spare=["Spare one?"]); assert "Spare one?" in heard and not T.asked and not s.R["words"]["a"]["spare"]
s, T, order, heard = lesson({"Exam 1?": "wrong", S1: "apple"}, fix, two, echo=False); assert not T.asked and S1 not in heard and SE.DEFAULTS["echo"] is True
print("5. without a teacher an unused wording stood in; with the step off nothing was asked")

# 6. a long story that already says its answer is not used
assert EC.told("The fibula is thin and lies beside the shin bone. What is it like?", "The fibula is thin.", "") and not EC.told("Tom touched the outside of his leg. Which bone was there?", "The fibula is on the outside.", "")
print("6. a story that already says the long answer is told apart from one that doesn't")

# 7. a new wording must come right by itself first: a missed one is repaired and the next one follows, and the story comes last
W["Exam 1?"] = ["Which fruit did Ann pick today?", "Which red fruit is crisp?", "Which fruit grows on this tree?"]; w1, w2, w3 = W["Exam 1?"]
s, T, order, heard = lesson({"Exam 1?": "wrong", w1: "wrong", w2: "apple", w3: "apple", S1: "apple"}, fix, two)
assert [q for q, _ in order] == ["Exam 1?", w1] and heard.index("Exam 1?") < heard.index(w1) < heard.index(w2) < heard.index(S1) and w3 not in heard, (order, heard)
x = s.R["echo"]["Exam 1?"]; assert x["passed"] and x["done"] and x["tried"] == [[w1, False], [w2, True]] and s.holds(w2), x
s, T, order, heard = lesson({"Exam 1?": "wrong", w1: "apple", w2: "wrong", w3: "apple", S1: "apple"}, fix, two, echo_words=2)
assert s.R["echo"]["Exam 1?"]["tried"] == [[w1, True], [w2, False], [w3, True]] and heard.index(w3) < heard.index(S1), heard
print("7. a new wording had to come right by itself before the story: one, or two when two are asked for")

# 8. none comes right: it ends, says so, and the exam is not held up for ever
s, T, order, heard = lesson({"Exam 1?": "wrong", w1: "wrong", w2: "wrong", w3: "wrong", S1: "apple"}, fix, two)
assert not s.R["echo"]["Exam 1?"]["passed"] and s.R["echo"]["Exam 1?"]["done"] and S1 in heard, s.R["echo"]
print("8. with no wording right by itself it repaired each, went on to the story and said so")

# 9. a story of three or four sentences is let through only when it is asked for
tale = "Tom has a garden behind his house. A tall tree stands in it. In autumn a red round fruit falls on the grass. Tom picks it up and takes a crisp bite. What fruit is it?"
for size, there in (("short", False), ("long", True)):
    s, T, order, heard = lesson({"Exam 1?": "wrong", w1: "apple", tale: "apple"}, fix, lambda x: [(tale, "apple")], echo_story=size); assert (tale in heard) == there and ("three or four" in T.asked[0][1]["ask"]) == there, (size, heard)
print("9. a longer story is asked only when the lesson is set to it")
# 10. the page is told what each missed exam question was given after its repair
from art_server.duet_trainer_v11 import routes as RT
assert RT.after(None) is None and RT.after(dict(need=2, tried=[["a?", False], ["b?", True], ["c?", True]], asked=[["s?", True]], done=True)) == dict(need=2, done=True, wordings=[False, True, True], stories=[True])
js = open(os.path.join(os.path.dirname(RT.__file__), "ui", "app.js"), encoding="utf-8").read(); assert "afterMiss(x.after)" in js and "echo_words:" in js and "echo_story:" in js
print("10. the page shows the new wordings and the story under a missed exam question")
