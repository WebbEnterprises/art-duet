"""The targeted check of old answers (recheck.py): after a fix, only the old answers that fix could have moved are asked again, and every
old answer is still read before each exam and before any old answer is adjusted. A setting, off unless it is chosen: with nothing chosen the
trainer asks every old answer after every fix, as before.

The first part is plain Python and numpy: the settings, which answers are chosen and why, what is owed to the ones left unread, the log line
and its summary, and the page's check mark. Each expected value was worked out by hand and is written next to the call.
The last part runs the real model named in ART_TEST_MODEL, or is skipped: the same two fixes with the full check, the targeted check, and the
targeted check with a silent full check behind it give the same weights, and the silent check finds nothing the targeted one missed.
python tests/test_duet10_recheck.py"""
import importlib.util, json, os, sys
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(HERE)
read = lambda *p: open(os.path.join(ROOT, *p), encoding="utf-8").read()


def load(name, *path):
    """One file of the repository as a module by itself, so that nothing else of the package (and no torch) is imported."""
    spec = importlib.util.spec_from_file_location(name, os.path.join(ROOT, *path)); m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m); return m


RC = load("recheck_alone", "art_server", "duet_trainer_v10", "recheck.py")


def refused(f, *a, part=""):
    try: f(*a)
    except ValueError as e: return part in str(e)
    return False


def test_the_mode_setting():
    assert RC.MODES == ("full", "targeted", "shadow") and RC.MODES[0] == "full"
    for v in (None, "", "full", " Full ", "today", "off", "all"): assert RC.mode(v) == "full", v
    for v in ("targeted", "Targeted", "on", "target"): assert RC.mode(v) == "targeted", v
    for v in ("shadow", "targeted+shadow", "targeted_shadow", "Targeted-Shadow"): assert RC.mode(v) == "shadow", v
    assert refused(RC.mode, "sometimes", part="recheck must be one of: full, targeted, shadow.") and refused(RC.mode, "full,targeted")


def test_the_runs_of_a_comparison():
    r = RC.runs("full,full+once,targeted+once,shadow+once")
    assert r == [dict(name="full", recheck="full", once=False), dict(name="full+once", recheck="full", once=True), dict(name="targeted+once", recheck="targeted", once=True), dict(name="shadow+once", recheck="shadow", once=True)]
    assert [x["name"] for x in RC.runs(" shadow , Targeted+ONCE ,, today+once")] == ["shadow", "targeted+once", "full+once"]
    assert refused(RC.runs, "full,full", part="twice") and refused(RC.runs, "", part="No mode") and refused(RC.runs, "full+fast", part="only +once") and refused(RC.runs, "quick")
    assert refused(RC.runs, "full,today", part="twice")   # two names for the same run


def test_what_every_row_starts_with():
    assert RC.shared([[1, 2, 3, 4], [1, 2, 5], [1, 2, 3, 9]]) == 2 and RC.shared([]) == 0 and RC.shared([[7, 8, 9]]) == 3 and RC.shared([[1, 2], [3, 4]]) == 0 and RC.shared([[1, 2], [1, 2, 3]]) == 2


def test_the_push_on_one_answer():
    v = np.array([[9., 1., 2., 3., 4., 8.], [5., 6., 7., 0., 0., 0.]])
    own, rest = RC.per_row(v, [(3, 5), None], skip=1); assert own == [4., None] and rest == [2., None]   # its own words are places 3 and 4. Of its question, places 1 and 2: place 0 is shared by every row
    own, rest = RC.per_row(v, [(3, 5), (1, 3)], skip=0); assert own == [4., 7.] and rest == [9., 5.]
    own, rest = RC.per_row(v, [(1, 3), (2, 2)], skip=4); assert own == [2., 0.] and rest == [0., 0.]   # shared words never reach past the first answer word. An answer with no place of its own has no push
    assert RC.push_of(.2, .7, last=True) == .2 and RC.push_of(.2, .7, last=False) == .7 and RC.push_of(.9, .7, last=False) == .9   # at the last block nothing carries a push from the question to the answer


