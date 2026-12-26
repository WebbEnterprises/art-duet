"""Which old answers an edit can move, worked out from numbers alone, so that only those are asked again.

An edit changes a few weights of one block's down matrix. For every stored old answer and every one of its word positions, what that block puts out
changes by exactly (the change in the weights) times (what the down matrix is fed there). That input does not depend on the edit, so it is read once
and kept. The length of that change is the `push` on a position. A position with no push at all gives exactly the word scores it gave before.

What is exact and what is not:
    the push itself                                   exact, at any block, with no run of the model
    at the last block                                 the push at an answer word is the whole change of that word's state before the final norm,
                                                      and pushes on the question's words cannot reach the answer at all
    before the last block                             the blocks after the edit have to be run to know a lead. No cheap bound on what they do to a
                                                      push is known that would prove anything, so the rule here is a measured one, with a margin

So the targeted check does not prove that an answer it leaves unread has held. It asks the answers most likely to have moved, measures on them how
far a lead really went for each unit of push (and how far it went on answers the edit hardly pushes), and asks every other answer that this scale,
doubled, would bring to zero. The rest are read later, in one pass: before the next exam, and before an old answer is adjusted. Shadow mode
runs the full check as well, for the record alone, and counts what the targeted check did not find. That count is the number to judge it by.

Nothing in this file needs the model: it takes plain lists and numpy arrays, so it can be tested on any machine."""
import math, os, traceback
import numpy as np

MODES = ("full", "targeted", "shadow")   # full: every old answer after every kept edit, as it always was. shadow: targeted, with the full check run silently beside it and logged
LEAST, PART, MOST = 16, .25, 64   # how many of the unread answers are always asked, the hardest pushed for the lead they have: a quarter of them, 16 at least, 64 at most
FRESH = 16     # the answers taught last are asked too: they sit on small new edits, and a later edit in the same place moves them first
PROBE = 4      # and the few it pushes hardest whatever their lead, so the scale is measured where the push is largest
SAFE = 2.      # an unread answer is asked when twice the largest lead change measured for a unit of push would use up its lead
NOISE = .05    # a quick lead differs by up to 0.04 between two readings of the same weights (16-bit rounding), so a change this small says nothing
FIRM = .05     # a measured change counts for the scale only when the push behind it is at least this share of the hardest push on any answer
SHARE = .6     # when the targeted check would cost more than this share of the full check, the full check runs: it is exact and stores what it reads
ROUNDS = 2     # after the first set is read the scale is measured again on everything read, and whoever it flags now is asked too, this many times
TABLE = 2.     # scoring one answer's words against every word of the vocabulary costs about as much as running that answer through two blocks
KEPT = 2       # for how many blocks what the old answers feed in stays in memory (16-bit, some 40 MB a block for 140 answers)
BLAME = 6      # how many kept edits back an answer that is found moved late can still be traced to the edit that pushed it hardest


def mode(v):
    """The check mode from a setting, a flag or an environment variable. Nothing given means today's way."""
    t = str(v or "full").strip().lower().replace("_", "-")
    t = {"": "full", "today": "full", "all": "full", "every": "full", "off": "full", "target": "targeted", "on": "targeted",
         "targeted+shadow": "shadow", "targeted-shadow": "shadow", "shadowed": "shadow"}.get(t, t)
    if t not in MODES: raise ValueError(f"recheck must be one of: {', '.join(MODES)}.")
    return t


def runs(text):
    """The runs a comparison makes, from a list like "full,full+once,targeted+once,shadow+once". Each is a name, the check mode, and whether the
    at-risk answers are asked once only per set of weights."""
    out = []
    for name in [x.strip() for x in str(text or "").split(",") if x.strip()]:
        bits = [b.strip().lower() for b in name.split("+")]; once = "once" in bits[1:]; rest = [b for b in bits[1:] if b != "once"]
        if rest: raise ValueError(f"{name}: after the mode only +once is known.")
        out.append(dict(name="+".join([mode(bits[0])] + ["once"] * once), recheck=mode(bits[0]), once=once))
    if not out: raise ValueError("No mode was named.")
    if len({r["name"] for r in out}) < len(out): raise ValueError("The same mode is named twice.")
    return out


