"""Little stories first: one edit that teaches an idea from many small scenes, so that it knows the idea in a scene it was never taught.
The neurons that fire for the stories and stay quiet for everything else are found first, and only their weights may change. A spread of other answers is
held while it learns. Then only the weights that moved most are kept, and those are trained again by themselves.
On the copy: 16 stories for each of three ideas, 12,300 weights in blocks 16, 18 and 20, about 10 minutes. Of 30 new stories it got 27 in economics (3 before) and 24 in
ethics (4 before), and of 100 everyday answers 71 and 74 (74 before)."""
import hashlib, json, os, random, time
import torch
from . import method as M, agents as A
from .. import runs as RU
from .fair import awkward
from ..engine.learner import clean

WHERE = (16 / 24, 18 / 24, 20 / 24)   # blocks, as a share of the model's depth
NEURONS = 48                      # in all blocks together, for a model as wide as the small Quinn
WEIGHTS = 12288
STEPS, RATE, BATCH = 60, 2e-3, 12
FIRST = 20   # steps of the first pass, which only shows which weights matter: 20 find them as well as 60 did
HOLD, HOLD_BATCHES = 60, 3        # chapter questions held beside the plain ones; batches of held answers read for each batch of stories
STORIES = 16                      # for each idea
PLAIN = 16   # plain lesson questions learned beside the stories, for each idea
FEWEST = 8
CAP = .08                         # no weight moves further than in any other edit
TIME = 1500
KEEP = 20   # models whose replies are kept
SHAPE = A.R.S_obj(dict(ideas={"type": "array", "items": A.R.S_obj(dict(id=A.R.S_str, stories=A.R.S_strs))}))
ASK = """Write {n} little stories for each idea. Each is one or two short, plain sentences about one person, animal or place, all different from each other, and ends with a short question
whose answer is the idea's term, like "What does this show?" or "What is this called?". The scene itself must show the idea so plainly that no other name fits as well, least of all one in look_alikes
or another idea in this list. Never use the term or any word of it. Where the idea can be missing, let some stories show somebody who lacks it, and ask what is missing. Use nothing in "already"."""


def spread(taught):
    """Questions about other things, held while the stories are learned. None of them is about a taught idea."""
    d = json.load(open(os.path.join(os.path.dirname(__file__), "spread.json"))); words = {clean(w) for w in taught if clean(w)}; about = lambda x: any(f" {w} " in f" {clean(t)} " or clean(t) and f" {clean(t)} " in f" {w} " for w in words for t in x["about"])
    return [x["q"] for x in d["chapters"] if not about(x)][:HOLD] + [q for q in d["plain"] if not any(f" {w} " in f" {clean(q)} " for w in words)]


def replies(D, rows, most=12):
    """What the model says to each of these questions. The replies are kept by a fingerprint of every weight, so the same model is never asked the same thing twice, and a model that changed by one weight is asked again."""
    h = hashlib.sha256(f"{most}|{torch.get_num_threads()}".encode())
    for n, p in D.L.model.named_parameters(): h.update(n.encode()); h.update(p.detach().contiguous().view(torch.uint8).numpy())
    folder = RU.root("duet-replies"); path = os.path.join(folder, h.hexdigest() + ".json"); kept = RU.read_json(path, {}) or {}; new = [r for r in rows if r["q"] not in kept]
    if new:
        kept.update({r["q"]: [int(x) for x in g["tokens"]] for r, g in zip(new, D.ask(new, maxnew=most))}); os.makedirs(folder, exist_ok=True); RU.write_json(path, kept)
        for old in sorted((os.path.join(folder, x) for x in os.listdir(folder) if x.endswith(".json")), key=os.path.getmtime)[:-KEEP]: os.remove(old)
    return [dict(tokens=kept[r["q"]]) for r in rows]


def firing(L, seqs, blocks, bs=12):
    """How strongly each neuron fires: at the last word of each prompt, and over all its words."""
    last, whole = ({b: torch.zeros(L.d_in) for b in blocks} for _ in range(2)); got = {}
    hs = [L.dp(b).register_forward_pre_hook(lambda m, a, b=b: got.__setitem__(b, a[0].detach().float())) for b in blocks]; od = sorted(range(len(seqs)), key=lambda i: len(seqs[i]))
    try:
        for k in range(0, len(od), bs):
            j = od[k:k + bs]; n = max(len(seqs[i]) for i in j)
            with torch.no_grad(): L.dec(input_ids=torch.tensor([seqs[i] + [seqs[i][-1]] * (n - len(seqs[i])) for i in j]), use_cache=False)
            for b in blocks:
                x = got[b].reshape(len(j), n, -1)
                for a, i in enumerate(j): v = x[a, :len(seqs[i])] ** 2; last[b] += v[-1]; whole[b] += v.mean(0)
    finally:
        for h in hs: h.remove()
    return {b: (last[b] / len(seqs), whole[b] / len(seqs)) for b in blocks}