def test_the_measured_scale():
    g, d = RC.scale([0., 1., 2., .01], [1., 1., 1., 1.], [.9, .5, .7, .8]); assert abs(g - .45) < 1e-9 and abs(d - .15) < 1e-9
    # pushed with some force: the ones at 1 and 2 (5% of the hardest push, 2, is .1). Their leads went .5 and .3, less .05 of noise: .45 for a push of 1, .25 for 2. The other two went .1 and .2: .15 after the noise
    assert RC.scale([], [], []) == (None, 0.)
    g, d = RC.scale([0., 0.], [1., 1.], [.97, .6]); assert g is None and abs(d - .35) < 1e-9   # nothing is pushed: all of it is drift
    g, d = RC.scale([1., 1.], [1., 1.], [.96, 1.04]); assert g == 0. and d == 0.   # inside the rounding noise: no change
    g, d = RC.scale([.5], [1.], [.45], most=100.); assert g is None and abs(d - .5) < 1e-9   # hardly pushed next to the hardest push on any answer: counted as drift
    assert abs(RC.reach_of(2., .3, .1) - 1.4) < 1e-9 and abs(RC.reach_of(2., None, .1) - .2) < 1e-9 and RC.reach_of(0., .3, 0.) == 0.
    assert RC.risk(1., 2.) == .5 and abs(RC.risk(1., 0.) - 20.) < 1e-9 and abs(RC.risk(1., -3.) - 20.) < 1e-9   # no lead at all counts as the noise
    assert [RC.how_many(n) for n in (0, 10, 40, 100, 400)] == [0, 10, 16, 25, 64]


LEAD = {0: 1., 1: 1., 2: .02, 3: .9, 4: 3., 5: .5, 6: 3., 7: 3., 8: 3., 9: 2.}
PUSH = {0: 0., 1: 0., 2: 0., 3: 5., 4: 6., 5: .1, 6: .3, 7: 0., 8: .6, 9: 0.}


def test_which_answers_are_chosen_and_why():
    few = dict(least=2, part=0., most=2, probe=1)
    order, why = RC.choose(range(10), LEAD, PUSH, read={0, 1}, fresh=[9, 0], owed={5: .5}, gain=.1, drift=0., **few)
    assert why == {9: "taught", 2: "thin", 3: "pushed", 5: "pushed", 4: "hardest"}, why
    # 9 was taught last (0 too, but it is read already). 2 has no lead to speak of. 3: twice (.1 a unit of push, times 5) is 1.0, and its lead is .9.
    # 5: this edit could cost it .02, earlier edits may have cost it .5, and its lead is .5. 4 is pushed hardest of all, and second hardest for its lead.
    assert order == [3, 4, 5, 2, 9], order   # the riskiest first: push for the lead it has
    order, why = RC.choose(range(10), LEAD, PUSH, read={0, 1}, fresh=[9], owed={5: .5}, gain=.1, drift=0., first=False, **few); assert order == [3, 5, 2, 9] and 4 not in why   # after the first set, only what the scale flags
    order, why = RC.choose(range(10), LEAD, PUSH, read=set(range(10)), fresh=[9], gain=.1); assert (order, why) == ([], {})
    order, why = RC.choose(range(10), LEAD, PUSH, read={0, 1, 2, 3, 5, 9}, gain=None, drift=1.6, first=False); assert order == [4, 8, 6, 7] and set(why.values()) == {"pushed"}   # a drift of 1.6, doubled, would use up a lead of 3: everyone is asked
    order, why = RC.choose(range(10), LEAD, PUSH, read={0, 1}, gain=0., drift=0., first=True); assert set(order) == {2, 3, 4, 5, 6, 8}   # by rank alone: 16 at least, so every one that is pushed at all, and the thin one
    ids = list(range(200)); lead = [1.] * 200; push = [float(i) for i in range(200)]; order, why = RC.choose(ids, lead, push, gain=0., drift=0.); assert len(order) == 50 and order[0] == 199 and set(why.values()) == {"hardest"}   # by rank alone: a quarter of the 200 unread
    assert json.dumps(why)   # plain enough for the log


