"""Version 9 is its own page: its own engine name, addresses and settings, found by the site from its folder name."""
import os, sys
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__))); sys.path.insert(0, ROOT)
import art_server.duet_trainer_v9 as V9

def read(*p): return open(os.path.join(ROOT, *p), encoding="utf-8").read()

def test_names():
    assert (V9.ENGINE, V9.PATH, V9.VERSION) == ("duet_trainer_v9", "/duet-trainer-v9/", 9)
    assert V9.TAUGHT_BY[0] == "duet_trainer_v9"

def test_the_site_finds_it_by_its_folder():
    code = lambda *p: "\n".join(l.split("#")[0] for l in read(*p).splitlines() if not l.lstrip().startswith(("#", '"""')))
    web = code("art_server", "web.py"); assert "duet_trainer_v9" not in web and r"duet_trainer_v\d+" in web      # no version is written into the site's code
    assert r"duet_trainer_v\d+" in read("art_server", "jobs.py") and r"duet_trainer_v\d+" in read("art_server", "runs.py")

def test_nothing_in_it_points_at_another_version():
    d = os.path.join(ROOT, "art_server", "duet_trainer_v9")
    for f in os.listdir(d):
        if f.endswith(".py") and f != "__init__.py": assert "duet_trainer_v8" not in read("art_server", "duet_trainer_v9", f), f
    js = read("art_server", "duet_trainer_v9", "ui", "app.js"); assert "/api/duet-trainer-v9" in js and "duet-trainer-v8" not in js
    assert "duet-trainer-v8" not in read("art_server", "duet_trainer_v9", "ui", "index.html")

if __name__ == "__main__":
    for k, v in list(globals().items()):
        if k.startswith("test_"): v(); print("ok", k)
    print("all passed")
