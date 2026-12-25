"""Results: the taught model as a full Hugging Face folder (edited matrices written back into their own files, in their own
number format), and optionally a GGUF made with llama.cpp's converter (Q8_0 by default: in the Quinn work Q8_0 kept every
lesson and Q4_K_M lost many, gguf/README.md)."""
import os, shutil, subprocess, sys, json
from safetensors import safe_open
from safetensors.torch import save_file, load_file


def full_model(L, state_dir, out_dir, log):
    edits = {}
    for f in sorted(os.listdir(state_dir)) if os.path.isdir(state_dir) else []:
        if f.startswith("down") and f.endswith(".safetensors"):
            b = int(f[4:-12]); shard, key = L.file_key(b); edits.setdefault(shard, {})[key] = load_file(os.path.join(state_dir, f))["w"]
    if os.path.exists(out_dir): shutil.rmtree(out_dir)
    os.makedirs(out_dir)
    for f in os.listdir(L.folder):
        src = os.path.join(L.folder, f)
        if os.path.isdir(src) or os.path.realpath(src) in {os.path.realpath(x) for x in edits}: continue
        shutil.copy2(src, os.path.join(out_dir, f), follow_symlinks=True)
    for shard, ed in edits.items():
        with safe_open(shard, "pt") as fh:
            meta = fh.metadata() or {"format": "pt"}
            tens = {k: (ed[k].to(fh.get_tensor(k).dtype).contiguous() if k in ed else fh.get_tensor(k)) for k in fh.keys()}
        save_file(tens, os.path.join(out_dir, os.path.basename(shard)), metadata=meta)
        for f in os.listdir(L.folder):   # other names that point at this file (links) get the edited copy too
            src = os.path.join(L.folder, f)
            if os.path.realpath(src) == os.path.realpath(shard) and f != os.path.basename(shard):
                shutil.copy2(os.path.join(out_dir, os.path.basename(shard)), os.path.join(out_dir, f))
    json.dump(dict(edited_blocks=sorted(int(f[4:-12]) for f in os.listdir(state_dir) if f.startswith("down")) if os.path.isdir(state_dir) else [],
                   note="Taught with ART. Only the listed blocks' MLP output matrices differ from the original."),
              open(os.path.join(out_dir, "art_edits.json"), "w"), indent=1)
    log(f"taught model written: {sum(len(v) for v in edits.values())} edited matrices in {len(edits)} file(s)")
    return out_dir


def gguf(full_dir, out_path, outtype, log):
    lc = os.environ.get("ART_LLAMACPP_DIR", "")
    conv = os.path.join(lc, "convert_hf_to_gguf.py")
    if not lc or not os.path.exists(conv):
        log("GGUF skipped: llama.cpp's converter isn't installed on this server (set ART_LLAMACPP_DIR). The full taught model is ready to convert anywhere.")
        return None
    p = subprocess.run([sys.executable, conv, full_dir, "--outfile", out_path, "--outtype", outtype], capture_output=True, text=True)
    if p.returncode != 0:
        log("GGUF conversion failed: " + p.stderr[-600:]); return None
    log(f"GGUF written ({outtype}): {os.path.getsize(out_path) / 1e9:.2f} GB"); return out_path