def test_cost_and_when_the_full_check_is_cheaper():
    assert RC.cost([(1, 20), (2, 22)], 24) == 14. and RC.cost([], 24) == 0. and RC.cost([(137, 20)], 24) == 137 * 6   # each answer: the blocks from its start to the end, and two more for the vocabulary
    assert RC.worth(6., 10.) and not RC.worth(6.1, 10.) and RC.worth(0., 0.)


def test_what_unread_answers_may_have_lost():
    out = RC.owed_after({1: .2, 2: .3, 9: 1.}, {1, 2, 3}, {2}, {1: 1., 3: 2.}, .1, .05); assert set(out) == {1, 3} and abs(out[1] - .35) < 1e-9 and abs(out[3] - .25) < 1e-9
    # 1 was left unread again: .2 from before and .1 a unit of push plus .05. 2 was read: it starts again from nothing. 3 is new. 9 is no longer in play
    assert RC.owed_after({1: .2}, {1, 2}, set(), {}, None, 0.) == {1: .2} and RC.owed_after(None, {1}, {1}, {1: 5.}, 1., 1.) == {}


def test_which_kept_edit_an_answer_is_traced_to():
    b = RC.blamed({}, {1, 2}, {1: .5, 2: 0.}, "E1", 1); assert b == {1: (.5, "E1", 1)}   # an answer the edit does not push at all is not traced to it
    b = RC.blamed(b, {1, 2}, {1: .3, 2: .2}, "E2", 2); assert b == {1: (.5, "E1", 1), 2: (.2, "E2", 2)}   # the hardest push wins
    assert RC.blamed(b, set(), {}, "E3", 3, most=1) == {2: (.2, "E2", 2)}   # only the last edits are remembered: each holds a copy of a block's weights


def test_moves_the_silent_check_has_seen_before():
    new, still, carry = RC.fresh_moves([3, 4, 5], {5}, {4, 9}); assert (new, still, carry) == ([3], [4], {3, 4})   # 5 is known to the lesson. 4 was counted at an earlier edit. 9 came back by itself
    assert RC.fresh_moves([], set(), {1}) == ([], [], set()) and RC.fresh_moves([1], set(), None) == ([1], [], {1})


def voice_rule():
    """The page's own rule for a reply that goes round in circles, taken out of voice.py as it stands, so that nothing else of that file (and no torch) is loaded."""
    import ast
    f = next(n for n in ast.parse(open(os.path.join(ROOT, "art_server", "duet_trainer_v10", "voice.py")).read()).body if isinstance(n, ast.FunctionDef) and n.name == "looping")
    ns = {}; exec(compile(ast.Module(body=[f], type_ignores=[]), "voice.py", "exec"), ns); return ns["looping"]


def test_a_reply_asked_off_the_page_is_cut_where_the_page_cuts_it():
    looping = voice_rule(); assert looping([7] * 6) and looping([1, 2, 3] * 3) and not looping([1, 2, 1, 2]) and not looping(list(range(30)))   # the package's own test of its rule
    def voiced(tokens):   # what the voice does with one reply: a word is let out, and the reply is over the moment the rule says it goes round
        out = []
        for t in tokens:
            out.append(t)
            if looping(out): return len(out)
        return None
    assert RC.cut_short([7, 9, 7, 9, 7, 9, 4, 4], looping) == 6    # "7 9" three times: stopped at the sixth word, whatever came after
    assert RC.cut_short([3, 7, 7, 7, 7, 7, 7, 5], looping) == 7    # one word six times in a row, after another word
    assert RC.cut_short([8, 8, 3] * 3 + [2], looping) == 9         # three words three times
    assert RC.cut_short([1, 2, 1, 2, 5], looping) is None and RC.cut_short([], looping) is None and RC.cut_short(list(range(30)), looping) is None
    rng = np.random.default_rng(5); cut = 0
    for _ in range(400):
        t = [int(x) for x in rng.integers(0, 2, int(rng.integers(0, 40)))]; k = RC.cut_short(t, looping); assert k == voiced(t), t; cut += k is not None
    assert 100 < cut < 300, cut   # replies of two words only: about half of them go round, so both kinds were tried


