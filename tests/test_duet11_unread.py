"""Duet Trainer v11: an answer nobody could read is never repaired and never scored, and the clock stands still while a lesson is held. No model, no keys."""
import os, runpy, sys, types, io, contextlib, inspect
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
with contextlib.redirect_stdout(io.StringIO()): T = types.SimpleNamespace(**runpy.run_path(os.path.join(os.path.dirname(os.path.abspath(__file__)), "test_duet11_meaning.py")))
from art_server.duet_trainer_v11 import method as M, agents as A, reading as RD, settings as SE, worker as W, chapter as C
H, NS, Reader, make = T.H, T.NS, T.Reader, T.make

# 1. the easier question's answer can't be read: nothing is taught for it, and the lesson goes on without calling anything a miss
order = []; mind = {"Hard?": "falling water", "Easy?": "wet stuff"}; s = make(mind, r := Reader({"falling water": dict(verdict="wrong", why="no")}), ["Hard?"])
s.R["eased"] = dict(p=[dict(q="Easy?")]); M.tiny_edit = H.edits(mind, lambda q: None, order); real = s.consult; s.consult = lambda e: [None] * len(e) if any(x["question"] == "Easy?" for x in e) else real(e)
s.one_by_one(["p"]); assert [q for q, _ in order].count("Easy?") == 0 and "Hard?" in [q for q, _ in order], order
print("1. an unread easier answer is not repaired")
# 2. the look-alike's own answer can't be read: it stays out of the repair
s = make({"Q?": "evaporation", "E?": "sun steam"}, Reader(raw=[A.R.RoleError("down")] * 9), ["Q?"], ("precipitation", "evaporation")); s.R["words"]["e"]["fit"] = ["E?"]; a = T.ask(s, "Q?"); assert s.twin("p", a) is None
print("2. an unread look-alike teaches nothing")
# 3. a name asked for in the form of a question with “do” is a name question; a real explanation isn't
assert RD.for_a_name("What do we call water that falls from clouds?") and RD.for_a_name("What do people call this change?") and not RD.for_a_name("Explain what we call evaporation.") and not RD.for_a_name("What does heat do to a puddle?") and not RD.for_a_name("Why is it called dew?")
print("3. “What do we call it?” asks for a name")
# 4. a call limit of nought leaves the marking to the key; a small one still reads
s = make({"Q?": "falling water"}, r := Reader(), ["Q?"]); r.counter.limit = 0; assert not s.chosen(); x = T.ask(s, "Q?"); assert not x["hit"] and not x.get("open")
s = make({"Q?": "falling water"}, r := Reader({"falling water": dict(verdict="right", why="same")}), ["Q?"]); r.counter.limit = 5; assert T.ask(s, "Q?")["hit"]
print("4. a small call limit still lets answers be read")
# 5. the clock: a lesson ended from outside ran until its last change, and one that finished keeps its own figure
at = lambda t: __import__("time").strftime("%Y-%m-%dT%H:%M:%SZ", __import__("time").gmtime(t))
assert SE.hours(dict(open=[1000, .5], wall_hours=.01), dict(updated=at(1000 + 1800))) == 1. and SE.hours(dict(wall_hours=.7, open=None), dict(updated=at(9e8))) == .7 and SE.hours({}, {}) == 0
print("5. the clock counts work, not waiting")
# 6. a taught model whose own old answers were never asked doesn't pass its short list on as what it knew
import tempfile, json
d = tempfile.mkdtemp(); m = os.path.join(d, "export", "model"); os.makedirs(m); json.dump(dict(rows=[dict(q="Q?", forms=["a"])], out=[]), open(os.path.join(m, "protected.json"), "w")); keep = W.RU.list_runs; W.RU.list_runs = lambda *a, **k: []
json.dump(dict(protected=[], quiet=[], wait=True), open(os.path.join(d, "start.json"), "w")); assert W.before(m, None, "x") is None
json.dump(dict(protected=[], quiet=[]), open(os.path.join(d, "start.json"), "w")); assert len(W.before(m, None, "x")["protected"]) == 1; W.RU.list_runs = keep
print("6. a list that was never asked is not passed on")
# 7. nobody could read the first exam: it has no score, leaves nothing behind, and a later perfect exam passes
mind = {}; r = Reader({"falling water": dict(verdict="right", why="same")}, raw=[A.R.RoleError("down")] * 2); s = make(mind, r, ["Lesson?"]); mind["Lesson?"] = "precipitation"; n = [0]
s.R.update(stage="exam", round=1, old_score="0/1", teaching=False, todo=["p"]); s.cfg["rounds"] = 3; M.tiny_edit = H.edits(mind, lambda q: None, [])
def exam(): n[0] += 1; qs = [f"Exam{n[0]} number{i}?" for i in range(12)]; mind.update({q: "falling water" for q in qs}); return [s.item("p", q) for q in qs]
def reload(rows, e=0): s.R["reason"] = None; no = H.say("something else"); return s.D.ask(rows), [dict(x, **no, **M.score(no, x)) for x in rows[:e]]
s.exam, s.reload = exam, reload; s.run_all(); assert len(s.R["exams"][-1]["unread"]) == 12 and s.R["exams"][-1]["unread"][0]["reply"]; assert s.R["status"] == "open" and "could not be graded" in s.R["note"] and not s.unread and not s.R["exams"][-1].get("hits"), (s.R["status"], s.R.get("note"), s.unread)
s.cfg["more"] = 1; s.cfg["rounds"] = 6; r.counter.limit = 40; s.run_all(); assert s.R["status"] == "passed" and s.R["new_score"] == "12/12" and n[0] == 2, (s.R["status"], s.R["new_score"], n, s.R.get("note"))
print("7. an exam nobody could read has no score, and the next one can pass")
print("all good")

