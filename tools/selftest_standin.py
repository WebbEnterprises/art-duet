#!/usr/bin/env python3
"""Self-test of tools/standin_helper.py. Standard library only; the trainer's own packages are not needed.

    python tools/selftest_standin.py [--chapters DIR] [-v]

It starts the stand-in on a free port of this machine, posts one realistic task for every helper job, in the same
form the trainer posts them, and checks each reply three ways:
  1. against the JSON schema the trainer sends with that job, with the small validator in this file;
  2. against the trainer's own filters, so that a question the stand-in writes is one the trainer would really use;
  3. against what the trainer does with the reply afterwards (the first-words check of the grader's verdicts, the
     quote of the first wrong words, the reviewer's sheet, the question checker's answer).

The tasks are built from a small chapter written out below, in the chapter format with statements of truth, and
from the chapters that come with the trainer when their folder is found (--chapters, or ../art_server/
duet_trainer_v11/chapters beside this file's folder).

The trainer's modules cannot be imported without its packages, so these small pure functions are copied here, each
named with the file it comes from. If one of them changes in the trainer, change it here too:
  clean, grade, NEG                       art_server/engine/learner.py
  normalize                               art_server/data.py
  S_obj, S_str, S_strs, GRADE, REVIEW     art_server/roles.py
  WORDS, WORDS_LONG, EXAM, EASY, DROP, BLIND_READ, READ, READ_LONG, SHORT, SHORT_LONG, the first lines of COMMON
  and COMMON_LONG                         art_server/duet_trainer_v11/agents.py
  fingerprint, gives_away, near, and the filters inside write(), told(), review(), sheeted(), sealed() and exam()
                                          art_server/duet_trainer_v11/chapter.py
  awkward, EITHER, the text of for_model(), and the first lines of astray() and reads_blind()
                                          art_server/duet_trainer_v11/fair.py
  for_a_name, and the checks inside consult()      art_server/duet_trainer_v11/reading.py
  found, plain, score, SMALL              art_server/duet_trainer_v11/method.py
  the filter inside more_short()          art_server/duet_trainer_v11/one.py
  STORIES, STORY_ASK, the filter inside scenes()   art_server/duet_trainer_v11/stories.py
  ECHO, ECHO_ASK and its parts, told(), the filters inside echo_stories()   art_server/duet_trainer_v11/echo.py
READ_V10 and READ_LONG_V10 are the grader's reply as trainer versions 9 and 10 ask for it, without "side", "kindest" and "kindest_passes".
"""
import argparse, glob, hashlib, json, os, re, sys, threading, urllib.error, urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import standin_helper as SH

# ---------------------------------------------------------------- copied from the trainer ----------------
NEG = {"not", "neither", "never", "no", "except"}


def clean(s):
    s = " ".join(re.findall("[a-z0-9]+", s.lower()))
    return re.sub(r"^(the |an |a )", "", s)


def grade(rep, forms, rivals=()):
    s = clean(rep["text"]); w = " " + s + " "
    fs = {clean(f) for f in forms} | {clean(f) + "s" for f in forms}
    has = any(" " + f + " " in w for f in fs if f)
    rival = any(" " + clean(r) + " " in w for r in rivals if clean(r) and clean(r) not in fs and not any(clean(r) in f for f in fs))
    neg = bool(NEG & set(s.split()))
    hit = bool(rep["stop"] and has and not rival and not neg)
    return dict(hit=hit, exact=bool(rep["stop"] and s in fs))


SMALL = set("""the a an it its s is are was called name named answer and or this that these those which what who how when because means mean measures measure
shows show tells tell counts count adds of in on for by from to you we they i think would be known as term word idea has have all total value one""".split())


def plain(text, forms, q=""):
    w = clean(text).split(); fs = sorted({tuple(clean(f + e).split()) for f in forms for e in ("", "s") if clean(f)}, key=len, reverse=True); before = SMALL | set(clean(q).split()); i = 0; hit = False; mark = []
    while i < len(w):
        f = next((f for f in fs if tuple(w[i:i + len(f)]) == f), None); mark.append(None if f else w[i]); i += len(f) if f else 1
    for k, x in enumerate(mark):
        if x is None and all(y is None or y in before for y in mark[max(0, k - 1):k]) and all(y is None or y in SMALL for y in mark[k + 1:k + 2]): hit = True
    return hit


def score(rep, item):
    g = grade(rep, item["forms"], item.get("rivals", ())); g["sure"] = bool(g["exact"] or g["hit"] and plain(rep["text"], item["forms"], item["q"])); return g


def normalize(ch, default_title="chapter"):
    ch = dict(ch); ch.setdefault("title", default_title); ch["concepts"] = [dict(c) for c in ch.get("concepts", [])]
    terms = [c.get("term", "") for c in ch["concepts"]]
    for c in ch["concepts"]:
        c.setdefault("id", re.sub(r"[^a-z0-9]+", "-", c.get("term", "").lower()).strip("-")[:40] or "concept")
        c["forms"] = list(dict.fromkeys([c["term"]] + list(c.get("forms") or [])))
        if not c.get("rivals"): c["rivals"] = [t for t in terms if t and clean(t) != clean(c["term"])]
        c.setdefault("meaning", (c.get("statements") or [""])[0])
        for k in ("teach", "lessons", "sealed"): c[k] = [list(x) for x in (c.get(k) or [])]
        c["practice"] = list(c.get("practice") or [])
        c["statements"] = list(c.get("statements") or [])
    return ch


def S_obj(props, req=None): return {"type": "object", "properties": props, "required": req or list(props), "additionalProperties": False}
S_str = {"type": "string"}; S_strs = {"type": "array", "items": S_str}; N = {"type": "integer"}; B = {"type": "boolean"}
GRADE = S_obj(dict(verdicts={"type": "array", "items": S_obj(dict(n=N, credit=B, why=S_str))}))
REVIEW = S_obj(dict(ok=B, summary=S_str, issues={"type": "array", "items": S_obj(dict(concept=S_str, where=S_str, text=S_str, problem=S_str, fix=S_str, blocking=B))}))
WORDS = S_obj(dict(ideas={"type": "array", "items": S_obj(dict(id=S_str, ordinary=S_strs, matching=S_strs, checking=S_strs))}))
WORDS_LONG = S_obj(dict(ideas={"type": "array", "items": S_obj(dict(id=S_str, facts=S_strs, ordinary=S_strs, matching=S_strs, checking=S_strs))}))
EXAM = S_obj(dict(ideas={"type": "array", "items": S_obj(dict(id=S_str, questions=S_strs))}))
EASY = S_obj(dict(ideas={"type": "array", "items": S_obj(dict(id=S_str, short={"type": "array", "items": S_obj(dict(question=S_str, answers=S_strs))}))}))
DROP = S_obj(dict(drop={"type": "array", "items": S_obj(dict(n=N, why=S_str, reworded=S_str))}, everyday={"type": "array", "items": S_obj(dict(question=S_str, answer=S_str))},
                  sheet={"type": "array", "items": S_obj(dict(id=S_str, also_right=S_strs, not_right=S_strs, easier=S_strs, details=S_strs))}))
