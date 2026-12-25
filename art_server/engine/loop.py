"""One chapter, taught with ART rounds. Port of Little Quinn's runner (run2_v39.py, Dec 20) with the model, the settings, the
API roles and the folders passed in instead of fixed.

Round: ask the teaching pool and every protected answer once (stored replies reused through the one-pass check) -> misses and
broken protected answers are cases -> choose a block (push scan + path comparison nominate, a contest on held-out wordings
against a random-direction control decides; fewer than 8 cases keep the last block) -> two-pass quick push -> anchored fold with
every right answer and the general prompts held still (meaning-only fold on round 1 pass 1) -> up to N passes -> bake once ->
cold reload in a new process -> grade the next sealed set, the pool and the protected list -> pass, or the next round."""
import json, os, sys, time, random, subprocess, shutil
import torch
from . import artcore as A
from .learner import clean

VARS0 = ("anchor-all", "concept", "concept-strong")
TAU = {"anchor-all": 2.0, "concept": 2.0, "concept-strong": 4.0}


class Stop(Exception):
    def __init__(self, why): super().__init__(why); self.why = why


class ChapterRun:
    def __init__(self, L, ch, n, s, run_dir, bank, general, roles, log, status, capped=(), threads=0):
        self.L = L; self.ch = ch; self.n = n; self.s = s; self.log = log; self.status = status
        self.roles = roles; self.threads = threads
        self.dir = os.path.join(run_dir, f"ch{n:02d}"); self.run_dir = run_dir
        self.state = os.path.join(run_dir, "state"); self.work = os.path.join(self.dir, "work")
        for d in (self.dir, self.state, self.work): os.makedirs(d, exist_ok=True)
        self.bank_path = bank; self.cap = set(capped); self.vars = VARS0; self.tau = dict(TAU)
        self.C = [dict(c) for c in ch["concepts"]]
        for c in self.C:   # example lessons are taught every round like the statements (chNN_teach.py in the Quinn runner)
            c["pool_teach"] = c["teach"] + [w for w in c["lessons"] if w not in c["teach"]]
        self.GEN = general; self.GENI = []
        self.cred_path = os.path.join(self.dir, "credit.json")
        self.PH = dict(ask=0.0)
        self.base_w = {}

    # ---------- items ----------
    def it(self, c, q, kind): return dict(q=q, forms=c["forms"], rivals=c["rivals"], term=c["term"], cid=c["id"], set=kind, meaning=c.get("meaning", ""))
    def nsets(self): return min(len(c["sealed"]) for c in self.C)
    def quizset(self, k): return [self.it(c, q, f"quiz{k + 1}") for c in self.C for q in c["sealed"][k]]
    def pool(self, k):
        r = [self.it(c, p[j], f"teach{chr(65 + j)}:{i}") for c in self.C for i, p in enumerate(c["pool_teach"]) for j in range(len(p))]
        r += [self.it(c, q, "practice") for c in self.C for q in c["practice"]]
        for kk in range(k + 1): r += self.quizset(kk)
        return r
    SLIM = ("q", "forms", "rivals", "term", "cid", "set", "meaning")
    def slim(self, r): return {k: r[k] for k in self.SLIM if k in r}
    def slimt(self, r):
        d = self.slim(r)
        if r.get("stop") and r.get("tokens") is not None: d.update(text=r["text"], stop=r["stop"], tokens=r["tokens"], hit=r.get("hit", False))
        return d

    # ---------- asking ----------
    def credit(self, rows):
        cr = json.load(open(self.cred_path)) if os.path.exists(self.cred_path) else {}
        for r in rows:
            if not r["hit"] and r["stop"] and clean(r["text"]) in cr.get(r["q"], []): r["hit"] = True; r["credited"] = True
        return rows

    def ask_full(self, its):
        return self.L.ask(its)

    def ask(self, its):
        t_ = time.time()
        st = [i for i, x in enumerate(its) if x.get("stop") and x.get("tokens") is not None and "text" in x]
        same = self.L.same_reply([its[i]["q"] for i in st], [its[i]["tokens"] for i in st]) if st else []
        keep = {i for i, ok in zip(st, same) if ok}
        rows = [None] * len(its); todo = [i for i in range(len(its)) if i not in keep]
        for i, r in zip(todo, self.ask_full([its[i] for i in todo])): rows[i] = r
        for i in keep: rows[i] = dict(its[i])
        self.PH["ask"] += time.time() - t_; self.PH["fast_reused"] = self.PH.get("fast_reused", 0) + len(keep)
        return self.credit(rows)

    def cold(self, state, its, tag):
        inp = os.path.join(self.work, f"{tag}.in.json"); out = os.path.join(self.work, f"{tag}.out.json")
        json.dump(its, open(inp, "w"))
        p = subprocess.run([sys.executable, "-m", "art_server.engine.cold", self.L.folder, state, inp, out, str(self.threads), json.dumps(self.L.suffix)],
                           capture_output=True, text=True, cwd=os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
        if p.returncode != 0: raise RuntimeError("cold check failed: " + p.stderr[-800:])
        return self.credit(json.load(open(out))["rows"])

    def remember(self, b):
        if b not in self.base_w: self.base_w[b] = self.L.base_weight(b)

    def gen_refresh(self):
        if not self.GEN: self.GENI = []; return
        t_ = time.time(); rs = self.L.reply_many(self.GEN, maxnew=3)
        self.GENI = [dict(q=g, tokens=r["tokens"], cid="gen") for g, r in zip(self.GEN, rs)]
        self.log(f"  general prompts held still: {len(self.GENI)} ({time.time() - t_:.0f}s)")

    # ---------- grading by meaning ----------
    def by_meaning(self, rnd, rows):
        """Near-misses go to the grader; the overseer must agree when that setting is on. Credits are kept in credit.json."""
        if not self.s["grade_by_meaning"] or not self.roles["GRADER"].available: return 0
        cand = []
        for r in rows:
            if r["hit"] or not r["stop"]: continue
            w = " " + clean(r["text"]) + " "; s_ = set(clean(r["text"]).split())
            if {"not", "no", "never", "neither", "except"} & s_: continue
            if any(" " + clean(x) + " " in w for x in r.get("rivals", ()) if clean(x) not in {clean(f) for f in r["forms"]}): continue
            if not clean(r["text"]) or len(s_) > 12: continue
            cand.append(r)
        if not cand: return 0
        items = [dict(n=i, question=r["q"], accepted=r["forms"], meaning=r.get("meaning", ""), look_alikes=r.get("rivals", []), reply=r["text"].strip(), stopped=True)
                 for i, r in enumerate(cand[:60])]
        from ..roles import GRADE
        v = self.roles["GRADER"].call(dict(replies=items, ask="Decide credit for each reply."), GRADE)
        yes = {x["n"]: x.get("why", "") for x in v.get("verdicts", []) if x.get("credit")}
        if yes and self.s["overseer_audits_credits"] and self.roles["OVERSEER"].available:
            from ..roles import GRADE
            aud = self.roles["OVERSEER"].call(dict(replies=[dict(items[n], grader_reason=w) for n, w in yes.items()],
                                                   ask="Audit these by-meaning credits. Set credit true only where you agree."), GRADE)
            agree = {x["n"] for x in aud.get("verdicts", []) if x.get("credit")}
            yes = {n: w for n, w in yes.items() if n in agree}
        if not yes: return 0
        cr = json.load(open(self.cred_path)) if os.path.exists(self.cred_path) else {}
        logp = os.path.join(self.dir, "credits_log.jsonl")
        with open(logp, "a") as f:
            for n, why in yes.items():
                r = cand[n]; cr.setdefault(r["q"], []).append(clean(r["text"])); r["hit"] = True; r["credited"] = True
                f.write(json.dumps(dict(round=rnd, q=r["q"], reply=r["text"], term=r["term"], why=why)) + "\n")
        json.dump(cr, open(self.cred_path, "w"), indent=1)
        return len(yes)

    # ---------- choosing and fixing ----------
    def make_case(self, row, use_tokens=False):
        return A.Case(self.L, row, row["text"], use_tokens=row["tokens"] if use_tokens else None)

    def parts(self, Kb, sbar):
        Xa, Xp, Sp = [], [], []
        for cid, r in Kb:
            if sbar is not None and cid in sbar: Xp.append(r[:1]); Sp.append(sbar[cid][None]); Xa.append(r[1:])
            else: Xa.append(r)
        cat = lambda v, d: torch.cat(v) if v else torch.zeros(0, d)
        return cat(Xa, self.L.d_in), cat(Xp, self.L.d_in), cat(Sp, self.L.d_out)

    @staticmethod
    def sbar_of(rows, sites, st):
        acc = {}
        for (r, ub), site, s in zip(rows, sites, st):
            if not ub and site[2] == 0: acc.setdefault(r["cid"], []).append(s[0])
        return {c: torch.stack(v).mean(0) for c, v in acc.items()}

    @torch.no_grad()
    def paths(self, prot_rows):
        L = self.L; by_term = {}
        for c in self.C:
            for f in [c["term"]] + c["forms"]: by_term.setdefault(clean(f), c)
        sets = []
        unrel = [r["q"] for r in prot_rows if r.get("cid") == "everyday"] or [r["q"] for r in prot_rows] or [self.C[0]["practice"][0]]
        for i, c in enumerate(self.C):
            partner = next((by_term[clean(r)] for r in c["rivals"] if clean(r) in by_term and by_term[clean(r)] is not c), None)
            if partner is None or len(c["teach"][0]) < 2: continue
            sets.append((c["id"], c["teach"][0][0], c["teach"][0][1], partner["teach"][0][0], unrel[i % len(unrel)]))
        if len(sets) < 2: return None
        qs = sorted({q for t in sets for q in t[1:]}); K = {b: {} for b in range(L.nb)}
        for q in qs:
            ids = L.encode(q); got = {}; hs = []
            for b in range(L.nb):
                def grab(m_, inp, o_, b=b): got[b] = inp[0][0, -1].detach().clone()
                hs.append(L.dp(b).register_forward_hook(grab))
            try: L.hidden(torch.tensor([ids]))
            finally:
                for h in hs: h.remove()
            for b in range(L.nb): K[b][q] = got[b]
        rows = []; cs = torch.nn.functional.cosine_similarity
        for b in range(L.nb):
            mu = torch.stack(list(K[b].values())).mean(0); same, con = [], []
            for _, a_, b_, r_, u_ in sets:
                a = K[b][a_] - mu
                same.append(1 - float(cs(a, K[b][b_] - mu, dim=0))); con.append(1 - float(cs(a, K[b][r_] - mu, dim=0)))
            md = lambda v: float(torch.tensor(v).median())
            rows.append(dict(block=b, ratio=round(md([x / max(y, 1e-6) for x, y in zip(same, con)]), 3)))
        order = sorted(rows, key=lambda r: r["ratio"])
        return dict(sets=len(sets), per_block=rows, best=[r["block"] for r in order[:3]])

    def art_round(self, rnd, k, prot):
        L = self.L; s = self.s; info = dict(passes=[]); chosen = None; variant = "anchor-all"
        P = self.pool(k); rng = random.Random(1000 * self.n + rnd)
        if s["general_prompts"]: self.gen_refresh()
        for p in range(s["passes_per_round"]):
            self.check_stop()
            self.status(phase=f"round {rnd}, fix pass {p + 1}")
            if p == 0 and self.LAST.get("pool") and len(self.LAST["pool"]) == len(P):
                cur = self.LAST["pool"]; ps = prot[:len(self.LAST["prot"])]; pr = self.LAST["prot"]
            elif p == 0:
                cur = self.ask(P); ps = prot; pr = self.ask([self.slimt(r) for r in ps])
            else:
                was = [r for r, ub in wrong if not ub]; keepers = rng.sample(good_pool, min(60, len(good_pool)))
                cur = self.ask([self.slimt(r) for r in was] + [self.slimt(r) for r in keepers])
                pb_ = [b0 for b0, ub in wrong if ub]; ps = pb_ + [r for r in prot if r not in pb_]
                pr = self.ask([self.slimt(r) for r in ps])
            wrong = [(r, False) for r in cur if not r["hit"]] + [(b0, True) for b0, r in zip(ps, pr) if not r["hit"]]
            good = [r for r in cur if r["hit"]] + [b0 for b0, r in zip(ps, pr) if r["hit"]]
            if p == 0: good_pool = [r for r in cur if r["hit"]]
            nb = sum(ub for _, ub in wrong)
            self.log(f"round {rnd} pass {p + 1}: taught wordings right {len(cur) - (len(wrong) - nb)}/{len(cur)}, protected kept {len(ps) - nb}/{len(ps)}")
            pinfo = dict(pool=[len(cur) - (len(wrong) - nb), len(cur)], protected=[len(ps) - nb, len(ps)])
            if not wrong: info["passes"].append(pinfo); break
            cases = [self.make_case(r, ub) for r, ub in wrong]; sites = [A.site_of(L, c) for c in cases]
            ok = [i for i, x in enumerate(sites) if x is not None]
            cases = [cases[i] for i in ok]; sites = [sites[i] for i in ok]; wrong = [wrong[i] for i in ok]
            if not cases: info["passes"].append(pinfo); break
            allowed = [b for b in range(L.nb) if b not in self.cap]
            if chosen is None and (len(wrong) < 8 or not s["contest"]) and self.LASTB.get("block") is not None and self.LASTB["block"] not in self.cap:
                chosen = self.LASTB["block"]; variant = "concept-strong"
                pinfo.update(chosen=chosen, why="too few cases for a contest; kept the block that earned it last")
            if chosen is None:
                chosen, variant = self.contest(wrong, cases, sites, good, prot, pinfo, rng, allowed)
                self.LASTB.update(block=chosen, variant=variant)
            b = chosen
            KB = A.keys_multi(L, good, [b])[b]
            if self.GENI: KB = KB + A.keys_multi(L, self.GENI, [b])[b]
            MEAN = s["meaning_fold_first_pass"] and rnd == 1 and p == 0
            Qm = A.meaning_basis(L, cur, b) if MEAN else None
            FOLD = (lambda X_, S_, A_: A.meaning_solve(X_, S_, A_, Qm)) if MEAN else A.fold
            pinfo["fold"] = "meaning" if MEAN else "current"
            def _fold_from(st_):
                X_ = torch.stack([x[2] for x in st_]); S_ = torch.stack([x[0] for x in st_])
                Xa_, Xp_, Sp_ = self.parts(KB, self.sbar_of(wrong, sites, st_) if variant.startswith("concept") else None)
                return FOLD(torch.cat([X_, Xp_]), torch.cat([S_, Sp_]), Xa_)
            st = A.fast_steer(L, cases, sites, b, self.tau.get(variant, 2.0), _fold_from)
            X = torch.stack([x[2] for x in st]); S = torch.stack([x[0] for x in st])
            Xa, Xp, Sp = self.parts(KB, self.sbar_of(wrong, sites, st) if variant.startswith("concept") else None)
            dW = FOLD(torch.cat([X, Xp]), torch.cat([S, Sp]), Xa); self.remember(b); A.apply(L, b, dW); self.edited.add(b)
            pinfo.update(folded=len(cases), block=b, variant=variant, dW_rel=float(dW.norm() / self.base_w[b].norm())); info["passes"].append(pinfo)
        return info

    def contest(self, wrong, cases, sites, good, prot, pinfo, rng, allowed):
        L = self.L; pc = self.paths(prot); pinfo["paths"] = pc and pc["best"]
        where = {(r["cid"], r["set"]): i for i, (r, ub) in enumerate(wrong) if not ub}
        pairs = [(i, where[(r["cid"], "teachB:" + r["set"][7:])]) for i, (r, ub) in enumerate(wrong)
                 if not ub and r["set"].startswith("teachA:") and (r["cid"], "teachB:" + r["set"][7:]) in where]
        rng.shuffle(pairs); pairs = pairs[:8]
        nfit = [a for a, _ in pairs]; held = [b_ for _, b_ in pairs]
        rest = [i for i in range(len(wrong)) if i not in nfit and i not in held]; rng.shuffle(rest)
        while len(nfit) < 6 and rest: nfit.append(rest.pop())
        while len(held) < 4 and rest: held.append(rest.pop())
        if not held: held = nfit[-max(1, len(nfit) // 3):]; nfit = nfit[:len(nfit) - len(held)] or held
        med, _ = A.scan(L, [cases[i] for i in nfit], [sites[i] for i in nfit])
        order = [b for b in sorted(range(L.nb), key=lambda b: med[b]) if b in allowed]
        cands = order[:2]
        for b in (pc["best"] if pc else []):
            if b not in cands and b in allowed: cands.append(b); break
        if len(cands) < 3 and len(order) > 2: cands.append(order[2])
        self.log(f"  scan: smallest push at {order[:3]} | paths {pc['best'] if pc else None} | candidates {cands}")
        if not self.s["contest"]: return cands[0], "concept-strong"
        ga = rng.sample(good, min(60, len(good))); gb = rng.sample(good, min(20, len(good)))
        KA = A.keys_multi(L, ga, cands); trials = []
        for b in cands:
            st = [A.steer(L, cases[i], sites[i], b) for i in nfit]; stv = {2.0: st}
            for tv in sorted({self.tau[v] for v in self.vars} - {2.0}): stv[tv] = [A.steer(L, cases[i], sites[i], b, tau=tv) for i in nfit]
            ctrl = 0
            for i, x in zip(nfit, st):
                rv = torch.randn(L.d_out); rv = rv / rv.norm() * x[0].norm()
                m, _, _, _ = A.run_with(L, A.site_ids(cases[i], sites[i][0]), sites[i][0], sites[i][1], shift_at=(b, rv)); ctrl += m > 0
            self.remember(b)
            for var in self.vars:
                sv = stv[self.tau[var]]; X = torch.stack([x[2] for x in sv]); S = torch.stack([x[0] for x in sv])
                sb = self.sbar_of([wrong[i] for i in nfit], [sites[i] for i in nfit], sv) if var.startswith("concept") else None
                Xa, Xp, Sp = self.parts(KA[b], sb)
                dW = A.fold(torch.cat([X, Xp]), torch.cat([S, Sp]), Xa); old = A.apply(L, b, dW)
                fit = A.score(self.ask([self.slim(wrong[i][0]) for i in nfit])); tr = A.score(self.ask([self.slim(wrong[i][0]) for i in held]))
                bk = A.score(self.ask([self.slim(r) for r in gb]))
                L.dp(b).weight.data.copy_(old)
                trials.append(dict(block=b, variant=var, n_fit=len(nfit), control_fixed=int(ctrl), fold_fixed=fit[0], transfer_fixed=tr[0],
                                   n_held=len(held), bank_kept=bk[0], bank_n=bk[1], dW_rel=float(dW.norm() / old.norm())))
        earned = [t for t in trials if t["bank_kept"] >= t["bank_n"] - max(0, t["bank_n"] // 30) and t["control_fixed"] <= max(1, t["n_fit"] // 10) and t["fold_fixed"] * 2 >= t["n_fit"]]
        best = max(earned or trials, key=lambda t: (t["bank_kept"] - t["bank_n"], t["transfer_fixed"], t["fold_fixed"], t["variant"] == "concept-strong", -t["dW_rel"]))
        pinfo.update(candidates=cands, trials=trials, earned=[t["block"] for t in earned], chosen=best["block"])
        self.log(f"  contest: chose block {best['block']} ({best['variant']}), carried {best['transfer_fixed']}/{best['n_held']} held-out wordings")
        return best["block"], best["variant"]

    # ---------- overseer watchdog ----------
    def check_stop(self):
        for f, why in (("stop", "stopped from the page"), ("pause", None)):
            p = os.path.join(self.run_dir, f)
            if os.path.exists(p): raise Stop(why or open(p).read().strip() or "paused by the overseer")
        try:
            import psutil
            if psutil.virtual_memory().percent > self.s["max_ram_percent"]:
                open(os.path.join(self.run_dir, "pause"), "w").write(f"overseer: memory above {self.s['max_ram_percent']}%")
                raise Stop(f"overseer paused the run: memory above {self.s['max_ram_percent']}%")
        except ImportError:
            pass

    def watch_round(self, info, moved):
        if self.s["auto_cap_rel"] > 0:
            for b, m in moved.items():
                if m["rel"] >= self.s["auto_cap_rel"] and b not in self.cap:
                    self.cap.add(b); self.LASTB.pop("block", None)
                    self.log(f"  overseer: block {b} has moved {m['rel']:.3f} of its size; it takes no new fixes from now on")
                    info.setdefault("overseer", []).append(f"capped block {b} at {m['rel']:.3f}")
        if info.get("secs_round", 0) > 60 * self.s["max_round_minutes"]:
            open(os.path.join(self.run_dir, "pause"), "w").write(f"overseer: round took {info['secs_round'] / 60:.0f} minutes")

    # ---------- the chapter ----------
    def run(self):
        L = self.L; s = self.s; T0 = time.time()
        self.edited = set(A.load_state(L, self.state))
        for b in self.edited: self.remember(b)
        self.LAST = {}; self.LASTB = {}
        res_path = os.path.join(self.dir, "resume.json"); rec_path = os.path.join(self.dir, "record.json")
        if os.path.exists(res_path):
            R = json.load(open(res_path))
            if R.get("closed"): return R["record"]
            rnd, k, quiz, prot, record = R["rnd"], R["k"], R["quiz"], R["prot"], R["record"]
            prot_ok = R.get("prot_ok", True); self.LAST.update(R.get("last") or {}); self.LASTB.update(R.get("lastb") or {})
            self.cap |= set(R.get("cap", []))
            self.log(f"chapter {self.n}: resumed at round {rnd}, score {A.score(quiz)}")
        else:
            prot = json.load(open(self.bank_path)) if os.path.exists(self.bank_path) else []
            self.status(phase="old score (before teaching)")
            quiz = self.cold(self.state if self.edited else "-", self.quizset(0), "old")
            self.by_meaning(0, quiz)
            record = dict(chapter=self.n, title=self.ch["title"], started=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), rounds=[],
                          old_score=list(A.score(quiz)), concepts=len(self.C), settings=s)
            rnd = 0; k = 0; prot_ok = True
            self.log(f"chapter {self.n} ({self.ch['title']}): old score {A.score(quiz)}, protected answers {len(prot)}")
            json.dump(dict(rnd=rnd, k=k, quiz=quiz, prot=prot, record=record, prot_ok=prot_ok), open(res_path, "w"))
        thr = s["pass_threshold"] / 100.0
        def passed(sc, ok_): return sc[1] and sc[0] / sc[1] >= thr and (ok_ or not s["protected_must_hold"])
        status = None
        while True:
            sc = A.score(quiz)
            if passed(sc, prot_ok): status = f"passed at {round(100 * sc[0] / sc[1])}% ({rnd} rounds)"; break
            if rnd >= s["max_rounds"]: status = f"open: {round(100 * sc[0] / sc[1])}% after {rnd} rounds (under {s['pass_threshold']}%)"; break
            self.check_stop()
            if k + 1 >= self.nsets():
                if not self.roles["SEALED"].available: status = "open: out of sealed question sets"; break
                from ..prep import write_sealed
                self.status(phase="writing spare sealed sets"); write_sealed(self.ch, s, self.roles["SEALED"], self.log, n_sets=2)
                for c, c2 in zip(self.C, self.ch["concepts"]): c["sealed"] = c2["sealed"]
                json.dump(self.ch, open(os.path.join(self.dir, "chapter.json"), "w"), indent=1)
                if k + 1 >= self.nsets(): status = "open: could not write spare sealed sets"; break
            rnd += 1
            fr = [r_["fresh"][0] for r_ in record["rounds"]]
            if len(fr) >= 3 and fr[-1] <= fr[-2] <= fr[-3] and "concept-6" not in self.vars:
                self.vars = self.vars + ("concept-6",); self.tau["concept-6"] = 6.0; self.LASTB.pop("block", None)
                self.log("  stalled two rounds: the contest adds a stronger margin variant")
            self.PH = dict(ask=0.0); t1 = time.time()
            self.status(phase=f"round {rnd}: asking and fixing", round=rnd)
            info = self.art_round(rnd, k, prot)
            t2 = time.time(); st_dir = os.path.join(self.work, f"state_r{rnd}")
            moved = A.save_state(st_dir, L, sorted(self.edited), self.base_w); t3 = time.time()
            P = self.pool(k); k += 1; fresh = self.quizset(k)
            self.status(phase=f"round {rnd}: cold reload and fresh questions")
            rows = self.cold(st_dir, fresh + P + [self.slim(r) for r in prot], f"cold_r{rnd}"); t4 = time.time()
            quiz = rows[:len(fresh)]; pool_new = rows[len(fresh):len(fresh) + len(P)]; prot_new = rows[len(fresh) + len(P):]
            info["credited"] = self.by_meaning(rnd, quiz)
            prot_ok = all(r["hit"] for r in prot_new)
            json.dump(dict(round=rnd, new_misses=[dict(q=r["q"], cid=r["cid"], term=r["term"], text=r["text"], stop=r["stop"]) for r in quiz if not r["hit"]],
                           protected_breaks=[dict(q=r["q"], cid=r.get("cid"), text=r["text"]) for r in prot_new if not r["hit"]]),
                      open(os.path.join(self.dir, f"misses_r{rnd}.json"), "w"), indent=1)
            self.LAST.clear(); self.LAST.update(pool=pool_new + quiz, prot=prot_new)
            info.update(round=rnd, fresh_set=k + 1, fresh=list(A.score(quiz)), taught=list(A.score(pool_new)), protected=list(A.score(prot_new)),
                        moved={str(b): round(m["rel"], 4) for b, m in moved.items()}, secs_round=round(t4 - t1),
                        phase_secs=dict(asking=round(self.PH["ask"]), fixing=round(t2 - t1 - self.PH["ask"]), baking=round(t3 - t2), retesting=round(t4 - t3)))
            self.watch_round(info, moved)
            record["rounds"].append({k_: v for k_, v in info.items()})
            self.log(f"ROUND {rnd}: fresh questions {A.score(quiz)}, taught {A.score(pool_new)}, protected kept {A.score(prot_new)}, {round((t4 - t1) / 60, 1)} min")
            for f in os.listdir(st_dir): shutil.copy2(os.path.join(st_dir, f), os.path.join(self.state, f))
            json.dump(dict(rnd=rnd, k=k, quiz=quiz, prot=prot, record=record, prot_ok=prot_ok, last=self.LAST, lastb=self.LASTB, cap=sorted(self.cap)), open(res_path, "w"))
            json.dump(record, open(rec_path, "w"), indent=1)
            self.status(round=rnd, last=dict(fresh=info["fresh"], protected=info["protected"], taught=info["taught"]))
        record.update(status=status, new_score=list(A.score(quiz)), rounds_used=rnd, minutes=round((time.time() - T0) / 60, 1),
                      finished=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()))
        if status.startswith("passed"):
            last = self.cold(self.state if self.edited else "-", [self.it(c, c["practice"][0], "practice") for c in self.C if c["practice"]]
                             + [self.it(c, c["teach"][0][0], "teachA:0") for c in self.C], "close")
            have = {r["q"] for r in prot}; prot += [self.slimt(r) for r in last + quiz if r["hit"] and r["q"] not in have]
            json.dump(prot, open(self.bank_path, "w"))
        json.dump(record, open(rec_path, "w"), indent=1)
        json.dump(dict(rnd=rnd, k=k, quiz=quiz, prot=prot, record=record, prot_ok=prot_ok, closed=status, cap=sorted(self.cap)), open(res_path, "w"))
        self.log(f"CHAPTER {self.n} {status}: old {record['old_score']}, new {record['new_score']}")
        return record
