"""The learner: any Hugging Face causal language model in full precision on CPU, asked and graded the way the ART loop asks.

Same rules as the Little Quinn runner (scripts/q.py, qb.py, fastcheck.py): bare question + suffix through the model's own chat
template (thinking off where the template has it), greedy decoding, a short reply cap, a clean stop required. Weights are held
in float32 for the maths; every edit is rounded back to the dtype the weights are stored in, so a bake is exact."""
import json, os, re, glob, collections, contextlib, time
import torch, torch.nn.functional as F

DOWN_NAMES = ("down_proj", "fc2", "dense_4h_to_h", "w2", "c_proj")
STOP_TOKENS = ("<|im_end|>", "<|eot_id|>", "<end_of_turn>", "<|end|>", "<|endoftext|>", "</s>")
NEG = {"not", "neither", "never", "no", "except"}


class NotHFWeights(Exception):
    pass


def check_model_folder(folder):
    """Plain-words reason a folder can't be taught, or None if it looks like full-precision HF weights."""
    if not os.path.isdir(folder):
        return "The model folder does not exist."
    files = os.listdir(folder)
    if any(f.lower().endswith(".gguf") for f in files) and not any(f.endswith(".safetensors") for f in files):
        return ("This folder holds a GGUF file. ART edits full-precision weights, and a GGUF is already squeezed down, "
                "so please upload the model's original Hugging Face weights (config.json plus .safetensors files). "
                "The server can make a GGUF of the taught model at the end.")
    if "config.json" not in files:
        return "No config.json found. Upload the model's Hugging Face folder (config.json, tokenizer files and .safetensors weights)."
    if not any(f.endswith(".safetensors") for f in files):
        return "No .safetensors weights found. Upload the model's original weights in safetensors format."
    return None


def clean(s):
    s = " ".join(re.findall("[a-z0-9]+", s.lower()))
    return re.sub(r"^(the |an |a )", "", s)


def grade(rep, forms, rivals=()):
    """Program first pass (same as the Quinn runner): reply stopped, an accepted form present as whole words, no rival, no negation."""
    s = clean(rep["text"]); w = " " + s + " "
    fs = {clean(f) for f in forms} | {clean(f) + "s" for f in forms}
    has = any(" " + f + " " in w for f in fs if f)
    rival = any(" " + clean(r) + " " in w for r in rivals if clean(r) and clean(r) not in fs and not any(clean(r) in f for f in fs))
    neg = bool(NEG & set(s.split()))
    hit = bool(rep["stop"] and has and not rival and not neg)
    return dict(hit=hit, exact=bool(rep["stop"] and s in fs))


@contextlib.contextmanager
def threads(n):
    old = torch.get_num_threads(); torch.set_num_threads(n)
    try: yield
    finally: torch.set_num_threads(old)


def _shard_files(folder):
    idx = os.path.join(folder, "model.safetensors.index.json")
    if os.path.exists(idx):
        return sorted({os.path.join(folder, f) for f in json.load(open(idx))["weight_map"].values()})
    return sorted(glob.glob(os.path.join(folder, "*.safetensors")))


