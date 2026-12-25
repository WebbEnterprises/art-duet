"""Duet Trainer v10: is a question fit for this model? Read blind before it is used, and a missed exam question is judged before any repair. No model, no keys."""
import os, runpy, sys, types, io, contextlib, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
with contextlib.redirect_stdout(io.StringIO()): T = types.SimpleNamespace(**runpy.run_path(os.path.join(os.path.dirname(os.path.abspath(__file__)), "test_duet10_exams.py")))
from art_server.duet_trainer_v10 import method as M, chapter as C, fair as F, agents as A
from art_server.duet_trainer_v10.board import Board
H, Reader = T.H, T.T.Reader
# 1. the rule: length for the model's size, either-or, two questions. A clue that says what the answer is not is no fault by itself
bad = ["Is it real GDP or nominal GDP?", "Which one is it: is it rain or is it snow?", "What is rain? What is snow?", "word " * 23 + "?"]; good = ["What need not last the same time each year?", "What do we call the goods or services a country makes?", "What falls from clouds as rain or snow?"]
assert all(F.awkward(q, 22) for q in bad) and not any(F.awkward(q, 22) for q in good), ([q for q in bad if not F.awkward(q, 22)], [q for q in good if F.awkward(q, 22)])
P = lambda n: types.SimpleNamespace(model=types.SimpleNamespace(parameters=lambda: [types.SimpleNamespace(numel=lambda: n)])); assert [F.room(P(int(n)))[0] for n in (8e8, 2e9, 7e9)] == [22, 28, 36]
print("1. how long a question may be goes by the size of the model")

class Blind(Reader):
    """`said`: what it answers to a question that it sees alone."""
    said, saw = {}, None
    def check(s, task): s.counter.used += 1; s.saw = (s.saw or []) + [task]; return dict(questions=[dict(dict(n=x["n"], answer="precipitation", clear=True, fits=True, why=""), **s.said.get(x["question"], {})) for x in task["questions"]])
def setup(said={}, qs=("Lesson one?",), used=0):
    r = Blind(used=used); r.said = said; s = T.T.make({q: "precipitation" for q in qs}, r, list(qs)); return s, r
# 2. the blind reader is told nothing but the questions
s, r = setup({"What falls?": dict(answer="snowball", clear=False, why="many things fall")}); s.blind.update(s.reads_blind(["What falls?", "What covers rain and snow?"])); assert set(r.saw[0]) == {"learner", "questions"} and all(set(x) == {"n", "question"} for x in r.saw[0]["questions"]) and "precipitation" not in str(r.saw)
assert "snowball" in s.astray("p", "What falls?") and not s.astray("p", "What covers rain and snow?") and s.reads_blind(["What falls?"]) == {} and r.counter.used == 1
print("2. the helper sees the questions and nothing else, once each")
# 3. an exam is read before it is sealed, and a question it took for something else isn't in it
W = "alpha bravo delta echo golf hotel india kilo lima mike november oscar papa quebec romeo sierra".split(); Q = [f"Sealed {w} about the grey cloud?" for w in W]
s, r = setup({Q[0]: dict(answer="thunder"), Q[1]: dict(clear=False, why="two answers fit")}); s.ag["examiner"] = types.SimpleNamespace(available=True, called="exam writer", counter=r.counter, call=lambda task, schema: dict(ideas=[dict(id="p", questions=Q)]))
got = [x["q"] for x in s.exam()]; assert len(got) >= 10 and Q[0] not in got and Q[1] not in got and len(r.saw) == 1, got
s, r = setup({q: dict(clear=False, why="two answers fit") for q in Q[2:]} | {Q[0]: dict(answer="thunder")}); s.ag["examiner"] = types.SimpleNamespace(available=True, called="exam writer", counter=r.counter, call=lambda task, schema: dict(ideas=[dict(id="p", questions=Q)]))
got = [x["q"] for x in s.exam()]; assert len(got) >= 10 and Q[1] in got and Q[0] not in got, got
print("3. a loose question never gets into the exam while there are better ones")
# 4. a missed exam question: judged first
def judged(rows, book, said={}, used=0):
    s, r = setup(said, used=used); s.book = {q: dict(hit=h) for q, h in book.items()}; ex = [dict(s.item("p", q), text="x", hit=h) for q, h in rows.items()]; E = {}; s.set_aside(E, ex); return s, r, E["aside"], ex
