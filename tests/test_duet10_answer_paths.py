"""Answer paths (path_store.py): each answer word's path is kept at every fix, adjustment and chapter close, reads back as it was saved, and changes nothing in the lesson.
The first part uses a small made-up model and needs no model files. The last part runs the real model named in ART_TEST_MODEL, or is skipped. python tests/test_duet10_answer_paths.py"""
import json, os, sys, tempfile, types
import numpy as np, torch
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__))); sys.path.insert(0, ROOT)
from art_server.duet_trainer_v10 import path_store as PS, settings as SE

NB, W, V = 6, 16, 50


class Block(torch.nn.Module):
    def __init__(s): super().__init__(); s.up = torch.nn.Linear(W, 3 * W); s.down = torch.nn.Linear(3 * W, W)
    def forward(s, x): return (x + s.down(torch.tanh(s.up(x + x.cumsum(1) / 8))),)   # each word also sees the words before it


class Dec(torch.nn.Module):
    def __init__(s): super().__init__(); s.emb = torch.nn.Embedding(V, W); s.layers = torch.nn.ModuleList(Block() for _ in range(NB)); s.norm = torch.nn.LayerNorm(W)
    def forward(s, input_ids, use_cache=False, output_hidden_states=False):
        h = s.emb(input_ids); hs = []
        for b in s.layers: hs.append(h); h = b(h)[0]
        h = s.norm(h); hs.append(h); return types.SimpleNamespace(hidden_states=tuple(hs), last_hidden_state=h)


class Tok:
    def decode(s, ids, skip_special_tokens=False): return " ".join(f"w{int(i)}" for i in ids)


class Model:
    """Only what the store reads from the trainer's own model object."""
    def __init__(s, seed=0):
        torch.manual_seed(seed); s.dec = Dec(); s.layers = list(s.dec.layers); s.nb = NB; s.head_w = torch.randn(V, W); s.head_b = None; s.tok = Tok(); s.stops = {0}; s.stop_tok = 0
    def logits_of(s, h): return torch.nn.functional.linear(h, s.head_w)
    def dp(s, b): return s.layers[b].down


def row(q, ids, tg): return dict(q=q, ids=ids, tg=tg + [0])


def store(L, **k):
    d = tempfile.mkdtemp(); logs = []; return PS.PathStore(L, os.path.join(d, "paths"), log=logs.append, **k), logs


def edit(L, b, by=.5):
    with torch.no_grad(): L.dp(b).weight[0, :4] += by


def test_round_trip():
    """What is read from the model is what comes back from the files, to 16-bit accuracy."""
    L = Model(); S, _ = store(L); rows = [row("a", [3, 4, 5], [7, 8]), row("b", [9, 1], [2, 3, 4])]; B = S.many(rows); line = S.write("fix", rows, B, None, ok=False)
    z = PS.Paths(S.folder).load(line); h = torch.cat([x["h"] for x in B]).numpy()
    assert z["before"].shape == (3 + 4, NB + 1, W) and line["words"] == 7 and line["points"] == NB + 1
    assert np.array_equal(z["before"], h.astype(np.float16).astype(np.float32)) and np.abs(z["before"] - h).max() < 5e-3
    assert [r["first"] for r in line["rows"]] == [0, 3] and line["rows"][1]["answer"] == "w2 w3 w4"


def test_end_matches_model():
    """The leading word noted at the end of a path is the word the model itself puts first there."""
    L = Model(); S, _ = store(L); r = row("a", [3, 4, 5], [7, 8]); x = S.one(r, blocks=True)
    with torch.no_grad(): lg = L.logits_of(L.dec(input_ids=torch.tensor([[3, 4, 5, 7, 8]])).last_hidden_state[0, 2:])
    assert x["top"].tolist() == lg.argmax(-1).tolist() and x["lead"].shape == (3, NB + 1)
    want = torch.tensor([7, 8, 0]); right = lg.gather(1, want[:, None])[:, 0]; other = lg.scatter(1, want[:, None], -1e9).max(-1).values
    assert torch.allclose(x["lead"][:, -1], right - other, atol=1e-5)
    assert x["place"].tolist() == ((lg > right[:, None]).sum(1) + 1).tolist()