def shared(seqs):
    """How many leading tokens every one of these sequences has in common (the start of the chat template). What an edit does there is the same for
    every answer, so it cannot tell one answer from another."""
    seqs = [list(q) for q in seqs]
    if not seqs: return 0
    k = 0
    for col in zip(*seqs):
        if any(t != col[0] for t in col): break
        k += 1
    return k


def per_row(norms, spans, skip=0):
    """From the length of the push at every position of a batch to two numbers for each answer: the hardest push on its own answer words, and the
    hardest on the words of its question after the first `skip` shared ones. spans[k] is (first answer position, end) for row k, or None for an
    empty seat. Returns two lists, with None for an empty seat."""
    v = np.asarray(norms, dtype=float); own, rest = [], []
    for k, sp in enumerate(spans):
        if sp is None: own.append(None); rest.append(None); continue
        a, e = sp; s = min(skip, a)
        own.append(float(v[k, a:e].max()) if e > a else 0.); rest.append(float(v[k, s:a].max()) if a > s else 0.)
    return own, rest


def push_of(own, rest, last):
    """The one number an answer is ranked by. At the last block only its own words count: nothing runs after the edit that could carry a push from
    the question to the answer. Before it, a push anywhere in the row can reach the answer through the later blocks."""
    return float(own) if last else max(float(own), float(rest))


def scale(push, before, after, most=None, noise=NOISE, firm=FIRM):
    """Two measured numbers from the answers that were read with the edit in place. `gain`: how far a lead moved for each unit of push, at the
    most, among the answers the edit pushes with some force (None when none of them was). `drift`: how far a lead moved, at the most, among the
    answers it hardly pushes at all: a change the push on an answer's own words does not explain, so it is assumed to reach every answer.
    A change inside the rounding noise counts as none."""
    p = np.asarray(push, dtype=float); d = np.clip(np.abs(np.asarray(after, dtype=float) - np.asarray(before, dtype=float)) - noise, 0, None)
    if not len(p): return None, 0.
    top = float(p.max()) if most is None else float(most); ok = (p > 0) & (p >= firm * top) if top > 0 else np.zeros(len(p), dtype=bool)
    return float((d[ok] / p[ok]).max()) if ok.any() else None, float(d[~ok].max()) if (~ok).any() else 0.


def risk(push, lead, noise=NOISE):
    """Push for the lead it has: the order the unread answers are asked in."""
    return float(push) / max(float(lead), noise)


def how_many(rest, least=LEAST, part=PART, most=MOST):
    """How many of `rest` unread answers the first set takes by rank alone."""
    return int(min(rest, most, max(least, math.ceil(part * rest))))


def reach_of(push, gain, drift, safe=SAFE):
    """How far this edit could bring an unread answer's lead down, by what was measured on the ones read, with the margin."""
    return safe * ((gain or 0.) * float(push) + float(drift or 0.))


def choose(ids, lead, push, read=(), fresh=(), owed=None, gain=None, drift=0., first=True, least=LEAST, part=PART, most=MOST, probe=PROBE, safe=SAFE, noise=NOISE):
    """Which more old answers to ask after an edit.
    ids: the protected answers in play (the ones waiting to be adjusted are left out by the caller). lead[i]: the last lead read for answer i.
    push[i]: how hard this edit pushes on it. read: asked already on these weights. fresh: taught last. owed[i]: the lead that earlier edits may
    have cost it since it was last read. gain, drift: the scale measured so far on these weights (see `scale`).
    first: the first set also takes the hardest pushed for their lead, and the few hardest pushed of all.
    Returns (the ones to ask now, the riskiest first, and why each one is asked)."""
    read = set(read); owed = owed or {}; rest = [i for i in ids if i not in read]; why = {}
    for i in fresh:
        if i in rest: why[i] = "taught"
    for i in rest:
        if lead[i] <= noise: why.setdefault(i, "thin")   # no lead to speak of: any push at all could take it
        elif reach_of(push[i], gain, drift, safe) + owed.get(i, 0.) >= lead[i] - noise: why.setdefault(i, "pushed")   # what was measured, with the margin, would use up its lead
    order = sorted(rest, key=lambda i: (-risk(push[i], lead[i], noise), i))
    if first:
        for i in [i for i in order if push[i] > 0][:how_many(len(rest), least, part, most)]: why.setdefault(i, "hardest")
        for i in sorted((i for i in rest if push[i] > 0), key=lambda i: (-push[i], i))[:probe]: why.setdefault(i, "hardest")
    return [i for i in order if i in why], why