BLIND_READ = S_obj(dict(questions={"type": "array", "items": S_obj(dict(n=N, answer=S_str, clear=B, fits=B, why=S_str))}))
VERDICTS = ("right", "fair", "part", "wrong")
READ = S_obj(dict(replies={"type": "array", "items": S_obj(dict(n=N, starts=S_str, kindest=S_str, kindest_passes=B, verdict={"type": "string", "enum": list(VERDICTS)}, side=S_str, why=S_str, first_false=S_str, corrected=S_str, clearer=S_str))}))
READ_LONG = S_obj(dict(replies={"type": "array", "items": S_obj(dict(n=N, starts=S_str, asks_for=S_str, answers_question=B, kindest=S_str, kindest_passes=B, verdict={"type": "string", "enum": ["right", "part", "wrong"]}, side=S_str, why=S_str, first_false=S_str, corrected=S_str, corrected_answers=B))}))
READ_V10 = S_obj(dict(replies={"type": "array", "items": S_obj(dict(n=N, starts=S_str, verdict={"type": "string", "enum": list(VERDICTS)}, why=S_str, first_false=S_str, corrected=S_str, clearer=S_str))}))
READ_LONG_V10 = S_obj(dict(replies={"type": "array", "items": S_obj(dict(n=N, starts=S_str, asks_for=S_str, answers_question=B, verdict={"type": "string", "enum": ["right", "part", "wrong"]}, why=S_str, first_false=S_str, corrected=S_str, corrected_answers=B))}))
STORIES = S_obj(dict(ideas={"type": "array", "items": S_obj(dict(id=S_str, stories=S_strs))}))
ECHO = S_obj(dict(items={"type": "array", "items": S_obj(dict(n=N, wordings=S_strs, stories={"type": "array", "items": S_obj(dict(story=S_str, answer=S_str))}))}))
STORY_ASK = """Write {n} little stories for each idea. Each is one or two short, plain sentences about one person, animal or place, all different from each other, and ends with a short question
whose answer is the idea's term, like "What does this show?" or "What is this called?". The scene itself must show the idea so plainly that no other name fits as well, least of all one in look_alikes
or another idea in this list. Never use the term or any word of it. Where the idea can be missing, let some stories show somebody who lacks it, and ask what is missing. Use nothing in "already"."""
ECHO_ASK = """The learner missed each question in "missed" in an exam and was just put right on it. For every item write two things.
"wordings": {n} new plain questions with the same answer, each asked in other words than "missed", in one short sentence of at most {most} words.
"stories": {n} little stories that lead it to the same answer by another road.
{size} """
ECHO_SIZE = dict(short="""Each story is one or two short plain sentences about one person, animal or place, then one short question at the end, and has at most {most} words in all.""",
                 long="""Each story is three or four short plain sentences about one person, animal or place, then one short question at the end, and has 30 to {most} words in all. It must also show how this idea goes with one other idea from "around", told plainly by its own name.""")
ECHO_SHORT = """The answer is always the idea's term: put it in "answer". Never use the term or any word of it in a wording or a story. Let the scene use one other true thing from "statements" as well, so that the
name is tied to what stands around it, and show it so plainly that no name in look_alikes fits as well."""
ECHO_LONG = """The answer is the one fact that "missed" asked for: put it in "answer" as one plain sentence that stays close to the words in "statements". Let the scene use one other true thing from
"statements" as well, so that the fact is tied to what stands around it. The story may name the idea, but it must not already say the answer."""
ECHO_AFTER = """ Ask for one thing only, never for a side of a picture or anything it can't know from the words. Use nobody and nothing that "missed" or "already" used, and word every question unlike them."""
STORY_N, STORY_FEWEST, ECHO_WRITTEN, TALE = 20, 8, 3, 65          # stories asked for an idea, the fewest that teach it, wordings and stories for one missed question, words in a long story
SHORT = """Write 5 short questions that are much easier than the one in already. The learner missed that one twice, so these are the steps up to it: at most ten words each, the last three
at most eight, each about the plainest everyday clue to the same idea and worded unlike the others. The answer to every one is still the idea's term. Put it in "answers"."""
SHORT_LONG = """Write 5 short questions that are much easier than the one in already. The learner missed that one twice, so these are the steps up to it. Here a few words are the whole answer, whatever
is said above about explaining. Each question has at most ten words and asks for one small fact in "statements" that is needed to answer the one in already; no yes or no questions. In "answers"
put the one to four words that answer it, copied from "statements", and any other fair way to say them that uses words found there."""
COMMON = "You help teach a small language model by ART: it is asked short questions, and its weights are edited until it answers them itself."
COMMON_LONG = "You help teach a small language model by ART: it is asked questions it answers in one or two short sentences, and its weights are edited until it answers them itself."

WORDINGS, MATCHING, CHECKING, PER_IDEA, LONG_IDEA, EXAM_LEAST, MOST = 16, 6, 6, (8, 4), (4, 2), 10, 22
EITHER = re.compile(r"^(is|are|was|were|do|does|did|will|would|can)\b[^?]*\bor\b|[:,] (is|are|was|were|do|does|did) (it|this|that|they)\b[^?]*\bor\b|\bor (not|is it|are they)\b", re.I)


def fingerprint(q): return hashlib.sha256(clean(q).encode()).hexdigest()
def gives_away(q, forms): w = " " + clean(q) + " "; return any(" " + clean(f) + " " in w for f in forms if clean(f))
def near(a, b): a, b = set(clean(a).split()), set(clean(b).split()); return len(a & b) / max(1, len(a | b)) > .8


def awkward(q, most):
    n = len(q.split())
    if n > most: return f"it has {n} words, and {most} is the most this model takes in"
    if EITHER.search(q): return "it asks it to pick one of two"
    if q.count("?") > 1: return "it asks two things at once"
    return ""


def for_model(level="second grade", most=MOST, who=False):
    size = ", with 0.8 billion weights"
    if who: return f"a very small language model{size} (qwen3_5). Level: {level}"
    return f"{level}. The learner is a very small model{size}, so each question holds one idea and one clear clue in a full sentence, mostly 10 to 14 words and never more than {most}. Say what the answer is or does, not only what it is not. No either-or, and nothing it must work out in steps"


def for_a_name(q):
    q = q.lower(); tells = r"\b(explain|describe|why)\b"
    if re.search(r"\bwhat (do|does|did|is|are) .{0,80}\b(call|called|name)\b", q) and not re.search(tells, q): return True
    return not re.search(r"\b(explain|describe|why|tell me about|in your own words|how (do|does|did|is|are|can|would|come))\b|\bwhat (do|does|did|happens|would happen) .{2,60}|\bwhat is meant\b", q)


def found(text, words):
    w = words.strip().lower(); at = [m.start() for m in re.finditer(r"(?<!\w)" + re.escape(w) + r"(?!\w)", text.lower())] if w else []
    return at[0] if len(at) == 1 else None


def tidy(t, n=110): return " ".join(str(t or "").split())[:n]
def own(c): return [q for k in ("teach", "lessons") for w in c[k] for q in w] + list(c["practice"])


# ---------------------------------------------------------------- a small chapter of this file's own ----------------
FOOD = normalize(dict(title="Food chains", level="second grade", concepts=[
    dict(id="producer", term="producer", forms=["producer", "autotroph"], rivals=["consumer", "decomposer"], meaning="a living thing that makes its own food",
         statements=["A producer makes its own food from sunlight.", "Plants and algae are producers.", "Every food chain starts with a producer."]),
    dict(id="consumer", term="consumer", forms=["consumer"], rivals=["producer", "decomposer"], meaning="a living thing that eats other living things",
         statements=["A consumer eats other living things to get energy.", "Rabbits and foxes are consumers.", "A consumer cannot make its own food."]),
    dict(id="decomposer", term="decomposer", forms=["decomposer"], rivals=["producer", "consumer"], meaning="a living thing that breaks down dead plants and animals",
         statements=["A decomposer breaks down dead plants and animals.", "Mushrooms and worms are decomposers.", "A decomposer returns nutrients to the soil."])]))

# ---------------------------------------------------------------- the test bench ----------------
FAILS, DONE, VERBOSE = [], [0], [False]


def check(name, ok, detail=""):
    DONE[0] += 1
    if not ok: FAILS.append(name); print(f"FAIL  {name}" + (f": {detail}" if detail else ""))
    elif VERBOSE[0]: print(f"ok    {name}")
    return bool(ok)


def valid(v, schema, at="reply"):
    """A small validator for the part of JSON Schema the trainer uses. Returns the first problem, or ""."""
    if "enum" in schema and v not in schema["enum"]: return f"{at}: {v!r} is not one of {schema['enum']}"
    t = schema.get("type")
    if t == "object":
        if not isinstance(v, dict): return f"{at}: not an object"
        for k in schema.get("required", []):
            if k not in v: return f"{at}: {k} is missing"
        for k, x in v.items():
            if k not in schema.get("properties", {}):
                if schema.get("additionalProperties") is False: return f"{at}: {k} is not allowed"
                continue
            bad = valid(x, schema["properties"][k], f"{at}.{k}")
            if bad: return bad
    elif t == "array":
        if not isinstance(v, list): return f"{at}: not a list"
        for i, x in enumerate(v):
            bad = valid(x, schema.get("items", {}), f"{at}[{i}]")
            if bad: return bad
    elif t == "string" and not isinstance(v, str): return f"{at}: not text"
    elif t == "integer" and (not isinstance(v, int) or isinstance(v, bool)): return f"{at}: not a whole number"
    elif t == "boolean" and not isinstance(v, bool): return f"{at}: not true or false"
    return ""


