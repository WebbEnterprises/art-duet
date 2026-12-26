"""What the public page is given. Built field by field from the files a lesson already writes, so nothing reaches a visitor unless a line
here names it. No web framework in this file: it only reads, and it never takes anything from the visitor.

Never sent: which run it is, who the helpers are, keys, settings, prompts, the log, why a lesson stopped, file names, or the name typed for a run."""
import hashlib, json, os, re, time

ENGINE = re.compile(r"duet_trainer_v(?:[89]|[1-9]\d)")                             # V8 and the trainers that follow it write the same kind of record
JOBS = ("teacher", "exam writer", "grader", "reviewer", "question checker")          # the minds around the learner, by the job they do
_SAME = {"examiner": "exam writer", "checker": "question checker"}
_JOB = "|".join(sorted(JOBS + tuple(_SAME), key=len, reverse=True))
_NAMED = re.compile(r"\b([Tt]he (?:%s))\s*\((?:[^()]|\([^()]*\))*\)" % _JOB)        # "the grader (Some Name)" becomes "the grader"
_ASKED = re.compile(r"^Asked the (%s)\b" % _JOB)
_BAD = re.compile(r"://|@|Traceback|\.py\b|\.json\b|\.safetensors|/(?:data|home|mnt|tmp|var|opt|srv|app)/|\bsk-[A-Za-z0-9]|api[_ -]?key|password|token=", re.I)
_BY = {"the answer key", "the grader", "the reviewer", "the reviewer's list", "the lesson's own true sentences", "the question checker", "the exam writer", "the teacher"}
_SAVED = re.compile(r"([\d,]+) weights now differ")
_HELD = re.compile(r"([\d,]+) of ([\d,]+) old answers held")
_EXAM = re.compile(r"Before the lesson it got (\d+) of these (\d+) exam questions right, now (\d+)")
# What each moment in a question's history leaves it as. wrong is red, redo is yellow, right and saved are green.
_AFTER = dict(missed="wrong", open="wrong", fixing="redo", trim="redo", clearer="redo", right="right", saved="saved", aside="aside")
_SHOWN = ("stage", "reviewed", "repair", "word", "trim", "fixed", "numbers", "saved", "approved", "missed", "broke", "agent", "review")
_KINDS = ("lesson", "new", "exam", "old")
_TITLE = re.compile(r"^MMLU \d+:\s*")                                                 # "MMLU 8: Geography" reads as "Geography"
TRIAL = (6 / 24, 10 / 24, 14 / 24, 17 / 24, 20 / 24, 22 / 24)                          # where in the model a tiny edit may land: the trainer's own TRIAL_AT (a test keeps the two the same)
MOST_NODES, MOST_STORY, MOST_EVENTS = 700, 16, 900


def _read(path, default=None):
    try:
        with open(path, encoding="utf-8") as f: return json.load(f)
    except (OSError, ValueError): return default