# 8. the exam's own process breaks off: nobody saw an answer, so its questions go back and the next exam is the very same one
mind = {}; s = make(mind, Reader(), ["Lesson?"]); qs = [f"Kept number{i}?" for i in range(3)]; s.R["exams"].append(dict(qs=qs, cids=["p"] * 3, prints=[])); C.RU.write_json(s.vault, {"p": ["Later?"]})
def broke(*a): raise C.Late("too long")
s.reload = broke
try: s.sitting([s.item("p", q) for q in qs], []); assert 0
except C.Late: pass
assert not s.R["exams"] and C.RU.read_json(s.vault, {}) == {"p": qs + ["Later?"]}, C.RU.read_json(s.vault, {})
print("8. an exam that broke off is given again, with the same questions")
# 9. a kept edit is settled even when the answer to its question can't be read yet
s = make({"Q?": "wet stuff"}, Reader(), ["Q?"]); r0 = dict(T.ask(s, "Q?"), hit=False, open=False); done = []; s.aims = lambda *a, **k: [1]; s.mates = lambda *a: []; s.twin = lambda *a: None
def tiny(*a, **k): s.now = [dict(r0, open=True)]; return True
s.tiny = tiny; s.settle = lambda c, r, now: done.append(now["q"]) or now; keep = M.row_of; M.row_of = lambda L, r, a: r; out = s.tries("p", r0); M.row_of = keep; assert done == ["Q?"] and out["open"]
print("9. a kept edit is settled while its answer waits for a reader")
# 10. questions are read blind in small parts, and one part that fails leaves the others read
class Check:
    available = True; n = []
    def check(s, d):
        s.n.append(len(d["questions"]))
        if len(s.n) == 2: raise A.R.RoleError("down")
        return dict(questions=[dict(n=x["n"], answer=x["question"][:9], clear=True, fits=True, why="") for x in d["questions"]])
s.ag["checker"] = Check(); got = s.reads_blind([f"Item {i:03d} what?" for i in range(50)]); assert Check.n == [20, 20, 10] and len(got) == 30 and all(b["said"] == q[:9].strip() for q, b in got.items()), (Check.n, len(got))
print("10. the question checker reads 20 at a time")
# 11. when an old answer broke, what the last edit was made for is held first
s.made = {"B?"}; s.D.recent = [dict(q="A?"), dict(q="B?"), dict(q="C?")]; assert [r["q"] for r in s.just_taught()] == ["B?", "A?", "C?"]
print("11. a repair of an old answer holds what was just taught")
# 12. a helper that declines a set of questions doesn't leave them unchecked: another one, on another model, reads them
class No:
    available, called, cfg = True, "question checker", dict(provider="x", model="one"); n = 0
    def check(s, d): s.n += 1; raise A.R.RoleError("The overseer model declined this request.")
class Yes(No):
    called, cfg = "grader", dict(provider="x", model="two")
    def check(s, d): s.n += 1; return dict(questions=[dict(n=x["n"], answer="bile", clear=False, fits=False, why="two organs fit") for x in d["questions"]])
no, yes, twin = No(), Yes(), No(); s.R["blind"] = {}; s.ag.update(checker=no, reviewer=twin, grader=yes); s.ag.pop("teacher", None); lines = []; s.log = lines.append
got = s.reads_blind(["Which organ stores bile?"]); assert got["Which organ stores bile?"]["why"] == "two organs fit" and no.n == 1 and yes.n == 1 and twin.n == 0, (got, no.n, yes.n, twin.n)
assert "declined" in lines[0] and "Another helper is asked" in lines[0], lines
s.ag["grader"] = twin; assert s.reads_blind(["Which organ makes bile?"]) == {} and twin.n == 0   # the same model again would only decline again
ag = A.Agent.__new__(A.Agent); ag.kind_of.__func__; ag.long, ag.job, ag.own = False, "grader", None; ag.kind_of(False); assert ag.standing_in("reviewer").system.endswith(A.PROMPTS["reviewer"]) and ag.system.endswith(A.PROMPTS["grader"])
print("12. a declined question check goes to another helper")