class Learner:
    def __init__(self, folder, suffix=" Answer in a few words.", maxnew=14, nthreads=None, system=None):
        from transformers import AutoTokenizer, AutoModelForCausalLM
        why = check_model_folder(folder)
        if why: raise NotHFWeights(why)
        self.folder = folder; self.suffix = suffix; self.maxnew = maxnew; self.system = system
        torch.set_num_threads(nthreads or os.cpu_count() or 4); torch.manual_seed(9218)
        self.tok = AutoTokenizer.from_pretrained(folder)
        self.model = AutoModelForCausalLM.from_pretrained(folder, dtype=torch.float32).eval()
        for p in self.model.parameters(): p.requires_grad_(False)
        self.dec = self.model.get_decoder()
        head = self.model.get_output_embeddings()
        self.head_w = head.weight; self.head_b = getattr(head, "bias", None)
        self.layers = self._find_layers()
        self.nb = len(self.layers)
        self._down = [self._find_down(l) for l in self.layers]
        w = self._down[0].weight
        self.d_out, self.d_in = w.shape          # nn.Linear: (out, in)
        self.store_dtype = self._stored_dtype()
        self.stops = self._stop_ids()
        self.stop_tok = next(iter(sorted(self.stops, key=lambda i: (i != self._pref_stop(), i))))
        self.softcap = getattr(self.model.config, "final_logit_softcapping", None)

    # ---------- structure ----------
    def _find_layers(self):
        for name in ("layers", "h", "blocks", "layer"):
            v = getattr(self.dec, name, None)
            if isinstance(v, torch.nn.ModuleList): return v
        best = None
        for n, m in self.dec.named_modules():
            if isinstance(m, torch.nn.ModuleList) and (best is None or len(m) > len(best)): best = m
        if best is None: raise RuntimeError("Could not find the model's layer list.")
        return best

    def _find_down(self, layer):
        mlp = getattr(layer, "mlp", None) or getattr(layer, "feed_forward", None) or layer
        for n in DOWN_NAMES:
            m = getattr(mlp, n, None)
            if isinstance(m, torch.nn.Linear): return m
        raise RuntimeError("This model's MLP output matrix is not a plain linear layer (mixture-of-experts and Conv1D models are not supported yet).")

    def dp(self, b): return self._down[b]

    def down_key_suffix(self, b):
        """Name of block b's MLP output weight, relative to the layer list, e.g. 'layers.3.mlp.down_proj.weight'."""
        target = self._down[b]
        for n, m in self.model.named_modules():
            if m is target: return n
        raise RuntimeError("down matrix not found by name")

    def file_key(self, b):
        """Key of block b's MLP output weight in the model's own safetensors files. Some models carry a second, unused stack
        ("mtp.layers.0...") whose block 0 ends in the same name; the model never answers with it, so it is passed over."""
        from safetensors import safe_open
        mod = self.down_key_suffix(b)                     # e.g. model.layers.3.mlp.down_proj
        tail = ".".join(mod.split(".")[-4:]) + ".weight"  # layers.3.mlp.down_proj.weight
        hits = []
        for f in _shard_files(self.folder):
            with safe_open(f, "pt") as fh:
                for k in fh.keys():
                    if k.endswith(tail) and "vision" not in k and "visual" not in k and "mtp" not in k.split("."): hits.append((f, k))
        if not hits: raise RuntimeError(f"weight {tail} not found in the model files")
        hits.sort(key=lambda h: (mod + ".weight" != h[1], len(h[1])))
        return hits[0]

    def base_weight(self, b):
        from safetensors import safe_open
        f, k = self.file_key(b)
        with safe_open(f, "pt") as fh: return fh.get_tensor(k).float()

    def _stored_dtype(self):
        from safetensors import safe_open
        try:
            f, k = self.file_key(0)
            with safe_open(f, "pt") as fh: return fh.get_tensor(k).dtype
        except Exception:
            return torch.bfloat16

    def round_w(self, w): return w.to(self.store_dtype).to(torch.float32)

    def _pref_stop(self):
        for t in STOP_TOKENS:
            i = self.tok.convert_tokens_to_ids(t)
            if isinstance(i, int) and i >= 0 and i != self.tok.unk_token_id: return i
        return self.tok.eos_token_id

    def _stop_ids(self):
        ids = {self.tok.eos_token_id, self.tok.pad_token_id}
        gc = getattr(self.model, "generation_config", None)
        if gc is not None and gc.eos_token_id is not None:
            ids |= set(gc.eos_token_id if isinstance(gc.eos_token_id, (list, tuple)) else [gc.eos_token_id])
        for t in STOP_TOKENS:
            i = self.tok.convert_tokens_to_ids(t)
            if isinstance(i, int) and i >= 0 and i != self.tok.unk_token_id: ids.add(i)
        return {i for i in ids if isinstance(i, int) and i >= 0}

    # ---------- prompts and logits ----------
    def encode(self, q):
        msgs = ([{"role": "system", "content": self.system}] if self.system else []) + [{"role": "user", "content": q + self.suffix}]
        if getattr(self.tok, "chat_template", None):
            for kw in (dict(enable_thinking=False), {}):
                try:
                    ids = self.tok.apply_chat_template(msgs, tokenize=True, add_generation_prompt=True, return_dict=False, **kw)
                    if isinstance(ids, dict): ids = ids["input_ids"]
                    return list(ids)
                except TypeError:
                    continue
        return self.tok.encode(f"Question: {q}{self.suffix}\nAnswer:")

    def logits_of(self, h):
        lg = F.linear(h, self.head_w, self.head_b)
        if self.softcap: lg = torch.tanh(lg / self.softcap) * self.softcap
        return lg

    def hidden(self, ids, **kw):
        return self.dec(input_ids=ids, use_cache=False, **kw).last_hidden_state

    def target_ids(self, rep_text, term):
        lead = " " if rep_text[:1] == " " else ""
        t = term if rep_text.strip()[:1].islower() else term[:1].upper() + term[1:]
        return self.tok.encode(lead + t, add_special_tokens=False)

    # ---------- asking ----------
    @torch.no_grad()
    def _gen(self, enc_rows, maxnew, on_token=None):
        """Greedy decoding for rows of equal prompt length. Full recompute each step: slower than a cache but works
        for every architecture and gives the same greedy tokens."""
        x = torch.tensor(enc_rows); outs = [[] for _ in enc_rows]; done = [False] * len(enc_rows)
        past = None
        use_kv = True
        last_emit = 0.0
        emitted = 0
        for _ in range(maxnew):
            if use_kv:
                try:
                    o = self.dec(input_ids=x if past is None else x[:, -1:], past_key_values=past, use_cache=True)
                    past = o.past_key_values; h = o.last_hidden_state[:, -1]
                except Exception as e:
                    print(f"KV-cache generation failed ({type(e).__name__}: {e}); finishing this reply without cache", flush=True)
                    use_kv = False
                    past = None
                    h = self.hidden(x)[:, -1]
            else:
                h = self.hidden(x)[:, -1]
            nxt = self.logits_of(h).argmax(-1).tolist()
            for k, t in enumerate(nxt):
                if done[k]: continue
                if t in self.stops: done[k] = True
                else: outs[k].append(t)
            if on_token and len(enc_rows) == 1:
                n = len(outs[0])
                now = time.time()
                if n and (n == 1 or n - emitted >= 2 or now - last_emit >= 0.25 or done[0]):
                    on_token(dict(text=self.tok.decode(outs[0]), tokens=list(outs[0]), done=done[0], step=n))
                    last_emit = now
                    emitted = n
            if all(done): break
            x = torch.cat([x, torch.tensor([[t] for t in nxt])], 1)
        if on_token and len(enc_rows) == 1:
            on_token(dict(text=self.tok.decode(outs[0]), tokens=list(outs[0]), done=done[0], step=len(outs[0])))
        return [dict(text=self.tok.decode(o), stop=d, tokens=o) for o, d in zip(outs, done)]

    def reply(self, q, on_token=None):
        return self._gen([self.encode(q)], self.maxnew, on_token=on_token)[0]

    def reply_many(self, qs, maxnew=None, bmax=16):
        maxnew = maxnew or self.maxnew; enc = [self.encode(s) for s in qs]
        groups = collections.defaultdict(list)
        for i, e in enumerate(enc): groups[len(e)].append(i)
        res = [None] * len(qs)
        for L, idx in groups.items():
            for a in range(0, len(idx), bmax):
                ii = idx[a:a + bmax]
                for i, r in zip(ii, self._gen([enc[i] for i in ii], maxnew)): res[i] = r
        return res

    @torch.no_grad()
    def same_reply(self, qs, toks, bmax=16):
        """One teacher-forced pass: would greedy decoding reproduce the stored reply and then stop?"""
        enc = [self.encode(q) for q in qs]; groups = collections.defaultdict(list)
        for i, (e, t) in enumerate(zip(enc, toks)): groups[len(e) + len(t)].append(i)
        res = [None] * len(qs)
        for L, idx in groups.items():
            for a in range(0, len(idx), bmax):
                ii = idx[a:a + bmax]
                x = torch.tensor([enc[i] + list(toks[i]) for i in ii])
                lg = self.logits_of(self.hidden(x))
                for k, i in enumerate(ii):
                    n = len(enc[i]); t = list(toks[i]); am = lg[k, n - 1:].argmax(-1).tolist()
                    res[i] = all(am[j] == t[j] for j in range(len(t))) and am[len(t)] in self.stops
        return res

    def ask(self, items):
        reps = self.reply_many([x["q"] for x in items]); out = []
        for x, r in zip(items, reps):
            out.append(dict(x, text=r["text"], stop=r["stop"], tokens=r["tokens"], **grade(r, x["forms"], x.get("rivals", ()))))
        return out
