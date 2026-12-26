"""Duet Trainer v10, idea 4: the setting exam_in_ram. Exams are sat on the weights in memory; the clean reload is the proof when an exam reaches the
pass mark and at the end of the lesson. If the file answers differently from memory it is said loudly and the file's answers count.
Made-up learner and a toy model with real tensors. No real model, no keys.   python tests/test_duet11_idea4.py"""
import os, runpy, sys, types, io, contextlib, json, tempfile
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
with contextlib.redirect_stdout(io.StringIO()): T = types.SimpleNamespace(**runpy.run_path(os.path.join(os.path.dirname(os.path.abspath(__file__)), "test_duet11_meaning.py")))
import torch
torch.set_num_threads(2)
from art_server.duet_trainer_v11 import method as M, chapter as C, settings as SE, cold, timing
from art_server.duet_trainer_v11.voice import Voice
from art_server.engine.loop import Stop
H = T.H; NS = types.SimpleNamespace

# ---------- 1. the setting ----------
assert SE.DEFAULTS["exam_in_ram"] is False and SE.merge({})["exam_in_ram"] is False and SE.merge(dict(exam_in_ram=True))["exam_in_ram"] is True and "exam_in_ram" in SE.HELP
for bad in ("on", 1, None):
    try: SE.merge(dict(exam_in_ram=bad)); raise SystemExit("a value that is not on or off was taken")
    except ValueError: pass
QLP = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "tools", "quick_lesson.py")   # the local lesson driver, where there is one
QL = types.SimpleNamespace(**runpy.run_path(QLP)) if os.path.exists(QLP) else NS(asked_for=lambda a, d: dict(exam_in_ram=a.more[0].endswith("=on")))
UI = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "art_server", "duet_trainer_v11", "ui"); assert 'id="examram"' in open(os.path.join(UI, "index.html")).read() and 'exam_in_ram: $("examram").checked' in open(os.path.join(UI, "app.js")).read()   # its box on the page
assert QL.asked_for(NS(more=["exam_in_ram=on"], recheck=None), SE.merge({})) == dict(exam_in_ram=True) and QL.asked_for(NS(more=["exam_in_ram=off"], recheck=None), SE.merge({})) == dict(exam_in_ram=False)
print("1. exam_in_ram is a setting that starts off, takes only on or off, and the lesson driver's --set exam_in_ram=on reaches it")


# ---------- 2. the lesson flow, on the made-up learner ----------
def play(plan, on, rounds=3, file=None, heal=True, fail=False, end_file=None, tamper=None, end_stop=False):
    """plan: how many of twelve each exam misses in memory. file(k, rows): what the saved file answers at exam k's proof, when not the same.
    end_file(rows): the same for the end of the lesson. tamper(k, s, mind): called as exam k is handed out. The record names a saved state, as it does before any real exam. Returns the chapter and what was called, in order."""
    mind = {"Lesson?": "precipitation"}; r = T.Reader(); s = T.make(mind, r, ["Lesson?"]); n = [0]; fixed = []; r.counter.limit = 40; calls = []; logs = []; s.log = logs.append; s.logs = logs
    s.R.update(stage="exam", round=1, old_score="0/1", teaching=False, todo=["p"], state="state/1"); s.cfg["rounds"] = rounds; M.tiny_edit = H.edits(mind, lambda q: {q: "precipitation"} if heal else None, fixed)
    if on is not None: s.cfg["exam_in_ram"] = on
    def exam():
        if n[0] >= len(plan): return None
        qs = [f"Exam{n[0]} number{i}?" for i in range(12)]; mind.update({q: "boiling" if i < plan[n[0]] else "precipitation" for i, q in enumerate(qs)}); n[0] += 1; tamper and tamper(n[0], s, mind); return [s.item("p", q) for q in qs]
    no = H.say("something else"); before = lambda rows: [dict(x, **no, **M.score(no, x)) for x in rows]
    def in_ram(rows, old, phase=None):
        calls.append(("memory", len(rows), len(old)))
        if end_stop and not rows: raise Stop("stopped at your request")
        return in_ram_(rows, old)
    def in_ram_(rows, old): s.R["reason"] = None if rows else s.R.get("reason"); return s.D.ask(rows + old), before(rows)
    def reload(rows, e=0, **k):
        calls.append(("clean", e, len(rows) - e, dict(k)))
        if fail: raise RuntimeError("The saved weights could not be reloaded for the check.")
        if not k: s.R["reason"] = None
        got = s.D.ask(rows); alt = (file(len(s.R["exams"]), got) if file and e else end_file(got) if end_file and not e else None) or got; return alt, ([] if k.get("proof") else before(rows[:e]))
    s.exam, s.in_ram, s.reload, s.write, s.no_exam, s.sig = exam, in_ram, reload, lambda *a, **k: None, lambda: "Nobody could write a new exam.", lambda: [len(fixed)]
    s.run_all(); return s, calls, [(e["score"], e["of"]) for e in s.R["exams"]], mind

