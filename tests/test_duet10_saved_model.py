"""The model a lesson hands over holds every edit, in every block, and nothing else. Runs the real model named in ART_TEST_MODEL, or skips."""
import os, shutil, sys, tempfile, torch
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
P = os.environ.get("ART_TEST_MODEL", os.path.join(os.environ.get("ART_DATA_DIR", "./art-data"), "models", "Qwen3.5-0.8B"))
if not os.path.isdir(P): print("skipped: no model here"); sys.exit(0)
from safetensors import safe_open
from safetensors.torch import save_file
from art_server import export
from art_server.duet_trainer_v10 import worker as W
from art_server.engine.learner import Learner
assert "L.file_key = lambda b: weight_key(L, b)" in open(W.__file__).read(), "a lesson must use it"
L = Learner(P, nthreads=4); L.file_key = lambda b: W.weight_key(L, b); names = {}
for b in range(L.nb):
    f, k = names[b] = L.file_key(b)
    with safe_open(f, "pt") as fh: assert torch.equal(fh.get_tensor(k).float(), L.dp(b).weight.detach().float()), (b, k)
assert len({k for _, k in names.values()}) == L.nb; print("PASS each block's name in the files holds that block's own weights")
d = tempfile.mkdtemp(dir=os.environ.get("ART_TEST_TMP")); os.mkdir(d + "/state"); want = {}
try:
    for b in (0, 1, L.nb - 1): w = L.dp(b).weight.detach().clone().float(); w[3, 5] += .05; want[b] = w; save_file({"w": w}, f"{d}/state/down{b}.safetensors")
    export.full_model(L, d + "/state", d + "/out", lambda *a: None); hit = {names[b][1]: b for b in want}
    for f in {f for f, _ in names.values()}:
        with safe_open(f, "pt") as A, safe_open(os.path.join(d, "out", os.path.basename(f)), "pt") as B:
            for k in A.keys():
                x, y = A.get_tensor(k), B.get_tensor(k)
                assert torch.equal(y, want[hit[k]].to(x.dtype)) and int((x != y).sum()) == 1 if k in hit else torch.equal(x, y), k
    print("PASS edits in the first, second and last block are all in the saved model, and nothing else changed")
finally: shutil.rmtree(d)
print("ALL PASS")
