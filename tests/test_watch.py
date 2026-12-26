"""The public Watch it learn page: view only, and nothing private in what it sends.
Run:  python tests/test_watch.py   (needs starlette and httpx, which the site already uses; no model, no network)"""
import json, os, re, sys, tempfile, time

DATA = tempfile.mkdtemp(prefix="watch-test-")
os.environ["ART_DATA_DIR"] = DATA; os.environ.pop("ART_WATCH", None)
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

from starlette.applications import Starlette
from starlette.routing import Route
from starlette.testclient import TestClient
from art_server import runs as RU
from art_server.watch import feed, routes

SECRETS = ["Zebulon-Prime", "zeb-model-9000", "My private run name", "sk-live1234567890abcdef", "/var/data/runs", "hunter2", "run_private_id_77", "settings-secret-value"]


def write(rid, name, obj):
    d = RU.run_dir(rid); os.makedirs(d, exist_ok=True)
    with open(os.path.join(d, name), "w", encoding="utf-8") as f:
        if name.endswith(".jsonl"): f.write("\n".join(json.dumps(x) for x in obj) + "\n")
        elif isinstance(obj, str): f.write(obj)
        else: json.dump(obj, f)


def lesson(rid, state="running", engine="duet_trainer_v8", fork="art", files=("mmlu-08-geography.json",)):
    now = time.time()
    write(rid, "run.json", dict(id=rid, engine=engine, fork=fork, name="My private run name", model_name="Little Quinn", chapter_files=list(files), settings=dict(note="settings-secret-value")))
    write(rid, "status.json", dict(state=state, phase="teaching", why="stopped: sk-live1234567890abcdef at /var/data/runs", chapter=1, title="MMLU 8: Geography", updated="2026-12-25T06:00:00Z"))
    write(rid, "settings.json", dict(password="hunter2", key="sk-live1234567890abcdef"))
    write(rid, "roles.json", dict(grader=dict(name="Zebulon-Prime", model="zeb-model-9000")))
    write(rid, "log.txt", "Traceback hunter2 /var/data/runs/run_private_id_77\n")
    write(rid, "metrics.json", dict(model=dict(blocks=24, billions=0.752)))
    rows = [dict(q="What is a map that shades areas by a value called?", kind="lesson", idea="choropleth map", first="Legend map",
                 slip=dict(kept="", wrong="Legend", want="Choropleth"),
                 story=[dict(at=5, kind="missed", text="Missed. The grader (Zebulon-Prime) said it names a different thing", reply="Legend map", by="the grader (Zebulon-Prime)"),
                        dict(at=9, kind="fixing", text="Fixing with a tiny edit"),
                        dict(at=20, kind="right", text="Right", reply="Choropleth map", by="Zebulon-Prime"),
                        dict(at=21, kind="saved", text="Saved into the weights")]),
            dict(q="Which graph shows ages and sexes of a population?", kind="lesson", idea="population pyramid", first="Population pyramid",
                 story=[dict(at=25, kind="right", text="Right", reply="Population pyramid", by="the grader")])]
    rep = dict(id=1, q=rows[0]["q"], kind="lesson", idea="choropleth map", began=9, ended=20, state="fixed", weights=8, block=20, said="Legend map", reply="Choropleth map", by="the grader (Zebulon-Prime)", broke=[])
    write(rid, "live.json", dict(began=now - 30, rows=rows, repairs=[rep], old=[4, 4], weights=8, stage=1))
    write(rid, "events.jsonl", [dict(at=1, kind="agent", text="Asked the grader (Zebulon-Prime, zeb-model-9000), call 1"),
                                dict(at=5, kind="missed", text="Sent to repair by Zebulon-Prime", q=rows[0]["q"]),
                                dict(at=6, kind="agent", text="Key sk-live1234567890abcdef loaded from /var/data/runs/run_private_id_77/keys.enc"),
                                dict(at=20, kind="repair closed", text="Repair approved", repair=rep),
                                dict(at=21, kind="saved", text="1 fixed answer saved into the weights. 8 weights now differ from the original model"),
                                dict(at=22, kind="numbers", text="4 of 4 old answers held")])
    write(rid, "stream.json", dict(lines=[dict(q="Which graph shows ages and sexes of a population?", text="Population pyr", done=False)], work=dict(step="size", block=20, size=32, tried=3, now="Zebulon-Prime is trying")))
    with open(RU.root("agents.json"), "w") as f: json.dump(dict(agents=[dict(id="agent-zz1", name="Zebulon-Prime", model="zeb-model-9000")]), f)


