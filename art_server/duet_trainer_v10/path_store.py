"""Keeps the path of every answer word at every fix, so a lesson leaves a full record of how each answer was reached.

A path is one answer word seen after every block of the model: what enters block 0, block 1, ... and what the last block hands on.
That is blocks + 1 points, each as wide as the model. It is read at the place in the text that has to produce that word, with the right
words before it already in place.

What is kept, in the run's own folder under paths/:
  index.jsonl   one line for every fix, adjustment and lesson close: the questions, the answer words, the block, the weights, when
  000001.npz    the numbers for that line: every word's path before the change, and after it from the first point that differs

Before a change and after it the paths are the same up to the block that was edited, so only the part after it is stored twice.
Nothing here changes a weight, a reply or a decision of the trainer. If saving a path ever fails, the lesson goes on and the log says so once.

Switches (read from the environment when the store is opened):
  ART_PATHS=off          keep nothing
  ART_PATHS_MAX_MB=4000  stop keeping numbers once the folder holds this much (the lines in index.jsonl go on)
  ART_PATHS_FREE_GB=8    stop keeping numbers when the disk has less than this free (the lines go on), so a lesson never runs short of room
  ART_PATHS_WORDS=8      the most words kept of one answer
  ART_PATHS_CLOSE=off    keep the paths at every fix, but not every held answer's path when a lesson ends
  ART_PATHS_LEADS=on     also work out, while saving, how far the right word leads at every block. It costs about 3 seconds more a fix,
                         and the same numbers can be worked out from the saved paths at any later time (Paths.leads), so it is off
"""
import json, os, shutil, time
import numpy as np
import torch

WORDS, MAX_MB, FREE_GB, CHUNK, VERSION = 8, 4000, 8, 48, 1
KINDS = dict(tiny_edit="fix", adjust="adjust", pull_back="pull back", family_lesson="lesson")


def final_step(L):
    """The model's own last scaling step, which turns a state into what the word list is read from."""
    for name in ("norm", "final_layernorm", "final_layer_norm", "ln_f"):
        v = getattr(L.dec, name, None)
        if v is not None: return v
    return None


