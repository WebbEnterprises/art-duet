"""Duet Trainer v11: no check turns an answer down only because it is worded differently. No model, no keys. python tests/test_duet11_new_words.py"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import contextlib, io
with contextlib.redirect_stdout(io.StringIO()): import test_duet11_long as T
from art_server.duet_trainer_v11 import chapter as C, method as M
from art_server.engine.learner import clean

class Grader(T.Grader):
    """Right unless the reply is on the wrong list: it goes by meaning, so new words are fine."""
    def read(s, task, prompt=None, **k):
        s.counter.used += 1; s.seen.append([x["reply"] for x in task["replies"]])
        return dict(replies=[dict(n=x["n"], verdict="wrong" if x["reply"] in s.false else "right", why="", first_false="", corrected="", clearer="") for x in task["replies"]])

def lesson(mind, long=False, grader=None):
    T.WORDS.clear(); s = T.chapter(mind, [T.idea("a", "water cycle")], dict(a=([], [])), grader=grader)
    for q, was in dict(q1="water cycle", q2="water cycle", q3="water cycle").items(): s.D.rows.append(dict(T.say("water cycle goes round" if long else was), q=q, term="water cycle", forms=["water cycle"], rivals=[], cid="a", hit=True, sure=True, exact=True, quiet=False, tg=[], **(dict(long=120) if long else {})))
    s.D.verdicts = s.R["verdicts"]; return s

for long in (False, True):
    kind = "long" if long else "short"; same = "water cycle goes round" if long else "water cycle"
    # 1. an old answer in new words is read before anything is repaired: a right one stays held, a wrong one goes to repair
    g = Grader("the dry sand", limit=1000); mind = dict(q1=same, q2="rain falls and rises again", q3="the dry sand"); s = lesson(mind, long, g); D = s.D
    D.out = s.recheck(); assert D.out == {1, 2}, (kind, D.out); s.meant(); assert D.out == {2} and len(g.seen) == 1 and sorted(g.seen[0]) == ["rain falls and rises again", "the dry sand"], (kind, D.out, g.seen)
    s.tally(); assert s.R["new_words"] == dict(q2=dict(was=same, now="rain falls and rises again")) and s.R["held"] == 2, s.R["new_words"]   # and it is shown as a result
    n = g.counter.used; D.out = s.recheck(); s.meant(); assert D.out == {2} and g.counter.used == n   # read once, it is never read again
    mind["q2"] = same; D.out = s.recheck(); D.heard[1] = T.say(same); s.tally(); assert not s.R["new_words"]
    # 2. nobody there to read: nothing is invented, it waits on the list as before
    s = lesson(dict(q1=same, q2="rain falls and rises again", q3=same), long); s.D.out = s.recheck(); s.meant(); assert s.D.out == {1}
    # 3. an answer that was cut off is heard to its end before it is read
    g = Grader(limit=1000); s = lesson(dict(q1=same, q2="rain falls and rises again", q3=same), long, g); s.D.out = s.recheck(); s.D.heard[1] = dict(T.say("rain falls and"), stop=False); s.meant(); assert not s.D.out and g.seen == [["rain falls and rises again"]], (s.D.out, g.seen)
    # 4. the finished file: what it says in new words is read before it counts
    g = Grader("the dry sand", limit=1000); s = lesson({}, long, g); rows = [{k: r[k] for k in ("q", "term", "forms", "rivals", "cid", "tokens") + (("long",) if long else ())} for r in s.D.rows] + [dict(q="q4", term="water cycle", forms=["water cycle"], rivals=[], cid="a", tokens=[])]
    w = lambda q, t, stop=True: dict(q=q, said=t, text=t, stop=stop, was=same); got = dict(asked=4, same=0, right=0, wrong=[w("q1", "it rains again"), w("q2", "the dry sand"), w("q3", ""), w("q4", "on and on and", False)], new=[])
    r = s.second_look(got, rows); assert r["right"] == 1 and [x["q"] for x in r["wrong"]] == ["q2", "q3", "q4"] and r["unread"] == [] and [x["q"] for x in r["new"]] == ["q1"], r
    s = lesson({}, long); r = s.second_look(got, rows); assert r["right"] == 0 and [x["q"] for x in r["unread"]] == ["q1", "q2"] and [x["q"] for x in r["wrong"]] == ["q3", "q4"], r   # not graded yet, never wrong
    print(f"{kind}: read before it counts, in a lesson and in the finished file")
# 5. a name that stands on the reviewer's list needs no call
g = Grader(limit=1000); s = lesson(dict(q1="water cycle", q2="hydrologic cycle", q3="water cycle"), False, g); s.R["sheet"] = dict(a=dict(also_right=["hydrologic cycle"])); C.Reading.by_sheet.__doc__
s.D.rows[1]["q"] = "What do we call water going round?"; s.D._really([1]); s.D.heard[1] = T.say("hydrologic cycle"); s.D.out = {1}; s.meant(); assert not s.D.out and not g.seen, (s.D.out, g.seen)
# 6. little words alone are no new wording
assert not M.reworded("The water cycle.", "water cycle", {}) and M.reworded("rain rises again", "water cycle", {}) and not M.reworded("", "x", {})
# 7. the days of the week: all seven days named, against the saved "Monday to Sunday." The reviewer reads it for its meaning, it stays held, and no repair starts
from art_server.duet_trainer_v11 import worker as W
DAYS = W.FIXED[1]; WEEK = "Sunday, Monday, Tuesday, Wednesday, Thursday, Friday, Saturday."
for long in (False, True):
    for said, right in ((WEEK, True), ("Monday, Tuesday, Wednesday, Thursday, Friday, Saturday, Sunday.", True), ("The days of the week are red and blue.", False)):
        g = Grader(*(() if right else (said,)), limit=1000); s = lesson(dict(q1="water cycle goes round" if long else "water cycle", q2="water cycle goes round" if long else "water cycle", q3="water cycle goes round" if long else "water cycle"), long, g); D = s.D
        q = DAYS["q"]; D.rows.append(dict(T.say("Monday to Sunday."), q=q, term=DAYS["term"], forms=DAYS["forms"], rivals=[], cid="", hit=True, sure=True, exact=False, quiet=False, tg=[])); n = len(D.rows) - 1
        D.out = {n}; D.heard[n] = T.say(said); s.meant()
        assert g.seen == [[said]] and (n not in D.out) == right, (long, said, g.seen, D.out)
        if right:
            tried = []; s.recheck = lambda *a, **k: set() if D.held(n, D.heard[n]) else {n}
            for f in ("one_shot", "adjust", "pull", "tiny"):
                if hasattr(s, f): setattr(s, f, lambda *a, _f=f, **k: tried.append(_f))
            s.mend(); assert not tried and not D.out, tried   # nothing to repair, so nothing is pushed
print("days of the week: the full list is read, stays held, and starts no repair")
print("new words: all good")
