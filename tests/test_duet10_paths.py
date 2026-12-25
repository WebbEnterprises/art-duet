"""The two paths drawn for a fix: the same up to the block of the edit, apart after it, and equal to what the model really does. Runs the real model named in ART_TEST_MODEL, or skips."""
import os, sys, torch
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from art_server.duet_trainer_v10 import method as M
P = os.environ.get("ART_TEST_MODEL", os.path.join(os.environ.get("ART_DATA_DIR", "./art-data"), "models", "Qwen3.5-0.8B"))
if not os.path.isdir(P): print("skipped: no model here"); sys.exit(0)
from art_server.engine.learner import Learner
L = Learner(P, nthreads=4); Q = ["What is the capital of France?", "How many legs does a spider have?", "What is frozen water called?", "What color is grass?"]
items = [dict(q=q, forms=[r["text"].strip()], term="x", cid="c", rivals=[], tokens=r["tokens"]) for q, r in zip(Q, L.reply_many(Q, maxnew=12))]
D = M.Desk(L, items, [], log=lambda *a: None); q = "What do we call a tax on goods from another country?"; r = M.row_of(L, dict(q=q, forms=["Tariff"], rivals=[], term="Tariff", cid="n"), L.target_ids("A", "Tariff"))
old = {b: L.dp(b).weight.detach().clone() for b in range(L.nb)}; full = lambda spot: M.road(M.Bank(L, D.fast, [r], list(range(L.nb))), spot)
start = {t: full(f"0.{t}") for t in range(len(r["tg"]))}
x = M.tiny_edit(D, [r]); assert x["ok"], x; p = x["path"]; b = p["block"]; assert b == x["block"] and len(p["line"]) == len(p["far"]) == L.nb + 1
assert not any(p["far"][:b + 1]) and all(v > 0 for v in p["far"][b + 1:]) and p["line"][-1] > 0 and abs(p["line"][-1] - p["far"][-1] / 2) < .01; print("PASS one path up to block", b, "and two after it")
low = min(x["rank"], key=lambda k: x["rank"][k][1]); real = M.apart(start[int(low.split(".")[1])], full(low)); assert all(abs(a - c) < .05 + .05 * abs(c) for w in ("far", "line") for a, c in zip(p[w], real[w])), (p, real); print("PASS the paths drawn are the ones the saved weights take")
assert p["was"][1] < 0 < p["now"][1] and p["now"][0] == 1 and p["weights"] == x["weights"] <= p["tried"], p; print("PASS the word's place, its gap and the weights are the repair's own:", p["word"], p["was"], p["now"], p["tried"], p["weights"])
assert M.apart(start[0], start[0]) is None; print("PASS nothing is drawn when nothing moved")
two = [M.row_of(L, dict(q=q, forms=[f], rivals=[], term=f, cid="n"), L.target_ids("A", f)) for q, f in (("What do we call goods sold to another country?", "Exports"), ("What do we call goods bought from another country?", "Imports"))]
y = M.tiny_edit(D, two); z = y.get("path"); assert y["ok"] and (z is None or z["row"] in (0, 1) and z["word"] and z["was"] == y["rank"][min(y["rank"], key=lambda k: y["rank"][k][1])]), y
class R: pass
from art_server.duet_trainer_v10.board import Board
B = R(); B.d = {}; got = {}; B.row = lambda r, k: got.setdefault(r["q"], dict(path="old")); B.tale = B.repair = lambda *a: None; B.d = dict(repair=None)
Board.trimmed(B, two, "lesson", y["weights"], y["block"], z); assert [bool(got[r["q"]].get("path")) for r in two] == [bool(z) and z["row"] == i for i in range(2)], got; print("PASS of two questions fixed together, only the one the picture is about gets it")
Board.trimmed(B, two, "lesson", 8, 20, None); assert not any("path" in v for v in got.values()); print("PASS a later fix without a picture takes the old one away")
import json; json.dumps(p); print("ALL PASS")
