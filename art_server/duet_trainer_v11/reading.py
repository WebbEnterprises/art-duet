"""Grading by meaning. The answer key can approve a reply but never turn one down by itself: what it doesn't approve is read by the grader, together
with every other reply that waits, in one call. The same call says where a reply first goes wrong and how it should read, and that corrected
reply is read again before anything is taught. A reply read once keeps its verdict. What nobody could read is "not graded yet", never a miss."""
import re
from ..engine.learner import clean
from . import method as M, agents as A

SPARE = A.SPARE
MOST = 60          # replies in one call
ROUNDS = 3         # how often one corrected reply may itself be corrected
FAIR_HELD = 3      # fair everyday answers of one idea held as old answers


def for_a_name(q):
    """Does the question want only a name? Then a right name followed by a false explanation is cut back to the name; otherwise the whole reply is put right."""
    q = q.lower(); tells = r"\b(explain|describe|why)\b"
    if re.search(r"\bwhat (do|does|did|is|are) .{0,80}\b(call|called|name)\b", q) and not re.search(tells, q): return True
    return not re.search(r"\b(explain|describe|why|tell me about|in your own words|how (do|does|did|is|are|can|would|come))\b|\bwhat (do|does|did|happens|would happen) .{2,60}|\bwhat is meant\b", q)


def name_only(r): return not r.get("long") and for_a_name(r["q"])


def tidy(t, n=110): return " ".join(str(t or "").split())[:n]


KEPT = .75         # an ideal version shorter than this part of the reply it corrects is asked for once more


def shortened(said, ideal, wrong=""):
    """Did the ideal version leave out more of the learner's own reply than the wrong words? Only then is it asked for again: a reply is never made
    shorter for its own sake. What stood after a false claim may go with it, so it is a question back to the reader and not a rule."""
    a, b = clean(said).split(), clean(ideal).split(); return len(a) >= 8 and len(b) < KEPT * (len(a) - min(len(clean(wrong).split()), 6))


def changed(said, ideal):
    """The first words that differ between a reply and its ideal version, as (what it said, what it should say, the words both start with)."""
    a, b = said.split(), ideal.split(); n = next((i for i, (x, y) in enumerate(zip(a, b)) if clean(x) != clean(y)), min(len(a), len(b))); e = 0
    while e < min(len(a), len(b)) - n and clean(a[-1 - e]) == clean(b[-1 - e]): e += 1
    return " ".join(a[n:len(a) - e]), " ".join(b[n:len(b) - e]), " ".join(a[:n])


