"""Duet Trainer v10: the reviewer's sheet. Other right names, wrong ones and easier questions come with its first look, so later replies need fewer calls. No model, no keys."""
import os, runpy, sys, types, io, contextlib
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
with contextlib.redirect_stdout(io.StringIO()): T = types.SimpleNamespace(**runpy.run_path(os.path.join(os.path.dirname(os.path.abspath(__file__)), "test_duet10_meaning.py")))
from art_server.duet_trainer_v10 import method as M
H, Reader, make = T.H, T.Reader, T.make
qs = ["Rain and snow are both called what?", "What do we call water that falls from clouds?", "What is one word for snow and hail?"]

def fresh(says, verdicts={}, sheet=None):
    mind = dict(zip(qs, says)); s = make(mind, r := Reader(verdicts), qs)
    if sheet: s.sheeted([dict(id="p", **sheet)], ["p"])
    return s, r
# 1. what the reviewer listed is marked without a call; a look-alike or a wrong name can't slip in as right
sheet = dict(also_right=["Falling water", "evaporation", "frost"], not_right=["frost", "Precipitation"], easier=["Rain is one kind of what?", "What is precipitation?", "Snow falls. " * 9 + "What is it?"])
s, r = fresh(["falling water", "frost", "falling water"], sheet=sheet); s.by["p"]["rivals"] = ["evaporation"]; s.sheeted([dict(id="p", **sheet), dict(id="nobody", **sheet), "junk"], ["p"]); S = s.R["sheet"]["p"]
assert S == dict(also_right=["falling water"], not_right=["frost"], easier=["Rain is one kind of what?"]) and list(s.R["sheet"]) == ["p"], S
c0 = r.counter.used; a, b = T.ask(s, qs[0]), T.ask(s, qs[1]); assert a["hit"] and not b["hit"] and not b.get("open") and r.counter.used == c0 and s.R["saved_calls"] == 2, (a, b, r.counter.used)
print("1. answers on the reviewer's sheet need no call")
# 2. a name read once counts for the idea's other questions; a wrong reading doesn't spread
s, r = fresh(["falling water", "falling water", "falling water"], {"falling water": dict(verdict="right", why="same")}); T.ask(s, qs[0]); n = r.counter.used; assert n > 0 and T.ask(s, qs[1])["hit"] and r.counter.used == n
s, r = fresh(["wet stuff"] * 3, {"wet stuff": dict(verdict="wrong", why="no")}); T.ask(s, qs[0]); assert not s.R.get("names", {}).get("p")
print("2. a right name is remembered for the same idea")
# 3. an exam answer is always read against its own question
s, r = fresh(["falling water"] * 3, {"falling water": dict(verdict="right", why="same")}, sheet); n = r.counter.used; s.judge([s.D.ask([s.item("p", qs[0])])[0]], exam=True); assert r.counter.used > n
print("3. the exam doesn't use the sheet")
# 4. an explanation doesn't use it either
q = "Explain what falls from clouds."; mind = {q: "falling water"}; s = make(mind, r := Reader({"falling water": dict(verdict="wrong", why="not an explanation")}), [q]); s.sheeted([dict(id="p", **sheet)], ["p"]); assert not T.ask(s, q)["hit"]
print("4. a question that wants an explanation is read")
# 5. the easier questions are there when it gets stuck, with no call
s, r = fresh(["x"] * 3, sheet=sheet); s.R["eased"] = dict(p=[]); s.ag["teacher"].available = False; s.by["p"]["teach"] = []; s.by["p"]["lessons"] = []; s.by["p"]["practice"] = []; assert s.more_short("p", dict(q=qs[0])) and s.R["eased"]["p"] == [dict(q="Rain is one kind of what?")], s.R["eased"]
print("5. the easier questions cost no call"); print("all good")
