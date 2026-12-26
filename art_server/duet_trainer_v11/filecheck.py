"""The finished file, asked again: python -m art_server.duet_trainer_v11.filecheck <finished model folder> <out.json> <threads>
[<original model folder> <saved lesson state>]

Every exam reloads the saved blocks into the original model. This reads the file that will be downloaded, on its own, and asks it
every protected answer once more. An answer given word for word is right as it was graded; any other is spoken again
and graded, and other words that the lesson already read and approved for that question count, just as they did in the lesson.
With the original and the saved lesson, it also compares weights: what the file answers with must be exactly what was saved, and
everything the lesson didn't teach must be exactly the original."""
import json, os, sys

import torch
from safetensors import safe_open
from ..engine.learner import Learner
from . import cpu, method as M


def shards(folder): return sorted(f for f in os.listdir(folder) if f.endswith(".safetensors") and os.path.isfile(os.path.join(folder, f)))


def spots(folder, original, state, L):
    """Only the taught spots moved: (blocks whose saved lesson isn't what the loaded file answers with, other weights that differ)."""
    saved = {int(f[4:-12]): os.path.join(state, f) for f in os.listdir(state) if f.startswith("down") and f.endswith(".safetensors")}
    missing, own = [], {}
    for b, f in sorted(saved.items()):
        with safe_open(f, "pt") as fh: own[b] = fh.get_tensor("w")
        w = L.dp(b).weight.detach()
        if own[b].shape != w.shape or not torch.equal(own[b].to(torch.bfloat16), w.to(torch.bfloat16)): missing.append(b)
    changed, taught = [], set()
    for f in shards(folder):
        src = os.path.join(original, f)
        if not os.path.exists(src): changed.append(f); continue
        with safe_open(os.path.join(folder, f), "pt") as new, safe_open(src, "pt") as old:
            if set(new.keys()) != set(old.keys()): changed.append(f); continue
            for k in new.keys():
                a, o = new.get_tensor(k), old.get_tensor(k)
                if a.dtype == o.dtype and a.shape == o.shape and torch.equal(a, o): continue
                b = next((b for b, w in own.items() if b not in taught and a.shape == w.shape and torch.equal(a, w.to(a.dtype))), None)
                if b is None: changed.append(k)
                else: taught.add(b)
    return dict(blocks=sorted(saved), missing=missing, elsewhere=changed[:20])


def ask(folder, threads, original=None, state=None):
    f = os.path.join(folder, "protected.json"); rows = json.load(open(f))["rows"] if os.path.exists(f) else []
    if not rows and not original: return dict(asked=0, same=0, right=0, wrong=[])
    L = Learner(folder, nthreads=threads); held = dict(spots=spots(folder, original, state, L)) if original else {}
    if not rows: return dict(asked=0, same=0, right=0, wrong=[], **held)
    M.mark(L, rows)
    keep = [[t for t in x.get("tokens") or [] if t not in L.stops] for x in rows]; go = [i for i, k in enumerate(keep) if k]
    same = {i for i, ok in zip(go, L.same_reply([rows[i]["q"] for i in go], [keep[i] for i in go])) if ok} if go else set()
    rest = [x for i, x in enumerate(rows) if i not in same]
    said = L.reply_many([x["q"] for x in rest], maxnew=M.most(rest, M.LONGEST)) if rest else []
    was = lambda x: L.tok.decode([t for t in x.get("tokens") or [] if t not in L.stops], skip_special_tokens=True).strip()
    ok = [M.still(r, x, was(x)) for x, r in zip(rest, said)]
    wrong = [dict(q=x["q"], said=r["text"].strip()[:300], text=r["text"], stop=bool(r["stop"]), was=was(x)[:300]) for x, r, k in zip(rest, said, ok) if not k]   # not counted out yet: the lesson's reviewer reads them first
    new = [dict(q=x["q"], was=was(x)[:300], said=r["text"].strip()[:300]) for x, r, k in zip(rest, said, ok) if k and M.reworded(r["text"], was(x), x)]
    return dict(asked=len(rows), same=len(same), right=len(rows) - len(wrong), wrong=wrong, new=new, **held)


if __name__ == "__main__":
    out = ask(sys.argv[1], cpu.threads(int(sys.argv[3])), *sys.argv[4:6]); tmp = sys.argv[2] + ".tmp"
    json.dump(out, open(tmp, "w")); os.replace(tmp, sys.argv[2])
