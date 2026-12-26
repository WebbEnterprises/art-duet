"""Duet Trainer v11: page, API, call limit and chapter rules. Fast; needs no model and no keys. python tests/test_duet11_trainer.py"""
import json, os, sys, tempfile, time
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
T = tempfile.mkdtemp(); os.environ.update(ART_DATA_DIR=T, ART_PASSWORD="test-only", ART_SECRET="test-only-secret", ART_BASE_PATH="", ART_DUET_CHAPTERS="0")
from fastapi.testclient import TestClient
from art_server import runs as RU, jobs
jobs.start = lambda: None
from art_server import web
from art_server.duet_trainer_v11 import agents as A, settings as SE, chapter as C, forks as F, ENGINE

RU.ensure(); c = TestClient(web.app, base_url="https://testserver", follow_redirects=False); P = "/duet-trainer-v11/"; api = "/api/duet-trainer-v11"; home = {"origin": "http://127.0.0.1:8000"}
ch = dict(title="Food chains", concepts=[dict(id="producer", term="producer", rivals=["consumer"], meaning="makes its own food", statements=["A producer makes its own food."]), dict(id="consumer", term="consumer", rivals=["producer"], meaning="eats other living things", statements=["A consumer eats other living things."])])
json.dump(ch, open(os.path.join(T, "training-data", "01-food.json"), "w")); m = os.path.join(T, "models", "little"); os.makedirs(m)
for f in ("config.json", "model.safetensors"): open(os.path.join(m, f), "w").write("{}")

# signed out: nothing opens
assert c.get(P).status_code in (302, 303, 307) and "/login" in c.get(P).headers["location"]
for u in ("/info", "/runs"): assert c.get(api + u).status_code == 401
assert c.post(api + "/runs", json={}, headers=home).status_code == 401
r = c.post("/login", data={"password": "test-only"}); assert r.status_code in (302, 303), r.status_code
c.cookies.update(r.cookies)
mine = lambda: c.get(api + "/info", headers=home).json()["forks"]["art"]["prefs"]["settings"]   # little stories start on, also for choices saved while they started off; a choice made after that stands
was = RU.root("duet-trainer-v11-settings.json"); keep = RU.read_json(was); assert mine()["stories"] is True
RU.write_json(was, dict(art=dict(settings=dict(stories=False, answers="long", deep=True)))); assert (mine()["stories"], mine()["answers"], mine()["deep"]) == (True, "long", True)
assert c.post(api + "/settings", json=dict(fork="art", settings=dict(stories=False, answers="short")), headers=home).status_code == 200 and mine()["stories"] is False
RU.write_json(was, keep or {}); print("little stories start on, and a choice made since then stands")
# signed in: the page, its files, and the links
p = c.get(P); assert p.status_code == 200 and "__BASE__" not in p.text and "script-src 'self'" in p.headers["content-security-policy"]
assert c.get(P + "app.js").status_code == c.get(P + "style.css").status_code == 200 and c.get(P + "routes.py").status_code == 404
for u in ("private/tideline.safetensors", "tideline.safetensors", "tideline.json", "private/tideline.json"): assert c.get(P + u).status_code == 404, u
def info():
    for _ in range(100):
        i = c.get(api + "/info").json()
        if not i["checking"] and "Checking" not in str(i["forks"]["tideline"]["models"][0]["problem"]): return i
        time.sleep(.05)
i = info(); art, tide = i["forks"]["art"], i["forks"]["tideline"]; assert (art["name"], tide["name"]) == ("ART Trainer", "Tideline") and art["how"].endswith("/methods/duet/latest/") and tide["how"].endswith("/methods/tideline/latest/")
assert "Tideline is coming" in tide["models"][0]["problem"], tide["models"]   # without its private file the tab stays off
assert [x["name"] for x in art["models"]] == ["little"] and i["chapters"][0]["ideas"] == 2 and set(i["jobs"]) == set(A.JOBS)
assert "api_key" not in json.dumps(i)
# only this site may start a run, and only with things that exist
good = dict(fork="art", model="little", chapters=["01-food.json"], settings=dict(short_lesson=True, max_calls=5))
assert c.post(api + "/runs", json=good).status_code == 403 and c.post(api + "/runs", json=good, headers={"origin": "https://elsewhere.example"}).status_code == 403
for bad in (dict(good, model="../little"), dict(good, chapters=[]), dict(good, chapters=["../../run.json"]), dict(good, settings=dict(rounds=99)), dict(good, settings=dict(key="x")), dict(good, agents=dict(teacher="nobody")), dict(good, extra=1), dict(good, fork="x"), dict(good, fork="tideline"), dict(good, fork="tideline", model="tideline")):
    assert c.post(api + "/runs", json=bad, headers=home).status_code in (400, 404), bad
