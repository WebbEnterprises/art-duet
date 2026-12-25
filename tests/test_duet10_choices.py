"""Duet Trainer v10: what the page lets him choose. After a missed exam only its misses are worked on, Deep training goes through the lesson again, and only asked questions plus three fixed ones are held. No model, no keys."""
import contextlib, io, json, os, runpy, sys, tempfile, types
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
with contextlib.redirect_stdout(io.StringIO()): X = types.SimpleNamespace(**runpy.run_path(os.path.join(os.path.dirname(os.path.abspath(__file__)), "test_duet10_meaning.py")))
from art_server.duet_trainer_v10 import method as M, settings as SE, worker as W
H, T = X.H, X

def play(deep, misses=(2, 0)):
    """A lesson of three questions, all right, then an exam with two misses, then a perfect one."""
    mind = {"One?": "precipitation", "Two?": "precipitation", "Three?": "precipitation"}; s = T.make(mind, T.Reader(), ["One?", "Two?", "Three?"]); n = [0]; fixed, heard, wrote = [], [], []
    s.R.update(stage="exam", round=1, old_score="0/1", teaching=False, todo=["p"]); s.cfg.update(rounds=4, deep=deep); M.tiny_edit = H.edits(mind, lambda q: {q: "precipitation"}, fixed)
    s.D.protect(s.D.ask([s.item("p", q) for q in ("One?", "Two?", "Three?")])); s.B.unasked = lambda q: q.startswith("Exam")
    def exam():
        if n[0] >= len(misses): return None
        qs = [f"Exam{n[0]} number{i}?" for i in range(12)]; mind.update({q: "boiling" if i < misses[n[0]] else "precipitation" for i, q in enumerate(qs)}); n[0] += 1; heard.append("EXAM"); return [s.item("p", q) for q in qs]
    def reload(rows, e=0): s.R["reason"] = None; no = H.say("something else"); return s.D.ask(rows), [dict(x, **no, **M.score(no, x)) for x in rows[:e]]
    was = s.D.ask
    def ask(items, how="lesson", **k):
        if len(items) < 12: heard.extend(x["q"] for x in items)   # not the exam itself
        return was(items, how=how, **k) if how != "lesson" else was(items, **k)
    s.D.ask = ask; s.exam, s.reload, s.no_exam, s.states = exam, reload, lambda: "Nobody could write a new exam.", []
    s.write = lambda cids, why="", full=False: wrote.append((list(cids), bool(s.R.get("fresh")))); s.run_all(); return s, [q for q, _ in fixed], heard, wrote

s, fixed, heard, wrote = play(False)
assert s.R["status"] == "passed" and [e["score"] for e in s.R["exams"]] == [10, 12] and fixed == ["Exam0 number0?", "Exam0 number1?"], (s.R["status"], fixed)
between = heard[heard.index("EXAM") + 1:]; between = between[:between.index("EXAM")]
assert s.R["words"]["p"]["fit"] == fixed and not any(f for _, f in wrote), (s.R["words"]["p"]["fit"], wrote)
assert not {"One?", "Two?", "Three?"} & set(between), between
print("1. an exam with two misses: only those two join the list and are fixed, no new wordings are written, and a new exam follows")
s, fixed, heard, wrote = play(True)
between = heard[heard.index("EXAM") + 1:]; between = between[:between.index("EXAM")]
assert s.R["status"] == "passed" and {"One?", "Two?", "Three?"} <= set(between) and any(f for _, f in wrote), (between, wrote)
print("2. Deep training: every question of the lesson is asked again before the new exam, with new wordings of the missed idea")

old = {k: v for k, v in SE.DEFAULTS.items() if k not in ("fixing", "protect", "deep", "cache")}; new = SE.merge(old); assert (new["fixing"], new["protect"], new["deep"]) == ("strategic", "asked", False)
for bad in (dict(fixing="both"), dict(protect="all"), dict(deep="yes")):
    try: SE.merge(bad); raise SystemExit(f"accepted {bad}")
    except ValueError: pass
print("3. settings saved before these choices still load, and start as Strategic, asked questions only, Deep training off")

d = tempfile.mkdtemp(); m = os.path.join(d, "export", "model"); os.makedirs(m)
rows = [dict(q=q, forms=["x"], cid=c) for q, c in (("Quiz?", "p"), ("Exam?", "p"), ("Moved?", "p"), ("Sky?", "everyday"), ("Other chapter?", "earlier"), ("What is rain?", "fixed"))]
json.dump(dict(rows=rows, out=["Moved?"]), open(os.path.join(m, "protected.json"), "w")); assert [r["q"] for r in W.asked_before(m)] == ["Quiz?", "Exam?"]
assert len(W.FIXED) == 3 and len({x["q"] for x in W.FIXED}) == 3
print("4. from a taught model only what it was asked in a lesson is held, not everyday questions it was only looked at with")
keep = W.RU.list_runs; W.RU.list_runs = lambda *a, **k: []
json.dump(dict(protected=rows[:1], quiet=[], asked=True), open(os.path.join(d, "start.json"), "w")); assert W.before(m, None, "x") is None; W.RU.list_runs = keep
print("5. a short list never stands in for the wide one"); print("all good")