def test_ranks_and_the_misses():
    assert RC.ranks([.1, .5, .5, 0.], [10, 11, 12, 13]) == {11: 1, 12: 2, 10: 3, 13: 4} and RC.ranks([3., 9.]) == {1: 1, 0: 2} and RC.ranks([]) == {}
    ids = [1, 7, 8, 9]; lead = {1: 1., 7: .5, 8: .2, 9: 2.}; push = {1: .1, 7: .4, 8: .3, 9: 0.}; after = {1: .9, 7: -.2, 8: -.1, 9: 2.}
    m = RC.missed([7, 8], [8], {1}, ids, lead, push, after, taught={7}, near={1}, names={7: "seven"}, why={1: "thin"}, joined={9})
    assert m == [dict(i=7, name="seven", read=False, rank_by_push=1, rank_by_risk=2, of=4, push=.4, lead_before=.5, lead_after=-.2, taught=True, joined=False, near=False, why=None)], m
    # 8 was found by the targeted check itself, so it is no miss. 7 is pushed hardest of the four, and second hardest for its lead (.4 for .5 against .3 for .2)
    m = RC.missed([7, 9], [], {7}, ids, [0., 1.], {}, None, joined={9}); assert [(x["i"], x["read"], x["joined"], x["push"], x["lead_before"], x["lead_after"]) for x in m] == [(7, True, False, None, None, None), (9, False, True, None, None, None)]
    assert RC.missed([], [], set(), ids, lead, push) == [] and json.dumps(m)


def test_where_a_slip_happened():
    def inner(): raise KeyError("x")
    def outer(): inner()
    try: outer()
    except KeyError as e: w = RC.where(e); one = RC.where(e, most=1)
    assert len(w) == 3 and all(x.startswith("test_duet10_recheck.py:") for x in w) and [x.split(" ")[1] for x in w] == ["test_where_a_slip_happened", "outer", "inner"] and one == w[-1:] and json.loads(json.dumps(w)) == w
    assert RC.where(ValueError("never raised")) == []


def test_the_log_line():
    lost = [dict(i=5, read=False)]
    r = RC.record(3, "shadow", 20, 8, "targeted", 137, 0, 40, 30, {1: "thin", 2: "pushed", 3: "pushed"}, .123456789, .01234567, [], dict(targeted=.123456, silent=1.5), full=[5], lost=lost, at=12.3, late=[], still=[4])
    assert r == dict(kind="check", n=3, at=12.3, mode="shadow", block=20, weights=8, path="targeted", guarded=137, out=0, near=40, asked=30, read=70, why=dict(thin=1, pushed=2), gain=.123457, drift=.0123, found=[], full=[5], missed=lost,
                     seconds=dict(targeted=.123, silent=1.5), rows=None, error=None, late=[], still=[4]), r
    r = RC.record(1, "full", 22, 8, "full", 10, 2, 0, 0, {}, None, 0., [], {}, full=[]); assert r["gain"] is None and r["full"] == [] and r["missed"] is None and r["read"] == 0 and json.loads(json.dumps(r)) == r