fair, negative, other, vague, open_ok, unread = "What covers rain and snow?", "What is not a kind of ice?", "What falls?", "What is it that comes?", "What does it not cover?", "What is water from the sky?"
s, r, aside, ex = judged({fair: False, negative: False, other: False, vague: False, open_ok: False, "Right?": True, unread: False}, {fair: False, negative: False, other: True, vague: False, open_ok: True}, {other: dict(answer="snowball"), vague: dict(clear=False, why="anything can come")})
assert set(aside) == {negative, other, vague} and "snowball" in aside[other] and "anything can come" in aside[vague] and r.counter.used == 1, aside
assert [bool(x.get("aside")) for x in ex] == [False, True, True, True, False, False, False] and not any(x["hit"] for x in ex if x.get("aside")) and len(s.R["too_hard"]["p"]) == 3
s, r, aside, _ = judged({fair: False}, {fair: False}); assert not aside
s, r, aside, _ = judged({negative: False, vague: False}, {negative: False, vague: False}, {vague: dict(clear=False, why="anything")}, used=20); assert set(aside) == {negative} and r.counter.used == 20
print("4. too hard means the model fails it with the facts in front of it and the question itself is at fault, or a reader took it for something else")
# 5. a whole lesson: still a miss in the score, never repaired as written, a simpler one asked instead, and a new exam follows
seen = []
real = C.Chapter.reload
def play(hard, plan):
    mind = {"Lesson?": "precipitation"}; r = Blind(); s = T.T.make(mind, r, ["Lesson?"]); s.B = Board(None) if False else s.B; fixed, wrote, n, heard = [], [], [0], []
    s.R.update(stage="exam", round=1, old_score="0/1", teaching=False, todo=["p"]); s.cfg["rounds"] = 5; M.tiny_edit = H.edits(mind, lambda q: {q: "precipitation"}, fixed)
    def exam():
        if n[0] >= len(plan): return None
        qs = [f"Exam{n[0]} number{i}?" for i in range(12)]; mind.update({q: "boiling" if i < plan[n[0]] else "precipitation" for i, q in enumerate(qs)}); r.said.update({q: dict(answer="snowball") for q in qs if q in hard}); n[0] += 1; return [s.item("p", q) for q in qs]
    def reload(rows, e=0): s.R["reason"] = None; no = H.say("something else"); s.book = [dict(x, **no, **M.score(no, x)) for x in rows[:e]]; return s.D.ask(rows), [dict(x, **no, **M.score(no, x)) for x in rows[:e]]
    def write(cids, why="", **k): wrote.append((list(cids), why, [x["question"] for x in (s.R.get("too_hard") or {}).get("p", [])])); s.R["words"]["p"]["fit"].append("Simpler?"); mind["Simpler?"] = "boiling"; s.R.get("too_hard", {}).pop("p", None)
    h = s.B.heard; s.B.heard = lambda rows, kind="lesson", *a: (heard.extend((x["q"], x.get("aside")) for x in rows if kind == "exam"), h(rows, kind, *a))[1]
    s.exam, s.reload, s.write, s.no_exam = exam, reload, write, lambda: "Nobody could write a new exam."; s.run_all(); return s, [q for q, _ in fixed], wrote, heard
hard = "Exam0 number0?"; s, fixed, wrote, heard = play({hard}, [2, 0]); E = s.R["exams"]
assert [(e["score"], e["of"]) for e in E] == [(10, 12), (12, 12)] and hard in E[0]["aside"] and hard not in fixed and "Exam0 number1?" in fixed and "Simpler?" in fixed, ([(e["score"], e["of"]) for e in E], fixed)
assert wrote == [(["p"], "missed", [hard])] and dict(heard)[hard] and s.R["status"] == "passed", (wrote, s.R["status"], s.R.get("note"))
print("5. it stays a miss in the score, is not repaired as written, and a simpler one takes its place before the next exam")
s, fixed, wrote, heard = play({hard}, [1, 0]); assert not any(q == hard for q in fixed) and [(e["score"]) for e in s.R["exams"]] == [11, 12] and s.R["status"] == "passed", (fixed, s.R.get("note"))
print("6. so does an exam whose only miss was too hard")
# 7. the lesson's own questions are read beside the lesson: one that is taken for something else is left out before it is asked
qs = [f"Lesson {w}?" for w in W[:8]]; s, r = setup({qs[6]: dict(answer="thunder"), qs[1]: dict(answer="thunder")}, qs); s.look_ahead(["p"]); s.ahead_[0].join(5); s.B.heard([dict(s.item("p", qs[1]), text="x", hit=True, exact=True)], "lesson"); s.looked(); W_ = s.R["words"]["p"]
assert qs[6] not in W_["fit"] and qs[6] in W_["old"] and qs[1] in W_["fit"] and r.counter.used == 1, W_
print("7. a lesson question it took for something else leaves before it is asked, and one already asked stays"); print("all good")
# the real writer: only the simpler question is added, nothing from the chapter's own leftovers
s = T.T.make({"Lesson?": "precipitation"}, Blind(), ["Lesson?"]); told = []; W = s.R["words"]["p"]; W["fit"], W["choose"], W["spare"] = ["Missed in the exam?"], [], []; s.R["too_hard"] = {"p": [dict(question="Too hard?", why="two steps")]}
class Teach:
    available = True
    class counter: limit, used = 10 ** 6, 0
    def call(t, x, *a, **k): told.append(x); return dict(ideas=[dict(id="p", ordinary=["What do we call water that falls from clouds?", "What is the name for rain and snow together?", "What word names wet weather from the sky?"], matching=[], checking=["What falls from a dark cloud?"])])
s.ag = dict(s.ag, teacher=Teach()); s.review = lambda items, near=(): {}; s.was_read = True; s.fresh = {}; s.write = types.MethodType(C.Chapter.write, s); s.write(["p"], why="missed", only=1)
assert W["fit"] == ["Missed in the exam?", "What do we call water that falls from clouds?"] and not W["choose"] and "p" not in s.R["too_hard"] and told[0]["ideas"][0]["too_hard"][0]["question"] == "Too hard?", (W, s.R["too_hard"])
print("6. in place of a question that was too hard, one simpler question is written and nothing else")