def cost(pairs, nb, table=TABLE):
    """Rows times blocks. pairs: (how many answers, the block their run starts at). Each answer is also scored against the vocabulary once."""
    return float(sum(r * (nb - c + table) for r, c in pairs))


def worth(read, full, share=SHARE):
    """Whether reading only the chosen answers is clearly cheaper than the full check."""
    return read <= share * full


def owed_after(owed, ids, read, push, gain, drift=0.):
    """What the unread answers may have lost by now: an edit kept without reading them adds what was measured for it, without the margin.
    One that was read starts again from nothing."""
    ids, read = set(ids), set(read); out = {i: v for i, v in (owed or {}).items() if i in ids and i not in read}
    for i in ids - read:
        v = (gain or 0.) * float(push.get(i, 0.)) + float(drift or 0.)
        if v > 0: out[i] = out.get(i, 0.) + v
    return out


def blamed(blame, unread, push, edit, n, most=BLAME):
    """Which kept edit pushed hardest on each answer it was kept without reading. blame[i] is (push, edit, the edit's number). When such an answer
    is found moved later, that edit's block and its weights from just before are the nearest thing there is to its own right path. Only the last
    `most` edits are remembered, because each holds a copy of one block's weights."""
    out = dict(blame or {})
    for i in unread:
        p = float(push.get(i, 0.))
        if p > 0 and (i not in out or p > out[i][0]): out[i] = (p, edit, n)
    last = sorted({e[2] for e in out.values()})[-most:]
    return {i: e for i, e in out.items() if e[2] in last}


def fresh_moves(full, out, known):
    """What the silent full check finds moved, in three parts: the ones first seen at this edit, the ones it found at an earlier kept edit that the
    trainer still does not know of, and the list to carry on with if this edit is kept. One that came back by itself drops off that list, so it
    counts again if it moves again. `out`: the moved answers the trainer knows of."""
    full = [i for i in full if i not in out]; known = set(known or ())
    return [i for i in full if i not in known], [i for i in full if i in known], set(full)


def cut_short(tokens, looping):
    """How many words of a reply the page's voice lets out when the reply goes round in circles: it stops at the word that makes the same few
    words come round once too often (`looping` is its own rule for that). None when the reply never does, and then it stands as it is. The full
    check hears every reply through that voice, so a reply asked off the page is cut the same way before it is judged."""
    for k in range(1, len(tokens) + 1):
        if looping(tokens[:k]): return k
    return None


def ranks(values, ids=None):
    """1 for the largest. ids: what each value belongs to (default: its place in the list). Equal values keep the order they came in."""
    ids = list(range(len(values))) if ids is None else list(ids); order = sorted(range(len(values)), key=lambda k: (-float(values[k]), k))
    return {ids[k]: n + 1 for n, k in enumerate(order)}


def missed(full, found, read, ids, lead, push, after=None, taught=(), near=(), names=None, why=None, joined=()):
    """The moved answers the full check found and the targeted check did not, each with where it stood: its rank by push and by push for its lead
    among all the answers in play, its lead before, and whether it was taught in this lesson (`taught`: an edit was made for it. `joined`: it
    joined the protected list since the lesson started). An answer the targeted check read and the full check still judged differently is listed
    too (`read` is true for it): that is a difference in rounding, not in what was asked."""
    at = (lambda v, i: None if v is None else v.get(i) if isinstance(v, dict) else v[i] if i < len(v) else None); found, read, taught, near, joined = set(found), set(read), set(taught), set(near), set(joined); out = []
    by_push = ranks([at(push, i) or 0. for i in ids], ids); by_risk = ranks([risk(at(push, i) or 0., at(lead, i) or 0.) for i in ids], ids)
    for i in full:
        if i in found: continue
        out.append(dict(i=int(i), name=(names or {}).get(i), read=i in read, rank_by_push=by_push.get(i), rank_by_risk=by_risk.get(i), of=len(ids), push=_r(at(push, i)), lead_before=_r(at(lead, i)),
                        lead_after=_r(at(after, i)), taught=i in taught, joined=i in joined, near=i in near, why=(why or {}).get(i)))
    return out