def client():
    routes._have.update(at=0.0, picked=0.0, src=None, stamp=None, body=b""); routes._shelf.update(at=0.0)
    return TestClient(Starlette(routes=[Route(p, fn, methods=["GET"]) for p, fn in routes.ROUTES]), follow_redirects=False)


def clear():
    import shutil
    routes._shelf.update(at=0.0, by={}, order=[], first=None)
    shutil.rmtree(RU.root("runs"), ignore_errors=True); os.makedirs(RU.root("runs"), exist_ok=True)


def test_reads_only():
    clear(); c = client()
    for p in routes.PUBLIC:
        assert c.get(p).status_code == (308 if p == "/watch" else 200), p
        for verb in ("post", "put", "patch", "delete"):
            assert getattr(c, verb)(p).status_code == 405, (verb, p)
    for p in ("/watch/start", "/watch/pause", "/watch/stop", "/watch/api", "/watch/sample.json", "/watch/feed.py", "/watch/../web.py", "/watch/ui/index.html"):
        assert c.get(p).status_code == 404, p
    src = open(routes.__file__, encoding="utf-8").read()
    assert not re.search(r"\.cookies|\.body\(|\.json\(\)|\.form\(|path_params", src), "a route looks at something the visitor sent"
    assert re.findall(r"query_params[^\n]{0,9}", src) == ['query_params.get("r")'], "the one word a visitor may send is r, on the feed"
    assert not re.search(r"\bopen\([^)]*[\"'][wa]|write_json|set_status|os\.remove|shutil|unlink|subprocess", src + open(feed.__file__, encoding="utf-8").read()), "the page's code can write or delete"


def test_page_is_locked_down():
    clear(); c = client(); r = c.get("/watch/"); h = r.headers; page = r.text
    assert "default-src 'none'" in h["content-security-policy"] and "script-src 'self'" in h["content-security-policy"] and "unsafe" not in h["content-security-policy"]
    assert h["x-content-type-options"] == "nosniff"
    assert not re.search(r"<script(?![^>]*\bsrc=\"(?:map|app)\.js\")", page) and " style=" not in page and "onclick" not in page.lower() and "<form" not in page.lower()
    out = re.findall(r"https?://[^\s\"'<>]+", page)
    assert out == ["https://github.com/WebbEnterprises/art-duet"], "the only outside address on the page is the link to the open package"
    assert '<a class="how" href="https://github.com/WebbEnterprises/art-duet" target="_blank" rel="noopener noreferrer">' in page, "and it is a plain link, so the page still loads nothing from another site"
    for name in ("app.js", "map.js"):
        js = c.get("/watch/" + name).text
        assert "innerHTML" not in js and "eval(" not in js and "document.write" not in js and "method:" not in js and not re.search(r"https?://", js), name
    js = c.get("/watch/app.js").text
    assert sorted(re.findall(r"fetch\(([^,]*),", js)) == sorted(['"now"', '"list"', 'pick ? "feed?r=" + encodeURIComponent(pick) : "feed"']) and js.count("fetch(") == 3


def test_sample_when_nothing_runs():
    clear(); c = client(); s = c.get("/watch/feed").json()
    assert s["mode"] == "replay" and s["nodes"] and s["title"] and c.get("/watch/now").json()["words"] is None


def test_live_lesson_and_nothing_private():
    clear(); lesson("run_private_id_77"); c = client()
    r = c.get("/watch/feed", headers={"accept-encoding": "identity"}); s = r.json(); n = c.get("/watch/now").json()
    assert s["mode"] == "live" and s["title"] == "Geography" and s["model"] == "Little Quinn" and len(s["nodes"]) == 2
    assert s["fixes"] == [[20, 0, 11, 8, 20, 1]] and s["old"] == [4, 4] and s["trial"] == [6, 10, 14, 17, 20, 22]
    assert n["mode"] == "live" and n["v"] == r.headers["etag"].strip('"') and n["words"]["lines"][0]["text"] == "Population pyr" and n["words"]["work"]["step"] == "size"
    assert set(s) == {"v", "mode", "title", "model", "state", "long", "at", "clock", "day", "stage", "blocks", "params", "ideas", "jobs", "trial", "old", "weights", "passed", "nodes", "links", "fixes", "wseries", "oseries", "calls", "exams", "events"}
    assert set(n) == {"v", "mode", "clock", "words"}
    sent = (r.text + json.dumps(n) + c.get("/watch/").text).lower()
    for secret in SECRETS: assert secret.lower() not in sent, secret
    for word in ("password", "api_key", "keys.enc", "agents.json", "traceback", "settings"): assert word not in (r.text + json.dumps(n)).lower(), word
    assert c.get("/watch/feed?run=run_private_id_77&mode=replay&state=stopped").json()["mode"] == "live"      # nothing a visitor adds changes anything
    before = {f: open(os.path.join(RU.run_dir("run_private_id_77"), f), "rb").read() for f in os.listdir(RU.run_dir("run_private_id_77"))}
    for _ in range(3): c.get("/watch/now"); c.get("/watch/feed")
    assert before == {f: open(os.path.join(RU.run_dir("run_private_id_77"), f), "rb").read() for f in os.listdir(RU.run_dir("run_private_id_77"))}, "watching changed a lesson file"
    assert sorted(os.listdir(RU.run_dir("run_private_id_77"))) == sorted(before), "watching left a file behind"


