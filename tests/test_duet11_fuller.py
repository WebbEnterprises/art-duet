"""Duet Trainer v11: a fuller right answer passes, and a repair keeps the learner's own sentence. No model, no keys. python tests/test_duet11_fuller.py"""
import contextlib, io, os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
with contextlib.redirect_stdout(io.StringIO()): import test_duet11_long as T
from art_server.engine.learner import clean
from art_server.duet_trainer_v11 import agents as A, method as M, reading as RD

PIZZA = "The liver makes bile to digest fats in your stomach, but the gallbladder stores and squeezes out this bile to help break down the cheese in your pizza."
IDEAL = PIZZA.replace("stomach,", "intestine,"); SHORT = "The liver makes bile, and the gallbladder squeezes it."

class Grader(T.Grader):
    """Answers from a script: reply -> what it says of it, one after the other. Anything else is right."""
    def __init__(s, **says): super().__init__(limit=1000); s.says, s.notes = {}, []
    def read(s, task, prompt=None, **k):
        s.counter.used += 1; s.seen.append([x["reply"] for x in task["replies"]]); s.notes += [x["note"] for x in task["replies"] if x.get("note")]; out = []
        for x in task["replies"]:
            L = s.says.get(x["reply"]); v = (L.pop(0) if len(L) > 1 else L[0]) if L else {}
            out.append(dict(dict(n=x["n"], verdict="right", side="", why="", first_false="", corrected="", clearer=""), **v))
        return dict(replies=out)

def lesson(says):
    T.WORDS.clear(); g = Grader(); g.says = says; s = T.chapter({}, [T.idea("a", "gallbladder")], dict(a=([], [])), grader=g); return s, g
def reply(s, text, q="Which organ squeezes out bile?"): return dict(s.item("a", q), long=120, **T.say(text), hit=False, sure=False, exact=False)

slip = dict(first_false="stomach,", why="bile works in the gut, not the stomach")
# 1. the asked thing is there and true, one detail is off: it counts as right, the detail is noted, and the ideal version is its own sentence with one word changed
s, g = lesson({PIZZA: [dict(slip, verdict="right", side="in your stomach", corrected=IDEAL)]}); r = s.judge([reply(s, PIZZA)], keep=0)[0]
assert r["hit"] and r["by_meaning"] and r["side"] == "in your stomach", r; v = s.reads[M.vkey(r)]
assert T.back(v["fix"]) == IDEAL and sum(a != b for a, b in zip(v["fix"], r["tokens"])) == 1 and len(v["fix"]) == len(r["tokens"]), T.back(v["fix"])
# 2. wrong about what was asked: the push aims at the ideal sentence, never at a short one
s, g = lesson({PIZZA: [dict(slip, verdict="wrong", corrected=IDEAL)]}); r = s.judge([reply(s, PIZZA)], keep=0)[0]
assert not r["hit"] and not r.get("side") and T.back(s.aims("a", r)) == IDEAL and not g.notes
# 3. an ideal version that dropped parts that were not wrong goes back once, and the fuller one is used
s, g = lesson({PIZZA: [dict(slip, verdict="wrong", corrected=SHORT), dict(slip, verdict="wrong", corrected=IDEAL)]}); r = s.judge([reply(s, PIZZA)], keep=0)[0]
assert len(g.notes) == 1 and "word for word" in g.notes[0] and T.back(s.aims("a", r)) == IDEAL, (g.notes, T.back(s.aims("a", r)))
# 4. it insists: the shorter one is taught after all, for a right answer at the end is what counts. Asked once, not again and again
s, g = lesson({PIZZA: [dict(slip, verdict="wrong", corrected=SHORT)]}); r = s.judge([reply(s, PIZZA)], keep=0)[0]
assert len(g.notes) == 1 and clean(T.back(s.aims("a", r))) == clean(SHORT), (g.notes, T.back(s.aims("a", r)))
# 5. a shorter explanation that was approved before does not take the place of the fuller one
s, g = lesson({PIZZA: [dict(slip, verdict="wrong", corrected=IDEAL)]}); r = reply(s, PIZZA); s.R["goods"] = {r["q"]: dict(tokens=T.num(SHORT), by="the grader")}; s.judge([r], keep=0); assert T.back(s.aims("a", r)) == IDEAL
# 6. the words that change, as the page shows them
assert RD.changed(PIZZA, IDEAL) == ("stomach,", "intestine,", "The liver makes bile to digest fats in your"), RD.changed(PIZZA, IDEAL)
assert RD.changed("A b c d", "A b d") == ("c", "", "A b") and RD.changed("A b", "A b c")[:2] == ("", "c")
assert RD.shortened(PIZZA, SHORT, "stomach,") and not RD.shortened(PIZZA, IDEAL, "stomach,") and not RD.shortened("It is a big red bone.", "It is a bone.")
# 7. what the reader is told
for t in ("fuller right answer", "word for word", "side"): assert t in " ".join(str(A.LONG_PROMPTS).replace("\\n", " ").split()), t
assert "at most 12 words" not in str(A.LONG_PROMPTS) and "side" in str(A.READ_LONG) and "side" in str(A.READ)
# 8. a detail beside a right answer gets one small push of its own; when that finds nothing it stays right, and nothing is repaired further
Q = "Why does rain fall?"; SAID = "Precipitation falls because drops get heavy inside the hot sun and drop down to the ground."; GOOD = SAID.replace("sun", "cloud")
for works in (True, False):
    T.WORDS.clear(); g = Grader(); g.says = {SAID: [dict(verdict="right", side="inside the hot sun", why="drops grow in clouds", first_false="sun", corrected=GOOD)]}; mind = {Q: SAID}; order, asked = [], {}
    with contextlib.redirect_stdout(io.StringIO()): s = T.long_chapter(mind, ([], []), g)
    s.D.item = s.item; stand = T.edits(mind, lambda q: {q: GOOD} if works else None, order)
    def tiny(D, rows, *a, **k): asked.update(k, aim=T.back([t for t in rows[0]["tg"]])); return stand(D, rows, *a, **k)
    M.tiny_edit = tiny; r = s.ask1("rain", Q); assert r["hit"] and r["side"], r; now = s.side_slip("rain", r); M.tiny_edit = T.keep_tiny
    assert now["hit"] and len(order) == 1 and asked["sizes"][-1] <= 512 and asked["aim"].startswith(GOOD) and s.R["sides"][Q]["fixed"] is works, (now, order, asked)
    x = next(x for x in s.B.d["rows"] if x["q"] == Q); assert x["state"] in ("right", "fixed") and x["reply"] == (GOOD if works else SAID), x
    if works: assert s.B.d["repairs"][-1]["ok"]["change"] == ["sun", "cloud"], s.B.d["repairs"][-1]["ok"]
print("fuller answers: all good")