class PathStore:
    def __init__(s, L, folder, on=None, words=None, max_mb=None, log=print):
        env = os.environ
        s.L, s.folder, s.log = L, folder, log; s.on = (env.get("ART_PATHS", "on").lower() not in ("off", "0", "no")) if on is None else bool(on)
        s.words = int(words or env.get("ART_PATHS_WORDS") or WORDS); s.max = float(max_mb or env.get("ART_PATHS_MAX_MB") or MAX_MB) * 1e6; s.room = float(env.get("ART_PATHS_FREE_GB") or FREE_GB) * 1e9
        s.at_close = env.get("ART_PATHS_CLOSE", "on").lower() not in ("off", "0", "no"); s.leads = env.get("ART_PATHS_LEADS", "off").lower() in ("on", "1", "yes")
        s.t0 = time.time(); s.n = 0; s.used = 0; s.full = False; s.failed = False; s.took = 0.; s.norm = final_step(L)
        if s.on:
            os.makedirs(folder, exist_ok=True); s.n = len(read_index(folder))   # a lesson that carries on after a stop goes on counting
            s.used = sum(os.path.getsize(os.path.join(folder, f)) for f in os.listdir(folder) if f.endswith(".npz"))

    # ---- reading a path out of the model ----
    def one(s, row, blocks=None):
        """The paths of one answer's words with the weights as they are now. `blocks`: also how far the right word leads at every point."""
        L = s.L; blocks = s.leads if blocks is None else blocks; ids = [int(t) for t in row["ids"]]; tg = [int(t) for t in row["tg"]]; want = tg if len(tg) <= s.words + 1 else tg[:s.words]
        raw = {}; hk = L.layers[L.nb - 1].register_forward_hook(lambda m, a, out: raw.__setitem__("x", (out[0] if isinstance(out, tuple) else out).detach()))
        try:
            with torch.no_grad(): o = L.dec(input_ids=torch.tensor([ids + want[:-1]], device=L.head_w.device), use_cache=False, output_hidden_states=True)
        finally: hk.remove()
        a = len(ids) - 1; y = torch.tensor(want, device=L.head_w.device)[:, None]
        # the model's own list ends with the last state AFTER its final scaling step. A path keeps what the last block hands on, before that step, like every other point
        h = torch.stack([x[0, a:] for x in o.hidden_states[:L.nb]] + [raw["x"][0, a:]], 0).float()   # points, words, width
        def lead(lg):
            lg = lg.float(); r = lg.gather(1, y)[:, 0]; top = lg.argmax(-1); place = (lg > r[:, None]).sum(1) + 1; lg = lg.scatter(1, y, -1e9); return r - lg.max(-1).values, top, place
        with torch.no_grad():
            end, top, place = lead(L.logits_of(o.last_hidden_state[0, a:]))
            if blocks and s.norm is not None: per = torch.stack([lead(L.logits_of(s.norm(h[p])))[0] for p in range(L.nb)] + [end], 0)   # points, words
            else: per = torch.full((L.nb + 1, len(want)), float("nan")); per[-1] = end
        return dict(h=h.permute(1, 0, 2).contiguous(), lead=per.T.contiguous().float(), top=top.int(), place=place.int(), want=want)

    def many(s, rows, blocks=None): return [s.one(r, blocks) for r in rows]

    # ---- writing ----
    def write(s, kind, rows, B, A=None, **info):
        """One line in the index and one file of numbers. B: the paths before, A: after (None when nothing changed)."""
        L = s.L; s.n += 1; n = s.n; P = L.nb + 1; hb = torch.cat([x["h"] for x in B]); same = P
        if A is not None:
            ha = torch.cat([x["h"] for x in A]); diff = (hb != ha).flatten(2).any(-1).any(0); same = int(diff.nonzero()[0]) if bool(diff.any()) else P
        dec = lambda t: L.tok.decode([int(t)]); out, at = [], 0
        for i, (r, b) in enumerate(zip(rows, B)):
            k = len(b["want"]); x = dict(q=r.get("q"), answer=L.tok.decode([t for t in r["tg"] if t not in L.stops], skip_special_tokens=True).strip(), tokens=b["want"], words=[dec(t) for t in b["want"]], first=at, count=k,
                                         lead_before=[round(float(v), 2) for v in b["lead"][:, -1]], said_before=[dec(t) for t in b["top"]])
            for key in ("cid", "term", "idea"):
                if r.get(key) is not None: x[key] = r[key]
            if A is not None:
                a = A[i]; x.update(lead_after=[round(float(v), 2) for v in a["lead"][:, -1]], said_after=[dec(t) for t in a["top"]], apart=[round(float(v), 3) for v in (a["h"] - b["h"]).norm(dim=-1).mean(0)])
            out.append(x); at += k
        line = dict(n=n, file=None, kind=kind, at=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), clock=round(time.time() - s.t0, 1), changed=A is not None, same=same, points=P, width=int(hb.shape[-1]), words=at, rows=out, v=VERSION, **info)
        if not s.full and s.free() < s.room: s.full = True; s.log(f"answer paths: the disk has under {s.room / 1e9:.0f} GB free, so from here only the index lines are kept")
        if not s.full:
            arr = dict(before=hb.numpy().astype(np.float16), lead_before=torch.cat([x["lead"] for x in B]).numpy().astype(np.float32), top_before=torch.cat([x["top"] for x in B]).numpy(), place_before=torch.cat([x["place"] for x in B]).numpy())
            if A is not None: arr.update(after=ha[:, same:].numpy().astype(np.float16), lead_after=torch.cat([x["lead"] for x in A]).numpy().astype(np.float32), top_after=torch.cat([x["top"] for x in A]).numpy(), place_after=torch.cat([x["place"] for x in A]).numpy())
            f = f"{n:06d}.npz"; tmp = os.path.join(s.folder, f + ".tmp")
            with open(tmp, "wb") as fh: np.savez(fh, **arr)
            os.replace(tmp, os.path.join(s.folder, f)); line["file"] = f; s.used += os.path.getsize(os.path.join(s.folder, f))
            if s.used > s.max: s.full = True; s.log(f"answer paths: the folder holds {s.used / 1e6:,.0f} MB, the most it may, so from here only the index lines are kept")
        with open(os.path.join(s.folder, "index.jsonl"), "a") as fh: fh.write(json.dumps(line, default=str) + "\n")
        return line

    # ---- the three moments ----
    def before(s, rows, kind="fix"):
        """Call just before a change. Returns what `after` needs, or None when nothing is kept."""
        if not s.on: return None
        return s.safely(lambda: s._before(rows, kind))

    def _before(s, rows, kind): return dict(kind=kind, rows=list(rows), B=s.many(rows))

    def after(s, held, result=None, **info):
        """Call when the change is over, kept or not. A change that wasn't kept leaves one line with the paths as they were."""
        if not held: return None
        r = result if isinstance(result, dict) else {}; ok = bool(r.get("ok")); b = r.get("block", r.get("blocks"))
        info = dict(ok=ok, block=b, weights=r.get("weights"), seconds=r.get("seconds"), moved=len(r.get("broke") or ()), **info)
        return s.safely(lambda: s.write(held["kind"], held["rows"], held["B"], s.many(held["rows"]) if ok else None, **info))

    def free(s):
        try: return shutil.disk_usage(s.folder).free
        except OSError: return float("inf")

    def close(s, rows, label="lesson close"):
        """Every answer held at the end of a lesson, as it stands then. Kept in files of CHUNK answers."""
        if not s.on or not s.at_close: return 0
        rows = [r for r in rows if not r.get("quiet") and r.get("ids") is not None and r.get("tg")]; t = time.time()
        def go():
            for a in range(0, len(rows), CHUNK): part = rows[a:a + CHUNK]; s.write("close", part, s.many(part, blocks=False), label=label, part=a // CHUNK, of=-(-len(rows) // CHUNK))
            s.log(f"answer paths: {len(rows)} held answers kept at {label} in {time.time() - t:.0f} s. So far {s.n} lines, {s.used / 1e6:,.0f} MB, {s.took + time.time() - t:.0f} s in all"); return len(rows)
        return s.safely(go) or 0

    def safely(s, f):
        t = time.time()
        try: return f()
        except Exception as e:
            if not s.failed: s.failed = True; s.log(f"answer paths: one could not be kept ({type(e).__name__}: {str(e)[:200]}). The lesson goes on")
            return None
        finally: s.took += time.time() - t


def install(M, store):
    """Has the trainer's four weight-changing steps (tiny_edit, adjust, pull_back, family_lesson) keep the paths before and after.
    M is the trainer's method module. Each step is called exactly as before and returns exactly what it returned."""
    if getattr(M, "_path_store", None) is not None: M._path_store = store; return store
    M._path_store = store; depth = [0]
    def rows_of(D, x):
        if isinstance(x, int): return [D.rows[x]]
        x = list(x); return [D.rows[i] if isinstance(i, int) else i for i in x]
    def wrap(name):
        inner = getattr(M, name)
        def outer(D, what, *a, **k):
            S = M._path_store
            if S is None or not S.on or depth[0]: return inner(D, what, *a, **k)   # a step inside a step is part of the outer one
            kind = "adjust" if name == "tiny_edit" and k.get("old") else KINDS[name]; held = S.safely(lambda: S._before(rows_of(D, what), kind)); depth[0] += 1
            try: r = inner(D, what, *a, **k)
            finally: depth[0] -= 1
            S.after(held, r); return r
        outer.__name__, outer.__doc__, outer._paths_inner = name, inner.__doc__, inner; setattr(M, name, outer)
    for name in KINDS:
        if hasattr(M, name): wrap(name)
    return store


def start(M, L, folder, on=None, log=print):
    """What the trainer calls once, after its Desk is made. Never stops a lesson: if the store can't be opened, the log says so and the lesson goes on without paths."""
    try: return install(M, PathStore(L, folder, on=on, log=log))
    except Exception as e: log(f"answer paths: could not be started ({type(e).__name__}: {str(e)[:200]}). The lesson goes on without them"); return None


def close(M, D, label="lesson close"):
    """For the end of a lesson: every held answer's path as it stands. Does nothing when no store is installed."""
    S = getattr(M, "_path_store", None)
    try: return S.close(D.rows, label) if S is not None else 0
    except Exception: return 0


# ---- reading the saved paths back ----
def read_index(folder):
    out = []; f = os.path.join(folder, "index.jsonl")
    if not os.path.exists(f): return out
    for line in open(f):
        try: out.append(json.loads(line))
        except ValueError: pass   # a line cut short by a stop
    return out


class Paths:
    """The saved paths of one lesson. `index` is the list of lines; `load(line)` gives that line's numbers."""
    def __init__(s, folder): s.folder = folder; s.index = read_index(folder)

    def load(s, line):
        """before, after: [words, points, width]. lead_before, lead_after: [words, points]. top_*, place_*: [words]. `after` is whole again."""
        if not line.get("file"): return None
        z = np.load(os.path.join(s.folder, line["file"])); out = {k: z[k] for k in z.files}; out["before"] = out["before"].astype(np.float32)
        if "after" in out: out["after"] = np.concatenate([out["before"][:, :line["same"]], out["after"].astype(np.float32)], 1)
        return out

    def words(s, kinds=None):
        """Every saved answer word, one at a time: its line, its row, its place in the answer and its numbers."""
        for line in s.index:
            if kinds and line["kind"] not in kinds: continue
            z = s.load(line)
            if z is None: continue
            for r in line["rows"]:
                for t in range(r["count"]):
                    i = r["first"] + t; yield dict(line=line, row=r, t=t, word=r["words"][t], token=r["tokens"][t], **{k: v[i] for k, v in z.items()})

    def leads(s, L, line):
        """How far the right word leads at every point of every path of one line, worked out from the saved numbers with the model at hand.
        lead_before, lead_after: [words, points]. The last point is the one the answer is read from."""
        z = s.load(line); norm = final_step(L); y = torch.tensor([t for r in line["rows"] for t in r["tokens"]])[:, None]; out = {}
        with torch.no_grad():
            for key in ("before", "after"):
                if key not in z: continue
                h = torch.tensor(z[key]); per = []
                for p in range(h.shape[1]):
                    lg = L.logits_of(norm(h[:, p])).float(); r = lg.gather(1, y)[:, 0]; per.append(r - lg.scatter(1, y, -1e9).max(-1).values)
                out["lead_" + key] = torch.stack(per, 1).numpy()
        return out

    def read_back(s, kinds=None):
        """How many saved words lead at the end of their path. For a kept change the path after it counts, else the path as it stood. (right, of)"""
        right = of = 0
        for w in s.words(kinds):
            if w["line"]["kind"] != "close" and not w["line"].get("ok"): continue
            top = w["top_after"] if "top_after" in w else w["top_before"]; of += 1; right += int(top) == int(w["token"])
        return right, of

    def check(s, L, kinds=None):
        """With the model at hand: the word list read from each saved end point (16-bit numbers) against the leading word noted when it was saved. (same, of)"""
        norm = final_step(L); same = of = 0
        with torch.no_grad():
            for w in s.words(kinds):
                for key in ("after", "before"):
                    if key in w: top = int(L.logits_of(norm(torch.tensor(w[key][-1]))).argmax()); of += 1; same += top == int(w["top_" + key]); break
        return same, of
