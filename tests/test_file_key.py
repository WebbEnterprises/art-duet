"""An edit in block 0 is saved into the block the model answers with, not into the unused second stack some models carry (mtp.layers.0...)."""
import os, sys, tempfile
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import torch
from safetensors.torch import save_file, load_file
from art_server import export
from art_server.engine.learner import Learner

class Toy(Learner):
    """Only the part that finds a weight's name in the files."""
    def __init__(s, folder, own="model.layers.{}.mlp.down_proj"): s.folder, s.own = folder, own
    def down_key_suffix(s, b): return s.own.format(b)

def files(d, *shards):
    for i, names in enumerate(shards): save_file({n: torch.full((2, 3), float(v)) for n, v in names.items()}, os.path.join(d, f"model-{i}.safetensors"))

T = "{}layers.{}.mlp.down_proj.weight"; main = "model.language_model."
def run(name, *shards, blocks=(0, 1, 10)):
    d = tempfile.mkdtemp(); files(d, *shards); L = Toy(d)
    for b in blocks:
        f, k = L.file_key(b); assert "mtp" not in k and f".{b}." in k, (name, b, k)
        st, out = tempfile.mkdtemp(), tempfile.mkdtemp() + "/out"; save_file({"w": torch.full((2, 3), 99.)}, f"{st}/down{b:03d}.safetensors"); export.full_model(L, st, out, lambda *_: None)
        was, now = {}, {}; [was.update(load_file(os.path.join(d, x))) for x in os.listdir(d)]; [now.update(load_file(os.path.join(out, x))) for x in os.listdir(out) if x.endswith(".safetensors")]
        changed = [n for n in was if not torch.equal(was[n], now[n])]; assert changed == [k], (name, b, changed)
    print("ok  ", name)

own = {T.format(main, b): b for b in range(12)}; extra = {T.format("mtp.", 0): 77}
run("one file with the unused stack", {**own, **extra})
run("the unused stack in a file of its own, first", extra, own)
run("no unused stack", own)
run("plain names", {T.format("model.", b): b for b in range(12)}, extra)

P = os.environ.get("ART_TEST_MODEL", os.path.join(os.environ.get("ART_DATA_DIR", "./art-data"), "models", "Qwen3.5-0.8B"))
if os.path.isdir(P):
    L = Learner(P); L.model.eval()
    for b in range(L.nb): assert torch.equal(L.base_weight(b).float(), L.dp(b).weight.detach().float()), b
    print("ok   every block's saved name holds the weights the model runs on,", L.nb, "blocks of", os.path.basename(P))
print("all passed")