class Bench:
    def __init__(s):
        s.srv = SH.make_server(0); s.url = f"http://127.0.0.1:{s.srv.server_address[1]}/v1"
        threading.Thread(target=s.srv.serve_forever, daemon=True).start(); s.calls = 0

    def raw(s, data, path="/chat/completions", headers=None):
        req = urllib.request.Request(s.url + path, data=data, headers=headers or {"Content-Type": "application/json"}, method="POST" if data is not None else "GET")
        try:
            with urllib.request.urlopen(req, timeout=20) as r: return r.status, r.read().decode()
        except urllib.error.HTTPError as e: return e.code, e.read().decode()

    def ask(s, task, schema, long=False, plain_json=False):
        """One helper call, in the form the trainer's own request has."""
        msg = "Task:\n" + json.dumps(task, ensure_ascii=False, indent=1) + "\n\nReturn JSON matching this schema:\n" + json.dumps(schema)
        body = dict(model="standin", max_tokens=12000, messages=[{"role": "system", "content": (COMMON_LONG if long else COMMON) + "\n\nYou are a helper."}, {"role": "user", "content": msg}],
                    response_format={"type": "json_object"} if plain_json else {"type": "json_schema", "json_schema": {"name": "answer", "strict": True, "schema": schema}})
        code, text = s.raw(json.dumps(body).encode()); s.calls += 1
        if code != 200: raise RuntimeError(f"HTTP {code}: {text[:200]}")
        d = json.loads(text); return json.loads(d["choices"][0]["message"]["content"])


# ---------------------------------------------------------------- the lesson's first steps, as the trainer takes them ----------------
def first_pool(c, wordings, checking, long=False):
    """write(): the chapter's own wordings spread over fit, choose and spare."""
    W = dict(fit=[], choose=[], old=[], spare=[]); have, pool = set(), []
    for q in [] if long else own(c):
        if clean(q) not in have and not gives_away(q, c["forms"]): have.add(clean(q)); pool.append(q)
    for i, q in enumerate(pool):
        if len(W["choose"]) < checking and i % 4 == 3: W["choose"].append(q)
        elif len(W["fit"]) < wordings: W["fit"].append(q)
        elif len(W["spare"]) < 3: W["spare"].append(q)
    return W


def teacher_task(part, words, wordings, checking, long=False, few=False, most=MOST):
    """write(): the task for up to four ideas, and the numbers it asks for."""
    short = 1 if few else max(wordings - len(words[c["id"]]["fit"]) for c in part); mt = min(MATCHING, short) if len(part) > 1 else 0
    ideas = [dict(id=c["id"], term=c["term"], accepted=c["forms"], look_alikes=c["rivals"], statements=c["statements"], already=(words[c["id"]]["fit"] + words[c["id"]]["old"])[:16]) for c in part]
    want = dict(ordinary=max(0, short - mt) + 2, matching=0 if few else mt, checking=0 if few else checking + 1)
    ask = f"For every idea: {want['ordinary']} ordinary, {want['matching']} matching, {want['checking']} checking." + (" And its three facts." if long else "")
    return dict(ideas=ideas, ask=ask, reading_level=for_model(most=most)), want


def usable(out, part, long=False, most=MOST):
    """write(): what is left of the teacher's reply after the trainer's own filter. Returns (kept, refused)."""
    by = {c["id"]: c for c in part}; got = [(x["id"], k, q) for x in out["ideas"] if x["id"] in by for k in ("matching", "ordinary", "checking") for q in x[k]]
    keep = [(c, k, q) for c, k, q in got if isinstance(q, str) and 8 < len(q) < 300 and (long or not gives_away(q, by[c]["forms"])) and not awkward(q, most)]
    return keep, len(got) - len(keep)


def place(keep, words, wordings, checking):
    """write(): each new wording goes to choose, fit or spare; one that is already there is left out. Returns how many were left out."""
    twice = 0
    for c, k, q in keep:
        W = words[c]
        if clean(q) in {clean(x) for x in W["fit"] + W["choose"] + W["old"] + W["spare"]}: twice += 1; continue
        if k == "checking" and len(W["choose"]) < checking: W["choose"].append(q)
        elif len(W["fit"]) < wordings: W["fit"].append(q)
        elif len(W["spare"]) < 3: W["spare"].append(q)
    return twice


def review_task(qs, by, new, long=False, true=None):
    """review(): the reviewer's task for these (idea, question) pairs."""
    task = dict(questions=[dict(n=i, question=q, answer=" ".join((true or {}).get(c, [])[:3]) or by[c]["term"] if long else by[c]["term"], also_accepted=by[c]["forms"]) for i, (c, q) in enumerate(qs)])
    if new: task["sheet_for"] = [dict(id=c, term=by[c]["term"], accepted=by[c]["forms"], look_alikes=by[c]["rivals"], statements=by[c]["statements"][:4]) for c in new]
    return task


def exam_ok(c, q, taught, used):
    """sealed(): may this question be used in an exam?"""
    return fingerprint(q) not in used and not gives_away(q, c["forms"]) and not any(near(q, t) for t in taught)


def told(story, answer, missed):
    """echo.py: does the story already say its answer?"""
    w = {x for x in clean(answer).split() if x not in SMALL and len(x) > 2}; return len(w) > 1 and w <= set(clean(story).split())


def story_task(part, words):
    """scenes(): the task for up to three ideas."""
    return dict(ideas=[dict(id=c["id"], term=c["term"], accepted=c["forms"], look_alikes=c["rivals"], statements=c["statements"], already=[q for k in ("fit", "choose", "old", "spare") for q in words.get(c["id"], {}).get(k, ())][:20]) for c in part],
                ask=STORY_ASK.format(n=STORY_N), reading_level=for_model())


def stories_kept(out, part):
    """scenes(): the stories the trainer's filter leaves for each idea."""
    by = {c["id"]: c for c in part}; got = [(x["id"], q.strip()) for x in out["ideas"] if x["id"] in by for q in x["stories"]]
    return {c: [q for i, q in got if i == c and 15 < len(q) < 300 and "?" in q and not gives_away(q, by[c]["forms"]) and not awkward(q, MOST)] for c in by}


def echo_task(missed, long=False, tale=False, true=None, around=()):
    """echo_stories(): the task for these (idea, missed exam question) pairs."""
    items = [dict(n=i, missed=q, term=c["term"], look_alikes=c["rivals"], statements=(true or {}).get(c["id"], []) if long else c["statements"], already=[], **(dict(around=list(around)[:4]) if tale else {})) for i, (c, q) in enumerate(missed)]
    return dict(items=items, ask=ECHO_ASK.format(n=ECHO_WRITTEN, most=MOST, size=ECHO_SIZE["long" if tale else "short"].format(most=TALE if tale else MOST)) + (ECHO_LONG if long else ECHO_SHORT) + ECHO_AFTER, reading_level=for_model())


def echo_kept(d, missed, seen, exam, long=False, tale=False):
    """echo_stories(): what the trainer's filter leaves for each missed question: (new wordings, stories). `exam`: the exam's questions, which nothing may come near."""
    seen = set(seen); out = {i: ([], []) for i in range(len(missed))}; like = lambda q: any(fingerprint(q) == fingerprint(e) or near(q, e) for e in exam)
    for x in d.get("items") or []:
        if not isinstance(x, dict) or not isinstance(x.get("n"), int) or not 0 <= x["n"] < len(missed): continue
        c, q = missed[x["n"]]; gives = lambda s: not long and gives_away(s, c["forms"])
        for w in x.get("wordings") or []:
            w = " ".join(str(w or "").split())
            if not 8 < len(w) < 300 or not w.endswith(("?", ".")) or clean(w) in seen or awkward(w, MOST) or gives(w) or like(w): continue
            seen.add(clean(w)); out[x["n"]][0].append(w)
        for y in x.get("stories") or []:
            s, a = (" ".join(str(y.get(k) or "").split()) for k in ("story", "answer")) if isinstance(y, dict) else ("", "")
            if not 15 < len(s) < (600 if tale else 300) or not s.endswith("?") or clean(s) in seen or awkward(s, TALE if tale else MOST) or gives(s) or like(s) or long and told(s, a, q): continue
            seen.add(clean(s)); out[x["n"]][1].append(dict(q=s, answer=a))
    return out