r = c.post(api + "/runs", json=good, headers=home); assert r.status_code == 200, r.text
rid = r.json()["id"]; run = RU.read_json(os.path.join(RU.run_dir(rid), "run.json")); assert run["engine"] == ENGINE and run["model"] == m and RU.status(rid)["state"] == "queued"
one = c.get(f"{api}/runs/{rid}").json(); assert one["chapters"][0]["status"] == "waiting" and one["settings"]["max_calls"] == 5
assert c.get(f"/api/runs/{rid}").status_code == 200
for a, st in (("pause", "paused"), ("resume", "queued"), ("stop", "stopped")): assert c.post(f"{api}/runs/{rid}/{a}", json={}, headers=home).status_code == 200 and RU.status(rid)["state"] == st
assert c.post(f"{api}/runs/{rid}/stop", json={}, headers=home).status_code == 409 and c.get(f"{api}/runs/nope").status_code == 404
sf, fl = os.path.join(RU.run_dir(rid), "settings.json"), os.path.join(RU.run_dir(rid), "switch"); turn = lambda v: c.post(f"{api}/runs/{rid}/answers", json=dict(answers=v), headers=home)   # Short and Long can be changed in a lesson
assert turn("middling").status_code == 400 and turn("short").status_code == 200 and not os.path.exists(fl); was = turn("long").status_code; assert was in (200, 400) and os.path.exists(fl) == (was == 200) == (RU.read_json(sf).get("answers") == "long"), was
assert c.post(f"{api}/runs/{rid}/answers", json=dict(answers="long")).status_code == 403 and turn("short").status_code == 200 and RU.read_json(sf)["answers"] == "short"; os.path.exists(fl) and os.remove(fl)
other = RU.new_run(m, [web._load_data("01-food.json")], {}); assert c.get(f"{api}/runs/{other}").status_code == 404 and c.post(f"{api}/runs/{other}/stop", json={}, headers=home).status_code == 404
assert c.post(api + "/settings", json=dict(fork="tideline", settings=dict(rounds=3)), headers=home).json()["settings"]["rounds"] == 3 and info()["forks"]["tideline"]["prefs"]["settings"]["rounds"] == 3 and info()["forks"]["art"]["prefs"]["settings"]["rounds"] == 8
for u in ("/",): assert c.get(u).status_code == 200, u
# the first visit has everything picked: a short lesson, no limit on helper calls, and an agent for every job
s0 = art["prefs"]["settings"]; assert s0["short_lesson"] is True and s0["max_calls"] == SE.NO_LIMIT and set(art["prefs"]["agents"]) == set(A.JOBS) and all(j["prompt"] for j in i["jobs"].values()) and "reading_level" in i["choices"]
# what Start was given is remembered for that tab only; own words, models, names and reading level are checked
more = dict(good, name="My lesson", settings=dict(short_lesson=False, max_calls=60, reading_level="second grade"), prompts=dict(teacher="Use farm animals.")); r = c.post(api + "/runs", json=more, headers=home); assert r.status_code == 200, r.text
r2 = r.json()["id"]; run2 = RU.read_json(os.path.join(RU.run_dir(r2), "run.json")); assert run2["prompts"]["teacher"] == "Use farm animals." and "My lesson" in run2["name"] and run2["asked_at"]
now = info()["forks"]; assert now["art"]["prefs"]["settings"]["max_calls"] == SE.NO_LIMIT and now["art"]["prefs"]["model"] == "little" and now["art"]["prefs"]["chapters"] == ["01-food.json"] and now["tideline"]["prefs"]["settings"]["max_calls"] == SE.NO_LIMIT
# the admin panel: no limit to begin with, a limit for the next lessons, and every call counted by what it was for
ad = c.get(api + "/admin").json(); assert ad["max_calls"] is None and {x["id"] for x in ad["lessons"]} >= {rid, r2}, ad
assert c.post(api + "/admin", json=dict(max_calls=60)).status_code == 403 and all(c.post(api + "/admin", json=dict(max_calls=n), headers=home).status_code == 400 for n in (3, True, "9", 10 ** 7)) and c.post(api + "/admin", json=dict(max_calls=60), headers=home).json()["max_calls"] == 60
free = {k: v for k, v in good.items() if k != "settings"}; r3 = c.post(api + "/runs", json=free, headers=home).json()["id"]; assert c.get(f"{api}/runs/{r3}").json()["settings"]["max_calls"] == 60 and info()["forks"]["art"]["prefs"]["settings"]["max_calls"] == 60
fm = c.post(api + "/admin", json=dict(finish=90), headers=home).json(); assert fm["finish"] == 90 and fm["max_calls"] == 60 and all(c.post(api + "/admin", json=j, headers=home).status_code == 400 for j in (dict(finish=99), dict(finish=True), {}))   # one setting never clears the other
r9 = c.post(api + "/runs", json=free, headers=home).json()["id"]; assert c.get(f"{api}/runs/{r9}").json()["settings"]["finish"] == 90 and info()["forks"]["art"]["prefs"]["settings"]["finish"] == 90 and c.get(f"{api}/runs/{r3}").json()["settings"]["finish"] == 100   # the next lesson on, not one already there
assert c.post(api + "/admin", json=dict(finish=100), headers=home).json()["finish"] == 100
assert c.post(api + "/admin", json=dict(max_calls=None), headers=home).json()["max_calls"] is None; r4 = c.post(api + "/runs", json=free, headers=home).json()["id"]; o4 = c.get(f"{api}/runs/{r4}").json(); assert o4["settings"]["max_calls"] == SE.NO_LIMIT and o4["calls_most"] == 0 and o4["carry_adds"] == 0
kd = os.path.join(RU.run_dir(r4), "calls.json"); cn = A.Counter(kd, SE.NO_LIMIT); [cn.take(j, k) for j, k in (("teacher", None), ("teacher", "Shorter questions"), ("checker", None), ("grader", None))]; o4 = c.get(f"{api}/runs/{r4}").json()
assert o4["calls_kinds"] == {"Teaching questions": 1, "Shorter questions": 1, "Fair-question check": 1, "Grading": 1} and sum(o4["calls"].values()) == 4 and not cn.capped and next(x for x in c.get(api + "/admin").json()["lessons"] if x["id"] == r4)["calls"] == 4
for x in (r3, r4): c.post(f"{api}/runs/{x}/stop", json={}, headers=home)
for bad in (dict(good, settings=dict(reading_level="martian")), dict(good, prompts=dict(nobody="x")), dict(good, prompts=dict(teacher="x" * 9000)), dict(good, agent_models=dict(teacher="made-up"))): assert c.post(api + "/runs", json=bad, headers=home).status_code == 400, bad
assert c.post(f"{api}/runs/{r2}/rename", json=dict(name="Food again"), headers=home).status_code == 200 and "Food again" in c.get(f"{api}/runs/{r2}").json()["name"] and c.post(f"{api}/runs/{r2}/rename", json=dict(name=" "), headers=home).status_code == 400
assert c.post(f"{api}/runs/{r2}/force", json={}).status_code == 403 and c.post(f"{api}/runs/{r2}/force", json={}, headers=home).status_code in (200, 409); c.post(f"{api}/runs/{r2}/stop", json={}, headers=home)
# the live board: missed, being fixed with its first wrong word, fixed, saved
from art_server.duet_trainer_v11.board import Board
W = ["gross", " domestic", " water", " product", "gros"]; tok = type("T", (), dict(decode=lambda s, t, **k: "".join(W[x] for x in t)))(); LL = type("L", (), dict(tok=tok, stops=[99]))()
b = Board(os.path.join(RU.run_dir(r2), "live.json"), LL); q = dict(q="What is it?", term="gdp", tg=[0, 1, 3, 99], text="gross domestic water", hit=False); b.heard([q]); b.fixing([q], "tiny edit", replies={0: dict(text=q["text"], tokens=[0, 1, 2])})
x = c.get(f"{api}/runs/{r2}").json()["board"]; assert x["now"]["slip"] == dict(kept="gross domestic", wrong="water", want="product", token=3, of=3) and x["rows"][0]["state"] == "fixing", x
b.live([q], [True]); b.heard([dict(q, hit=True, text="gross domestic product")]); b.saved(812); x = Board(b.path, LL).d["rows"][0]; assert x["state"] == "fixed" and x["saved"] and x["first"] == "gross domestic water" and x["reply"] == "gross domestic product" and "live" not in x
kinds = [e["kind"] for e in c.get(f"{api}/runs/{r2}").json()["board"]["events"]]; assert kinds == ["repair", "fixed", "saved"], kinds
assert len(open(os.path.join(RU.run_dir(r2), "events.jsonl")).readlines()) == 3 and "gross domestic water" in b.d["events"][0]["reply"]
# deeper repairs, one inside the other: the main question, the easier one it needs, and the old answer that one changed; each with its place counted from the start of the reply
b = Board(os.path.join(RU.run_dir(r2), "live3.json"), LL); said = {0: dict(text="gross domestic water", tokens=[0, 1, 2])}
A1, A2, A3 = (dict(q=q, term="gdp", tg=[0, 1, 3, 99], text="gross domestic water", hit=False) for q in ("Main?", "Easier?", "Old one?")); b.heard([A1, A2]); b.heard([A3], "old")
m1 = b.open([A1], "missed"); b.close(m1, "not fixed"); b.fixing([A2], "tiny edit", replies=said); m2 = b.open([A2], "simpler step", m1); b.trimmed([A2], "lesson", 64, 17)
now = [dict(A2, hit=True, text="gross domestic product", by="the answer key")]; b.heard(now); b.close(m2, "fixed", now, weights=64, block=17, broke=["Old one?"]); b.fixing([A3], "tiny edit", "old", said); m3 = b.open([A3], "old answer", m2, "old")
d = b.d["deep"]; assert [x["q"] for x in d] == ["Main?", "Easier?", "Old one?"] and [x["why"] for x in d] == ["main", "easier", "broke"], d
assert d[0]["failed"] and d[1]["done"] and d[1]["weights"] == 64 and d[1]["reply"] == "gross domestic product" and d[2]["slip"]["token"] == 3 and d[2]["slip"]["wrong"] == "water" and not d[2].get("done"), d
b.close(m3, "fixed", [dict(A3, hit=True, text="gross domestic product")], weights=8, block=22); b.saved(900); m4 = b.open([A1], "missed", after=m1); d = b.d["deep"]
assert [(x["q"], x.get("closed", False)) for x in d] == [("Main?", False), ("Easier?", True), ("Old one?", True)] and "saved" in d[1], d
E_ = [json.loads(x) for x in open(os.path.join(RU.run_dir(r2), "events.jsonl"))]; op = [e for e in E_ if e["kind"] == "repair opened"]; assert [(e["repair"]["depth"], e["repair"]["why"], e["repair"].get("parent_q")) for e in op] == [(0, "missed", None), (1, "simpler step", "Main?"), (2, "old answer", "Easier?"), (0, "missed", None)], op
assert not any(e["kind"].startswith("repair ") for e in b.d["events"]) and "deep" in c.get(f"{api}/runs/{r2}").json()["board"]
# the words as they come: same replies as the engine's plain loop, a small file the page reads, and a loop is cut off
import torch
from art_server.duet_trainer_v11.voice import Voice, looping
from art_server.duet_trainer_v11 import cpu
assert looping([7] * 6) and looping([1, 2, 3] * 3) and not looping([1, 2, 1, 2]) and not looping(list(range(30)))
class Toy:
    """Says its last word minus one until it reaches 0, the stop; word 50 goes on for ever."""
    stops, maxnew, tok = [0], 40, type("T", (), dict(decode=lambda s, t, **k: " ".join(map(str, t))))()
    def encode(s, q): return [int(x) for x in q.split()]
    def dec(s, input_ids, past_key_values, use_cache): return type("O", (), dict(past_key_values=1, last_hidden_state=input_ids[:, :, None].float()))()
    def logits_of(s, h): v = h[:, 0].long(); return torch.nn.functional.one_hot(torch.where(v == 50, v, v - 1).clamp(min=0), 60).float()