def lines():
    """A made-up lesson's log."""
    c = lambda n, path, **k: dict(dict(kind="check", n=n, path=path, guarded=100, read=60, found=[], full=None, missed=None, seconds={}), **k)
    return [dict(kind="start", recheck="shadow"),
            c(1, "targeted", full=[], missed=[], still=[], seconds=dict(targeted=.5, silent=2.)), dict(kind="kept", check=1),
            c(2, "targeted", full=[7], missed=[dict(i=7, read=False, taught=True)], still=[], seconds=dict(targeted=.4, silent=2.1)), dict(kind="kept", check=2),
            c(3, "targeted", full=[9], missed=[dict(i=9, read=False)], seconds=dict(targeted=.4, silent=2.)),   # this edit was not kept
            c(4, "near", found=[3], full=[3, 4], seconds=dict(targeted=.1, full=3.)), dict(kind="kept", check=4),
            c(5, "all", guarded=50, read=50, full=[8], missed=[dict(i=8, read=True)], still=[7], seconds=dict(targeted=.2, silent=1.)), dict(kind="kept", check=5),
            c(6, "error", error="RuntimeError: x", full=[], seconds=dict(targeted=.1, full=3.)), dict(kind="kept", check=6),
            c(7, "targeted", seconds=dict(targeted=.4)), dict(kind="kept", check=7),   # no silent check beside this one
            dict(kind="kept", check=None), dict(kind="catch_up", read=100, unread=40, low=[7], seconds=1.5), dict(kind="late", late=[7])]


def test_what_a_log_adds_up_to():
    s = RC.summary(lines())
    assert s["checks"] == 7 and s["by_path"] == dict(all=1, error=1, near=1, targeted=4) and s["kept"] == 7 and s["kept_checked"] == 6
    assert s["kept_targeted"] == 4 and s["compared"] == 3 and s["moved_by_full"] == 2   # kept on the targeted check: 1, 2, 5 and 7. The silent check ran beside three of them
    assert s["missed"] == 1 and s["missed_answers"] == [7] and s["missed_taught"] == 1 and s["edits_with_a_miss"] == 1 and s["judged_differently"] == 1 and s["still_open"] == 1   # check 3's miss does not count: that edit was not kept
    assert s["handed_over"] == 1 and s["moved_at_hand_over"] == 2 and s["found_before_hand_over"] == 1 and s["errors"] == 1
    assert s["answers_guarded"] == 90. and s["answers_read"] == 58. and s["catch_ups"] == 1 and s["read_late"] == 100 and s["late"] == 1   # over the five targeted checks: four of 100 and one of 50
    assert s["seconds"] == dict(targeted=2.1, full=6.0, silent=7.1, catch_up=1.5), s["seconds"]
    e = RC.summary([]); assert e["checks"] == 0 and e["missed"] == 0 and e["answers_read"] == 0 and e["by_path"] == {} and json.dumps(e)


ROWS = dict(i=[0, 1, 2, 3, 4, 5], lead=[.03, 1., 1., 2., 2., .4], push=[0., 2., 1., .1, 0., .5], after=[.03, .2, .6, 1.99, 2., -.1], near=[0, 1], fresh=[], owed={})


def test_a_logged_check_decided_again_with_other_numbers():
    line = dict(kind="check", n=1, path="targeted", full=[5], rows=ROWS); log = [line, dict(kind="kept", check=1)]
    r = RC.replay(line); assert r["missed"] == [] and r["read"] == 5 and r["asked"] == 3 and r["guarded"] == 6 and abs(r["gain"] - .9) < 1e-9, r
    # the two at risk were read: one lead went from 1 to .2 under a push of 2, so .375 a unit after the noise. Doubled, that would use up the .4 of answer 5 under its push of .5: it is asked, and found.
    # Measured again with 5 among the ones read, the scale is .9 a unit (its lead went .5 under a push of .5), and nobody else is flagged
    r = RC.replay(line, least=0, part=0., most=0, probe=0, safe=0.); assert r["missed"] == [5] and r["read"] == 2 and r["asked"] == 0   # with no margin and nothing asked by rank, it is missed
    assert RC.what_if(log) == dict(checks=1, missed=0, read=5.0, guarded=6.0) and RC.what_if(log, least=0, part=0., most=0, probe=0, safe=0.) == dict(checks=1, missed=1, read=2.0, guarded=6.0)
    assert RC.replay(dict(kind="check", n=2, full=[5])) is None and RC.replay(dict(kind="check", n=2, full=None, rows=ROWS)) is None and RC.what_if([line]) == dict(checks=0, missed=0, read=0, guarded=0)   # not kept: not counted
    line2 = dict(line, rows=dict(ROWS, owed={"3": 1.96}, fresh=[4])); r = RC.replay(line2, least=0, part=0., most=0, probe=0, safe=0.); assert r["read"] == 4 and r["missed"] == [5]   # 3 is owed nearly all its lead, and 4 was taught last: both are asked