def test_last_point_is_before_the_final_step():
    """The last point is what the last block hands on, not the scaled state the model lists last."""
    L = Model(); S, _ = store(L); x = S.one(row("a", [3, 4, 5], [7]))
    with torch.no_grad(): o = L.dec(input_ids=torch.tensor([[3, 4, 5, 7]]))
    assert torch.allclose(L.dec.norm(x["h"][:, -1]), o.last_hidden_state[0, 2:], atol=1e-5) and not torch.allclose(x["h"][:, -1], o.last_hidden_state[0, 2:], atol=1e-3)


def test_same_up_to_the_edited_block():
    """Before and after an edit in block b the paths are the same at points 0..b, and only the rest is stored twice."""
    for b in (0, 3, NB - 1):
        L = Model(); S, _ = store(L); rows = [row("a", [3, 4, 5], [7, 8])]; held = S.before(rows); edit(L, b); line = S.after(held, dict(ok=True, block=b, weights=4, seconds=1.0, broke=[2]))
        z = PS.Paths(S.folder).load(line); raw = np.load(os.path.join(S.folder, line["file"]))
        assert line["same"] == b + 1 and line["block"] == b and line["weights"] == 4 and line["moved"] == 1 and line["changed"]
        assert raw["after"].shape[1] == NB + 1 - (b + 1) and z["after"].shape == z["before"].shape
        assert np.array_equal(z["after"][:, :b + 1], z["before"][:, :b + 1]) and not np.array_equal(z["after"][:, b + 1:], z["before"][:, b + 1:])
        assert all(v == 0 for v in line["rows"][0]["apart"][:b + 1]) and line["rows"][0]["apart"][-1] > 0
        now = S.one(rows[0]); assert np.array_equal(z["after"], now["h"].numpy().astype(np.float16).astype(np.float32)) and z["top_after"].tolist() == now["top"].tolist()


def test_a_change_not_kept():
    L = Model(); S, _ = store(L); held = S.before([row("a", [3, 4], [7])]); line = S.after(held, dict(ok=False, seconds=3)); z = PS.Paths(S.folder).load(line)
    assert line["ok"] is False and not line["changed"] and "after" not in z and line["same"] == NB + 1
    line = S.after(S.before([row("a", [3, 4], [7])]), None); assert line["ok"] is False


def fake_method(L, calls):
    """Stands in for the trainer's method module: four steps that change a weight and return what the real ones return."""
    M = types.ModuleType("method")
    def tiny_edit(D, rows, choose=(), hold=(), blocks=None, old=False, again=True):
        calls.append("tiny_edit")
        if again: return M.tiny_edit(D, rows, choose, hold, blocks=blocks, old=old, again=False)   # the real one calls itself when it widens the search
        edit(L, 2); return dict(ok=True, block=2, weights=4, seconds=1, broke=[])
    def adjust(D, ids, hold=(), clock=None): calls.append("adjust"); edit(L, 4); return dict(ok=True, block=4, weights=8, seconds=2, broke=[1])
    def pull_back(D, i, firm=None): calls.append("pull_back"); return None
    def family_lesson(D, rows, *a, **k): calls.append("family_lesson"); edit(L, 1); return dict(ok=True, blocks=[1, 2], weights=40, seconds=5)
    M.tiny_edit, M.adjust, M.pull_back, M.family_lesson = tiny_edit, adjust, pull_back, family_lesson; return M


def desk(): return types.SimpleNamespace(rows=[row("old 0", [5, 6], [9]), row("old 1", [6, 7], [10, 11]), dict(row("quiet", [1], [2]), quiet=True)])


