"""Duet Trainer v10: a miss is fixed together with the other wordings of the same idea that would miss too. No model, no keys. python tests/test_duet10_together.py"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_duet10_hard_cases as H
from art_server.duet_trainer_v10 import method as M, one as ONE
M.row_of = lambda L, r, aim: dict(q=r["q"], aim=list(aim))
qs = ["First?", "Second?", "Third?", "Fourth?"]

def lesson(mind, works, fixing="grouped"):
    s = H.chapter(mind, [H.idea("a", "apple")], dict(a=(list(qs), []))); s.cfg["fixing"] = fixing; s.R["words"]["a"]["spare"] = ["Kept back?"]; s.front = [("a", q, None)[:2] for q in qs[1:]] + [("a", "Kept back?")]; s.now = []; log = []
    def tiny(rows, choose, hold, **k):
        log.append([x["q"] for x in rows]); did = works(rows); s.now = []
        if did: mind.update({x["q"]: "apple" for x in rows}); s.now = s.D.quiet([s.item("a", x["q"]) for x in rows])
        return did
    s.tiny = tiny; s.aims = lambda c, r, done=(): H.num("apple") if tuple(H.num("apple")) not in done else None; s.settle = lambda c, r, now: now; s.twin = lambda c, r: None; s.judge = lambda rows, **k: rows; s.unsure = lambda r: False
    return s, log, s.tries("a", s.D.quiet([s.item("a", "First?")])[0])

s, log, r = lesson({"Second?": "apple"}, lambda rows: True)
assert log == [["First?", "Third?", "Fourth?"]] and r["hit"], log
print("1. the wordings it would miss go into the same fix; one it has right, and the ones kept to test it, do not")
s, log, r = lesson({"Second?": "apple"}, lambda rows: len(rows) == 1)
assert log == [["First?", "Third?", "Fourth?"], ["First?"]] and r["hit"], log
print("2. too much for one small fix: the question gets its own")
keep, ONE.MATES = ONE.MATES, 1
s, log, r = lesson({}, lambda rows: True); assert log == [["First?", "Second?"]], log
ONE.MATES = 0; s, log, r = lesson({}, lambda rows: True); assert log == [["First?"]], log
ONE.MATES = keep; print("3. never more of them than allowed")
s, log, r = lesson({}, lambda rows: True, "strategic"); assert log == [["First?"]] and r["hit"], log
print("4. Strategic: the question alone, however many others would miss"); print("all good")
