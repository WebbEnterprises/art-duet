"""The finished file is opened on its own and asked every protected answer again before the lesson says it is finished."""
import ast, json, os, subprocess, sys, tempfile, time, types
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")); os.environ["ART_DATA_DIR"] = tempfile.mkdtemp()
from art_server import runs as RU
from art_server.duet_trainer_v10 import filecheck as FC, worker as W
from art_server.duet_trainer_v10.chapter import Late
from art_server.engine.loop import Stop

# 1. what counts: word for word is right as graded; anything else is spoken again and graded
d = tempfile.mkdtemp(); rows = [dict(q=f"q{i}", forms=["sun"], tokens=[i, 9]) for i in range(4)] + [dict(q="q4", forms=["sun"])]
json.dump(dict(rows=rows), open(d + "/protected.json", "w")); asked = []
class L:
    stops = {9}
    def __init__(s, folder, nthreads): assert folder == d
    def same_reply(s, qs, keep): assert keep == [[0], [1], [2], [3]] and qs == ["q0", "q1", "q2", "q3"]; return [True, True, False, False]
    def reply_many(s, qs, maxnew): asked.extend(qs); return [dict(text={"q2": "The sun.", "q3": "The moon.", "q4": "sun"}[q], stop=True, tokens=[]) for q in qs]
FC.Learner = L; FC.M = types.SimpleNamespace(mark=lambda L, r: None, most=lambda r, m: 24, LONGEST=60, score=lambda r, x: dict(hit="sun" in r["text"]))
got = FC.ask(d, 1); assert asked == ["q2", "q3", "q4"] and (got["asked"], got["same"], got["right"]) == (5, 2, 4) and got["wrong"] == [dict(q="q3", said="The moon.")], got
os.remove(d + "/protected.json"); assert FC.ask(d, 1)["asked"] == 0
print("1. counting")

# 2. the worker's step: result kept, a crash is said, a stop ends it without spoiling the lesson
tree = ast.parse(open(W.__file__).read()); fn = next(f for f in ast.walk(tree) if isinstance(f, ast.FunctionDef) and f.name == "ask_file")
rid = "20261225-000000-test"; d = RU.run_dir(rid); os.makedirs(d + "/export/taught-model"); json.dump(dict(rows=[]), open(d + "/export/taught-model/protected.json", "w")); json.dump(dict(sha256="abc"), open(d + "/version.json", "w"))
said, plan = [], {}
class P:
    def __init__(s, cmd, **k): assert cmd[2] == "art_server.duet_trainer_v10.filecheck" and cmd[3].endswith("taught-model") and cmd[6:] == ["/orig", d + "/s1"]; s.returncode = plan.get("code", 0); s.dead = False; s.n = 0; plan["p"] = s; plan.get("out") and json.dump(plan["out"], open(cmd[4], "w"))
    def poll(s): s.n += 1; return s.returncode if s.n > 1 else None
    def kill(s): s.dead = True
    def wait(s): pass
def tick():
    if plan.get("stop"): raise Stop("paused at your request")
json.dump(dict(state="s1"), open(d + "/latest.json", "w")); class_L = types.SimpleNamespace(folder="/orig")
env = dict(L=class_L, os=os, sys=sys, time=time, RU=RU, d=d, rid=rid, log=said.append, status=lambda **k: said.append(k["phase"]), tick=tick, cpu=W.cpu, cfg=dict(threads=1, step_minutes=5), Stop=Stop, Late=Late, open=open, round=round, getattr=getattr, subprocess=types.SimpleNamespace(Popen=P, DEVNULL=subprocess.DEVNULL))
exec(compile(ast.Module([fn], []), "w", "exec"), env); go = env["ask_file"]; f = d + "/file-check.json"
plan.update(out=dict(asked=5, same=2, right=4, wrong=[dict(q="q3", said="The moon.")])); go(); r = json.load(open(f)); assert r["right"] == 4 and r["sha256"] == "abc" and any("q3 -> The moon." in x for x in said)
plan.update(code=1, out=None); go(); assert json.load(open(f))["failed"]
open(os.path.join(d, "pause"), "w").close(); plan.update(code=0, stop=True); go(); assert plan["p"].dead and not os.path.exists(f) and not os.path.exists(os.path.join(d, "pause"))
print("2. the step")

# 3. only a finished lesson asks; a new file takes the old result away
src = open(W.__file__).read(); assert src.count("ask_file()") == 2 and "deliver() and ask_file()" in src
assert src.index('os.remove(os.path.join(d, "file-check.json"))') < src.index("export.full_model(L, os.path.join(d, latest")

# 4. only the taught spots changed: a lesson saved into the wrong weight, and any other change, are both named
import torch
from safetensors.torch import save_file
o, n, st = (tempfile.mkdtemp() for _ in range(3)); K = "model.layers.{}.mlp.down_proj.weight"; T = lambda x: torch.full((2, 3), float(x)).to(torch.bfloat16)
base = {K.format(0): T(1), K.format(1): T(2), "mtp.layers.0.mlp.down_proj.weight": T(3), "norm": T(4)}
def spots(made, saved):
    for x in os.listdir(st): os.remove(os.path.join(st, x))
    save_file(base, o + "/model.safetensors"); save_file(made, n + "/model.safetensors")
    for b, w in saved.items(): save_file(dict(w=w), f"{st}/down{b}.safetensors")
    net = types.SimpleNamespace(dp=lambda b: types.SimpleNamespace(weight=made[K.format(b)].float())); return FC.spots(n, o, st, net)
assert spots({**base, K.format(1): T(9)}, {1: T(9)}) == dict(blocks=[1], missing=[], elsewhere=[])
assert spots({**base, "mtp.layers.0.mlp.down_proj.weight": T(9)}, {0: T(9)})["missing"] == [0]          # saved where the model never looks
assert spots({**base, K.format(1): T(9), "norm": T(5)}, {1: T(9)}) == dict(blocks=[1], missing=[], elsewhere=["norm"])
assert spots(base, {1: T(2)}) == dict(blocks=[1], missing=[], elsewhere=[])                               # an edit undone to nothing
print("4. only the taught spots")

# 5. short of memory: the lesson saves and pauses, and the big file isn't written then
from art_server.duet_trainer_v10 import cpu
assert cpu.room() is None or cpu.room() > 0
tk = next(f for f in ast.walk(tree) if isinstance(f, ast.FunctionDef) and f.name == "tick"); left = [5e9]; clock = [1000.0]
e2 = dict(time=types.SimpleNamespace(time=lambda: clock[0]), os=os, d=d, busy=lambda t: None, beat=[0], desk={}, looked=[0.0], cpu=types.SimpleNamespace(room=lambda: left[0], LEAST=1e9), Stop=Stop, Late=Late, cfg=dict(step_minutes=5))
exec(compile(ast.Module([tk], []), "w", "exec"), e2); e2["tick"](); left[0] = 5e8; e2["tick"]()   # looked a moment ago
clock[0] += 3
try: e2["tick"](); raise AssertionError("went on")
except Stop as x: assert "out of memory" in x.why and "stopped" not in x.why
left[0] = None; clock[0] += 3; e2["tick"]()
print("5. memory")
print("file check: all good")