def exam_task(part, per, already, long=False, true=None, most=MOST):
    return dict(ideas=[dict(id=c["id"], term=c["term"], accepted=c["forms"], meaning=" ".join((true or {}).get(c["id"], [])) or c["meaning"] if long else c["meaning"]) for c in part], already=already[-120:],
                ask=f"Write {per * 2 + 2 if len(part) * per <= 16 else per + 2} questions for every idea, each about something different.", reading_level=for_model(most=most))


def verdicts_kept(d, part):
    """consult(): the verdicts the trainer keeps. One with a bad number, an unknown verdict or other first words than its reply is thrown away."""
    out = {}
    for x in d.get("replies") or []:
        if not isinstance(x, dict) or not isinstance(x.get("n"), int) or isinstance(x["n"], bool) or not 0 <= x["n"] < len(part) or x.get("verdict") not in VERDICTS: continue
        said, starts = clean(part[x["n"]]["reply"]).split(), clean(str(x.get("starts") or "")).split()
        if starts and said[:len(starts)] != starts: continue
        out[x["n"]] = dict(verdict=x["verdict"], why=tidy(x.get("why")), first_false=tidy(x.get("first_false"), 300), corrected=tidy(x.get("corrected"), 600), clearer=tidy(x.get("clearer"), 300), answers=x.get("answers_question"), fits=x.get("corrected_answers", True))
    return out


def entry(c, q, reply, long=False, true=None):
    """entry(): one reply as the grader is given it."""
    return dict(question=q, idea=c["term"], accepted=c["forms"], look_alikes=c["rivals"], meaning=" ".join(true) if long else c.get("meaning", ""), **(dict(wants="an explanation in a sentence or two, not only the name") if long else {}), reply=reply)


# ---------------------------------------------------------------- the tests ----------------
def test_teacher(T, ch, name):
    by = {c["id"]: c for c in ch["concepts"]}; part = ch["concepts"][:2]
    # 1. the first call of a lesson that asks one question at a time: 8 wordings and 4 kept back for each idea
    words = {c["id"]: first_pool(c, *PER_IDEA) for c in part}; task, want = teacher_task(part, words, *PER_IDEA); out = T.ask(task, WORDS)
    check(f"{name}: teacher reply fits WORDS", not valid(out, WORDS), valid(out, WORDS))
    check(f"{name}: teacher answers every idea, in order", [x["id"] for x in out["ideas"]] == [c["id"] for c in part])
    for x in out["ideas"]:
        check(f"{name}: teacher wrote the numbers asked for ({x['id']})", all(len(x[k]) == want[k] for k in want), {k: (len(x[k]), want[k]) for k in want})
        every = x["ordinary"] + x["matching"] + x["checking"]
        check(f"{name}: no teacher question twice ({x['id']})", len({clean(q) for q in every}) == len(every))
        check(f"{name}: no teacher question repeats one in already ({x['id']})", not {clean(q) for q in every} & {clean(q) for q in words[x["id"]]["fit"] + words[x["id"]]["old"]})
        check(f"{name}: every teacher question asks for a name, not an explanation, unless its statement does ({x['id']})", all(for_a_name(q) for q in every if all(for_a_name(s_) for s_ in by[x["id"]]["statements"])))
    keep, refused = usable(out, part); check(f"{name}: the trainer's filter refuses none of the teacher's questions", refused == 0, refused)
    twice = place(keep, words, *PER_IDEA)
    check(f"{name}: after the call every idea has its wordings kept back for the new-wording check", all(len(words[c["id"]]["choose"]) >= PER_IDEA[1] for c in part), {c["id"]: len(words[c["id"]]["choose"]) for c in part})
    check(f"{name}: after the call no idea is too thin to teach", all(len(words[c["id"]]["fit"]) >= 4 for c in part))
    taught = [q for c in part for k in ("fit", "choose", "spare") for q in words[c["id"]][k]]
    # 2. a lesson that teaches ideas together, on a chapter with no wordings of its own: 16 and 6, and matching sentences
    bare = [dict(c, teach=[], lessons=[], practice=[]) for c in ch["concepts"][:3]]; words2 = {c["id"]: first_pool(c, WORDINGS, CHECKING) for c in bare}
    task, want = teacher_task(bare, words2, WORDINGS, CHECKING); out = T.ask(task, WORDS); keep, refused = usable(out, bare); place(keep, words2, WORDINGS, CHECKING)
    check(f"{name}: together lesson, reply fits WORDS", not valid(out, WORDS), valid(out, WORDS))
    check(f"{name}: together lesson, the filter refuses none", refused == 0, refused)
    check(f"{name}: together lesson, matching questions were written for every idea", all(len(x["matching"]) == want["matching"] for x in out["ideas"]), [len(x["matching"]) for x in out["ideas"]])
    check(f"{name}: together lesson, no idea is too thin to teach from the teacher's questions alone", all(len(words2[c["id"]]["fit"]) >= 4 for c in bare), {c["id"]: len(words2[c["id"]]["fit"]) for c in bare})
    # 3. a second call must not repeat the first
    task, _ = teacher_task(bare, words2, WORDINGS + 4, CHECKING); again = T.ask(task, WORDS); keep, refused = usable(again, bare)
    seen = {c["id"]: {clean(q) for q in words2[c["id"]]["fit"] + words2[c["id"]]["old"]} for c in bare}
    check(f"{name}: a second call repeats nothing it was shown in already", not any(clean(q) in seen[c] for c, _, q in keep))
    # 4. easier questions for a stuck idea, and simpler ones in place of exam questions that were too hard
    c = part[0]; stuck = words[c["id"]]["fit"][:6]
    out = T.ask(dict(ideas=[dict(id=c["id"], term=c["term"], accepted=c["forms"], look_alikes=c["rivals"], statements=c["statements"], already=stuck)], ask="Write 4 ordinary questions that are much easier than the ones in already. 0 matching, 0 checking.", reading_level="second grade"), WORDS)
    qs = [q for i in out["ideas"] if i["id"] == c["id"] for q in i["ordinary"] if isinstance(q, str) and 8 < len(q) < 300 and not gives_away(q, c["forms"])][:4]
    check(f"{name}: easier questions fit WORDS", not valid(out, WORDS), valid(out, WORDS))
    check(f"{name}: four easier questions, none of them matching or checking", len(qs) == 4 and not out["ideas"][0]["matching"] and not out["ideas"][0]["checking"], out)
    hard = [dict(question=stuck[0], why="it has 30 words, and 22 is the most this model takes in")]
    out = T.ask(dict(ideas=[dict(id=c["id"], term=c["term"], accepted=c["forms"], look_alikes=c["rivals"], statements=c["statements"], already=stuck, too_hard=hard)],
                     ask="For every idea: 3 ordinary, 0 matching, 0 checking. The questions in too_hard were missed in an exam and are not fair to this learner. Begin \"ordinary\" with one simpler question for each of them, on the same small thing, with that thing said plainly as its one clue.", reading_level=for_model()), WORDS)
    keep, refused = usable(out, [c]); check(f"{name}: questions in place of too hard ones: 3, and the filter refuses none", len(keep) == 3 and refused == 0, out)
    return taught