# setting off, and a chapter that does not know the setting at all: the reload at every exam, called exactly as before, and nothing new in the record
for on in (None, False):
    s, calls, ex, _ = play([3, 1, 0], on, rounds=4)
    assert calls == [("clean", 12, len(c[2:3]) and c[2], {}) for c in calls] and [c[0] for c in calls] == ["clean"] * 3 and ex == [(9, 12), (11, 12), (12, 12)] and s.R["status"] == "passed", (calls, ex)
    assert not any("sat" in e for e in s.R["exams"]) and not any(k in s.R for k in ("proved", "end_proof", "ram_mismatch")) and all("reloaded in a clean process, help off" in x for x in s.logs if x.startswith("sealed exam")), s.logs
print("2. off: every exam reloads in a clean process, the reload is called as it always was, and the record holds nothing new")

# setting on: the same lesson, the same scores. Exam 1 (9 of 12) in memory only. Exams 2 and 3 reach the mark: memory, then the clean proof
s, calls, ex, _ = play([3, 1, 0], True, rounds=4); kinds = [(c[0], c[1]) for c in calls]
assert ex == [(9, 12), (11, 12), (12, 12)] and s.R["status"] == "passed" and s.R["passed"]["exam"] == 2, (ex, s.R.get("note"))
assert kinds == [("memory", 12), ("memory", 12), ("clean", 12), ("memory", 12), ("clean", 12)] and all(c[3] == dict(proof=True) for c in calls if c[0] == "clean"), calls
sat = [e["sat"] for e in s.R["exams"]]; assert sat[0]["proof"] is None and sat[1]["proof"]["same"] and sat[2]["proof"]["same"] and all(x["where"] == "memory" for x in sat), sat
assert s.R["end_proof"] == dict(ran=False, why="the last clean reload proved these very weights") and "ram_mismatch" not in s.R, s.R["end_proof"]
L_ = [x for x in s.logs if x.startswith("sealed exam")]; assert "below the pass mark" in L_[0] and "proved by a clean reload" in L_[1] and "proved by a clean reload" in L_[2], L_
print("3. on: below the pass mark an exam is sat in memory only; at the pass mark the saved file sits it again in a clean process; proved weights are not reloaded again at the end")

# no exam reaches the mark: no clean reload at any exam, and one at the very end, for the protected answers alone
s, calls, ex, _ = play([3, 3], True, rounds=2); kinds = [(c[0], c[1]) for c in calls]
assert ex == [(9, 12), (9, 12)] and s.R["status"] == "open" and kinds[:2] == [("memory", 12), ("memory", 12)] and kinds[2:] == [("memory", 0), ("clean", 0)] and calls[-1][3] == dict(proof=True), calls
E = s.R["end_proof"]; assert E["ran"] and E["same"] and E["held"] == E["asked"] == calls[-1][2] > 0 and not E["newly_out"] and s.R["proved"] == s.sig(), E
print("4. on: a lesson that never reaches the pass mark reloads once, at its very end, and asks every protected answer there")

# the pass, then a repair, then the last exam below the mark and another repair: the end is proved again, because the weights changed since the proof
s, calls, ex, _ = play([1, 3], True, rounds=2); kinds = [(c[0], c[1]) for c in calls]
assert ex == [(11, 12), (9, 12)] and kinds == [("memory", 12), ("clean", 12), ("memory", 12), ("memory", 0), ("clean", 0)] and s.R["end_proof"]["ran"] and s.R["status"] == "passed", (kinds, ex, s.R["end_proof"])
print("5. on: weights edited after the proof are proved again at the end of the lesson")