def test_the_one_cheap_proof_at_the_last_block():
    """For an edit in the last block: a lead larger than (the answer word's row of the table plus the longest row) times how far the answer
    word's state moved after the final norm is still a lead. Checked against the real change on random tables, with and without a cap on the scores."""
    rng = np.random.default_rng(0); proved = 0
    norm = lambda u: u / np.sqrt((u ** 2).mean() + 1e-6)
    for trial in range(400):
        d, V = 24, 60; W = rng.standard_normal((V, d)); u = rng.standard_normal(d) * 3; cap = None if trial % 2 else 30.; score = lambda x: W @ x if cap is None else np.tanh(W @ x / cap) * cap
        x0 = norm(u); s0 = score(x0); y = int(s0.argmax()); lead0 = float(s0[y] - np.delete(s0, y).max())
        x1 = norm(u + rng.standard_normal(d) * rng.choice([.01, .05, .2, 1.])); s1 = score(x1); lead1 = float(s1[y] - np.delete(s1, y).max())
        ok = RC.holds_at_last(lead0, np.linalg.norm(W[y]), np.linalg.norm(W, axis=1).max(), np.linalg.norm(x1 - x0))
        if ok: proved += 1; assert lead1 > 0, (trial, lead0, lead1)
    assert proved >= 20, proved   # and it is not empty: small moves are proved safe
    assert not RC.holds_at_last(.5, 1., 1., .3) and RC.holds_at_last(.7, 1., 1., .3)


def test_the_settings_the_trainer_reads():
    """recheck and check_once are settings like the others: a default that changes nothing, a list of choices, a line of help, and a plain refusal."""
    if ROOT not in sys.path: sys.path.insert(0, ROOT)
    from art_server.duet_trainer_v10 import settings as SE, forks as FK
    assert SE.DEFAULTS["recheck"] == "full" and SE.DEFAULTS["check_once"] is False and SE.CHOICES["recheck"] == RC.MODES and SE.HELP["recheck"] and SE.HELP["check_once"]
    for fork in FK.FORKS: m = SE.merge(None, fork); assert m["recheck"] == "full" and m["check_once"] is False, fork   # nothing asked: today's way, on every fork
    m = SE.merge(dict(recheck="shadow", check_once=True)); assert m["recheck"] == "shadow" and m["check_once"] is True and SE.merge({})["cache"] is True
    assert refused(SE.merge, dict(recheck="sometimes"), part="recheck must be one of: full, targeted, shadow.") and refused(SE.merge, dict(check_once="yes"), part="check_once must be on or off.") and refused(SE.merge, dict(recheck=True))
    for k in ("recheck", "check_once"): assert k not in SE.LIMITS


def test_the_check_mark_on_the_page():
    """One check mark, off unless the saved choice says targeted. Ticked, it sends the targeted check with one read for each fix, the pair that was run on whole lessons."""
    page, js = read("art_server", "duet_trainer_v10", "ui", "index.html"), read("art_server", "duet_trainer_v10", "ui", "app.js")
    assert page.count('id="targeted"') == 1 and '<input type="checkbox" id="targeted" checked' not in page
    assert '$("targeted").checked = s.recheck === "targeted" || s.recheck === "shadow"' in js and 'check_once: $("targeted").checked' in js and ': "full", check_once' in js
    w = read("art_server", "duet_trainer_v10", "worker.py"); assert w.count('recheck=cfg["recheck"], once=cfg["check_once"]') == 1 and w.count("PS.start(M, L, ") == 1   # beside the answer paths, not in their place