def test_short(T, ch, name):
    """more_short(): five short questions for one stuck question, and the filter the trainer puts them through."""
    c = ch["concepts"][0]; W = first_pool(c, *PER_IDEA); stuck = W["fit"][0] if W["fit"] else "What is it?"
    out = T.ask(dict(ideas=[dict(id=c["id"], term=c["term"], accepted=c["forms"], look_alikes=c["rivals"], statements=c["statements"], already=[stuck])], ask=SHORT, reading_level="second grade", learner=for_model()), EASY)
    check(f"{name}: short questions fit EASY", not valid(out, EASY), valid(out, EASY))
    had = {clean(q) for w in W.values() for q in w} | {clean(stuck)}; n = 0
    for y in (y for i in out["ideas"] if i["id"] == c["id"] for y in i["short"]):
        q = y.get("question")
        if isinstance(q, str) and 8 < len(q) < 160 and clean(q) not in had and not gives_away(q, c["forms"]) and not awkward(q, MOST): had.add(clean(q)); n += 1
        check(f"{name}: a short question's answers are the idea's accepted names", [clean(a) for a in y["answers"]] == [clean(f) for f in c["forms"]], y)
    check(f"{name}: five short questions, and the trainer's filter keeps all five", n == 5 == len(out["ideas"][0]["short"]), (n, out))