def pick(L, stories, others, blocks, each):
    """The neurons that fire for the stories and stay quiet for everything else."""
    S, G = firing(L, stories, blocks), firing(L, others, blocks); out = {}
    for b in blocks: g = G[b][0] + G[b][1]; out[b] = (S[b][0] / (g + .05 * g.mean())).topk(each).indices.sort().values
    return out


def teach(D, rows, held, say=lambda *_: None):
    """rows: story rows with ids and tg. held: rows of the model's own replies to other questions. Leaves the edit in the weights and returns what it did, or puts everything back."""
    t0 = time.time(); L = D.L; blocks = sorted({min(L.nb - 1, round(w * L.nb)) for w in WHERE}); wide = L.d_in / 3584; each = max(2, round(NEURONS * wide / len(blocks))); keep = max(8, round(WEIGHTS * D.scale))
    say("finding the neurons that fire for these stories and stay quiet for the rest"); D.tick(); cols = pick(L, [list(r["ids"]) for r in rows], [list(r["ids"]) for r in held], blocks, each)
    first = blocks[0]; fit, hold = M.Bank(L, D.fast, rows, [first], bs=BATCH), M.Bank(L, D.fast, held, [first], bs=BATCH); W0 = {b: L.dp(b).weight.detach().clone() for b in blocks}
    was = sum(v > 0 for v in fit.leads()); mask = {b: torch.zeros(W0[b].shape) for b in blocks}
    for b in blocks: mask[b][:, cols[b]] = 1
    put = lambda V: [L.dp(b).weight.data.copy_(L.round_w(W0[b].float() + V[b])) for b in blocks]
    def back(): [L.dp(b).weight.data.copy_(W0[b]) for b in blocks]
    def train(what, STEPS=STEPS):
        V, mo, sq = ({b: torch.zeros(W0[b].shape) for b in blocks} for _ in range(3))
        for it in range(1, STEPS + 1):
            D.tick(); say(f"{what}: step {it} of {STEPS}")
            for bank, n, far in [(fit, (it - 1) % len(fit.B), 1.)] + [(hold, ((it - 1) * HOLD_BATCHES + k) % len(hold.B), .5) for k in range(HOLD_BATCHES if hold.B else 0)]:
                with torch.enable_grad(), D.fast():
                    m, _ = bank.lead(bank.run(n, first), n, 1); loss = (far - m[:, 0]).clamp(min=0).sum() / len(bank.B[n])
                    if float(loss.detach()) > 0: loss.backward()
            for b in blocks:
                p = L.dp(b).weight; g = p.grad.float() * mask[b] if p.grad is not None else torch.zeros(p.shape); p.grad = None
                mo[b].mul_(.9).add_(g, alpha=.1); sq[b].mul_(.99).add_(g * g, alpha=.01); V[b] -= RATE * (mo[b] / (1 - .9 ** it)) / ((sq[b] / (1 - .99 ** it)).sqrt() + 1e-6); V[b].clamp_(-CAP, CAP)
                with torch.no_grad(): p.copy_((W0[b].float() + V[b]).to(p.dtype))
        return V
    asked = {b: L.dp(b).weight.requires_grad for b in blocks}
    try:
        for b in blocks: L.dp(b).weight.requires_grad_(True)
        V = train("learning the stories", FIRST); size = torch.cat([V[b].abs().flatten() for b in blocks]); least = size.topk(min(keep, size.numel())).values[-1]
        for b in blocks: mask[b] *= (V[b].abs() >= least) & (V[b] != 0)
        back(); V = train(f"learning them again with the {keep:,} weights that matter most")
        with torch.no_grad(): put(V)
    except BaseException:
        with torch.no_grad(): back()
        raise
    finally:
        for b in blocks: L.dp(b).weight.requires_grad_(asked[b]); L.dp(b).weight.grad = None
    D.just = D.checked = D.spare = D.seen = None; right, still = sum(v > 0 for v in fit.leads()), sum(v > 0 for v in hold.leads()); n = sum(int((L.dp(b).weight != W0[b]).sum()) for b in blocks)
    if right <= was or not n: back(); return dict(ok=False, why=f"the stories got {right} of {len(rows)}, no more than before", taught_right=right, was=was, seconds=round(time.time() - t0))
    return dict(ok=True, blocks=blocks, weights=n, taught_right=right, taught_of=len(rows), was=was, held=still, held_of=len(held), before=W0, seconds=round(time.time() - t0))


