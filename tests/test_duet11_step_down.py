"""An old answer that moved and did not come back in its tries goes to shorter questions of its idea, then back up to itself. No model."""
import contextlib, io, os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__)))); sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
with contextlib.redirect_stdout(io.StringIO()): import test_duet11_hard_cases as H   # its stand-ins, after its own checks pass
M, mind_of = H.M, dict
M.row_of = lambda L, r, tg, **k: dict(r, tg=list(tg))

def lesson(plan, late=False, eased=("Short 1?", "Short 2?")):
    mind = {"Old?": "whale", "New?": "wrong", "Short 1?": "wrong", "Short 2?": "whale"}; order = []
    s = H.chapter(mind, [H.idea("a", "apple"), H.idea("w", "whale")], dict(a=(["New?"], []), w=([], [])))
    s.R["eased"] = {"w": [dict(q=q) for q in eased]}; s.D.protect(s.D.ask([s.item("w", "Old?")]))
    M.tiny_edit = H.edits(mind, lambda q: plan(q, mind, order), order)
    if late:
        def slow(*a): s.late = True; return False
        s.pull = slow
    s.listed = lambda cids: None; s.one_by_one(["a"]); return s, mind, order

# 1. the hard question fails twice; the short one is fixed, an unseen short one comes right, and then the old answer comes back
def plan(q, mind, order):
    if q == "New?": return {"New?": "apple", "Old?": "shark"}
    if q == "Short 1?": return {"Short 1?": "whale"}
    return {"Old?": "whale"} if mind["Short 1?"] == "whale" else None
s, mind, order = lesson(plan); qs = [q for q, _ in order]
assert mind["Old?"] == "whale" and not s.D.out, (order, s.D.out)
assert "Short 1?" in qs and qs[-1] == "Old?" and qs[:qs.index("Short 1?")].count("Old?") <= M_TRIES if (M_TRIES := H.C.TRIES) else 0, order
assert s.R["stepped"] == {"Old?": 1}
print("1. a moved old answer that would not come back was reached through a shorter question:", " > ".join(qs))

# 2. a try that ran out of time counts at once: it goes to the shorter questions with no second long try
s, mind, order = lesson(plan, late=True); qs = [q for q, _ in order]
assert qs == ["New?", "Short 1?", "Old?"] and not s.D.out, order
print("2. a try that used up its time went straight to the shorter questions:", " > ".join(qs))

# 3. when nothing helps it ends: once in a round, and the answer stays named as open
s, mind, order = lesson(lambda q, m, o: {"New?": "apple", "Old?": "shark"} if q == "New?" else None); n = len(order)
assert s.D.out and s.R["stepped"] == {"Old?": 1} and n < 14, order
s.step_down(last=True); assert len(order) == n, "a second time in the same round"
print(f"3. nothing helped: it stopped after {n} tries in all, and the answer stays open")

# 4. an old answer that comes back in its own tries never gets there
s, mind, order = lesson(lambda q, m, o: {"New?": "apple", "Old?": "shark"} if q == "New?" else {"Old?": "whale"}); assert [q for q, _ in order] == ["New?", "Old?"] and not s.R.get("stepped"), order
print("4. one that came back at its first try asked no shorter question")
