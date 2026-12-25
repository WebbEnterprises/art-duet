"""Duet Trainer v10: a passed exam with misses goes back to repair, is saved, and a brand new exam follows. Made-up learner, no model, no keys."""
import os, runpy, sys, types, io, contextlib
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
with contextlib.redirect_stdout(io.StringIO()): T = types.SimpleNamespace(**runpy.run_path(os.path.join(os.path.dirname(os.path.abspath(__file__)), "test_duet10_meaning.py")))
from art_server.duet_trainer_v10 import method as M, chapter as C
H = T.H
def play(plan, rounds=3, write=None, heal=True, limit=20):
    """plan: how many of twelve each exam misses. `heal`: whether a repair works."""
    mind = {"Lesson?": "precipitation"}; r = T.Reader(); s = T.make(mind, r, ["Lesson?"]); s.seen = []; n = [0]; fixed = []; r.counter.limit = limit
    s.R.update(stage="exam", round=1, old_score="0/1", teaching=False, todo=["p"]); s.cfg["rounds"] = rounds; M.tiny_edit = H.edits(mind, lambda q: {q: "precipitation"} if heal else None, fixed)
    def exam():
        if n[0] >= len(plan): return None
        qs = [f"Exam{n[0]} number{i}?" for i in range(12)]; mind.update({q: "boiling" if i < plan[n[0]] else "precipitation" for i, q in enumerate(qs)}); n[0] += 1; s.seen += qs; return [s.item("p", q) for q in qs]
    def reload(rows, e=0): s.R["reason"] = None; no = H.say("something else"); return s.D.ask(rows), [dict(x, **no, **M.score(no, x)) for x in rows[:e]]
    s.exam, s.reload, s.write, s.no_exam, s.states = exam, reload, lambda *a, **k: None, lambda: "Nobody could write a new exam.", []; s.run_all(); return s, [(e["score"], e["of"]) for e in s.R["exams"]], [q for q, _ in fixed], mind
