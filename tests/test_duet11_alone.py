"""A miss met while many questions are read side by side is asked once more alone, and that reply counts. And memory Python has finished with is handed back. Made-up learner, no model.
python tests/test_duet11_alone.py"""
import contextlib, os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from art_server.duet_trainer_v11 import cpu, method as M


class Learner:
    """Reads "Thin?" right alone and wrong beside others, and "Bad?" wrong both ways."""
    def __init__(s): s.calls = []
    def reply_many(s, qs, maxnew=None):
        s.calls.append(list(qs)); good = lambda q: q == "Good?" or q == "Thin?" and len(qs) == 1
        return [dict(text="latitude" if good(q) else "north", stop=True, tokens=[1]) for q in qs]


D = M.Desk.__new__(M.Desk); D.L = Learner(); D.fast = lambda: contextlib.nullcontext(); D.asking = lambda how, items: contextlib.nullcontext(); M.mark = lambda L, items: None
rows = [dict(q=q, forms=["latitude"], rivals=["longitude"], cid="a") for q in ("Good?", "Thin?", "Bad?")]
for read in (D.ask, D.quiet):
    D.L.calls = []; got = [r["sure"] for r in read(rows)]
    assert got == [True, True, False], got
    assert D.L.calls == [["Good?", "Thin?", "Bad?"], ["Thin?"], ["Bad?"]], D.L.calls   # only the misses are asked again
D.L.calls = []; D.ask(rows[2:]); assert len(D.L.calls) == 1   # one question by itself needs no second look
low = [None]; seen = iter((100, 150, 900, 200, 250)); keep = cpu.held; trims = []; cpu.held = lambda: next(seen)
gc, cpu.gc = cpu.gc, type("G", (), dict(collect=staticmethod(lambda: trims.append(1))))
cpu.give_back(500, low); cpu.give_back(500, low); assert not trims and low == [100]   # not grown enough yet
cpu.give_back(500, low); assert trims == [1] and low == [200], (trims, low)
cpu.give_back(500, low); assert trims == [1]
cpu.held, cpu.gc = keep, gc; cpu.give_back(); assert cpu.held() is None or cpu.held() > 0
print("a thin right answer counts as right when it is right alone, a real miss stays a miss, and grown memory is handed back")
