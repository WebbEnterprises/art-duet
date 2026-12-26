"""Version 11 is its own page beside versions 10 and 9: its own engine name, addresses and settings, found by the site from its folder name."""
import os, sys
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__))); sys.path.insert(0, ROOT)
import art_server.duet_trainer_v11 as V11

def read(*p): return open(os.path.join(ROOT, *p), encoding="utf-8").read()

def test_names():
    assert (V11.ENGINE, V11.PATH, V11.VERSION) == ("duet_trainer_v11", "/duet-trainer-v11/", 11)
    assert V11.TAUGHT_BY[:3] == ("duet_trainer_v11", "duet_trainer_v10", "duet_trainer_v9")      # a lesson here can go on from a model version 10 or 9 taught
    if os.path.isdir(os.path.join(ROOT, "art_server", "duet_trainer_v10")):
        import art_server.duet_trainer_v10 as V10
        assert (V10.ENGINE, V10.PATH, V10.VERSION) == ("duet_trainer_v10", "/duet-trainer-v10/", 10) and "duet_trainer_v11" not in V10.TAUGHT_BY      # version 10 stays as it was

def test_the_site_finds_it_by_its_folder():
    code = lambda *p: "\n".join(l.split("#")[0] for l in read(*p).splitlines() if not l.lstrip().startswith(("#", '"""')))
    web = code("art_server", "web.py"); assert "duet_trainer_v11" not in web and r"duet_trainer_v\d+" in web      # no version is written into the site's code
    assert r"duet_trainer_v\d+" in read("art_server", "jobs.py") and r"duet_trainer_v\d+" in read("art_server", "runs.py")

def test_nothing_in_it_points_at_older_code():
    d = os.path.join(ROOT, "art_server", "duet_trainer_v11")
    for f in os.listdir(d):
        if f.endswith(".py") and f != "__init__.py":
            t = read("art_server", "duet_trainer_v11", f); assert "duet_trainer_v10" not in t and "duet_trainer_v9" not in t and "duet_trainer_v8" not in t, f
    app = read("art_server", "duet_trainer_v11", "ui", "app.js"); assert "/api/duet-trainer-v11" in app and "duet-trainer-v10" not in app and "duet-trainer-v9" not in app and "duet-trainer-v8" not in app

def test_one_switch_with_two_choices():
    page, app = (read("art_server", "duet_trainer_v11", "ui", f) for f in ("index.html", "app.js")); box = page.split('id="kinds"')[1].split("</fieldset>")[0]
    seen = [x for x in box.split("<input")[1:] if " hidden" not in x.split(">")[0]]; assert len(seen) == 2 and "Short" in seen[0] and "Long" in seen[1], box
    assert 'value="both" hidden' in box and page.count('name="answers"') == 3 and "kindSwitch" not in app and "Short, then Long" not in page + app   # the third keeps an older lesson as it was
    assert "R.switching" in app and "switching=" in read("art_server", "duet_trainer_v11", "routes.py")
    from art_server.duet_trainer_v11 import settings as SE; assert SE.merge(dict(answers="both"))["answers"] == "both"

if __name__ == "__main__":
    for k, v in list(globals().items()):
        if k.startswith("test_"): v(); print("ok", k)
    print("all passed")