toy = Toy(); f = os.path.join(RU.run_dir(r2), "stream.json"); V = Voice(toy, f)
with V.asking("choose", lambda i, r: r["stop"]): out = toy.reply_many(["9 4", "9 50", "3"])
assert [x["tokens"] for x in out] == [[3, 2, 1], [50] * 6, [2, 1]] and [x["stop"] for x in out] == [True, False, True], out
s = c.get(f"{api}/runs/{r2}/stream").json(); V.write(True); s = c.get(f"{api}/runs/{r2}/stream").json(); assert s["done"] == 3 and s["of"] == 3 and {x["ok"] for x in s["recent"]} == {True, False} and s["mode"] == "choose", s
c2 = TestClient(web.app, base_url="https://testserver", follow_redirects=False); assert c2.get(f"{api}/runs/{r2}/stream").status_code == 401 and c.get(f"{api}/runs/nope/stream").status_code == 404
assert 1 <= cpu.threads(0) <= (os.cpu_count() or 1) and cpu.threads(1) == 1
# a finished lesson that hasn't passed can go on, with another helping of calls; a passed one can't
os.makedirs(os.path.join(RU.run_dir(r2), "ch01"), exist_ok=True); rec = os.path.join(RU.run_dir(r2), "ch01", "record.json"); RU.write_json(rec, dict(status="passed")); RU.set_status(r2, state="done")
assert c.post(f"{api}/runs/{r2}/resume", json={}, headers=home).status_code == 409; RU.write_json(rec, dict(status="open")); one = c.get(f"{api}/runs/{r2}").json(); assert one["can_go_on"] and one["calls_most"] == 60
assert c.post(f"{api}/runs/{r2}/resume", json={}, headers=home).status_code == 200 and RU.status(r2)["state"] == "queued" and c.get(f"{api}/runs/{r2}").json()["calls_most"] == 120; c.post(f"{api}/runs/{r2}/stop", json={}, headers=home)
assert set(c.get(api + "/runs").json()["versions"]) == {"art", "tideline"}
# the call limit counts every try, also failed ones, and holds across a restart
f = os.path.join(T, "calls.json"); os.environ.update(ART_ROLE_LESSON_PROVIDER="openai", ART_ROLE_LESSON_MODEL="stand-in", ART_ROLE_LESSON_BASE_URL="http://127.0.0.1:9/v1")
import art_server.roles as R; R.time.sleep = lambda *_: None
def teacher(): return A.Agent("teacher", None, A.Counter(f, 3), None, lambda *_: None)
for k in (2, 3, 3):
    try: teacher().call({}, A.WORDS); assert False
    except A.R.RoleError: pass
    assert A.Counter(f, 3).used == k, A.Counter(f, 3).used