class Stories:
    """The part of a lesson that comes before its questions, when stories are on."""
    def scenes(s, cids):
        """The teacher writes the stories and the question checker reads them. They are taught and never asked, and the exam writer may not come near them."""
        T = s.ag["teacher"]; have = s.R.setdefault("stories", {}); need = [c for c in cids if len(have.get(c, ())) < STORIES]
        for a in range(0, len(need) if T.available else 0, 3):
            part = need[a:a + 3]; s.say("the teacher is writing little stories"); ideas = [dict(id=c, term=s.by[c]["term"], accepted=s.by[c]["forms"], look_alikes=s.by[c]["rivals"], statements=s.by[c]["statements"], already=[q for k in ("fit", "choose", "old", "spare") for q in s.R["words"].get(c, {}).get(k, ())][:20]) for c in part]
            try: out = T.call(dict(ideas=ideas, ask=ASK.format(n=STORIES + 4), reading_level=s.for_model()), SHAPE)
            except A.R.RoleError as e: s.log(f"no stories: {e}"); break
            got = [(x["id"], q.strip()) for x in out["ideas"] if x["id"] in part for q in x["stories"]]; got = [(c, q) for c, q in got if 15 < len(q) < 300 and "?" in q and not s.gives(q, s.by[c]["forms"], c) and not awkward(q, s.most)]; bad = s.review(got)
            for i, (c, q) in enumerate(got):
                if i in bad: q = s.fresh.get(i)
                W = s.R["words"].setdefault(c, dict(fit=[], choose=[], old=[], spare=[])); mine = have.setdefault(c, []); seen = {clean(x) for k in ("fit", "choose", "old", "spare") for x in W.get(k, ())} | {clean(x) for x in mine} | {clean(x) for e in s.R["exams"] for x in e["qs"]}
                if q and clean(q) not in seen and len(mine) < STORIES: mine.append(q); W.setdefault("old", []).append(q)   # what stands in `old` is never written again, for a lesson or an exam
            s.log(f"teacher wrote {len(got)} stories for {', '.join(s.by[c]['term'] for c in part)}; {len(bad)} changed or dropped by the checker"); s.save()
        return [c for c in cids if len(have.get(c, ())) >= FEWEST]

    def plain(s, c):
        """Some of the chapter's own plain lesson questions on an idea, learned beside its stories. Never one of its exam questions."""
        x = s.by[c]; exam = {q.strip().lower() for w in x["sealed"] for q in w}; qs = [q for q in dict.fromkeys(q for k in ("teach", "lessons") for w in x[k] for q in w) if q.strip().lower() not in exam]
        return random.Random(1).sample(qs, min(PLAIN, len(qs)))

    def kin(s, todo):
        """Up to three ideas to an edit. Ideas that are easily mixed up learn in the same one, so that neither covers the other, and an idea like no other fills a place that is left."""
        names = {c: {clean(r) for r in s.by[c]["rivals"]} for c in todo}; term = {c: clean(s.by[c]["term"]) for c in todo}; alike = lambda a, b: (term[b] in names[a]) + (term[a] in names[b]); left, sets = list(todo), []
        while left:
            g = [max(left, key=lambda c: (max([alike(c, x) for x in left if x != c], default=0), sum(alike(c, x) for x in left if x != c), -left.index(c)))]; left.remove(g[0])
            while left and len(g) < 3:
                best = max(left, key=lambda c: (sum(alike(c, x) for x in g), -left.index(c)))
                if not sum(alike(best, x) for x in g): break
                g.append(best); left.remove(best)
            sets.append(g)
        out = []
        for g in sorted(sets, key=len, reverse=True):
            room = next((x for x in out if len(x) + len(g) <= 3), None)
            if room is None: out.append(g)
            else: room.extend(g)
        return out

    def lesson_right(s, part):
        """What the lesson's other ideas already get right, from their stories and their plain questions. It is held while these stories are learned, so that a new idea doesn't answer for an older one."""
        told = s.R.get("stories") or {}; taught = [c for c in s.R.get("storied") or () if c in s.by and c not in part and not s.kind(c)]
        rows = [M.row_of(s.L, s.item(c, q), s.L.target_ids("A", s.by[c]["term"][:1].upper() + s.by[c]["term"][1:] + ".")) for c in taught for q in list(told.get(c, [])) + s.plain(c)]
        leads = M.Bank(s.L, s.D.fast, rows, [min(s.L.nb - 1, round(WHERE[0] * s.L.nb))], bs=BATCH).leads() if rows else []
        return [x for x, v in zip(rows, leads) if v > 0] + s.own_words(part)

    def own_words(s, part):
        """Ideas still waiting for their stories: what the model already says right about them in its own words. Read once a lesson, and held as it was said until that idea has its own stories."""
        if getattr(s, "_said", None) is None:
            its = [s.item(c, q) for c in s.by if c not in (s.R.get("storied") or ()) and not s.kind(c) for q in s.plain(c)]; s._said = []
            for o, g in zip(its, replies(s.D, its) if its else []):
                text = f" {clean(s.L.tok.decode(list(g['tokens']), skip_special_tokens=True))} "
                if any(f" {clean(f)} " in text for f in [s.by[o["cid"]]["term"], *s.by[o["cid"]]["forms"]] if clean(f)): s._said.append((o["cid"], M.row_of(s.L, o, list(g["tokens"])[:12])))
        return [r for c, r in s._said if c not in part and c not in (s.R.get("storied") or ())]

    def story_time(s, cids):
        """Once for each idea that is answered by its name: its stories, up to three ideas at a time, before its first question."""
        done = s.R.setdefault("storied", []); todo = [c for c in cids if c not in done and not s.kind(c)]
        if not s.cfg.get("stories") or not todo: return
        todo = s.scenes(todo)
        for part in s.kin(todo):
            names = ", ".join(s.by[c]["term"] for c in part); s.D.first(); s.B.stage(4); s.say("little stories: " + names); s.B.event("try", f"Teaching {names} from little stories and plain questions, before the lesson")
            rows = [M.row_of(s.L, s.item(c, q), s.L.target_ids("A", s.by[c]["term"][:1].upper() + s.by[c]["term"][1:] + ".")) for c in part for q in s.R["stories"][c] + s.plain(c)]
            others = [dict(q=q, forms=["x"], rivals=[], term="x", cid="spread") for q in spread([w for c in part for w in [s.by[c]["term"], *s.by[c]["forms"]]])]; said = replies(s.D, others); held = [M.row_of(s.L, o, list(g["tokens"])[:12]) for o, g in zip(others, said) if g["tokens"]]
            held += [s.D.rows[i] for i in s.D.guarded if i not in s.D.out]; mine = s.limited("reading what this lesson already knows", lambda: s.lesson_right(part), TIME) or []; held += mine; random.Random(0).shuffle(held); r = s.limited("little stories", lambda: teach(s.D, rows, held, s.say), TIME)
            done += part
            if r is None or not r["ok"]: s.B.event("notfixed", "The stories did not take, so its questions come next as usual"); s.log("little stories: " + (r["why"] if r else "out of time")); s.save(); continue
            b = r["blocks"]; before = r.pop("before"); broke, _ = s.D.broken(b[0]); s.D.settle_in(b[0]); s.D.last = (b[-1], before[b[-1]]); s.D.out |= set(broke)
            s.B.event("trim", f"Learned {r['taught_right']} of {r['taught_of']} little stories and plain questions with {r['weights']:,} weights in blocks {', '.join(map(str, b))}, and kept {r['held']} of {r['held_of']} other answers. Now its questions")
            s.step("stories", names=names, ok=True, block=b, weights=r["weights"], fixed=r["taught_right"] - r["was"], of=r["taught_of"], broke=len(broke), seconds=r["seconds"]); s.log(f"little stories ({names}): {r['taught_right']} of {r['taught_of']} right ({r['was']} before) with {r['weights']} weights in blocks {b}, {r['held']} of {r['held_of']} others held, {len(mine)} of them this lesson's own, {len(broke)} to adjust; {r['seconds']} s")
            s.tally(); s.checkpoint(); s.mend(); s.checkpoint()