# the file answers one exam question differently from memory: said loudly, and the file's answer is the one that counts
def one_wrong(k, rows): bad = H.say("boiling"); return [dict(rows[0], **bad, **M.score(bad, rows[0]))] + rows[1:] if k == 1 else None
s, calls, ex, _ = play([0, 0], True, file=one_wrong)
assert ex[0] == (11, 12) and s.R["exams"][0]["replies"][0] == "boiling" and not s.R["exams"][0]["hits"][0] and s.R["exams"][0]["sat"]["proof"]["same"] is False, (ex, s.R["exams"][0]["sat"])
assert len(s.R["ram_mismatch"]) == 1 and s.R["ram_mismatch"][0]["differ"][0]["part"] == "exam" and s.R["ram_mismatch"][0]["differ"][0]["file"] == "boiling" and any(x.startswith("WARNING: MEMORY AND THE SAVED FILE DISAGREE at exam 1") for x in s.logs), s.logs
assert any(e["kind"] == "stage" and "MEMORY AND THE SAVED FILE DISAGREE" in e["text"] for e in s.events()) and ex[1] == (12, 12) and s.R["status"] == "passed"
print("6. on: a file that answers an exam question differently is named loudly in the log, on the page and in the record, and its answer is the one scored")

# the file has lost a protected answer memory still gives, at the proof of a perfect exam: the file counts, so the lesson goes on exactly as it
# does today when the reload at an exam finds an answer gone
def old_lost(k, rows): bad = H.say("snow"); return rows[:12] + [dict(rows[12], **bad, **M.score(bad, rows[12]))] + rows[13:] if k == 2 and len(rows) > 12 else None
s, calls, ex, _ = play([1, 0], True, file=old_lost); E2 = s.R["exams"][1]; d = s.R["ram_mismatch"][0]["differ"]
assert ex == [(11, 12), (12, 12)] and (E2["old_kept"], E2["old_of"]) == (11, 12) and E2["sat"]["proof"]["same"] is False and len(d) == 1 and d[0]["part"] == "old" and d[0]["memory"] == "precipitation" and d[0]["file"] == "snow", (ex, E2, d)
assert s.R["passed"]["exam"] == 1 and s.R["more_to_do"] and any("DISAGREE at exam 2" in x for x in s.logs) and "protected answers right: 11/12" in [x for x in s.logs if x.startswith("sealed exam 2")][0], (s.R["passed"], s.logs)
o, _, exo, _ = play([1, 0], False, file=old_lost); same = lambda a, b: all(a.R.get(k) == b.R.get(k) for k in ("status", "note", "more_to_do", "carried", "left_out", "round")) and [(e["score"], e["of"], e["old_kept"], e["old_of"], e["replies"], e["hits"]) for e in a.R["exams"]] == [(e["score"], e["of"], e["old_kept"], e["old_of"], e["replies"], e["hits"]) for e in b.R["exams"]]
assert exo == ex and same(s, o), (s.R.get("note"), o.R.get("note"))
print("7. on: a protected answer the file no longer gives is counted as the file gives it, and the lesson goes on just as it does with a reload at every exam")

# the clean process breaks off during the proof: nothing counts, the questions go back, and Resume gives the very same exam
try: play([0], True, fail=True); raise SystemExit("a broken proof went unnoticed")
except RuntimeError as e: assert "could not be reloaded" in str(e)
print("8. on: a proof that cannot run stops the lesson as a broken reload always did; a pass is never taken on memory's word alone")

# the end of the lesson: the file does not give a protected answer memory gives. Said loudly, saved by name, and the lesson still ends
def end_lost(rows): bad = H.say("snow"); return [dict(rows[0], **bad, **M.score(bad, rows[0]))] + rows[1:]
s, calls, ex, _ = play([3, 3], True, rounds=2, end_file=end_lost); E = s.R["end_proof"]
assert E["ran"] and not E["same"] and E["held"] == E["asked"] - 1 and E["newly_out"] == [s.D.rows[s.D.guarded[0]]["q"]] and s.D.guarded[0] in s.D.out and s.R["carried"] == E["newly_out"] and s.R["left_out"] == E["newly_out"], (E, s.R["carried"])
assert any("DISAGREE at the end of the lesson" in x for x in s.logs)
print("9. on: at the end of the lesson an answer the file does not give is said loudly and saved by name as one to adjust")

# an old answer an earlier subject left out is no bar for a pass. So it is none for the proof either: the pass is still proved by the file
def earlier(k, s, mind):
    if k == 2: i = s.D.guarded[0]; q = s.D.rows[i]["q"]; mind[q] = "snow"; s.R["was_out"] = [q]; s.D.out.add(i)