# an agent that doesn't answer is named and left out after two calls, so the lesson goes on
said = []; t = A.Agent("teacher", None, A.Counter(f + "2", 99), None, said.append)
for _ in range(2):
    try: t.call({}, A.WORDS); assert False
    except A.R.RoleError: pass
assert not t.available and "isn't answering" in said[-1] and t.public()["silent"], said
# a worker that dies is never left reading as running
class Dead:
    def poll(s): return 1
RU.set_status(rid, state="running"); jobs._procs[rid] = Dead(); jobs.MAX = 0; jobs.tick(); assert RU.status(rid)["state"] in ("failed", "stopped") and "saved" in RU.status(rid)["phase"], RU.status(rid)
# a step past its limit is dropped and the weights go back
import types
w = torch.nn.Parameter(torch.zeros(3)); D = types.SimpleNamespace(family=[0], trial=[0], C={1: 1}, deadline=None, spare=None, work=lambda d: None); ch1 = C.Chapter.__new__(C.Chapter); ch1.D = D; ch1.cfg = dict(step_minutes=5); ch1.log = said.append; ch1.B = types.SimpleNamespace(event=lambda *a, **k: None); ch1.step = lambda *a, **k: said.append(k)
ch1.L = types.SimpleNamespace(store_dtype=torch.float32, dp=lambda b: types.SimpleNamespace(weight=w))
def slow(): w.data += 1; raise C.Late("x")
assert ch1.limited("tiny edit", slow) is None and float(w.sum()) == 0 and said[-1]["late"] and not D.limited and not D.C
# unless it already had an edit that leaves fewer wrong answers: that one is kept
def slow2(): w.data += 1; D.spare = dict(keep=lambda: dict(ok=True, right=2)); raise C.Late("x")
assert ch1.limited("tiny edit", slow2) == dict(ok=True, right=2) and float(w.sum()) == 0; D.spare = None
# Tideline: built only from the right base, checked before and after, and never over the uploaded model
from safetensors.torch import save_file
import hashlib
k = "model.language_model.layers.0.mlp.down_proj.weight"; a, z = torch.zeros(2, 4).bfloat16(), torch.ones(3); mp = os.path.join(m, "model.safetensors"); save_file({k: a, "x": z}, mp); before = F.sha(mp)
pack = os.path.join(T, "pack.safetensors"); save_file({k + "|at": torch.tensor([1, 5], dtype=torch.int32), k + "|to": torch.tensor([.5, 2.])}, pack); want = a.float(); want.view(-1)[[1, 5]] = torch.tensor([.5, 2.])
card = dict(base_sha256=before, base_bytes=os.path.getsize(mp), changes_sha256=F.sha(pack), values_sha256=hashlib.sha256(k.encode() + want.numpy().tobytes()).hexdigest(), tables=[k]); F.CHANGES, F.CARD = pack, os.path.join(T, "card.json"); put = lambda **x: json.dump(dict(card, **x), open(F.CARD, "w"))
put(values_sha256="0"); assert F.problem() is None
try: F.build(); assert False
except RuntimeError as e: assert "doesn't match" in str(e) and not F.built()
put(changes_sha256="0"); assert "don't match" in F.problem(); put(base_sha256="0"); assert "fingerprint" in F.problem(); put(); F.build(); assert F.built() and F.sha(mp) == before and F.home() != m and not F.home().startswith(RU.models_dir())
# chapter rules
idea = lambda t, *r: dict(id=t, term=t, rivals=list(r)); G = lambda n: [len(g) for g in C.groups([idea(f"t{k}") for k in range(n)])]
assert G(1) == [1] and G(2) == [2] and G(4) == [2, 2] and all(2 <= x <= 4 and sum(G(n)) == n for n in range(2, 20) for x in G(n)), [G(n) for n in range(1, 12)]
g = C.groups([idea("a"), idea("b"), idea("c", "a"), idea("d"), idea("e")]); assert {"a", "c"} <= {x["id"] for x in g[0]}
assert C.fingerprint("What is it?") == C.fingerprint("what  is it") and C.gives_away("A slump, what is it?", ["slump"]) and not C.gives_away("Slumped over?", ["slump"])
# a right name that means something else is never approved by the key alone
from art_server.duet_trainer_v11 import method as M_
for text, want in (("GDP", 1), ("GDP.", 1), ("Gross domestic product (GDP)", 1), ("It is GDP", 1), ("GDP per capita", 0), ("GDP growth", 0), ("The GDP deflator", 0), ("green GDP", 0), ("GDP is the value of everything made", 1), ("Inflation. GDP", 0)):
    g = M_.score(dict(text=text, stop=True), dict(q="Which number shows the size of an economy?", forms=["GDP", "gross domestic product"], rivals=["real GDP"])); assert g["hit"] and g["sure"] == bool(want), (text, g)
print("all good")