def test_long(T, ch, name, declarative):
    part = ch["concepts"][:2]; by = {c["id"]: c for c in part}
    words = {c["id"]: first_pool(c, *LONG_IDEA, long=True) for c in part}; task, want = teacher_task(part, words, *LONG_IDEA, long=True); out = T.ask(task, WORDS_LONG, long=True)
    check(f"{name}: long teacher reply fits WORDS_LONG", not valid(out, WORDS_LONG), valid(out, WORDS_LONG))
    true = {}
    for x in out["ideas"]:   # told(): the facts the trainer keeps
        true[x["id"]] = [" ".join(f.split()) for f in x.get("facts") or [] if isinstance(f, str) and 12 < len(f) < 240 and not f.strip().endswith("?")][:4]
        check(f"{name}: three facts the trainer keeps ({x['id']})", len(true[x["id"]]) == 3 == len(x["facts"]), x["facts"])
        check(f"{name}: every fact holds the idea's name, so the answer is in it ({x['id']})", all(any(clean(n) in clean(f) for n in by[x["id"]]["forms"]) for f in true[x["id"]]), true[x["id"]])
        if declarative: check(f"{name}: the facts are the chapter's own statements ({x['id']})", all(f in by[x["id"]]["statements"] for f in true[x["id"]]), true[x["id"]])
        check(f"{name}: long teacher wrote the numbers asked for ({x['id']})", all(len(x[k]) == want[k] for k in want), {k: (len(x[k]), want[k]) for k in want})
    keep, refused = usable(out, part, long=True); place(keep, words, *LONG_IDEA)
    check(f"{name}: long lesson, the filter refuses none, and no idea is too thin", refused == 0 and all(len(words[c]["fit"]) >= 3 for c in words), refused)
    # the reviewer in a long lesson: a question may name its idea, so nothing is dropped
    qs = [(c, q) for c in words for q in words[c]["fit"] + words[c]["choose"]]; d = T.ask(review_task(qs, by, [], long=True, true=true), DROP, long=True)
    check(f"{name}: long lesson, the reviewer's reply fits DROP and drops nothing", not valid(d, DROP) and d["drop"] == [] and d["everyday"] == [] and d["sheet"] == [], d)
    # the exam writer in a long lesson
    per = max(4, -(-EXAM_LEAST // len(part))); taught = [q for c in words for k in ("fit", "choose", "spare") for q in words[c][k]]; used = {fingerprint(q) for q in taught}
    e = T.ask(exam_task(part, per, [], long=True, true=true), EXAM, long=True); check(f"{name}: long exam fits EXAM", not valid(e, EXAM), valid(e, EXAM))
    for x in e["ideas"]:
        good = [q for q in x["questions"] if isinstance(q, str) and 8 < len(q) < 300 and fingerprint(q) not in used and not any(near(q, t) for t in taught) and not awkward(q, MOST)]
        check(f"{name}: long exam, enough usable questions ({x['id']})", len(good) >= per and len(good) == len(x["questions"]), (len(good), len(x["questions"])))
    # the grader in a long lesson
    c = part[0]; t = true[c["id"]]; q = words[c["id"]]["fit"][0]
    cases = [("right", t[0]), ("wrong", "Bananas are yellow and grow on tall trees far away."), ("part", t[0] + " Bananas are yellow and grow on trees."), ("wrong", q)]
    ents = [entry(c, q, r, long=True, true=t) for _, r in cases]; d = T.ask(dict(replies=[dict(n=i, **e_) for i, e_ in enumerate(ents)]), READ_LONG, long=True)
    check(f"{name}: long grader reply fits READ_LONG", not valid(d, READ_LONG), valid(d, READ_LONG)); got = verdicts_kept(d, ents)
    check(f"{name}: long grader, every verdict passes the first-words check", len(got) == len(cases), sorted(got))
    for i, (want_, r) in enumerate(cases):
        v = got.get(i) or {}; check(f"{name}: long grader says {want_} for case {i}", v.get("verdict") == want_, (r, v))
        if v.get("verdict") in ("part", "wrong"):
            check(f"{name}: long grader gives a corrected reply for case {i}", bool(v["corrected"]) and not v["corrected"].endswith("?"), v)
            check(f"{name}: long grader's first wrong words stand once in the reply, case {i}", not v["first_false"] or found(r, v["first_false"]) is not None, v)
        if v.get("verdict") == "part": check(f"{name}: the corrected reply keeps every word before the first wrong one, case {i}", r.startswith(v["corrected"].rstrip(".")) and found(r, v["first_false"]) >= len(v["corrected"]) - 1, v)
        check(f"{name}: answers_question agrees with the verdict, case {i}", (v.get("answers") is False) == (v.get("verdict") == "wrong"), v)
    back = [entry(c, q, got[i]["corrected"], long=True, true=t) for i in got if got[i]["verdict"] in ("part", "wrong")]; d = T.ask(dict(replies=[dict(n=i, **e_) for i, e_ in enumerate(back)]), READ_LONG, long=True)
    check(f"{name}: a corrected reply, read again, is right", all(x["verdict"] == "right" for x in d["replies"]) and len(d["replies"]) == len(back), d)
    # short questions about small facts
    out = T.ask(dict(ideas=[dict(id=c["id"], term=c["term"], accepted=c["forms"], look_alikes=c["rivals"], statements=t, already=[q])], ask=SHORT_LONG, reading_level="second grade", learner=for_model()), EASY, long=True)
    check(f"{name}: small-fact questions fit EASY", not valid(out, EASY), valid(out, EASY)); known = set(clean(" ".join(t + c["forms"])).split()); n = 0
    for y in out["ideas"][0]["short"]:
        forms = [a.strip().rstrip(".") for a in y.get("answers") or () if isinstance(a, str) and a.strip() and set(clean(a).split()) <= known][:4]
        ok = bool(forms) and 8 < len(y["question"]) < 160 and not gives_away(y["question"], forms) and not awkward(y["question"], MOST) and len(y["question"].split()) <= 10; n += ok
        check(f"{name}: a small-fact question passes the trainer's filter and its answer stands in the true sentences", ok, y)
    if declarative: check(f"{name}: small-fact questions were written", n >= 2, out)


def test_reviewer_checker(T, ch, name, taught_words):
    part = ch["concepts"][:2]; by = {c["id"]: c for c in part}; qs = [(c["id"], q) for c in part for q in own(c)[:6]] + [(part[0]["id"], q) for q in taught_words[:4]]
    planted = f"Is it true that {part[0]['term']} is the name of this?"; qs.append((part[0]["id"], planted))
    task = review_task(qs, by, [c["id"] for c in part]); task["everyday_for"] = [c["term"] for c in part]; d = T.ask(task, DROP)
    check(f"{name}: reviewer reply fits DROP", not valid(d, DROP), valid(d, DROP))
    check(f"{name}: the reviewer drops the one question that holds its answer, and no other", [x["n"] for x in d["drop"]] == [len(qs) - 1], d["drop"])
    check(f"{name}: no everyday questions are made up", d["everyday"] == [])
    check(f"{name}: one sheet entry for each idea asked for", [x["id"] for x in d["sheet"]] == [c["id"] for c in part], d["sheet"])
    for x in d["sheet"]:   # sheeted(): what the trainer keeps of an entry
        c = by[x["id"]]; short = lambda k: [t for t in {clean(str(v)): None for v in x.get(k) or [] if isinstance(v, str)} if t and len(t.split()) < 6]; names = {clean(f) for f in c["forms"]}; other = {clean(r) for r in c["rivals"]}
        no = [t for t in short("not_right") if t not in names]; yes = [t for t in short("also_right") if t not in other and t not in no]
        check(f"{name}: the sheet approves no other answer and adds no question ({x['id']})", yes == [] and x["easier"] == [] and x["details"] == [], x)
        check(f"{name}: the sheet's wrong answers are the idea's look-alikes, and none is an accepted name ({x['id']})", set(no) <= other and len(no) == len(x["not_right"]), (no, x["not_right"]))
    # the question checker: reads_blind() and astray()
    blind = sorted({q for _, q in qs}, key=lambda q: clean(q)[::-1])[:20]; d = T.ask(dict(learner=for_model(who=True), questions=[dict(n=i, question=q) for i, q in enumerate(blind)]), BLIND_READ)
    check(f"{name}: checker reply fits BLIND_READ", not valid(d, BLIND_READ), valid(d, BLIND_READ))
    got = {blind[x["n"]]: dict(said=" ".join(str(x.get("answer") or "").split())[:80], clear=bool(x.get("clear")) and x.get("fits") is not False, why=" ".join(str(x.get("why") or "").split())[:120]) for x in d["questions"] if isinstance(x.get("n"), int) and 0 <= x["n"] < len(blind)}
    check(f"{name}: the checker answers every question once", len(got) == len(blind) == len(d["questions"]))
    check(f"{name}: no question is taken the wrong way or called unclear on the checker's word", all(not b["said"] and b["clear"] and not b["why"] for b in got.values()), got)


def test_examiner(T, ch, name, taught_by_teacher):
    """exam(): a chapter with no sealed questions of its own, so the exam writer has to write them. Two exams in a row."""
    part = ch["concepts"][:2]; per = max(4, -(-EXAM_LEAST // len(part))); taught = list(taught_by_teacher) + [q for c in part for q in own(c)]; used = {fingerprint(q) for q in taught}; already = []
    for round_ in (1, 2):
        e = T.ask(exam_task(part, per, already), EXAM); check(f"{name}: exam {round_} fits EXAM", not valid(e, EXAM), valid(e, EXAM)); new = []
        for x, c in zip(e["ideas"], part):
            qs = [q for q in x["questions"] if isinstance(q, str) and 8 < len(q) < 300 and exam_ok(c, q, taught, used) and not awkward(q, MOST)]
            check(f"{name}: exam {round_}, the trainer would use every question written ({c['id']})", len(qs) == len(x["questions"]), [q for q in x["questions"] if q not in qs])
            check(f"{name}: exam {round_}, at least {per} questions for the idea, so the exam can be passed ({c['id']})", len(qs) >= per, len(qs))
            new += qs[:per]
        taught += new; used |= {fingerprint(q) for q in new}; already += new


def test_stories(T, ch, name, taught):
    """Trainer version 11. scenes(): little stories before the lesson. echo_stories(): new wordings and a story for every missed exam question."""
    part = ch["concepts"][:3]; words = {c["id"]: first_pool(c, *PER_IDEA) for c in part}; out = T.ask(story_task(part, words), STORIES)
    check(f"{name}: the stories reply fits STORIES", not valid(out, STORIES), valid(out, STORIES)); kept = stories_kept(out, part)
    check(f"{name}: one entry of stories for each idea, in the order asked", [x["id"] for x in out["ideas"]] == [c["id"] for c in part], [x["id"] for x in out["ideas"]])
    for x, c in zip(out["ideas"], part):
        k = kept[c["id"]]; check(f"{name}: the trainer would use every little story written ({c['id']})", len(k) == len(x["stories"]), [q for q in x["stories"] if q.strip() not in k])
        check(f"{name}: at least {STORY_FEWEST} little stories, so the idea is taught by stories ({c['id']})", len(k) >= STORY_FEWEST, len(k))
        check(f"{name}: no two little stories are the same, and none is a lesson wording ({c['id']})", len({clean(q) for q in k}) == len(k) and not {clean(q) for q in k} & {clean(q) for q in own(c) + c["statements"]})
        check(f"{name}: every little story ends with its question ({c['id']})", all(q.endswith("?") for q in k), [q for q in k if not q.endswith("?")])
    told_before = [q for v in kept.values() for q in v]
    # an exam the stand-in writes, and three of its questions missed: two of one idea and one of another, as one call can hold
    two = [dict(c, sealed=[]) for c in part[:2]]; e = T.ask(exam_task(two, 5, []), EXAM); exam = [q for x in e["ideas"] for q in x["questions"]]
    missed = [(two[0], q) for q in e["ideas"][0]["questions"][:2]] + [(two[1], q) for q in e["ideas"][1]["questions"][:1]]
    seen = {clean(q) for q in list(taught) + told_before + exam + [q for c in part for q in own(c)]}
    d = T.ask(echo_task(missed), ECHO); check(f"{name}: after an exam, the reply fits ECHO", not valid(d, ECHO), valid(d, ECHO)); got = echo_kept(d, missed, seen, exam)
    check(f"{name}: after an exam, one entry for each missed question", sorted(x["n"] for x in d["items"]) == list(range(len(missed))), [x["n"] for x in d["items"]])
    for x in d["items"]:
        c, q = missed[x["n"]]; w, s = got[x["n"]]
        check(f"{name}: the trainer would use every new wording and story written (missed question {x['n']})", len(w) == len(x["wordings"]) and len(s) == len(x["stories"]), (x["wordings"], [y["story"] for y in x["stories"]]))
        check(f"{name}: a new wording and a story for the missed question, so it can pass (missed question {x['n']})", len(w) >= 1 and len(s) >= 1, (len(w), len(s)))
        check(f"{name}: the story's answer is the idea's name (missed question {x['n']})", all(clean(y["answer"]) == clean(c["term"]) for y in s), [y["answer"] for y in s])
        check(f"{name}: no new wording is the missed question again (missed question {x['n']})", not any(near(t, q) for t in w + [y["q"] for y in s]), w)
    # the same for a lesson with long answers: the answer is a true sentence, and the story must not say it
    task, _ = teacher_task(two, {c["id"]: first_pool(c, *LONG_IDEA, long=True) for c in two}, *LONG_IDEA, long=True); f = T.ask(task, WORDS_LONG, long=True)
    true = {x["id"]: [" ".join(s.split()) for s in x.get("facts") or [] if isinstance(s, str) and 12 < len(s) < 240 and not s.strip().endswith("?")][:4] for x in f["ideas"]}
    e = T.ask(exam_task(two, 5, [], long=True, true=true), EXAM, long=True); exam = [q for x in e["ideas"] for q in x["questions"]]; missed = [(c, x["questions"][0]) for c, x in zip(two, e["ideas"]) if x["questions"]]
    for tale in (False, True):
        d = T.ask(echo_task(missed, long=True, tale=tale, true=true, around=[c["statements"][0] for c in part[2:]]), ECHO, long=True); kind = "long answers, long story" if tale else "long answers"
        check(f"{name}: after an exam ({kind}), the reply fits ECHO", not valid(d, ECHO), valid(d, ECHO)); got = echo_kept(d, missed, {clean(q) for q in exam}, exam, long=True, tale=tale)
        for x in d["items"]:
            c, q = missed[x["n"]]; w, s = got[x["n"]]
            check(f"{name}: after an exam ({kind}), the trainer would use all that was written (missed question {x['n']})", len(w) == len(x["wordings"]) and len(s) == len(x["stories"]), (x["wordings"], [y["story"] for y in x["stories"]]))
            check(f"{name}: after an exam ({kind}), a new wording and a story (missed question {x['n']})", len(w) >= 1 and len(s) >= 1, (len(w), len(s)))
            check(f"{name}: after an exam ({kind}), the story's answer is one of the idea's true sentences (missed question {x['n']})", all(y["answer"] in true[c["id"]] for y in s), [y["answer"] for y in s])


def test_grader(T, ch, name):
    c = ch["concepts"][0]; other = next((r for r in c["rivals"] if clean(r) and not any(clean(r) in clean(f) for f in c["forms"])), "something else"); t = c["term"]; q = (own(c) or c["statements"])[0]
    cases = [("right", f"It is called {t}."), ("right", f"The answer is {t}s"), ("wrong", f"{other.capitalize()}."), ("wrong", "Water turns  into\n a gas when it is warm."),
             ("part", f"{t.capitalize()} is the same thing as {other}."), ("part", f"The {t}, which is not what you think."), ("wrong", f"It could be {other} or {t}."),
             ("wrong", f"That is not {t}."), ("wrong", "A -- -- yes"), ("wrong", "..."), ("right", f"\u201c{t.upper()}\u201d \u2013 of course!")]
    ents = [entry(c, q, r) for _, r in cases]; ents[3]["note"] = "Your first_false must be copied from this reply exactly and appear in it only once, with a few of the words around it, and corrected must not be empty."
    d = T.ask(dict(replies=[dict(n=i, **e) for i, e in enumerate(ents)]), READ)
    check(f"{name}: grader reply fits READ", not valid(d, READ), valid(d, READ)); got = verdicts_kept(d, ents)
    check(f"{name}: every verdict passes the trainer's first-words check", len(got) == len(cases), sorted(set(range(len(cases))) - set(got)))
    check(f"{name}: the first words are the reply's own first three", all(x["starts"] == " ".join(ents[x["n"]]["reply"].split()[:3]) for x in d["replies"] if len(clean(ents[x["n"]]["reply"]).split()) > 2), [x["starts"] for x in d["replies"]])
    for i, (want, r) in enumerate(cases):
        v = got.get(i) or {}; check(f"{name}: grader says {want} for case {i}", v.get("verdict") == want, (r, v))
        check(f"{name}: never fair, never a clearer question, case {i}", v.get("verdict") != "fair" and not v.get("clearer"))
        check(f"{name}: a reason of under twelve words, case {i}", 0 < len((v.get("why") or "").split()) < 12, v.get("why"))
        if v.get("verdict") in ("part", "wrong"):
            check(f"{name}: the corrected reply is the plain right answer by the answer key, case {i}", score(dict(text=v["corrected"], stop=True), dict(q=q, forms=c["forms"], rivals=c["rivals"]))["exact"], v)
            check(f"{name}: the first wrong words stand exactly once in the reply, case {i}", not v["first_false"] or found(r, v["first_false"]) is not None, v)
            check(f"{name}: the first wrong words are given whenever the reply has plain words, case {i}", bool(v["first_false"]) or not re.search(r"[A-Za-z0-9]", r) or re.search(r"\s{2,}|\n", r), v)
        else: check(f"{name}: a right reply has no correction, case {i}", not v.get("first_false") and not v.get("corrected"), v)
        if v.get("verdict") == "part": check(f"{name}: a part-right reply is cut after the name, case {i}", r.startswith(v["corrected"][:-1]) and found(r, v["first_false"]) >= len(v["corrected"]) - 1, v)
    # the three fixed questions every lesson holds have a label for a term, not an answer
    e = dict(question="What is rain?", idea="rain", accepted=["water", "drops of water"], look_alikes=[], meaning="", reply="Rain is a kind of weather.")
    d = T.ask(dict(replies=[dict(n=0, **e)]), READ); check(f"{name}: an accepted answer decides, not the label of the question", d["replies"][0]["verdict"] == "wrong" and d["replies"][0]["corrected"] == "Water.", d)
    # 60 replies in one call, as the trainer sends at most
    many = [entry(c, q, f"{t} number {i}") for i in range(60)]; d = T.ask(dict(replies=[dict(n=i, **e) for i, e in enumerate(many)]), READ)
    check(f"{name}: sixty replies in one call, each with its own number", sorted(x["n"] for x in d["replies"]) == list(range(60)) and len(verdicts_kept(d, many)) == 60)
    # version 11 asks for "side", a false detail beside a right answer. The stand-in never names one; versions 9 and 10 do not ask, and get none
    check(f"{name}: where the trainer asks for a side detail, every reply has an empty one", all(x.get("side") == "" for x in d["replies"]), [x.get("side") for x in d["replies"][:3]])
    # version 11 also asks for the kindest reading of a reply that is not called right. The stand-in reads by rule and offers none, and it
    # gives a reason with every reply it does not call right, so the trainer never takes one of them for right for want of a reason
    check(f"{name}: where the trainer asks for the kindest reading, it is empty and passes only for a right reply", all(x.get("kindest") == "" and x.get("kindest_passes") is (x["verdict"] == "right") for x in d["replies"]), [(x.get("kindest"), x.get("kindest_passes"), x["verdict"]) for x in d["replies"][:3]])
    check(f"{name}: every reply that is not called right comes with its reason", all(x["verdict"] == "right" or str(x.get("why") or "").strip() for x in d["replies"]), [x for x in d["replies"] if x["verdict"] != "right" and not str(x.get("why") or "").strip()][:2])
    for shape, kind in ((READ_V10, "READ"), (READ_LONG_V10, "READ_LONG")):
        d = T.ask(dict(replies=[dict(n=i, **e) for i, e in enumerate(ents[:4])]), shape, long=kind == "READ_LONG"); check(f"{name}: the grader's reply fits {kind} as versions 9 and 10 ask for it", not valid(d, shape) and len(d["replies"]) == 4, valid(d, shape))
    d = T.ask(dict(replies=[dict(n=i, **e) for i, e in enumerate(ents[:4])]), READ_LONG, long=True); check(f"{name}: the grader's reply fits READ_LONG with a side detail and the kindest reading", not valid(d, READ_LONG) and all(x.get("side") == "" and x.get("kindest") == "" and x.get("kindest_passes") is (x["verdict"] == "right") and (x["verdict"] == "right" or str(x.get("why") or "").strip()) for x in d["replies"]), valid(d, READ_LONG) or d["replies"][:2])


def test_service(T):
    c = FOOD["concepts"][0]
    words = lambda frames: {w for f in frames for part in (f if isinstance(f, tuple) else (f,)) for w in re.findall("[a-z0-9]+", part.lower())}
    both = words(SH.EXAM_FRONT + SH.EXAM_BACK) & words([f for k in SH.FRAMES.values() for f in k])
    check("frames: the exam writer's sentence frames share no word with the teacher's", not both, sorted(both))
    check("frames: no frame holds a question mark or asks for an explanation", all("?" not in t and for_a_name(t) for t in SH.EXAM_FRONT + SH.EXAM_BACK + [x for k in SH.FRAMES.values() for f in k for x in f]))
    # the job is told from the schema's property names alone: no system message, and the schema only at the end of the user message
    task = dict(learner="a model", questions=[dict(n=0, question="What makes its own food?")]); d = T.ask(task, BLIND_READ, plain_json=True)
    check("service: a request for plain JSON is answered from the schema in the message", not valid(d, BLIND_READ) and len(d["questions"]) == 1, d)
    for schema, what in ((GRADE, "GRADE"), (REVIEW, "REVIEW"), (S_obj(dict(a=S_obj(dict(b=S_strs, c={"type": "number"})), d={"type": "string", "enum": ["x", "y"]})), "a made-up schema")):
        d = T.ask(dict(anything=[1, 2, 3]), schema); check(f"service: an unknown schema ({what}) gets the smallest object that fits it", not valid(d, schema), (d, valid(d, schema)))
    for schema, what in ((WORDS, "WORDS"), (WORDS_LONG, "WORDS_LONG"), (EASY, "EASY"), (EXAM, "EXAM"), (READ, "READ"), (READ_LONG, "READ_LONG"), (DROP, "DROP"), (BLIND_READ, "BLIND_READ")):
        for task, kind in (({}, "an empty task"), (dict(ideas="no", replies=7, questions=[None, 3, "x"], ask=None, sheet_for={"a": 1}), "a task of the wrong shape"),
                           (dict(ideas=[dict(id=5, term=None, accepted="x", statements=[None, 4], already=None)], replies=[dict(n="1"), dict(n=True), dict(n=0)], questions=[dict(n=0), dict(question="q")]), "a task with bad fields")):
            d = T.ask(task, schema, long="LONG" in what); check(f"service: {what} with {kind} still gets a reply that fits", not valid(d, schema), (d, valid(d, schema)))
    bad = [(b"{not json", "a body that is not JSON"), (b"[1, 2]", "a body that is a list"), (json.dumps(dict(messages=[])).encode(), "no messages"),
           (json.dumps(dict(messages=[dict(role="user", content="hello")])).encode(), "a message with no task"),
           (json.dumps(dict(messages=[dict(role="user", content="Task:\n{oops\n\nReturn JSON matching this schema:\n{}")])).encode(), "a task that is not JSON"),
           (json.dumps(dict(messages=[dict(role="user", content="Task:\n{}\n\nReturn JSON matching this schema:\nnone")])).encode(), "no schema"), (b"\xff\xfe\x00", "bytes that are not text")]
    for data, what in bad:
        code, text = T.raw(data)
        try: err = json.loads(text).get("error")
        except ValueError: err = None
        check(f"service: {what} is answered with HTTP 400 and a short JSON error", code == 400 and isinstance(err, str) and 0 < len(err) < 120, (code, text[:120]))
        check(f"service: the error for {what} holds none of the words that make the trainer change and repeat its request", not any(w in text for w in ("response_format", "json_schema", "max_completion_tokens")), text)
    code, _ = T.raw(b"{}", path="/nowhere"); check("service: another address is answered with 404", code == 404, code)
    code, text = T.raw(None, path="/models"); check("service: GET shows it is up and counts calls by job", code == 200 and json.loads(text)["calls"].get("teacher", 0) > 0, text[:200])
    d = T.ask(dict(learner="x", questions=[dict(n=0, question="Still there?")]), BLIND_READ); check("service: it still answers after every bad request", len(d["questions"]) == 1)
    # the trainer reads questions ahead while the lesson goes on, so two helpers can be asked at the same moment
    got = []; task = dict(replies=[dict(n=i, **entry(c, "What makes its own food?", f"{c['term']} {i}")) for i in range(30)])
    def one():
        try: got.append(len(T.ask(task, READ)["replies"]))
        except Exception as e: got.append(repr(e))
    ts = [threading.Thread(target=one) for _ in range(16)]; [t.start() for t in ts]; [t.join(30) for t in ts]
    check("service: sixteen requests at the same moment are all answered", got == [30] * 16, got)


def sweep(T, files):
    """Every chapter that comes with the trainer: the first teacher call of a lesson and a written exam for every idea."""
    ideas = refused = thin = unkept = exam_short = exam_refused = wrote = 0; long_meanings = []; st_refused = st_few = ec_refused = ec_none = ec_items = 0
    for f in files:
        ch = normalize(json.load(open(f, encoding="utf-8")), os.path.basename(f)); cs = ch["concepts"]
        for a in range(0, len(cs), 4):
            part = cs[a:a + 4]; words = {c["id"]: first_pool(c, *PER_IDEA) for c in part}; task, want = teacher_task(part, words, *PER_IDEA); out = T.ask(task, WORDS)
            if valid(out, WORDS): check(f"sweep: {os.path.basename(f)} teacher reply fits WORDS", False, valid(out, WORDS))
            keep, r = usable(out, part); refused += r; wrote += len(keep) + r; place(keep, words, *PER_IDEA)
            unkept += sum(len(words[c["id"]]["choose"]) < PER_IDEA[1] for c in part); thin += sum(len(words[c["id"]]["fit"]) < 4 for c in part); ideas += len(part)
            taught = [q for c in part for k in ("fit", "choose", "spare") for q in words[c["id"]][k]] + [q for c in part for q in own(c)]; used = {fingerprint(q) for q in taught}; before = []
            for b in range(0, len(part), 3):
                three = part[b:b + 3]; out = T.ask(story_task(three, words), STORIES); kept = stories_kept(out, three)
                st_refused += sum(len(x["stories"]) for x in out["ideas"]) - sum(len(v) for v in kept.values()); st_few += sum(len(v) < STORY_FEWEST for v in kept.values()); before += [q for v in kept.values() for q in v]
            for b in range(0, len(part), 2):
                two = part[b:b + 2]; per = max(4, -(-EXAM_LEAST // len(two))); e = T.ask(exam_task(two, per, []), EXAM); missed = []
                for x, c in zip(e["ideas"], two):
                    good = [q for q in x["questions"] if 8 < len(q) < 300 and exam_ok(c, q, taught, used) and not awkward(q, MOST)]; exam_refused += len(x["questions"]) - len(good); missed += [(c, q) for q in (good + [s for S in c["sealed"] for s in S])[:1]]
                    if len(good) < per: exam_short += 1; long_meanings.append(len(c["meaning"].split()))
                exam = [q for x in e["ideas"] for q in x["questions"]] + [s for c in two for S in c["sealed"] for s in S]
                if missed:
                    d = T.ask(echo_task(missed), ECHO); got = echo_kept(d, missed, {clean(q) for q in taught + before + exam}, exam); ec_items += len(missed)
                    ec_refused += sum(len(x["wordings"]) + len(x["stories"]) for x in d["items"]) - sum(len(w) + len(s) for w, s in got.values()); ec_none += sum(not w or not s for w, s in got.values())
    print(f"sweep: {len(files)} chapters, {ideas} ideas, {wrote} teacher questions, {T.calls} calls so far")
    check("sweep: the trainer's filter refuses no teacher question in any chapter", refused == 0, refused)
    check("sweep: every idea gets its four new wordings kept back", unkept == 0, unkept)
    check("sweep: no idea is too thin to teach", thin == 0, thin)
    check("sweep: the trainer would use every exam question the stand-in writes", exam_refused == 0, exam_refused)
    check("sweep: the trainer would use every little story the stand-in writes", st_refused == 0, st_refused)
    print(f"sweep: ideas with fewer than {STORY_FEWEST} little stories, which are then taught by questions only: {st_few} of {ideas}")
    print(f"sweep: after an exam, {ec_items} missed questions were given new wordings and stories; the trainer's filter refused {ec_refused} of them, and {ec_none} missed questions were left without a wording or a story")
    print(f"sweep: ideas for which the stand-in cannot write enough exam questions (their meaning line is too long to put in a frame): {exam_short} of {ideas}" + (f", meaning lines of {min(long_meanings)} to {max(long_meanings)} words" if long_meanings else ""))
    check("sweep: the exam writer falls short only for meaning lines of 17 words or more", all(n >= 17 for n in long_meanings), sorted(long_meanings)[:5])


def main():
    ap = argparse.ArgumentParser(description="Self-test of the stand-in helper.")
    ap.add_argument("--chapters", default=os.environ.get("ART_SELFTEST_CHAPTERS") or os.path.join(HERE, "..", "art_server", "duet_trainer_v11", "chapters"), help="folder with the trainer's chapter files")
    ap.add_argument("-v", "--verbose", action="store_true", help="print every check, not only the ones that fail")
    a = ap.parse_args(); VERBOSE[0] = a.verbose
    err = sys.stderr; sys.stderr = open(os.devnull, "w")          # the stand-in's own line for every call is not wanted here
    try:
        T = Bench(); files = sorted(glob.glob(os.path.join(a.chapters, "*.json")))
        sets = [("food chains (statements of truth)", FOOD, True)]
        small = next((f for f in files if os.path.basename(f).startswith("03-")), files[0] if files else None)
        if small: sets.append((os.path.basename(small), normalize(json.load(open(small, encoding="utf-8"))), False))
        else: print(f"no chapter files in {a.chapters}: only the built-in chapter is used")
        for name, ch, declarative in sets:
            taught = test_teacher(T, ch, name); test_short(T, ch, name); test_reviewer_checker(T, ch, name, taught)
            test_examiner(T, dict(ch, concepts=[dict(c, sealed=[]) for c in ch["concepts"]]), name, taught); test_stories(T, ch, name, taught); test_grader(T, ch, name); test_long(T, ch, name, declarative)
        test_service(T)
        if files: sweep(T, files)
        T.srv.shutdown()
    finally: sys.stderr = err
    print(f"{DONE[0] - len(FAILS)} of {DONE[0]} checks passed, {T.calls} helper calls answered")
    if FAILS: print("FAILED: " + "; ".join(FAILS[:8]) + (" ..." if len(FAILS) > 8 else ""))
    else: print("stand-in self-test: all passed")
    return 1 if FAILS else 0


if __name__ == "__main__":
    sys.exit(main())