def _r(v, n=4): return None if v is None else round(float(v), n)


def where(e, most=6):
    """Where a slip happened, the innermost place last, each as file:line and the name of the function: what someone needs to find it."""
    return [f"{os.path.basename(f.filename)}:{f.lineno} {f.name}" for f in traceback.extract_tb(e.__traceback__)][-most:]


def record(n, mode, block, weights, path, guarded, out, near, asked, why, gain, drift, found, seconds, full=None, lost=None, rows=None, error=None, at=None, **more):
    """One line of the log for one check after an edit that got its rows right. path says how it was decided:
    full      today's way: every protected answer was asked (only written when the log is on)
    targeted  only the chosen answers were read, and none of them had moved
    all       there were so few that every answer in play was read
    near      the at-risk check had already found a moved answer, so the full check ran
    found     the targeted read found a moved answer, so the full check ran
    early     the edit is in a block before the last third, where the full check stays
    waiting   an old answer is waiting to be adjusted, and adjusting it reads every answer anyway, so the full check ran
    costly    reading the chosen ones would have cost nearly as much as the full check, so that ran
    error     the targeted check could not be worked out, so the full check ran
    full: what the full check found that was not known before (run for real after `full`, `near`, `found`, `early`, `waiting`, `costly`, `error`; run silently
    in shadow mode after `targeted` and `all`). lost: the misses, from `missed`. more: anything else worth a field (`still`, `late`, and `where` a slip happened)."""
    kinds = {}
    for v in (why or {}).values(): kinds[v] = kinds.get(v, 0) + 1
    return dict(kind="check", n=int(n), at=at, mode=mode, block=int(block), weights=int(weights), path=path, guarded=int(guarded), out=int(out), near=int(near), asked=int(asked), read=int(near) + int(asked),
                why=kinds, gain=_r(gain, 6), drift=_r(drift), found=[int(i) for i in found], full=None if full is None else [int(i) for i in full], missed=lost, seconds={k: round(float(v), 3) for k, v in (seconds or {}).items()},
                rows=rows, error=error, **more)


def summary(lines):
    """What a lesson's log adds up to. The number that matters is `missed`: moved answers the silent full check found after a kept edit that the
    targeted check had left unread, each counted once, at the edit where it first showed. `late` counts what the trainer itself found afterwards:
    answers that had moved and were only seen when the unread ones were read. `handed_over`: checks where the targeted read found a moved answer
    and gave way to the full check, with how many moved answers that found and how many of them the targeted read had found first."""
    checks = [x for x in lines if x.get("kind") == "check"]; kept = {x.get("check") for x in lines if x.get("kind") == "kept"}; ups = [x for x in lines if x.get("kind") == "catch_up"]
    mine = [x for x in checks if x["path"] in ("targeted", "all")]; held = [x for x in mine if x["n"] in kept]; both = [x for x in held if x.get("full") is not None]
    lost = [m for x in both for m in x.get("missed") or [] if not m.get("read")]; odd = [m for x in both for m in x.get("missed") or [] if m.get("read")]; over = [x for x in checks if x["path"] in ("near", "found") and x.get("full") is not None]
    sec = lambda k, rows: round(sum((x.get("seconds") or {}).get(k, 0.) for x in rows), 1); found_late = [i for x in lines if x.get("kind") in ("catch_up", "late") for i in x.get("late") or []]
    return dict(checks=len(checks), by_path={p: sum(x["path"] == p for x in checks) for p in sorted({x["path"] for x in checks})}, kept=len([x for x in lines if x.get("kind") == "kept"]), kept_checked=len([x for x in checks if x["n"] in kept]),
                kept_targeted=len(held), compared=len(both), moved_by_full=sum(len(x["full"]) for x in both), missed=len(lost), missed_taught=sum(bool(m.get("taught") or m.get("joined")) for m in lost), missed_answers=sorted({m["i"] for m in lost}), handed_over=len(over), moved_at_hand_over=sum(len(x["full"]) for x in over), found_before_hand_over=sum(len(x.get("found") or []) for x in over),
                judged_differently=len(odd), edits_with_a_miss=sum(any(not m.get("read") for m in x.get("missed") or []) for x in both), still_open=max((len(x.get("still") or []) for x in both), default=0),
                answers_guarded=round(sum(x["guarded"] for x in mine) / len(mine), 1) if mine else 0, answers_read=round(sum(x["read"] for x in mine) / len(mine), 1) if mine else 0, errors=sum(x["path"] == "error" or bool(x.get("error")) for x in checks),
                catch_ups=len(ups), read_late=sum(x.get("read", 0) for x in ups), late=len(found_late),
                seconds=dict(targeted=sec("targeted", checks), full=sec("full", checks), silent=sec("silent", checks), catch_up=round(sum(x.get("seconds", 0.) for x in ups), 1)))