s, ex, fixed, mind = play([0]); assert s.R["status"] == "passed" and ex == [(12, 12)] and not fixed and not s.R.get("more_to_do")
print("1. a perfect exam ends the lesson")
s, ex, fixed, mind = play([1, 0]); assert s.R["status"] == "passed" and ex == [(11, 12), (12, 12)] and fixed == ["Exam0 number0?"] and mind[fixed[0]] == "precipitation" and s.R["passed"]["score"] == 11 and not s.R.get("more_to_do") and len(set(s.seen)) == 24, (ex, fixed, s.R["status"], s.R.get("note"))
print("2. passed with one miss: the whole exam first, then its repair, then a brand new exam")
s, ex, fixed, mind = play([1, 1, 1]); assert s.R["status"] == "passed" and ex == [(11, 12)] * 3 and s.R["more_to_do"] and "It passed exam 1 with 11 of 12." in s.R["note"] and "rounds" in s.R["note"], (ex, s.R["status"], s.R.get("note"))
print("3. at the round limit it stays passed, and what is left is named")
s, ex, fixed, mind = play([1, 3], rounds=2); assert s.R["status"] == "passed" and ex == [(11, 12), (9, 12)] and "came out lower, 9 of 12" in s.R["note"], (ex, s.R.get("note"))
print("4. a later exam below 90% is told, and the pass stands")
s, ex, fixed, mind = play([3, 1, 0], rounds=4); assert s.R["status"] == "passed" and ex == [(9, 12), (11, 12), (12, 12)] and s.R["passed"]["exam"] == 2, (ex, s.R.get("note"))
s, ex, fixed, mind = play([3, 3], rounds=2); assert s.R["status"] == "open" and not s.R.get("passed"), (ex, s.R.get("note"))
print("5. below 90% is no pass until an exam reaches it")
s, ex, fixed, mind = play([1]); assert s.R["status"] == "passed" and s.R["more_to_do"] and "Nobody could write" in s.R["note"] and mind["Exam0 number0?"] == "precipitation", s.R.get("note")
print("6. nobody to write the next exam: the repair is kept, and it says so")
s, ex, fixed, mind = play([1, 0], heal=False); assert s.R["status"] == "passed" and ex == [(11, 12)] and s.R["more_to_do"] and "would not hold" in s.R["note"], (ex, s.R["status"], s.R.get("note"))
s.cfg["more"] = 1; s.cfg["rounds"] = 6; M.tiny_edit = H.edits(mind, lambda q: {q: "precipitation"}, []); s.run_all(); assert s.R["status"] == "passed" and [(e["score"]) for e in s.R["exams"]] == [11, 12] and not s.R["more_to_do"], (s.R["exams"][-1].get("score"), s.R.get("note"))
print("7. a miss that won't hold is named, and Resume takes it up again")
# ---- what the second review found ----
s, ex, fixed, mind = play([0], limit=1); s.R.update(status=None, exams=[], stage="exam"); s.ag["grader"].counter.used = 1; asked = []; s.exam = lambda: asked.append(1); del s.no_exam; s.run_all()
assert not asked and s.R["status"] == "open" and "helper calls" in s.R["note"], (asked, s.R.get("status"), s.R.get("note"))
print("8. no exam is given when no call is left to mark it, so its questions stay unused")
s, *_ = play([0]); i = s.D.guarded[0]; q = s.D.rows[i]["q"]; s.recheck = lambda *a, **k: {i}
s.R["was_out"] = [q]; assert q not in [r["q"] for r in s.gate()]
s.R["was_out"] = []; assert q in [r["q"] for r in s.gate()]
print("9. an old answer an earlier subject lost is no bar for this one, one lost here is")
s, *_ = play([0]); s.R["exams"] = []; q = "Which change makes drops fall from a grey cloud?"; s.R["sealed"] = None
s.D.rows.append(dict(s.D.rows[0], q=q, cid="p", quiet=False)); _, _, _, ok = s.sealed(); assert not ok("p", q); s.D.rows[-1]["quiet"] = True; _, _, _, ok = s.sealed(); assert ok("p", q)
print("10. an exam question it was already held to can never be exam evidence again")
# ---- what the third review found ----
q = "Which change makes drops fall from a grey cloud?"
s, *_ = play([0]); s.R["exams"] = []; s.R["sealed"] = None; _, _, _, ok = s.sealed(); assert ok("p", q)
s.sat_known, s.sat_prints, s.sat_seen = [q], {C.fingerprint(q)}, {}; _, _, _, ok = s.sealed(); assert not ok("p", q) and not ok("p", q.replace("a grey", "a big grey"))
print("11. an exam question sat in an earlier lesson, or one very like it, is never exam evidence in the next")
s, *_ = play([0]); s.R["exams"] = []; s.R["reviewed"] = []; W = s.R["words"]["p"]; w = (W["fit"] or W["choose"] or W["old"])[0]; s.fresh = {}
s.was_read = False; s.clearer_own([("p", w)], set(), 0); assert s.R["reviewed"] == []
s.was_read = True; s.clearer_own([("p", w)], set(), 0); assert s.R["reviewed"] == [w]
print("12. a wording nobody read is not counted as read")
s, *_ = play([0]); s.ag["grader"].counter.limit, s.ag["grader"].counter.used = 20, 20; assert s.left() == 0 and s.marks(12) == 1 and s.marks(C.MOST + 1) == 2
s.ag["grader"].counter.limit = 0; assert s.left() > 1000
print("13. the calls left and the calls an exam's marking takes are counted the same way everywhere")
s, *_ = play([0]); i = s.D.guarded[0]; a = s.D.rows[i]["q"]; s.R["was_out"] = [a]
s.D.out = {i}; s.tally(); assert s.R["was_out"] == [a] and s.R["carried"] == [a]      # still missing from before: not this subject's doing
s.D.out = set(); s.tally(); s.D.out = {i}; s.tally(); assert s.R["was_out"] == [] and s.R["carried"] == [a]   # back once, then lost again: it counts
print("14. an old answer that came back and was lost again counts against this subject")
print("all good")
# ---- teaching the same chapter again on the taught model ----
s, *_ = play([0]); s.R["exams"] = []; sets = [["Which change drops water from a grey sky?", "What brings puddles after a storm?"], ["Name what falls when a cloud is heavy.", "What wets a garden from above?"]]; s.C[0]["sealed"] = sets; s.cfg["exam_questions"] = 2; s.sat_known = list(sets[0]); s.sat_prints = {C.fingerprint(q) for q in sets[0]}; s.sat_seen = {}
got, *_ = s.sealed(); assert got["p"][:2] == sets[1], got
print("15. a sealed set an earlier lesson used up is passed over, and the next one is used")
