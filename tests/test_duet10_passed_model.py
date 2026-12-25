"""The version that passed stays downloadable while repairs go on after it, and goes away once a later exam has no misses."""
import json, os, sys, tempfile
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")); os.environ["ART_DATA_DIR"] = tempfile.mkdtemp()
import ast, shutil, types
from art_server.duet_trainer_v10 import worker as W
src = open(W.__file__).read(); tree = ast.parse(src); d = tempfile.mkdtemp(); made = []
def full(L, state, out, log): shutil.rmtree(out, ignore_errors=True); os.makedirs(out); open(os.path.join(out, "from"), "w").write(os.path.basename(state)); made.append(state)
RU = types.SimpleNamespace(read_json=lambda p, dflt=None: json.load(open(p)) if os.path.exists(p) else dflt, write_json=lambda p, v: json.dump(v, open(p, "w")))
env = dict(os=os, shutil=shutil, RU=RU, export=types.SimpleNamespace(full_model=full), d=d, L=None, log=print)
for f in ast.walk(tree):
    if isinstance(f, ast.FunctionDef) and f.name in ("passed_too", "finished"): exec(compile(ast.Module([f], []), "w", "exec"), env)
os.makedirs(d + "/ch01"); os.makedirs(d + "/state/a"); os.makedirs(d + "/state/b"); os.makedirs(d + "/export")
def rec(**k): json.dump(k, open(d + "/ch01/record.json", "w"))
go = lambda st: env["passed_too"](dict(state=st, chapter=1)); out = d + "/export/passed-model"
P = dict(exam=1, score=11, of=12, state="state/a")
rec(status="running"); go("state/a"); assert not os.path.exists(out), "nothing passed yet"
rec(status="running", passed=P); go("state/a"); assert not os.path.exists(out), "the newest version is the one that passed"
rec(status="passed", more_to_do=True, passed=P); go("state/b"); assert open(out + "/from").read() == "a" and json.load(open(out + ".json"))["score"] == 11
n = len(made); go("state/b"); assert len(made) == n, "not written twice"
rec(status="passed", passed=P); go("state/b"); assert not os.path.exists(out) and not os.path.exists(out + ".json"), "a clean exam later: one version is enough"
print("passed-model: all good")
