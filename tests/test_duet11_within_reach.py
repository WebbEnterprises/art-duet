"""Duet Trainer v11: a long exam question is tried on the model with the facts in front of it before the exam is sealed. No model, no keys."""
import os
src = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "test_duet11_switch.py")).read().split("\n# 1. ")[0]; exec(compile(src, "switch's stand-ins", "exec"))
W = "red blue green tall small wet dry cold warm old new loud sharp round quiet heavy".split(); Q = [f"Why would the {w} boots by the {W[-i - 1]} door need a wipe?" for i, w in enumerate(W)]
EASY = [f"What does the {w} cloud drop on the {W[-i - 1]} field, and why?" for i, w in enumerate(W)]
def exam(hard, easy=EASY, hard_easy=()):
    """`hard`: what this model can't answer even with the facts in front of it."""
    s = lesson("long", {}, dict(rain=(EXPLAIN, []))); tried, asks = [], []
    def many(qs, **k): tried.extend(qs); return [say("a wet dog" if any(q in x for q in [*hard, *hard_easy]) else "precipitation falls") for x in qs]
    def writes(task, schema): asks.append(task); return dict(ideas=[dict(id="rain", questions=easy if "too_hard" in task["ideas"][0] else Q)])
    s.D.L.reply_many = many; s.ag["examiner"] = NS(available=True, called="exam writer", counter=NS(limit=50, used=0), call=writes); rows = s.exam(); return s, [r["q"] for r in rows], tried, asks

# 1. every long question is tried, with this idea's facts in front of it, asked the long way
s, got, tried, asks = exam(Q[:3]); assert len(tried) == len(Q) and all(x.startswith("Facts:\n") and "Precipitation is water that falls from clouds." in x and x.split("Question: ")[1] in Q for x in tried), tried[:1]
assert all(x in s.L._duet_long for x in tried) and not set(got) & set(Q[:3]) and len(got) >= 10 and len(asks) == 1, (got, len(asks))
print("1. one the model can't answer with the book open stays out while there are others")
# 2. too few left: simpler ones are asked for once, tried the same way, and take their place
s, got, tried, asks = exam(Q[2:]); assert len(asks) == 2 and asks[1]["ideas"][0]["too_hard"] and "Write simpler ones" in asks[1]["ask"] and set(got) <= set(Q[:2] + EASY) and len(got) >= 10 and len(set(tried)) == len(tried) == len(Q) + len(EASY), (got, len(asks), len(tried))
print("2. too few left: simpler ones are written and tried")
# 3. nothing else to ask: it may be used, still counts as a miss, and is set aside instead of repaired
s, got, tried, asks = exam(Q, hard_easy=EASY); assert len(got) >= 10 and len(asks) == 2
ex = [dict(s.item("rain", q), text="x", hit=False) for q in got[:2]] + [dict(s.item("rain", got[2]), text="precipitation", hit=True)]; E = {}; s.set_aside(E, ex); assert set(E["aside"]) == set(got[:2]) and "facts in front of it" in E["aside"][got[0]] and not ex[0]["hit"] and len(s.R["too_hard"]["rain"]) == 2, E
print("3. a miss on one that slipped in is set aside, with the reason")
# 4. a fair one that is missed is repaired
s, got, tried, asks = exam([]); E = {}; s.set_aside(E, [dict(s.item("rain", got[0]), text="x", hit=False)]); assert not E["aside"]
# 5. nobody reads answers in this lesson: nothing is tried, and the exam is as it was
s = lesson("long", {}, dict(rain=(EXPLAIN, []))); s.ag["grader"].counter.limit = 0; s.D.L.reply_many = None; s.try_open([("rain", Q[0])]); assert not s.reach
print("4. a fair one is repaired, and without a grader nothing changes"); print("all good")