s, calls, ex, _ = play([3, 0], True, tamper=earlier); E2 = s.R["exams"][1]
assert ex == [(9, 12), (12, 12)] and [(c[0], c[1]) for c in calls] == [("memory", 12), ("memory", 12), ("clean", 12)] and E2["sat"]["proof"]["same"] and E2["old_kept"] == E2["old_of"] - 1 and s.R["status"] == "passed" and s.R["passed"]["exam"] == 2, (calls, ex, E2, s.R.get("note"))
# one that moved in this subject: memory itself says it is no pass yet, so nothing is reloaded for it, and the reason is written down
def here(k, s, mind):
    if k == 2: i = s.D.guarded[0]; mind[s.D.rows[i]["q"]] = "snow"
s, calls, ex, _ = play([3, 0], True, tamper=here); E2 = s.R["exams"][1]
assert ex[:2] == [(9, 12), (12, 12)] and [(c[0], c[1]) for c in calls][:2] == [("memory", 12), ("memory", 12)] and E2["sat"]["proof"] is None and "moved" in E2["sat"]["why"] and (s.R.get("passed") or {}).get("exam") != 2, (calls, ex, E2, s.R.get("passed"))
assert any("no clean reload: a protected answer has moved" in x for x in s.logs if x.startswith("sealed exam 2")), s.logs
print("10. on: the proof follows the pass rule itself: an answer an earlier subject left out does not stop it, one that moved here means no pass and no reload")

# a passed lesson whose end proof finds an answer gone: the pass stands, it is named in the note, and the lesson is one that goes on
s, calls, ex, _ = play([1, 3], True, rounds=2, end_file=end_lost)
assert s.R["status"] == "passed" and s.R["more_to_do"] and "At the very end the saved file" in s.R["note"] and s.R["end_proof"]["newly_out"] == s.R["left_out"] and len(s.R["left_out"]) == 1, (s.R["note"], s.R["end_proof"])
# a stop while the end is being proved: written down, and the stop goes on up
box = []
try: play([3, 3], True, rounds=2, end_stop=True, tamper=lambda k, s, mind: box.append(s)); raise SystemExit("the stop was swallowed")
except Stop: assert box[0].R["end_proof"] == dict(ran=False, failed="stopped before it was done") and box[0].R["status"] == "open", box[0].R.get("end_proof")
s = box[0]; no = H.say("something else"); s.in_ram = lambda rows, old, phase=None: (s.D.ask(rows + old), []); s.run_all()   # Resume: the lesson is over, and the proof that was cut short is done now
assert s.R["end_proof"]["ran"] and s.R["end_proof"]["same"] and s.R["end_proof"]["held"] == s.R["end_proof"]["asked"] > 0 and s.R["left_out"] == [] and s.R["status"] == "open", s.R["end_proof"]
n = len(s.logs); s.run_all(); assert len(s.logs) == n   # and only once
print("11. on: an answer the file does not give at the end is named in the note and the pass stands; a stop during the end proof is written down, and Resume does that proof")


# ---------- 3. the sitting itself, on a toy model with real tensors: memory against a clean copy ----------
class Toy:
    """Counts down from the last word of the question. Its one weight says how: by ones untouched (weight 0), by twos once taught (weight 1). Word 0 is the stop."""
    stops, maxnew, nb, d_in, d_out, store_dtype = {0}, 40, 1, 1, 1, torch.bfloat16
    tok = type("T", (), dict(decode=lambda s, t, **k: " ".join(map(str, t))))()
    def __init__(s): s.lin = torch.nn.Linear(1, 1, bias=False); s.lin.weight.requires_grad_(False); s.lin.weight.data.zero_(); s.layers = [s.lin]; s.asked = []
    def dp(s, b): return s.lin
    def encode(s, q): return [int(x) for x in q.split() if x.isdigit()]
    def dec(s, input_ids, past_key_values, use_cache): s.asked.append(float(s.lin.weight[0, 0])); return type("O", (), dict(past_key_values=1, last_hidden_state=input_ids[:, :, None].float()))()
    def logits_of(s, h): v = h[:, 0].long(); return torch.nn.functional.one_hot((v - 1 - int(round(float(s.lin.weight[0, 0])))).clamp(min=0), 60).float()
    def same_reply(s, qs, toks): return [r["stop"] and r["tokens"] == list(t) for r, t in zip(type(s).plain(s, qs), toks)]
    def plain(s, qs):
        out = []
        for q in qs:
            v, o = s.encode(q)[-1], []
            while True:
                v = max(0, v - 1 - int(round(float(s.lin.weight[0, 0]))))
                if v == 0: break
                o.append(v)
            out.append(dict(text=" ".join(map(str, o)), stop=True, tokens=o))
        return out