def replay(line, least=LEAST, part=PART, most=MOST, probe=PROBE, fresh=FRESH, safe=SAFE, noise=NOISE, firm=FIRM, rounds=ROUNDS):
    """One logged check, decided again with other numbers, from what shadow mode wrote down: which answers would have been read, and which of the
    moved ones would have been left unread. Needs a line with `rows` and the full check's leads in it. Returns None for a line without them."""
    R = line.get("rows")
    if not R or R.get("after") is None or line.get("full") is None: return None
    ids = list(R["i"]); at = {i: k for k, i in enumerate(ids)}; lead = {i: R["lead"][at[i]] for i in ids}; push = {i: R["push"][at[i]] for i in ids}; after = {i: R["after"][at[i]] for i in ids}
    owed = {int(k): v for k, v in (R.get("owed") or {}).items()}; read = set(R.get("near") or []) & set(ids); taught = [i for i in (R.get("fresh") or []) if i in at][-fresh:] if fresh else []; top = max(push.values(), default=0.)
    def measured(): r = sorted(read); return scale([push[i] for i in r], [lead[i] for i in r], [after[i] for i in r], most=top, noise=noise, firm=firm)
    (g, dr), asked = measured(), []
    for turn in range(1 + rounds):
        pick, _ = choose(ids, lead, push, read, taught, owed, g, dr, first=not turn, least=least, part=part, most=most, probe=probe, safe=safe, noise=noise)
        if not pick: break
        asked += pick; read |= set(pick); g, dr = measured()
    return dict(n=line.get("n"), read=len(read), asked=len(asked), guarded=len(ids), missed=[i for i in line["full"] if i in at and i not in read], gain=g, drift=dr)


def what_if(lines, **numbers):
    """Every kept, targeted check of a shadow log decided again with other numbers. Says how many moved answers would have been left unread and how
    many answers a check would have read on average, so the numbers can be tuned without running the model again."""
    kept = {x.get("check") for x in lines if x.get("kind") == "kept"}; got = [r for r in (replay(x, **numbers) for x in lines if x.get("kind") == "check" and x.get("n") in kept) if r]
    return dict(checks=len(got), missed=sum(len(r["missed"]) for r in got), read=round(sum(r["read"] for r in got) / len(got), 1) if got else 0, guarded=round(sum(r["guarded"] for r in got) / len(got), 1) if got else 0)


def holds_at_last(lead, own_len, longest, moved):
    """The one cheap proof there is, for an edit in the last block. `moved` is how far the answer word's state has gone after the final norm.
    No word's score can rise against the answer's by more than (the length of the answer word's own row of the output table plus the longest row)
    times that distance, so a lead larger than this is still a lead. A cap on the scores or a different stop word does not weaken it: the cap
    keeps the order of the words and only shrinks the lead that is measured. It says nothing when the lead is smaller: then the answer is read."""
    return float(lead) > (float(own_len) + float(longest)) * float(moved)
