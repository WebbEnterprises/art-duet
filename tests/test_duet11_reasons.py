"""Duet Trainer v11: no black box. Every reply sent to repair comes with a plain reason, on the page too, and one whose kindest reading answers the question is right. No model, no keys. python tests/test_duet11_reasons.py"""
import contextlib, io, os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
with contextlib.redirect_stdout(io.StringIO()): import test_duet11_fuller as F
from art_server.duet_trainer_v11 import agents as A, method as M
T = F.T
for sc in (A.READ, A.READ_LONG):
    k = list(sc["properties"]["replies"]["items"]["properties"]); assert k.index("kindest") < k.index("kindest_passes") < k.index("verdict") < k.index("why") < k.index("corrected"), k
for w in (A.PROMPTS["grader"], A.LONG_PROMPTS["grader"]): assert "kindest" in w and "second" in w and "billion" in w
Q = "Why does your body need the fibula?"; SAID = "The fibula is a long bone located in the lower leg. It holds a significant amount of muscle tissue."; IDEAL = SAID.replace("holds a significant amount of muscle tissue", "gives your leg muscles a place to hold on")
KIND = "muscles hold on to it"
def one(q=Q, text=SAID, **v):
    s, g = F.lesson({text: [v]}); r = s.judge([F.reply(s, text, q)], keep=0)[0]; return s, r, s.reads[M.vkey(r)]
base = dict(answers_question=True, asks_for="what it does", first_false="holds", corrected=IDEAL)
# 1. it said wrong, but its own kindest reading answers the question: right, and nothing goes to repair
s, r, v = one(**base, verdict="wrong", why="bone does not hold tissue", kindest=KIND, kindest_passes=True); assert r["hit"] and v["verdict"] == "right" and v["spared"] and v["kindest"] == KIND, (r, v)
# 2. no reason, no repair
s, r, v = one(**base, verdict="part", why="", kindest="", kindest_passes=False); assert r["hit"] and v["spared"], v
# 3. a real mistake keeps its reason and its kindest reading, in the record
s, r, v = one(**base, verdict="wrong", why="it says what is near the bone, not what it does", kindest=KIND, kindest_passes=False); k = M.vkey(r)
assert not r["hit"] and s.R["whys"][k].startswith("it says what is near") and s.R["kindest"][k] == KIND and s.reviewed(dict(q=r["q"]), SAID) == (s.R["whys"][k], KIND), v
# 4. a true sentence that answers another question is never waved through by a kind reading
s, r, v = one(**dict(base, answers_question=False), verdict="wrong", why="", kindest=KIND, kindest_passes=True); assert not r["hit"] and v["why"], v
# 5. the page: a new answer and an old one that moved both show the reason under what it said and what it needs
s, r, v = one(**base, verdict="wrong", why="it says what is near the bone, not what it does", kindest=KIND, kindest_passes=False); B = s.B
r.setdefault("tg", v.get("fix") or r["tokens"]); B.fixing([r], "bringing back an old answer that moved", "old", {0: r}); x = next(x for x in B.d["rows"] if x["q"] == r["q"]); assert x["why"].startswith("it says what is near") and x["kindest"] == KIND, x
rid = B.open([r], "old answer", None, "old"); d = B.repair(rid); assert d["reason"].startswith("it says what is near") and d["kindest"] == KIND, d
print("reasons: a kind reading that answers passes, no reason means no repair, and every repair keeps its reason")