def test_which_lessons_show():
    P = lambda runs, ok=lambda r: True: feed.pick(runs, ok)
    mk = lambda engine, state, fork="art", i="a": dict(id=i, engine=engine, fork=fork, status=dict(state=state))
    assert P([mk("duet_trainer_v9", "running")])[1] == "live" and P([mk("duet_trainer_v8", "running")])[1] == "live" and P([mk("duet_trainer_v12", "done")])[0]
    for engine in ("duet_trainer_v7", "duet_trainer_v6", "resident_v19", "grokbot_art_trainer", "duet_trainer_v8x", None, 9):
        assert P([mk(engine, "running")]) == (None, "replay"), engine
    assert P([mk("duet_trainer_v9", "running", fork="tideline")]) == (None, "replay")                       # the private kind never shows
    for state in ("paused", "stopped", "failed", "queued"): assert P([mk("duet_trainer_v9", state)]) == (None, "replay"), state
    assert P([mk("duet_trainer_v9", "done", i="old"), mk("duet_trainer_v8", "running", i="new")])[0]["id"] == "new"
    clear(); lesson("r_tide", fork="tideline"); lesson("r_done", state="done"); lesson("r_paused", state="paused"); c = client()
    assert c.get("/watch/feed").json()["mode"] == "replay" and c.get("/watch/now").json()["words"] is None
    os.environ["ART_WATCH"] = "off"; lesson("r_live"); c = client()
    try: assert c.get("/watch/feed").json()["mode"] == "replay"
    finally: os.environ.pop("ART_WATCH")
    c = client(); assert c.get("/watch/feed").json()["mode"] == "live"


def finish(rid, answers="short", passed=True, title="MMLU 8: Geography", when=None):
    """Turn a made-up lesson into a finished one."""
    write(rid, "status.json", dict(state="done", chapter=1, title=title, updated="2026-12-24T12:00:00Z"))
    os.makedirs(os.path.join(RU.run_dir(rid), "ch01"), exist_ok=True)
    write(rid, "ch01/record.json", dict(status="passed" if passed else "open", answers=answers, title=title, passed=dict(exam=2, score=12, of=12) if passed else None))
    j = RU.read_json(os.path.join(RU.run_dir(rid), "run.json")); j["created"] = when or time.time(); write(rid, "run.json", j)