def _int(v, default=0):
    try: return int(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else int(str(v).replace(",", ""))
    except (TypeError, ValueError): return default


def clean(text, cap=300, hide=()):
    """A line that may be shown: helper names taken out, cut to length, and dropped whole when it looks like anything but plain words."""
    if not isinstance(text, str): return None
    t = _NAMED.sub(lambda m: m.group(1), text)
    for h in hide:
        if h and len(h) > 2: t = re.sub(re.escape(h), "a helper", t, flags=re.I)
    t = " ".join(t.split())[:cap]
    return None if not t or _BAD.search(t) else t


def by(text, hide=()):
    t = clean(text, 60, hide)
    if not t: return None
    t = _SAME.get(t[4:], t[4:]) if t.lower().startswith("the ") else t
    t = "the " + t if not t.startswith("the ") else t
    return t if t in _BY else "a helper"


def _events(d):
    out = []
    try:
        with open(os.path.join(d, "events.jsonl"), encoding="utf-8") as f:
            for line in f:
                try: e = json.loads(line)
                except ValueError: continue
                if isinstance(e, dict) and isinstance(e.get("at"), (int, float)): out.append(e)
    except OSError: pass
    return out


def snapshot(d, mode="replay", hide=(), now=None):
    """Everything the page draws, for the lesson kept in folder d. mode is "live" while it runs, "replay" for a finished one."""
    board = _read(os.path.join(d, "live.json"), {}) or {}; status = _read(os.path.join(d, "status.json"), {}) or {}; run = _read(os.path.join(d, "run.json"), {}) or {}
    metrics = _read(os.path.join(d, "metrics.json"), {}) or {}; events = _events(d) or [e for e in board.get("events") or [] if isinstance(e, dict)]
    C = lambda t, cap=300: clean(t, cap, hide)
    n = _int(status.get("chapter"), 1) or 1; rec = _read(os.path.join(d, f"ch{n:02d}", "record.json")) or _read(os.path.join(d, "record.json"), {}) or {}

    # Every question is one dot on the map, however many times it was asked: in the lesson, in an exam, or as an old answer that moved.
    nodes, where = [], {}
    def node(q, kind="old", idea=""):
        q = C(q)
        if not q: return None
        k = q.lower()
        if k not in where:
            if len(nodes) >= MOST_NODES: return None
            where[k] = len(nodes); nodes.append(dict(q=q, kind=kind if kind in _KINDS else "old", idea=C(idea, 80) or "", first=None, want=None, slip=None, story=[]))
        x = nodes[where[k]]
        if kind in _KINDS and _KINDS.index(kind) < _KINDS.index(x["kind"]): x["kind"] = kind
        if not x["idea"] and idea: x["idea"] = C(idea, 80) or ""
        return x
    for r in board.get("rows") or []:
        if not isinstance(r, dict): continue
        x = node(r.get("q"), r.get("kind"), r.get("idea"))
        if x is None: continue
        if x["first"] is None and r.get("first"): x["first"] = C(r["first"], 160)
        s = r.get("slip")
        if isinstance(s, dict) and not x["slip"]: x["slip"] = [C(s.get("kept"), 120) or "", C(s.get("wrong"), 60) or "", C(s.get("want"), 60) or ""]
        k = (r.get("kind") or "lesson")[:1]
        for m in r.get("story") or []:
            if not isinstance(m, dict) or m.get("kind") not in _AFTER: continue
            x["story"].append([_int(m.get("at")), m["kind"], C(m.get("text"), 160) or "", C(m.get("reply"), 160), by(m.get("by"), hide), _AFTER[m["kind"]], k])
            if m["kind"] == "right" and m.get("reply"): x["want"] = C(m["reply"], 160)

    # Each fix: how long it took, how many weights it changed, in which block, and whether it moved another answer.
    fixes, links, reps = [], [], {}
    for e in events:
        if e.get("kind") in ("repair closed", "old answers adjusted") and isinstance(e.get("repair"), dict) and e["repair"].get("id") is not None: reps[e["repair"]["id"]] = e["repair"]
    for r in board.get("repairs") or []:
        if isinstance(r, dict) and r.get("id") is not None: reps.setdefault(r["id"], r)
    for r in sorted(reps.values(), key=lambda r: _int(r.get("ended") or r.get("began"))):
        x = node(r.get("q"), r.get("kind"), r.get("idea"))
        if x is None or r.get("ended") is None: continue
        i = where[x["q"].lower()]; t0, t1 = _int(r.get("began")), _int(r.get("ended")); done = r.get("state") == "fixed"
        if not x["want"] and done and r.get("reply"): x["want"] = C(r["reply"], 160)
        if not any(m[0] >= t0 - 1 and m[0] <= t1 + 1 for m in x["story"]):   # an answer that moved and is not in the lesson's own line: its history is the adjustment
            x["story"] += [[t0, "fixing", "Adjusting an answer that a fix moved" if r.get("why") == "old answer" else "Fixing with a tiny edit", C(r.get("said"), 160), None, "redo", "o"]] + ([[t1, "right", "Right", C(r.get("reply"), 160), by(r.get("by"), hide), "right", "o"]] if done else [])
        fixes.append([t1, i, max(0, t1 - t0), _int(r.get("weights")), _int(r.get("block"), -1), 1 if done else 0])
        for q in r.get("broke") or []:
            y = node(q, "old")
            if y is None: continue
            kid = next((c for c in reps.values() if c.get("parent") == r["id"] and clean(c.get("q"), 300, hide) == y["q"]), None)
            links.append([i, where[y["q"].lower()], t1, _int(kid["ended"]) if kid and kid.get("ended") is not None and kid.get("state") == "fixed" else None])
    for x in nodes: x["story"] = sorted(x["story"], key=lambda m: m[0])[-MOST_STORY:]

    # Counts over time, so the page can show any moment of the lesson.
    weights, held, calls, exams, feed = [], [], [], [], []
    for e in events:
        at, kind, text = _int(e.get("at")), e.get("kind"), e.get("text") if isinstance(e.get("text"), str) else ""
        m = kind == "saved" and _SAVED.search(text)
        if m: weights.append([at, _int(m.group(1))])
        m = kind == "numbers" and _HELD.search(text)
        if m: held.append([at, _int(m.group(1)), _int(m.group(2))])
        m = kind == "stage" and _EXAM.search(text)
        if m: exams.append(dict(at=at, before=_int(m.group(1)), of=_int(m.group(2)), score=_int(m.group(3))))
        m = kind == "agent" and _ASKED.match(text)
        if m: j = _SAME.get(m.group(1), m.group(1)); calls.append([at, JOBS.index(j)])
        if kind in _SHOWN and not (kind == "agent" and not m):
            t = C(text, 200); q = C(e.get("q")) if e.get("q") else None
            if t: feed.append([at, "moved" if kind == "broke" else kind, t, where.get(q.lower(), -1) if q else -1])
    old = board.get("old") if isinstance(board.get("old"), list) and len(board.get("old")) == 2 else None
    state = status.get("state"); p = rec.get("passed") if isinstance(rec.get("passed"), dict) else None
    end = max([0] + [e[0] for e in feed] + [m[0] for x in nodes for m in x["story"]])
    ideas = []
    for x in nodes:
        if x["idea"] and x["idea"] not in ideas: ideas.append(x["idea"])
    out = dict(
        v=1, mode="live" if mode == "live" else "replay", title=_TITLE.sub("", C(status.get("title") or rec.get("title"), 80) or "") or "a new lesson", model=C(run.get("model_name"), 60) or "",
        state="working" if mode == "live" else "passed" if rec.get("status") == "passed" else "finished", at=end,
        long=rec.get("answers") in LONG,
        clock=max(end, round((now or time.time()) - board["began"])) if mode == "live" and isinstance(board.get("began"), (int, float)) else end,
        day=(status.get("updated") or "")[:10] if mode != "live" and re.fullmatch(r"\d{4}-\d\d-\d\d", (status.get("updated") or "")[:10]) else None,
        stage=board.get("stage") if isinstance(board.get("stage"), int) else None, blocks=min(96, max(1, _int((metrics.get("model") or {}).get("blocks"), 24))),
        params=round(float((metrics.get("model") or {}).get("billions") or 0), 3) or None, ideas=ideas[:40], jobs=list(JOBS), trial=None,
        old=[_int(old[0]), _int(old[1])] if old else None, weights=_int(board.get("weights")) or (weights[-1][1] if weights else 0),
        passed=dict(exam=_int(p.get("exam")), score=_int(p.get("score")), of=_int(p.get("of"))) if p and mode != "live" else None,
        nodes=[dict(q=x["q"], kind=x["kind"], idea=ideas.index(x["idea"]) if x["idea"] in ideas[:40] else -1, first=x["first"], want=x["want"], slip=x["slip"], story=x["story"]) for x in nodes],
        links=links, fixes=fixes, wseries=weights, oseries=held, calls=calls, exams=exams, events=feed[-MOST_EVENTS:])
    out["trial"] = sorted({min(out["blocks"] - 1, max(0, round(p * out["blocks"]))) for p in TRIAL})
    return out


def words(d, hide=()):
    """The words it is saying right now, and what a repair is trying. Small, and asked for often."""
    s = _read(os.path.join(d, "stream.json"), {}) or {}; C = lambda t, cap=200: clean(t, cap, hide); w = s.get("work") if isinstance(s.get("work"), dict) else None
    lines = [dict(q=C(x.get("q"), 300) or "", text=C(x.get("text"), 200) or "", done=bool(x.get("done"))) for x in (s.get("lines") or [])[-4:] if isinstance(x, dict)]
    work = None
    if w and w.get("step") in ("map", "block", "size", "old", "together", "adjust"):
        nw = w.get("now"); work = dict(step=w["step"], block=_int(w.get("block"), -1) if w.get("block") is not None else (_int(nw, -1) if isinstance(nw, int) and w["step"] == "block" else -1),
                                       size=_int(nw) if w["step"] == "size" and isinstance(nw, int) else _int(w.get("size")) or None, tried=len(w["tried"]) if isinstance(w.get("tried"), list) else None)
    return dict(lines=lines, done=_int(s.get("done")) if s.get("done") is not None else None, of=_int(s.get("of")) if s.get("of") is not None else None, work=work)


def pick(runs, ok=lambda run: True):
    """Which lesson the page shows. The visitor has no say: the one running now, or else the newest finished one, and only lessons that may be shown."""
    mine = [r for r in runs if isinstance(r.get("engine"), str) and ENGINE.fullmatch(r["engine"]) and (r.get("fork") or "art") == "art" and ok(r)]
    for state, mode in (("running", "live"), ("done", "replay")):
        r = next((r for r in mine if (r.get("status") or {}).get("state") == state), None)
        if r: return r, mode
    return None, "replay"


def finished(runs, ok=lambda run: True):
    """The finished lessons that may be replayed, in the order given (the site lists the newest first)."""
    return [r for r in runs if isinstance(r.get("engine"), str) and ENGINE.fullmatch(r["engine"]) and (r.get("fork") or "art") == "art"
            and (r.get("status") or {}).get("state") == "done" and isinstance(r.get("id"), str) and ok(r)]


LONG = ("long", "both")    # the trainer's Answers choices that ask for long answers: Long, and Short, then Long


def used_long(d):
    """Whether the lesson in folder d asked for long answers (Long, or Short, then Long). Read from its own record."""
    n = _int((_read(os.path.join(d, "status.json"), {}) or {}).get("chapter"), 1) or 1
    rec = _read(os.path.join(d, f"ch{n:02d}", "record.json")) or _read(os.path.join(d, "record.json"), {}) or {}
    return rec.get("answers") in LONG and rec.get("status") == "passed"


def card(snap):
    """The few plain facts the replay list shows about one finished lesson."""
    p = snap.get("passed") or {}
    return dict(title=snap.get("title") or "", day=snap.get("day"), minutes=max(1, round((snap.get("at") or 0) / 60)), long=bool(snap.get("long")),
                score=p.get("score") if isinstance(p.get("score"), int) else None, of=p.get("of") if isinstance(p.get("of"), int) else None)


def pack(snap):
    """The bytes sent, and a short tag that changes only when they do."""
    raw = json.dumps(snap, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    return raw, hashlib.sha256(raw).hexdigest()[:16]