def test_the_real_model():
    """The same two fixes three ways. Skipped where there is no model."""
    P = os.environ.get("ART_TEST_MODEL", os.path.join(os.environ.get("ART_DATA_DIR", "./art-data"), "models", "Qwen3.5-0.8B"))
    if not os.path.isdir(P): print("skipped: no model here"); return
    import time, torch
    if ROOT not in sys.path: sys.path.insert(0, ROOT)
    from art_server.duet_trainer_v10 import method as M
    from art_server.engine.learner import Learner
    L = Learner(P, nthreads=4); Q = ["What is the capital of France?", "How many legs does a spider have?", "What gas do plants take in?", "What is frozen water called?", "What do bees make?", "What color is grass?", "Which planet do we live on?", "What do we call a baby cat?", "What is 2 plus 2?", "What do cows drink?",
                                     "What do we call frozen rain?", "How many days are in a week?", "What is the opposite of hot?", "What animal says moo?", "What do we breathe?", "What comes after Monday?", "What shape is a ball?", "What is the color of the sky?", "What do birds lay?", "How many wheels does a bike have?"]
    it = lambda q, r: dict(q=q, forms=[r["text"].strip()], term="x", cid="c", rivals=[], tokens=r["tokens"]); items = [it(q, r) for q, r in zip(Q, L.reply_many(Q, maxnew=12))]
    base = {b: L.dp(b).weight.detach().clone() for b in range(L.nb)}; got = {}
    for name, mode, once in (("full", "full", False), ("targeted", "targeted", True), ("shadow", "shadow", True)):
        for b, w in base.items(): L.dp(b).weight.data.copy_(w)
        log = []; D = M.Desk(L, items[:16], items[16:], log=lambda *a: None, recheck=mode, once=once); D.told = log.append; D.strict = True   # a slip in the check's own working stops the test
        q = "What do we call the ups and downs of the economy over time?"; a = "business cycle"; row = M.row_of(L, dict(q=q, forms=[a], rivals=[], term=a, cid="c"), L.target_ids("A", a)); t = time.time()
        r = M.tiny_edit(D, [row]); D.settle_in(D.trial[0])
        q2, a2 = "Which map colors each area by its number?", "choropleth map"; row2 = M.row_of(L, dict(q=q2, forms=[a2], rivals=[], term=a2, cid="d"), L.target_ids("A", a2)); r2 = M.tiny_edit(D, [row2], hold=[D.rows[1], D.rows[4], row]); D.settle_in(D.trial[0])
        late = D.catch_up(); assert not D.behind()   # before an exam nobody is left unread
        got[name] = dict(fix=(r["ok"], r.get("block"), r.get("weights")), second=(r2["ok"], r2.get("block"), r2.get("weights")), late=late, out=sorted(D.out), W={b: L.dp(b).weight.detach().clone() for b in base}, s=time.time() - t,
                         checks=[x for x in log if x.get("kind") == "check"], sum=RC.summary(log))
    A = got["full"]; assert A["fix"][0] and A["second"][0], (A["fix"], A["second"])
    for name in ("targeted", "shadow"):
        B = got[name]; assert B["fix"] == A["fix"] and B["second"] == A["second"], (name, A["fix"], B["fix"], A["second"], B["second"])
        assert all(torch.equal(A["W"][b], B["W"][b]) for b in base), f"{name}: other weights than the full check"
        assert B["out"] == A["out"] and B["checks"] and not B["sum"]["errors"], (name, A["out"], B["out"], B["sum"])
    S = got["shadow"]["sum"]; assert S["missed"] == 0, S   # the silent full check found nothing the targeted one had not
    print(f"same fixes three ways: {A['fix'][2]} weights in block {A['fix'][1]}, then {A['second'][2]} in block {A['second'][1]}; every weight identical; targeted check read {S['answers_read']:.0f} of {S['answers_guarded']:.0f} old answers on average and missed {S['missed']}; "
          + ", ".join(f"{n} {got[n]['s']:.1f} s" for n in got))


def main():
    for name, f in list(globals().items()):
        if name.startswith("test_"): f(); print("ok", name)
    print("PASS")


if __name__ == "__main__": main()