def test_install_keeps_every_step_once():
    L = Model(); S, _ = store(L); calls = []; M = fake_method(L, calls); D = desk(); PS.install(M, S)
    r = M.tiny_edit(D, [row("new", [3, 4, 5], [7, 8])], (), (), blocks=None); assert r == dict(ok=True, block=2, weights=4, seconds=1, broke=[]) and calls == ["tiny_edit", "tiny_edit"]
    M.tiny_edit(D, [D.rows[0]], old=True); M.adjust(D, [0, 1], clock=5); M.pull_back(D, 1); M.family_lesson(D, [row("f", [3], [4])], [0], ["x"])
    ix = PS.Paths(S.folder).index
    assert [x["kind"] for x in ix] == ["fix", "adjust", "adjust", "pull back", "lesson"] and [x["n"] for x in ix] == [1, 2, 3, 4, 5]
    assert [x["same"] for x in ix] == [3, 3, 5, NB + 1, 2] and [len(x["rows"]) for x in ix] == [1, 1, 2, 1, 1] and ix[2]["rows"][1]["q"] == "old 1" and ix[3]["ok"] is False and ix[4]["block"] == [1, 2]
    assert M.tiny_edit.__name__ == "tiny_edit" and PS.install(M, S) is S and M.tiny_edit._paths_inner.__name__ == "tiny_edit"   # installing twice wraps once


def test_off_keeps_nothing_and_changes_nothing():
    L = Model(); S, _ = store(L, on=False); calls = []; M = fake_method(L, calls); PS.install(M, S)
    r = M.tiny_edit(desk(), [row("new", [3, 4, 5], [7, 8])]); assert r["ok"] and not os.path.exists(S.folder) and PS.close(M, desk()) == 0


def test_the_same_weights_with_and_without():
    """Keeping paths changes no weight: the same steps leave the same model."""
    out = []
    for on in (True, False):
        L = Model(); S, _ = store(L, on=on); M = fake_method(L, []); PS.install(M, S); D = desk(); M.tiny_edit(D, [row("new", [3, 4, 5], [7, 8])]); M.adjust(D, [0]); out.append(torch.cat([p.flatten() for p in L.dec.parameters()]))
    assert torch.equal(*out)


def test_a_failure_never_stops_the_lesson():
    L = Model(); S, logs = store(L); calls = []; M = fake_method(L, calls); PS.install(M, S)
    r = M.tiny_edit(desk(), [dict(q="no tokens")]); assert r["ok"] and calls == ["tiny_edit", "tiny_edit"] and len(logs) == 1 and "goes on" in logs[0]
    M.tiny_edit(desk(), [dict(q="again")]); assert len(logs) == 1   # said once
    r = M.tiny_edit(desk(), [row("fine", [3, 4], [7])]); assert r["ok"] and len(PS.Paths(S.folder).index) == 1


def test_a_stop_passes_through():
    """A pause or a stop raised inside a step comes out as it is, nothing half-made is left, and the next step is kept again."""
    L = Model(); S, _ = store(L); M = types.ModuleType("m"); go = [False]
    def tiny_edit(D, rows):
        if not go[0]: raise KeyboardInterrupt
        return dict(ok=False)
    M.tiny_edit = tiny_edit; PS.install(M, S)
    try: M.tiny_edit(desk(), [row("x", [3], [4])]); assert False
    except KeyboardInterrupt: pass
    assert PS.Paths(S.folder).index == []; go[0] = True; M.tiny_edit(desk(), [row("x", [3], [4])]); assert len(PS.Paths(S.folder).index) == 1


def test_full_folder_keeps_the_lines():
    L = Model(); S, logs = store(L, max_mb=1e-9); a = S.after(S.before([row("a", [3, 4], [7])]), dict(ok=False)); b = S.after(S.before([row("b", [3, 4], [7])]), dict(ok=False))
    assert a["file"] and b["file"] is None and S.full and len(logs) == 1 and len(PS.Paths(S.folder).index) == 2 and PS.Paths(S.folder).load(b) is None


def test_low_disk_keeps_the_lines():
    L = Model(); S, logs = store(L); S.free = lambda: 1e9; a = S.after(S.before([row("a", [3, 4], [7])]), dict(ok=False))
    assert a["file"] is None and S.full and len(logs) == 1 and "GB free" in logs[0] and len(PS.Paths(S.folder).index) == 1


def test_carrying_on_after_a_stop():
    L = Model(); S, _ = store(L); S.after(S.before([row("a", [3, 4], [7])]), dict(ok=False))
    open(os.path.join(S.folder, "index.jsonl"), "a").write('{"n": 2, "kind": "fi')   # a line cut short
    S2 = PS.PathStore(L, S.folder, log=lambda *a: None); assert S2.n == 1 and S2.used == S.used
    open(os.path.join(S.folder, "index.jsonl"), "a").write("\n"); line = S2.after(S2.before([row("b", [3, 4], [7])]), dict(ok=False)); assert line["n"] == 2 and line["file"] == "000002.npz"