def test_replay_list():
    clear(); routes._shelf.update(at=0.0, by={}, order=[], first=None)
    lesson("r1_long"); finish("r1_long", answers="long", title="MMLU 8: Geography")
    time.sleep(0.02); lesson("r2_short"); finish("r2_short", title="MMLU 30: Prehistory")
    time.sleep(0.02); lesson("r3_open"); finish("r3_open", passed=False, title="MMLU 2: Not passed")
    lesson("r4_tide", fork="tideline"); finish("r4_tide", answers="long", title="Private kind")
    lesson("r5_v7", engine="duet_trainer_v7"); finish("r5_v7", answers="long", title="Old trainer")
    lesson("r6_paused", state="paused"); lesson("r7_v9", engine="duet_trainer_v9"); finish("r7_v9", title="MMLU 9: Water")
    c = client(); L = c.get("/watch/list"); j = L.json(); titles = sorted(i["title"] for i in j["items"])
    assert titles == ["Geography", "Prehistory", "Water"], titles                                  # passed, public kind, V8 or later, finished: nothing else
    assert j["live"] is False and set(j) == {"live", "first", "items"} and all(set(i) == {"k", "title", "day", "minutes", "long", "score", "of"} for i in j["items"])
    by = {i["title"]: i for i in j["items"]}; assert by["Geography"]["long"] is True and j["first"] == by["Geography"]["k"], "the long-questions lesson is shown first"
    assert all(re.fullmatch(r"[0-9a-f]{12}", i["k"]) for i in j["items"])
    assert c.get("/watch/feed").json()["title"] == "Geography" and c.get("/watch/feed").json()["long"] is True
    assert c.get("/watch/feed?r=" + by["Prehistory"]["k"]).json()["title"] == "Prehistory" and c.get("/watch/feed?r=" + by["Water"]["k"]).json()["title"] == "Water"
    assert c.get("/watch/now").json()["v"] == c.get("/watch/feed").headers["etag"].strip('"')
    for bad in ("r3_open", "r4_tide", "r1_long", "../r4_tide", "0" * 12, "%2e%2e%2f", "x" * 4000, by["Water"]["k"] + "0", *[routes._key(dict(RU.read_json(os.path.join(RU.run_dir(x), "run.json")), id=x)) for x in ("r4_tide", "r3_open", "r5_v7")]):
        assert c.get("/watch/feed", params={"r": bad}).json()["title"] == "Geography", bad       # anything not on the list gets the usual lesson
    sent = (L.text + "".join(c.get("/watch/feed?r=" + i["k"]).text for i in j["items"])).lower()
    for secret in SECRETS + ["r1_long", "r2_short", "r7_v9", "Private kind", "Old trainer", "Not passed"]: assert secret.lower() not in sent, secret
    # A lesson set to Short, then Long asks long questions too, so the list marks it and, being newer, it is shown first.
    time.sleep(0.02); lesson("r8_both", engine="duet_trainer_v10"); finish("r8_both", answers="both", title="MMLU 12: Rivers")
    routes._shelf.update(at=0.0, by={}, order=[], first=None); j = c.get("/watch/list").json(); by = {i["title"]: i for i in j["items"]}
    assert by["Rivers"]["long"] is True and j["first"] == by["Rivers"]["k"] and by["Water"]["long"] is False, "Short, then Long counts as long questions"
    assert c.get("/watch/feed?r=" + by["Rivers"]["k"]).json()["long"] is True
    routes._shelf.update(at=0.0, by={}, order=[], first=None)                                      # a restart, or another copy of the site: the keys must be the same
    assert client().get("/watch/list").json() == j, "a replay's key changed between starts"
    lesson("r8_live"); routes._shelf["at"] = 0.0; c = client(); j2 = c.get("/watch/list").json()
    assert j2["live"] is True and c.get("/watch/feed").json()["mode"] == "live"
    assert c.get("/watch/feed?r=" + j2["items"][0]["k"]).json()["mode"] == "replay" and c.get("/watch/feed?r=nonsense").json()["mode"] == "live"
    os.environ["ART_WATCH"] = "off"; routes._shelf["at"] = 0.0
    try: assert client().get("/watch/list").json() == dict(live=False, first=None, items=[])
    finally: os.environ.pop("ART_WATCH"); routes._shelf["at"] = 0.0


def test_quiet_lesson_is_not_called_live():
    clear(); lesson("r_stale"); d = RU.run_dir("r_stale"); long_ago = time.time() - routes.STALE - 60
    for f in os.listdir(d): os.utime(os.path.join(d, f), (long_ago, long_ago))
    assert client().get("/watch/feed").json()["mode"] == "replay"


def test_trial_blocks_match_the_trainer():
    src = open(os.path.join(os.path.dirname(routes.__file__), "..", "duet_trainer_v9", "method.py"), encoding="utf-8").read()
    m = re.search(r"^TRIAL_AT\s*=\s*\(([^)]*)\)", src, re.M); assert m, "the trainer no longer names its trial blocks the same way"
    assert tuple(round(eval(x, {"__builtins__": {}}), 6) for x in m.group(1).split(",") if x.strip()) == tuple(round(x, 6) for x in feed.TRIAL)


def test_sample_holds_nothing_private():
    raw = open(os.path.join(os.path.dirname(routes.__file__), "sample.json"), encoding="utf-8").read()
    assert not re.search(r"https?://|@|sk-[A-Za-z0-9]|/(?:var|home|mnt|data)/|run_\d|password|api[_ -]?key", raw, re.I)


if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn): fn(); print("ok", name)
    print("all watch tests passed")
