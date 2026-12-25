"""The 57 chapters: added once, nothing overwritten, listed by the site and the page, and every one accepted by Start. python tests/test_duet10_library.py"""
import json, os, sys, tempfile, time
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
T = tempfile.mkdtemp(); os.environ.update(ART_DATA_DIR=T, ART_PASSWORD="test-only", ART_SECRET="test-only-secret", ART_BASE_PATH="")
os.makedirs(os.path.join(T, "training-data")); there = os.path.join(T, "training-data", "05-waves-quinn.json"); own = json.dumps(dict(title="My own waves", concepts=[dict(id="w", term="wave", statements=["A wave moves."])])); open(there, "w").write(own)
from fastapi.testclient import TestClient
from art_server import runs as RU, jobs
jobs.start = lambda: None
from art_server import web
from art_server.duet_trainer_v10 import library as L
assert open(there).read() == own, "a file already there was changed"
names = sorted(os.listdir(RU.data_dir())); assert len(names) == 57 and L.put_in() == []
os.remove(there); assert L.put_in() == [] and not os.path.exists(there); os.remove(RU.root("duet-chapters.json")); assert L.put_in() == ["05-waves-quinn.json"]
c = TestClient(web.app, base_url="https://testserver", follow_redirects=False); home = {"origin": "http://127.0.0.1:8000"}; assert c.get("/api/data").status_code == 401
c.cookies.update(c.post("/login", data={"password": "test-only"}).cookies)
d = c.get("/api/data").json(); assert len(d) == 57 and not any(x.get("error") or x["blocking"] for x in d); assert [x["title"].split(":")[0] for x in d] == [f"MMLU {n}" for n in range(1, 58)], [x["title"] for x in d]
m = RU.root("models", "little"); os.makedirs(m); [open(os.path.join(m, f), "w").write("{}") for f in ("config.json", "model.safetensors")]
api = "/api/duet-trainer-v10"; t = time.time(); i = c.get(api + "/info").json(); s = time.time() - t; assert len(i["chapters"]) == 57 and not any(x["problem"] for x in i["chapters"]) and s < 10, s
assert all(x["group"] == "Study MMLU" for x in i["chapters"])
open(os.path.join(RU.data_dir(), "99-mine.json"), "w").write(own); mine = c.get(api + "/info").json()["chapters"]; assert mine[0]["name"] == "99-mine.json" and mine[0]["group"] is None and len(mine) == 58   # his own come first, outside the group
for x in i["chapters"]:
    r = c.post(api + "/runs", json=dict(fork="art", model="little", chapters=[x["name"]]), headers=home); assert r.status_code == 200, (x["name"], r.text[:200])
# the whole set as one lesson: 57 subjects, and what Resume adds once every one had its turn
r = c.post(api + "/runs", json=dict(fork="art", model="little", chapters=[x["name"] for x in i["chapters"]], settings=dict(short_lesson=True, max_calls=20)), headers=home); assert r.status_code == 200, r.text[:200]
rid = r.json()["id"]; D = RU.run_dir(rid); one = c.get(f"{api}/runs/{rid}").json(); assert len(one["subjects"]) == 57 and one["calls_most"] == 57 * 20, one.get("calls_most")
for n in range(1, 58): os.makedirs(os.path.join(D, f"ch{n:02d}"), exist_ok=True); RU.write_json(os.path.join(D, f"ch{n:02d}", "record.json"), dict(status="open" if n == 4 else "passed", more_to_do=n == 9, new_score="9/12", passed=dict(exam=1, score=11, of=12) if n != 4 else None))
RU.set_status(rid, state="done", chapter=57); one = c.get(f"{api}/runs/{rid}").json(); assert one["carry_adds"] == 40 and one["can_go_on"], one["carry_adds"]   # the open one, and the one that passed with something left
assert one["subjects"][8]["score"] == "11/12" and one["subjects"][3]["score"] == "9/12"   # the score that passed, not a later lower one
# a later exam below 90% is shown beside the one that passed, and neither hides the other
RU.write_json(os.path.join(D, "ch09", "record.json"), dict(status="passed", new_score="9/12", passed=dict(exam=1, score=11, of=12), exams=[dict(score=11, of=12), dict(score=9, of=12)]))
RU.write_json(os.path.join(D, "ch10", "record.json"), dict(status="passed", new_score="12/12", passed=dict(exam=1, score=11, of=12), exams=[dict(score=11, of=12), dict(score=12, of=12)]))
one = c.get(f"{api}/runs/{rid}").json(); assert (one["subjects"][8]["score"], one["subjects"][8]["later"]) == ("11/12", "9/12") and one["subjects"][9]["later"] is None, one["subjects"][8]
# the page opens with the model the last lesson made, once that lesson passed; a choice saved by hand after it stands
at = lambda: c.get(api + "/info").json()["forks"]["art"]["prefs"]["model"]
import time; time.sleep(1.1)   # lesson ids are in seconds: two in the same second have no order
rid = c.post(api + "/runs", json=dict(fork="art", model="little", chapters=[names[0]]), headers=home).json()["id"]; D = RU.run_dir(rid); assert at() == "little"
E = os.path.join(D, "export", "taught-model"); os.makedirs(E); [open(os.path.join(E, f), "w").write("{}") for f in ("config.json", "model.safetensors")]
os.makedirs(os.path.join(D, "ch01"), exist_ok=True); put = lambda s: RU.write_json(os.path.join(D, "ch01", "record.json"), dict(status=s)); put("open"); RU.set_status(rid, state="done"); assert at() == "little", "an open lesson moved the choice"
put("passed"); RU.set_status(rid, state="running"); assert at() == "little"; RU.set_status(rid, state="done"); assert at() == "run:" + rid
P = RU.root("duet-trainer-v10-settings.json"); old = RU.read_json(P); del old["art"]["lesson"]; RU.write_json(P, old); assert at() == "run:" + rid, "choices saved before this were not carried on"
assert c.post(api + "/settings", json=dict(fork="art", model="little", chapters=[names[0]]), headers=home).status_code == 200; assert at() == "little"
print(f"all good: 57 chapters listed and accepted, {sum(x['ideas'] for x in i['chapters'])} ideas, the list takes {s:.1f} s")