def test_close_and_read_back():
    L = Model(); S, _ = store(L); M = fake_method(L, []); PS.install(M, S); D = types.SimpleNamespace(rows=[row(f"q{i}", [3, 4, i % 40 + 1], [i % 30 + 5]) for i in range(PS.CHUNK + 5)] + [dict(row("quiet", [1], [2]), quiet=True)])
    assert PS.close(M, D, "chapter 1") == PS.CHUNK + 5; P = PS.Paths(S.folder); assert [(x["kind"], len(x["rows"]), x["part"], x["of"], x["label"]) for x in P.index] == [("close", PS.CHUNK, 0, 2, "chapter 1"), ("close", 5, 1, 2, "chapter 1")]
    words = list(P.words()); assert len(words) == 2 * (PS.CHUNK + 5) and words[0]["before"].shape == (NB + 1, W) and np.isnan(words[0]["lead_before"][:-1]).all() and not np.isnan(words[0]["lead_before"][-1])
    right, of = P.read_back(); same, n = P.check(L); assert of == n == len(words) and same == n and 0 <= right <= of
    assert right == sum(int(w["top_before"]) == w["token"] for w in words)


def test_close_switch():
    os.environ["ART_PATHS_CLOSE"] = "off"
    try: L = Model(); S, _ = store(L); assert S.close([row("a", [3, 4], [5])]) == 0 and S.after(S.before([row("a", [3, 4], [5])]), dict(ok=False))["n"] == 1
    finally: del os.environ["ART_PATHS_CLOSE"]
    for v in ("off", "0"):
        os.environ["ART_PATHS"] = v
        try: S, _ = store(Model()); assert not S.on and S.before([row("a", [3, 4], [5])]) is None
        finally: del os.environ["ART_PATHS"]


def test_leads_at_every_block_now_or_later():
    """The lead at every block can be worked out while saving, or later from the saved paths: the same numbers either way."""
    L = Model(); S, _ = store(L); rows = [row("a", [3, 4, 5], [7, 8]), row("b", [9, 1], [2])]; quick = S.many(rows); full = S.many(rows, blocks=True)
    assert np.isnan(quick[0]["lead"][:, :-1].numpy()).all() and torch.equal(quick[0]["lead"][:, -1], full[0]["lead"][:, -1]) and torch.equal(quick[0]["h"], full[0]["h"])
    held = S.before(rows); edit(L, 2); line = S.after(held, dict(ok=True, block=2, weights=4)); P = PS.Paths(S.folder); later = P.leads(L, line); now = torch.cat([x["lead"] for x in S.many(rows, blocks=True)]).numpy()
    assert later["lead_after"].shape == (5, NB + 1) and np.abs(later["lead_after"] - now).max() < .05 and np.abs(later["lead_before"] - torch.cat([x["lead"] for x in full]).numpy()).max() < .05
    os.environ["ART_PATHS_LEADS"] = "on"
    try: S2, _ = store(L); assert S2.leads and not np.isnan(S2.one(rows[0])["lead"].numpy()).any()
    finally: del os.environ["ART_PATHS_LEADS"]


def test_long_answers_are_cut():
    L = Model(); S, _ = store(L, words=3); x = S.one(row("a", [3, 4], [5, 6, 7, 8, 9])); assert x["want"] == [5, 6, 7] and x["h"].shape[0] == 3
    x = S.one(row("a", [3, 4], [5, 6, 7])); assert x["want"] == [5, 6, 7, 0]


def read(*p): return open(os.path.join(ROOT, *p), encoding="utf-8").read()