class Reading:
    # ---------- who reads ----------
    def reader(s):
        """The grader, or the reviewer when no grader answers."""
        return next((s.ag[k] for k in ("grader", "reviewer") if s.ag[k].available), None)

    def chosen(s): return s.ag["grader"].counter.limit > 0 and any(s.ag[k].available or getattr(s.ag[k], "down", False) for k in ("grader", "reviewer"))

    def spare(s):
        """Calls left alone for what must still come: before the first exam that exam, a round of new wordings and a second exam; after it, the next exam."""
        done = any("hits" in e for e in s.R["exams"]); return min(SPARE, (s.ag["grader"].counter.limit - getattr(s.ag["grader"].counter, "base", 0)) // 2, 2 + s.exam_calls() if done else SPARE)

    def calls(s): T = s.reader(); return T.counter.limit - T.counter.used if T else 0

    @property
    def reads(s): return s.R.setdefault("reads", {})

    def entry(s, r, **more): return dict(question=r["q"], idea=r["term"], accepted=r["forms"], look_alikes=r.get("rivals") or [], meaning=(" ".join(s.true(r["cid"])) if r.get("long") and r.get("cid") in s.by else "") or r.get("meaning", ""), **(dict(wants="an explanation in a sentence or two, not only the name") if r.get("long") else {}), reply=r["text"], **more)

    def consult(s, entries):
        """One call for each 60 replies. Whatever comes back out of shape for one of them leaves only that one unread."""
        if s.mixed and len({"wants" in e for e in entries}) > 1:   # explanations are read by other rules than names, so each kind gets its own call
            out = [None] * len(entries)
            for k in (False, True):
                at = [i for i, e in enumerate(entries) if ("wants" in e) == k]
                for i, v in zip(at, s.consult([entries[i] for i in at])): out[i] = v
            return out
        out = [None] * len(entries)
        for a in range(0, len(entries), MOST):
            T = s.reader()
            if T is None or s.calls() <= 0: break
            part = entries[a:a + MOST]
            try: d = T.read(dict(replies=[dict(n=i, **e) for i, e in enumerate(part)]), s.ag["grader"].own if getattr(s.ag["grader"], "own", None) else None, **(dict(long="wants" in part[0]) if s.mixed else {}))
            except A.R.RoleError as e: s.log(f"the replies were not read: {e}"); break
            for x in (d.get("replies") if isinstance(d, dict) else None) or []:
                if not isinstance(x, dict) or not isinstance(x.get("n"), int) or isinstance(x["n"], bool) or not 0 <= x["n"] < len(part) or x.get("verdict") not in A.VERDICTS: continue
                said, starts = clean(part[x["n"]]["reply"]).split(), clean(str(x.get("starts") or "")).split()
                if starts and said[:len(starts)] != starts: s.log("one verdict came back under another reply's number, so that reply counts as not read"); continue   # never filed under the wrong question
                if x.get("answers_question") is False: x = dict(x, verdict="wrong" if x["verdict"] in ("right", "fair") else x["verdict"], why=x.get("why") or "it does not answer what this question asks")
                if x["verdict"] not in ("right", "fair") and "kindest_passes" in x and x.get("answers_question") is not False and (x["kindest_passes"] is True or not tidy(x.get("why"))): x = dict(x, verdict="right", side=x.get("side") or x.get("why"), spared=True)   # a kind second grader's teacher would take it, or the reviewer had no reason to give: it passes
                out[a + x["n"]] = dict(verdict=x["verdict"], **(dict(kindest=tidy(x["kindest"], 200)) if tidy(x.get("kindest")) else {}), **(dict(spared=True) if x.get("spared") else {}), **(dict(side=tidy(x["side"], 300)) if x["verdict"] == "right" and tidy(x.get("side")) else {}), why=tidy(x.get("why")), first_false=tidy(x.get("first_false"), 300), corrected=tidy(x.get("corrected"), 600), clearer=tidy(x.get("clearer"), 300), by="the " + T.called, **({} if x.get("corrected_answers", True) else dict(fits=False)))
        return out

    def file(s, k, v):
        """Kept with the record, and at hand for the check of the old answers."""
        if v: s.reads[k] = v; s.R["verdicts"][k] = v["verdict"] in ("right", "fair"); s.R.setdefault("whys", {})[k] = v["why"]; s.R.setdefault("kindest", {})[k] = v.get("kindest") or ""

    def named(s, r, v):
        """Another right way to say an idea's name is remembered for its other questions."""
        t = clean(r["text"]); c = r.get("cid")
        if v and v["verdict"] == "right" and c in s.by and name_only(r) and r["term"] == s.by[c]["term"] and len(t.split()) < 6 and t not in {clean(x) for x in s.by[c]["rivals"]} | set((s.R.get("sheet", {}).get(c) or {}).get("not_right", ())) and t not in s.R.setdefault("names", {}).setdefault(c, []): s.R["names"][c].append(t)

    def unsure(s, r): return bool(r.get("stop") and clean(r.get("text") or "") and not r.get("exact") and M.vkey(r) not in s.R["verdicts"])

    def read(s, rows, fix=True, keep=0):
        """These replies are read in one call. `fix`: the corrected replies are then read too, in one more."""
        uniq = {M.vkey(r): r for r in rows if M.vkey(r) not in s.R["verdicts"]}
        if uniq:
            for (k, r), v in zip(uniq.items(), s.consult([s.entry(r) for r in uniq.values()])): s.file(k, v); s.named(r, v)
        if fix: s.prepare(list(uniq.values()), keep)
        s.save()

    def prepare(s, rows, keep=0):
        """What a reply that went wrong should have been: everything before its first false word stays exactly as it was said, and the corrected
        whole is read again before it is taught. A quoted word that isn't there, or is there twice, is asked for once more, never guessed."""
        work = []; G = s.reads
        for r in rows:
            k0 = M.vkey(r); v = G.get(k0)
            if not v or v["verdict"] not in ("part", "wrong") and not (v.get("side") and v.get("corrected") and r.get("long")) or "fix" in v or "tokens" not in r or not r.get("cid") in s.by: continue
            if name_only(r) and M.right_start(s.L, r, r["forms"]): v["fix"] = None; continue   # the right name is there: the repair keeps it and stops
            work.append(dict(top=v, r=r, v=v, asked=False))
        say = lambda t: s.L.tok.decode(t, skip_special_tokens=True).strip()
        for _ in range(ROUNDS + 2):
            pend = []
            for w in work:
                if "fix" in w["top"]: continue
                r, v = w["r"], w["v"]
                if not v["corrected"]:
                    if w["asked"]: w["top"]["fix"] = None
                    else: w["asked"] = True; pend.append((w, "where", s.entry(r, note="Your first_false must be copied from this reply exactly and appear in it only once, with a few of the words around it, and corrected must not be empty.")))
                    continue
                if r.get("long") and not w["asked"] and shortened(r["text"], v["corrected"], v["first_false"]):
                    w["asked"] = True; pend.append((w, "ideal", s.entry(r, note="Your corrected version left out or reworded parts of this reply that were not wrong. Copy the reply word for word and change only the wrong words. If those parts are wrong too, or it can't be done, give your corrected version again."))); continue
                at = v["first_false"] if v["first_false"] and M.found(r["text"], v["first_false"]) is not None else ""   # a quote that isn't there: the correction itself shows where the two part
                t = M.mended(s.L, r, at, v["corrected"])
                if t is None or name_only(r) and t[:1] != r["tokens"][:1]: w["top"]["fix"] = None; continue   # nothing of it can be kept, so the plain right answer is taught
                r2 = dict(r, text=say(t), tokens=t, stop=True); g = M.score(r2, r2); r2.update(g); k = M.vkey(r2); w["next"] = r2
                if g["exact"] or g["sure"] and name_only(r) and len(clean(r2["text"]).split()) < 5: s.good(w, "the answer key")
                elif k in G: s.after(w, G[k])
                elif r.get("long") and v.get("fits", True) and clean(r2["text"]) == clean(v["corrected"]): s.file(k, dict({a: b for a, b in v.items() if a != "side"}, verdict="right", why="the grader's own words", first_false="", corrected="", clearer="")); s.good(w, v["by"])   # word for word what the grader wrote after reading this reply. What the model then says is read from scratch
                elif s.known(r, t): w["top"].update(fix=s.known(r, t), fix_by=s.R["goods"][r["q"]]["by"])
                else: pend.append((w, "read", s.entry(r2)))
            if not pend or s.calls() <= keep: break
            for (w, kind, _), v in zip(pend, s.consult([e for *_, e in pend])):
                if kind == "ideal":   # asked once. No better one: the first one is used, for a right answer at the end is what counts
                    if v and v["corrected"] and len(v["corrected"].split()) > len(w["v"]["corrected"].split()): w["v"] = dict(w["v"], corrected=v["corrected"], first_false=v["first_false"] or w["v"]["first_false"])
                    continue
                if v is None: w["top"]["fix"] = None; continue
                if kind == "where": w["v"] = v if v["verdict"] in ("part", "wrong") else w["v"]
                else: s.file(M.vkey(w["next"]), v); s.after(w, v)
        s.save()

    def known(s, r, t):
        """An explanation of this very question that was read and approved before is taught again without another call, when it keeps as much of
        the reply as the new correction does, or when half the calls are used."""
        g = s.R.get("goods", {}).get(r["q"]) if r.get("long") else None
        if not g or len(g["tokens"]) < .8 * len(t): return None   # a fuller answer is never traded for a shorter one that was read before
        same = lambda x: next((i for i, (a, b) in enumerate(zip(x, r["tokens"])) if a != b), min(len(x), len(r["tokens"])))
        return list(g["tokens"]) if same(g["tokens"]) >= min(3, same(t)) or s.calls() * 2 <= s.ag["grader"].counter.limit else None

    def good(s, w, by):
        n = w["next"]; w["top"].update(fix=list(n["tokens"]), fix_by=by)
        if n.get("long"): s.R.setdefault("goods", {})[n["q"]] = dict(tokens=list(n["tokens"]), by=by)

    def after(s, w, v):
        """The corrected reply was read: right, it is what gets taught; wrong further on, that spot is corrected the same way."""
        if v["verdict"] in ("right", "fair"): s.good(w, v["by"])
        else: w.update(r=w["next"], v=v, asked=False)

    # ---------- marking ----------
    def judge(s, rows, exam=False, whole=False, keep=None):
        """The key approves what is plainly right. Everything else is read. `whole`: a reply with an explanation is read before it counts. `keep`: calls left alone."""
        keep = 0 if exam else s.spare() if keep is None else keep; one = s.way == "one" and len(rows) == 1 and not exam; G = s.reads
        for r in rows:   # saying exactly what it was taught isn't proof: an explanation counts only once those words were read against this very question
            if r.get("long") and r.get("exact") and r.get("cid") in s.by and s.R["verdicts"].get(M.vkey(r)) is not True: r.update(exact=False, hit=False, sure=False)
        if not exam: [s.by_sheet(r) for r in rows]
        must = [r for r in rows if s.unsure(r) and (whole or not one or not r.get("sure"))]
        if must and s.calls() > keep: s.read(must + s.unread + (s.ahead(rows[0]["q"]) if one else []), fix=not exam, keep=keep)
        elif must and s.chosen() and not s.R.get("saving"): s.R["saving"] = True; s.B.event("review", f"The last {s.calls()} helper calls are kept for the exam. Until then an answer that isn't on the key waits, marked “not graded yet”" if s.calls() else "No helper can read answers now. One that isn't on the key waits, marked “not graded yet”")
        for r in rows:
            for k in ("open", "fair", "by_meaning", "side"): r.pop(k, None)
            r["by"] = "the answer key"
            if r["hit"] and r["exact"]: continue
            v = G.get(M.vkey(r)) if r["stop"] else None
            if v is not None:
                ok = v["verdict"] in ("right", "fair"); r.update(hit=ok, by=v["by"], why=None if ok else v["why"] or None, kindest=None if ok else v.get("kindest"))
                if ok: r["by_meaning"] = True
                if v["verdict"] == "fair": r["fair"] = True
                if ok and v.get("side"): r["side"] = v["side"]
            elif r["hit"] and r.get("sure"): s.wait(r)
            elif s.unsure(r) and s.spent(keep) and not r["hit"] and not r.get("long") and not exam and r.get("cid") in s.by: r.update(hit=False, why="not the name on the answer key, and no helper calls are left to read it")
            elif s.unsure(r) and s.chosen(): r.update(hit=False, open=True, why="not graded yet"); s.wait(r)
            elif r["hit"]: r["hit"] = False; r["why"] = "the right name is in it, but it may mean something else"
        s.D.voice.verdict(rows); s.save(); return rows

    def by_sheet(s, r):
        """A bare name that was read before for the same idea, or stands on the reviewer's sheet, needs no call. In a lesson only: every exam answer is read against its own question."""
        if r.get("cid") not in s.by or not s.unsure(r) or not name_only(r) or r["term"] != s.by[r["cid"]]["term"]: return
        t = clean(r["text"]); I = s.R.get("sheet", {}).get(r["cid"]) or {}; ok = True if t in I.get("also_right", ()) or t in s.R.get("names", {}).get(r["cid"], ()) else False if t in I.get("not_right", ()) else None
        if ok is not None: s.file(M.vkey(r), dict(verdict="right" if ok else "wrong", why="" if ok else "that names something else", first_false="", corrected="", clearer="", by="the reviewer's list")); s.R["saved_calls"] = s.R.get("saved_calls", 0) + 1

    def spent(s, keep):
        """The helper calls for reading are used up. A helper that is only silent for now is another matter: then the answer waits."""
        n = s.ag["grader"].counter; return n.limit > 0 and n.limit - n.used <= keep and any(s.ag[k].available for k in ("grader", "reviewer"))

    front = ()   # the questions of this pass still to come

    def ahead(s, q):
        """One reply has to be read, so the ones still to come are asked quietly and read in the same call. Each is still asked in its turn; it only needs no call then."""
        mine = next((c for c, x in s.front if x == q), None); rows = [s.item(c, x) for c, x in s.front if x != q and (not s.kind(c) or c == mine)][:40]   # a long answer changes with every repair, so only this idea's are read ahead
        return [r for r in s.D.quiet(rows) if s.unsure(r) and not r.get("sure")] if rows else []

    def wait(s, r):
        """An answer the key let through, with words around it nobody has read yet."""
        if M.vkey(r) not in s.R["verdicts"] and all(M.vkey(x) != M.vkey(r) for x in s.unread): s.unread.append({k: r[k] for k in ("q", "forms", "rivals", "term", "cid", "meaning", "long", "text", "stop", "tokens") if k in r})

    def readall(s, keep=None):
        """The waiting ones are read now, with the old answers that changed and couldn't be brought back. A false one no longer counts as held: an old
        answer goes on the list to bring back, a lesson's own question is returned, to be repaired. What nobody could read keeps waiting, by name."""
        V = s.R["verdicts"]; D = s.D; more = []; keep = s.spare() if keep is None else keep
        for i in sorted(D.out):
            h = D.heard.get(i)
            if h: r = dict(D.rows[i], text=h["text"], stop=h["stop"], tokens=h["tokens"], exact=False); more += [r] if s.unsure(r) else []
        if (more or any(M.vkey(r) not in V for r in s.unread)) and s.calls() > keep: s.say("the grader reads the longer answers"); s.read(s.unread + more, keep=keep)
        for r in more:
            if V.get(M.vkey(r)): D.out -= {i for i in D.out if D.rows[i]["q"] == r["q"]}   # changed, and still a right answer
        false = [r for r in s.unread if V.get(M.vkey(r)) is False]; s.unread = [r for r in s.unread if M.vkey(r) not in V]; out = []
        for r in false:
            i = next((i for i in D.guarded if D.rows[i]["q"] == r["q"]), None); same = i is not None and clean(s.L.tok.decode(D.rows[i]["tokens"], skip_special_tokens=True)) == clean(r["text"])
            if same: D.rows[i]["quiet"] = True; D.out.discard(i); D.near = None   # held as right by mistake
            elif i is not None: D.out.add(i)
            if r["cid"] in s.by and (same or i is None): out.append(dict(r, hit=False, exact=False, sure=False, why=s.R.get("whys", {}).get(M.vkey(r)) or None))
        s.save(); return out

    # ---------- what is held from now on ----------
    def hold(s, rows):
        """Right answers join the ones it must keep. A fair everyday answer isn't proof that the name was learned: it is held as the everyday answer it is, a few for each idea."""
        fair = s.R.setdefault("fair", {}); good = []
        for r in rows:
            if not r.get("fair"): good.append(r); continue
            L = fair.setdefault(r["cid"], [])
            if r["q"] in L or len(L) >= FAIR_HELD: continue
            L.append(r["q"]); good.append(dict({k: v for k, v in r.items() if k != "meaning"}, forms=[r["text"].strip().rstrip(".")], rivals=[], term=r["text"].strip().rstrip(".")[:60], cid="everyday"))
        if good: s.D.protect(good)

    def everyday(s, pairs):
        """Plain questions whose right answer is a common word near the idea ("Rain"): the ones it answers now are held, so the new name can't take their place."""
        rows = [dict(q=tidy(p.get("question"), 300), forms=[tidy(p.get("answer"), 60)], rivals=[], term=tidy(p.get("answer"), 60), cid="everyday") for p in pairs if isinstance(p, dict)]
        have = {r["q"] for r in s.D.rows}; rows = [r for r in rows if len(r["q"]) > 8 and clean(r["forms"][0]) and r["q"] not in have][:3 * len(s.C)]
        if rows:
            ok = [r for r in s.D.quiet(rows) if r["sure"]]; s.D.protect(ok); s.held()
            if ok: s.B.event("stage", f"{len(ok)} everyday answer{'' if len(ok) == 1 else 's'} close to these ideas, like “{ok[0]['term']}”, {'is' if len(ok) == 1 else 'are'} kept too")