def item(q, forms): return dict(q=q, forms=forms, rivals=[], term=forms[0], cid="c")
def lesson(moved=False):
    """A lesson's memory: the weight was edited from 0 to 1 and saved. `moved`: the desk's own reading says the second protected answer's lead is gone."""
    d = tempfile.mkdtemp(); L = Toy(); V = Voice(L, os.path.join(d, "stream.json")); base = {0: L.lin.weight.detach().to(L.store_dtype, copy=True)}; L.lin.weight.data.fill_(1.)
    old = [dict(item("11", ["9 7 5 3 1"]), tokens=[9, 7, 5, 3, 1], text="9 7 5 3 1"), dict(item("21 6", ["4 2"]), tokens=[4, 2], text="4 2"), dict(item("8", ["5 2"]), tokens=[5, 2], text="5 2")]   # the last one is not what it says now: 6 4 2
    rows = [dict(r, tg=r["tokens"] + [0], quiet=False) for r in old] + [dict(item("30", ["x"]), tg=[1, 0], tokens=[1], quiet=True)]
    D = NS(family=[0], trial=[0], base=base, voice=V, near="set", rows=rows, guarded=[0, 1, 2], now=[1., -1. if moved else 1., -1., 1.], unread=set(), behind=lambda: False, fast=lambda want=True: contextlib.nullcontext())
    s = NS(D=D, L=L, cfg=dict(general=False), way="one", R={}, B=NS(sat=lambda n, of: seen.append((n, of))), status=lambda **k: None, say=lambda phase, **k: said.append(phase), open_book=lambda rows: [f"Facts: one two\nQuestion: {r['q']}" for r in rows])
    s.known_old = types.MethodType(C.Chapter.known_old, s); return s, L, old
seen, said = [], []
exam = [item("9", ["7 5 3 1"]), item("12 7", ["5 3 1"]), item("5", ["4"])]
s, L, old = lesson(); w0 = L.lin.weight.detach().clone(); back, was = C.Chapter.in_ram(s, exam, old)
assert torch.equal(L.lin.weight, w0) and float(w0[0, 0]) == 1., "the lesson's own weights must be on the desk again, bit for bit"
assert [r["text"] for r in was] == ["8 7 6 5 4 3 2 1", "6 5 4 3 2 1", "4 3 2 1"] and [bool(r["hit"]) for r in was] == [False, False, True], was   # the untouched model answered these
assert [r["text"] for r in back[:3]] == ["7 5 3 1", "5 3 1", "3 1"] and [bool(r["hit"]) for r in back[:3]] == [True, True, False], back[:3]   # the taught weights answered these
assert [r["text"] for r in back[3:]] == ["9 7 5 3 1", "4 2", "6 4 2"] and [r["q"] for r in back[3:]] == ["11", "21 6", "8"] and len(s.book) == 3 and s.D.near is None and seen == [(1, 3), (2, 3), (3, 3)], (back[3:], seen)
assert "sit" not in s.D.voice.d and said == ["sitting the exam in memory, with no help"] and timing.TOOK[C.IN_RAM] > 0
# a clean copy: the original weights, the saved block put in when the sitting asks for it, and every protected answer read from scratch
def clean_copy(rows, n, proof=False):
    L2 = Toy(); V2 = Voice(L2, os.path.join(tempfile.mkdtemp(), "words.json")); d = dict(rows=json.loads(json.dumps(rows)), exam=n, book=s.open_book(rows[:n]) if n else None, probe=[], **(dict(proof=True) if proof else {}))
    return cold.sit(L2, V2, d, lambda: (L2.lin.weight.data.copy_(w0.to(torch.bfloat16).float()), [0])[1]), L2
out, L2 = clean_copy(exam + old, 3); same = lambda a, b: [(x["q"], x["text"], x["stop"], list(x["tokens"]), bool(x["hit"])) for x in a] == [(x["q"], x["text"], x["stop"], list(x["tokens"]), bool(x["hit"])) for x in b]
assert same(back, out["rows"]) and same(was, out["before"]) and same(s.book, out["book"]) and out["edited"] == [0] and out["probe"] == [0, 0, 0] and C.Chapter.differ(s, back, out["rows"], 3) == []
print("12. toy model: the exam in memory gives word for word what a clean copy gives (untouched model, open book, exam, protected answers), and leaves the weights exactly as they were")