def test_a_store_that_cannot_open_never_stops_a_lesson():
    logs = []; assert PS.start(types.SimpleNamespace(), object(), os.path.join(tempfile.mkdtemp(), "work", "paths"), log=logs.append) is None and len(logs) == 1 and "goes on" in logs[0]
    L = Model(); S = PS.start(types.SimpleNamespace(), L, os.path.join(tempfile.mkdtemp(), "work", "paths"), log=logs.append); assert S is not None and os.path.isdir(S.folder) and len(logs) == 1
    assert PS.close(types.SimpleNamespace(_path_store=S), object()) == 0   # a desk it can't read


def test_the_setting():
    assert SE.merge({})["paths"] is True and SE.merge(dict(paths=False))["paths"] is False and "paths" in SE.HELP
    try: SE.merge(dict(paths="no")); raise SystemExit("accepted a word for the paths setting")
    except ValueError: pass


def test_the_trainer_uses_it():
    w = read("art_server", "duet_trainer_v10", "worker.py"); assert w.count("PS.start(M, L, os.path.join(d, \"work\", \"paths\")") == 1 and w.count("PS.close(M, D, ") == 1   # in the work folder, which is never shown or downloaded
    page, js = read("art_server", "duet_trainer_v10", "ui", "index.html"), read("art_server", "duet_trainer_v10", "ui", "app.js")
    assert page.count('id="paths"') == 1 and '$("paths").checked = s.paths !== false' in js and 'paths: $("paths").checked' in js


def test_on_the_real_model():
    """A real fix with and without saving: the same block, the same weights, every weight identical; the saved path ends where the model really is."""
    P = os.environ.get("ART_TEST_MODEL", os.path.join(os.environ.get("ART_DATA_DIR", "./art-data"), "models", "Qwen3.5-0.8B"))
    if not os.path.isdir(P): print("skipped: no model here"); return
    from art_server.duet_trainer_v10 import method as M
    from art_server.engine.learner import Learner
    L = Learner(P, nthreads=4); Q = ["What is the capital of France?", "How many legs does a spider have?", "What gas do plants take in?", "What is frozen water called?", "What do bees make?", "What color is grass?"]
    items = [dict(q=q, forms=[r["text"].strip()], term="x", cid="c", rivals=[], tokens=r["tokens"]) for q, r in zip(Q, L.reply_many(Q, maxnew=12))]
    base = {b: L.dp(b).weight.detach().clone() for b in range(L.nb)}; got = {}; q, a = "What do we call the ups and downs of the economy over time?", "business cycle"
    for on in (False, True):
        for b, w in base.items(): L.dp(b).weight.data.copy_(w)
        D = M.Desk(L, items, [], log=lambda *a: None); S = PS.install(M, PS.PathStore(L, os.path.join(tempfile.mkdtemp(), "paths"), on=on, log=lambda *a: None))
        row = M.row_of(L, dict(q=q, forms=[a], rivals=[], term=a, cid="n"), L.target_ids("A", a)); r = M.tiny_edit(D, [row])
        got[on] = dict(ok=r["ok"], block=r.get("block"), n=r.get("weights"), W={b: L.dp(b).weight.detach().clone() for b in base}, S=S, row=row)
    A, B = got[False], got[True]; M._path_store = None
    assert A["ok"] and (A["ok"], A["block"], A["n"]) == (B["ok"], B["block"], B["n"]) and all(torch.equal(A["W"][b], B["W"][b]) for b in base), "saving the paths changed the fix"
    assert not PS.read_index(A["S"].folder); R = PS.Paths(B["S"].folder); fix = [x for x in R.index if x["kind"] == "fix"]; assert len(fix) == 1 and fix[0]["changed"] and fix[0]["same"] == B["block"] + 1, fix
    z = R.load(fix[0]); now = B["S"].one(B["row"]); assert np.allclose(z["after"], now["h"].numpy(), atol=2e-2, rtol=2e-3) and list(z["top_after"]) == [int(t) for t in now["top"]] and int(z["top_after"][0]) == now["want"][0]
    same, of = R.check(L, ("fix",)); assert of and same == of, (same, of)
    print(f"real model: the same block {B['block']} and {B['n']} weights with and without saving, every weight identical; the saved path parts after block {B['block']} and ends on the right words")


if __name__ == "__main__":
    ok = 0
    for k, f in sorted(globals().items()):
        if k.startswith("test_"): f(); ok += 1; print("passed", k)
    print(ok, "checks passed")
