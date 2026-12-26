"""Duet Trainer v10: the finish mark under Admin. 100% is how it has always worked; a lower one ends the lesson once its exam reaches it and every miss is fixed. Made-up learner, no model, no keys."""
import contextlib, io, os, runpy, sys, types
here = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, here)
with contextlib.redirect_stdout(io.StringIO()): X = types.SimpleNamespace(**runpy.run_path(os.path.join(here, "test_duet10_exams.py")))
from art_server.duet_trainer_v10 import settings as SE, chapter as C, worker as W
import inspect
src = inspect.getsource(X.play)
def play(mark, plan, **k):
    """The same lesson as in the exam tests, with a finish mark set."""
    ns = dict(X.play.__globals__); exec(src.replace('s.cfg["rounds"] = rounds', f's.cfg.update(rounds=rounds, finish={mark})'), ns); return ns["play"](plan, **k)
assert [SE.reach(12, m) for m in SE.MARKS] == [12, 12, 11, 11, 10] and SE.reach(20, 95) == 19 and SE.DEFAULTS["finish"] == 100
for bad in (99, 0, 101, True, "90", 87):
    try: SE.merge(dict(finish=bad)); raise SystemExit(f"took {bad}")
    except ValueError: pass
print("1. five marks and nothing else, and 100 unless somebody picks another")
s, ex, fixed, mind = play(100, [1, 0]); assert ex == [(11, 12), (12, 12)] and s.R["status"] == "passed" and not s.R.get("closed")
s, ex, fixed, mind = play(95, [1, 0]); assert ex == [(11, 12), (12, 12)] and not s.R.get("closed"), ex
print("2. at 100% a miss still means a new exam, and at 95% of twelve questions too")
s, ex, fixed, mind = play(90, [1, 0]); assert ex == [(11, 12)] and s.R["status"] == "passed" and s.R["closed"] and not s.R["more_to_do"] and not s.R.get("end") and fixed == ["Exam0 number0?"] and mind[fixed[0]] == "precipitation" and "finish mark is 90%" in s.R["note"] and "was fixed after" in s.R["note"], (ex, s.R["status"], s.R.get("note"), fixed)
print("3. at 90% the miss is fixed first, and then the lesson is done with no new exam")
s, ex, fixed, mind = play(90, [2, 0]); assert ex == [(10, 12), (12, 12)] and s.R["passed"]["exam"] == 2 and not s.R.get("closed"), ex
s, ex, fixed, mind = play(80, [2, 0]); assert ex == [(10, 12)] and s.R["passed"]["score"] == 10 and s.R["closed"] and len(fixed) == 2 and "2 questions it missed were fixed" in s.R["note"], (ex, s.R.get("note"))
s, ex, fixed, mind = play(80, [3, 0]); assert ex == [(9, 12), (12, 12)], ex
print("4. a mark below 90% is also what passes, and one short of it goes on")
s, ex, fixed, mind = play(90, [1], rounds=1); assert s.R["closed"] and not s.R["more_to_do"] and "rounds" not in s.R["note"], s.R.get("note")
print("5. on the last round it ends as finished, not as out of rounds")
s, ex, fixed, mind = play(90, [1, 0], heal=False); assert ex == [(11, 12)] and s.R["more_to_do"] and "would not hold" in s.R["note"] and not s.R.get("closed"), s.R.get("note")
s.cfg.update(more=1, rounds=6); C.M.tiny_edit = X.H.edits(mind, lambda q: {q: "precipitation"}, []); s.run_all(); assert s.R["status"] == "passed" and len(s.R["exams"]) == 1 and s.R["closed"] and not s.R["more_to_do"], (s.R["status"], s.R.get("note"))
print("6. a miss that won't hold keeps the lesson open, and Resume finishes it once it's fixed")
assert 'not rec.get("closed")' in inspect.getsource(W), "the version that sat the exam must stay downloadable"
print("all good")
