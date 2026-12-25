#!/usr/bin/env python3
"""The Crow, run from an agent's own computer. No web page and no API keys needed:
the agent writes complete chapters itself (see docs/PROCESS.md, sections 1 and 6), this script does the ART math on the CPU.

  python crow.py check  CHAPTERS            what each chapter still lacks for the settings
  python crow.py run    --model DIR --chapters CHAPTERS [--settings FILE] [--name NAME]
  python crow.py status [RUN_ID]            where a run stands (newest if no id)
  python crow.py settings                   every setting with its default and a plain explanation

CHAPTERS is a folder of chapter files (.json or .md, see the chapters in art_server/duet_trainer_v10/chapters/ for the format) or one file.
Runs live in ./crow-data/runs/<id>/ (set ART_DATA_DIR to move it). API roles are optional: set
ART_ROLE_<ROLE>_PROVIDER/_MODEL/_API_KEY only if you want the script to write missing parts or grade by meaning itself."""
import argparse, json, os, sys

os.environ.setdefault("ART_DATA_DIR", os.path.abspath("crow-data"))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from art_server import data as D, runs as RU, settings as SE  # noqa: E402


def load_chapters(path):
    files = [path] if os.path.isfile(path) else [os.path.join(path, f) for f in sorted(os.listdir(path)) if f.endswith((".json", ".md"))]
    out = []
    for f in files:
        text = open(f, encoding="utf-8").read()
        ch = json.loads(text) if f.endswith(".json") else D.parse_markdown(text)
        out.append((os.path.basename(f), D.normalize(ch)))
    if not out: sys.exit(f"No chapter files (.json or .md) found in {path}")
    return out


def load_settings(p):
    return SE.merge(json.load(open(p)) if p else {})


def cmd_check(a):
    s = load_settings(a.settings); bad = False
    for name, ch in load_chapters(a.chapters):
        need = sorted(D.needs_writing(ch, s)); probs = D.check(ch, s)
        print(f"{name}: {ch['title']}, {len(ch['concepts'])} concepts")
        print("  still to write: " + (", ".join(need) if need else "nothing, ready to run"))
        for p in probs: print("  - " + p)
        bad |= bool(need) or bool(D.blocking(probs))
    sys.exit(1 if bad else 0)


def cmd_run(a):
    from art_server import worker
    s = load_settings(a.settings)
    chs = [ch for _, ch in load_chapters(a.chapters)]
    rid = RU.new_run(os.path.abspath(a.model), chs, s, name=a.name)
    print(f"run {rid}: folder {RU.run_dir(rid)}  (follow log.txt there)", flush=True)
    worker.main(RU.run_dir(rid))
    st = RU.status(rid); print(f"run {rid}: {st.get('state')}, {st.get('phase')}")
    for r in st.get("results", []) or []: print(f"  chapter {r['chapter']} {r['title']}: {r['status']}, new {r['new']}, rounds {r['rounds']}")
    sys.exit(0 if st.get("state") == "done" else 1)


def cmd_status(a):
    runs = RU.list_runs()
    if not runs: sys.exit("No runs yet.")
    r = next((x for x in runs if x["id"] == a.run), None) if a.run else runs[0]
    if not r: sys.exit(f"No run {a.run}")
    print(json.dumps(dict(id=r["id"], name=r["name"], status=r["status"]), indent=1))
    log = os.path.join(RU.run_dir(r["id"]), "log.txt")
    if os.path.exists(log): print("".join(open(log).readlines()[-15:]))


def cmd_settings(a):
    for k, v in SE.DEFAULTS.items():
        h = SE.HELP.get(k)
        print(f"{k} = {json.dumps(v)}" + (f"\n    {h[0]}: {h[1]}" if h else ""))


p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
sub = p.add_subparsers(dest="cmd", required=True)
c = sub.add_parser("check"); c.add_argument("chapters"); c.add_argument("--settings"); c.set_defaults(f=cmd_check)
r = sub.add_parser("run"); r.add_argument("--model", required=True); r.add_argument("--chapters", required=True)
r.add_argument("--settings"); r.add_argument("--name"); r.set_defaults(f=cmd_run)
t = sub.add_parser("status"); t.add_argument("run", nargs="?"); t.set_defaults(f=cmd_status)
g = sub.add_parser("settings"); g.set_defaults(f=cmd_settings)
a = p.parse_args(); a.f(a)