# what memory spends: the protected answers the desk already read are not asked again; the clean copy asks every one of them
s, L, old = lesson(); n0 = len(L.asked); C.Chapter.in_ram(s, [], old, "the end"); spoken = len(L.asked) - n0; assert said[-1] == "the end" and "reason" not in s.R and not hasattr(s, "book")
s, L, old = lesson(); calls = []; L.same_reply = lambda qs, toks: calls.append(len(qs)) or Toy.same_reply(L, qs, toks); C.Chapter.in_ram(s, exam, old); assert calls == [] and spoken == 4, (calls, spoken)   # one changed answer spoken: three words and its stop
out, L2 = clean_copy(old, 0, proof=True); assert out["before"] == [] and out["book"] is None and [r["text"] for r in out["rows"]] == ["9 7 5 3 1", "4 2", "6 4 2"]
print("13. toy model: in memory only an answer whose lead is gone is spoken again; the proof run asks the saved weights alone")

# an answer the desk has not read since an edit was kept is never taken on trust: it is spoken
s, L, old = lesson(); assert sorted(C.Chapter.known_old(s, old)) == [0, 1]   # version 11 reads every protected answer after each edit that is kept, so the desk is never behind
s, L, old = lesson(moved=True); assert sorted(C.Chapter.known_old(s, old)) == [0]; back, _ = C.Chapter.in_ram(s, [], old); assert [r["text"] for r in back] == ["9 7 5 3 1", "4 2", "6 4 2"]
s.D.rows[1]["tg"] = [7, 0]; s.D.now[1] = 1.; assert C.Chapter.known_old(s, old)[1] == dict(text="7", stop=True, tokens=[7])   # an answer now followed in other words is given in those words
print("14. toy model: an answer whose lead is gone is spoken; one followed in new words is given in those words")

# a stop in the middle of the untouched model's answers: the lesson's weights are back before anything else happens
s, L, old = lesson(); w0 = L.lin.weight.detach().clone(); own = s.D.voice.reply_many; n = [0]
def stopping(qs, **k):
    n[0] += 1
    if n[0] == 1: assert float(L.lin.weight[0, 0]) == 0.; raise Stop("stopped at your request")
    return own(qs, **k)
L.reply_many = stopping
try: C.Chapter.in_ram(s, exam, old); raise SystemExit("the stop was swallowed")
except Stop: pass
assert torch.equal(L.lin.weight, w0) and "sit" not in s.D.voice.d
print("15. toy model: a stop while the untouched model answers puts the lesson's own weights back at once")

# where the two can differ, and what is then reported
a = [dict(q="a", text="x y", stop=True, tokens=[1, 2]), dict(q="b", text="z", stop=True, tokens=[3])]; b = [dict(a[0]), dict(a[1], text="w", tokens=[4])]
assert C.Chapter.differ(None, a, b, 1) == [dict(q="b", part="old", memory="z", file="w")] and C.Chapter.differ(None, a, b[:1], 1)[-1]["part"] == "count" and C.Chapter.differ(None, a, [dict(a[0], stop=False), a[1]], 1)[0]["part"] == "exam"
print("16. a different word, a reply that no longer stops and a missing answer each count as a difference")

# the sums: as_clean switches the model's short cut off for the exam and puts it back, also after an error
mod = types.ModuleType("toy_gated"); took = []
def rule(query, *a, **k): took.append(k.get("chunk_size")); return query
mod.torch_chunk_gated_delta_rule = rule; sys.modules["toy_gated"] = mod; Layer = type("Layer", (torch.nn.Module,), {}); Layer.__module__ = "toy_gated"
LL = NS(layers=[Layer()], dec=torch.nn.Sequential()); M._no_waste(LL); f = mod.torch_chunk_gated_delta_rule; q = torch.zeros(1, 9)
f(q)
with M.as_clean(LL): f(q)
f(q)
try:
    with M.as_clean(LL): raise KeyError
except KeyError: f(q)
with M.as_clean(NS()): pass
with M.as_clean(Toy()): pass
assert took == [9, None, 9, 9], took
print("17. inside an exam in memory the model is asked with the same sums as in a clean process, and the short cut is back afterwards")
print("all good")
