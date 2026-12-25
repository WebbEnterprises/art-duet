"""Version 10 is its own page beside version 9: its own engine name, addresses and settings, found by the site from its folder name."""
import os, sys
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__))); sys.path.insert(0, ROOT)
import art_server.duet_trainer_v10 as V10

def read(*p): return open(os.path.join(ROOT, *p), encoding="utf-8").read()

def test_names():
    assert (V10.ENGINE, V10.PATH, V10.VERSION) == ("duet_trainer_v10", "/duet-trainer-v10/", 10)
    assert V10.TAUGHT_BY[:2] == ("duet_trainer_v10", "duet_trainer_v9")      # a lesson here can go on from a model version 9 taught
    if os.path.isdir(os.path.join(ROOT, "art_server", "duet_trainer_v9")):
        import art_server.duet_trainer_v9 as V9
        assert (V9.ENGINE, V9.PATH, V9.VERSION) == ("duet_trainer_v9", "/duet-trainer-v9/", 9) and "duet_trainer_v10" not in V9.TAUGHT_BY      # version 9 stays as it was

def test_the_site_finds_it_by_its_folder():
    code = lambda *p: "\n".join(l.split("#")[0] for l in read(*p).splitlines() if not l.lstrip().startswith(("#", '"""')))
    web = code("art_server", "web.py"); assert "duet_trainer_v10" not in web and r"duet_trainer_v\d+" in web      # no version is written into the site's code
    assert r"duet_trainer_v\d+" in read("art_server", "jobs.py") and r"duet_trainer_v\d+" in read("art_server", "runs.py")

def test_nothing_in_it_points_at_older_code():
    d = os.path.join(ROOT, "art_server", "duet_trainer_v10")
    for f in os.listdir(d):
        if f.endswith(".py") and f != "__init__.py":
            t = read("art_server", "duet_trainer_v10", f); assert "duet_trainer_v9" not in t and "duet_trainer_v8" not in t, f
    app = read("art_server", "duet_trainer_v10", "ui", "app.js"); assert "/api/duet-trainer-v10" in app and "duet-trainer-v9" not in app and "duet-trainer-v8" not in app

if __name__ == "__main__":
    for k, v in list(globals().items()):
        if k.startswith("test_"): v(); print("ok", k)
    print("all passed")
