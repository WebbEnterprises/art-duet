#!/usr/bin/env python3
"""A stand-in for the trainer's five helper agents, so a short lesson can be tried without any AI key.

What it is
    A small web service that speaks the OpenAI chat-completions format on 127.0.0.1. The trainer sends each
    helper job (teacher, exam writer, grader, reviewer, question checker) to it and gets back JSON that fits
    the schema it asked for. Every answer is built by fixed rules from the task that was sent, and from
    nothing else. No model runs here, nothing is downloaded, and nothing leaves the machine.

What it is for
    Trying the program out, and tests. A real lesson should use real helper agents, because this one works
    by matching words, not by meaning:
      - the grader calls a reply right when an accepted name stands in it as whole words and no look-alike
        does. It cannot tell a true sentence from a false one, and it never calls an answer "fair";
      - the teacher and the exam writer do not write new questions. They put each statement, or the idea's
        meaning line, into a different sentence frame;
      - the reviewer drops only a question that holds its own answer, and the question checker has no
        objection to any question;
      - a "little story" (trainer version 11) is one of the idea's own statements told about one person in
        one place, and a new wording after a missed exam question is a statement in one more frame.
    A score reached with this stand-in says that the program works. It says little about what was learned.

How to start it
    python tools/standin_helper.py 8499
    It binds 127.0.0.1 only. The port is optional (8499 when left out). Stop it with Ctrl+C.
    GET http://127.0.0.1:8499/ shows that it is up and how many calls of each job it has answered.

How to point the trainer at it
    Set these in the environment of the server before it starts (same port as above):
      ART_ROLE_LESSON_PROVIDER=openai    ART_ROLE_LESSON_BASE_URL=http://127.0.0.1:8499/v1    ART_ROLE_LESSON_MODEL=standin
      ART_ROLE_SEALED_PROVIDER=openai    ART_ROLE_SEALED_BASE_URL=http://127.0.0.1:8499/v1    ART_ROLE_SEALED_MODEL=standin
      ART_ROLE_GRADER_PROVIDER=openai    ART_ROLE_GRADER_BASE_URL=http://127.0.0.1:8499/v1    ART_ROLE_GRADER_MODEL=standin
      ART_ROLE_OVERSEER_PROVIDER=openai  ART_ROLE_OVERSEER_BASE_URL=http://127.0.0.1:8499/v1  ART_ROLE_OVERSEER_MODEL=standin
      ART_ROLE_BUILDER_PROVIDER=openai   ART_ROLE_BUILDER_BASE_URL=http://127.0.0.1:8499/v1   ART_ROLE_BUILDER_MODEL=standin
    The trainer uses these only while no key is saved on the site's Keys page, no AI key is set in the
    environment (ANTHROPIC_API_KEY, OPENAI_API_KEY, XAI_API_KEY) and the site's Agents page has never been
    saved. With a key in place the lesson goes to the real, paid service instead. The model name can be any word.

How a job is recognised
    By the property names of the JSON schema that comes with the request, never by the wording of a prompt.
    One thing the task does not say is whether the lesson asks for names or for explanations. The schema
    tells that for the teacher and the grader. For the exam writer and the reviewer the stand-in looks for
    one fixed phrase in the first, unchangeable part of the system message; without it, it assumes names.

Standard library only. Python 3.10 or newer.
"""
import json
import re
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

DEFAULT_PORT = 8499
MOST_WORDS = 22          # the longest question the smallest model takes, used when the task names no limit
LONG_OVERLAP = 0.6       # long answers: this share of a reply's content words must stand in the true sentences
MAX_BODY = 20 * 1024 * 1024
LONG_MARK = "answers in one or two short sentences"   # stands only in the system message of a long-answer lesson

# ---------------------------------------------------------------------------------------------------------
# The trainer's own small rules, written out again here so that every question passes them before it is sent.
# ---------------------------------------------------------------------------------------------------------
_EITHER = re.compile(r"^(is|are|was|were|do|does|did|will|would|can)\b[^?]*\bor\b|[:,] (is|are|was|were|do|does|did) (it|this|that|they)\b[^?]*\bor\b|\bor (not|is it|are they)\b", re.I)
_NEG = {"not", "neither", "never", "no", "except"}
_NT = re.compile(r"n['\u2019]t\b", re.I)
_ARTICLES = ("the", "an", "a")


def clean(s):
    """Lower case, letters and digits only, one leading article taken off. The trainer compares answers this way."""
    s = " ".join(re.findall("[a-z0-9]+", str(s).lower()))
    return re.sub(r"^(the |an |a )", "", s)


def gives_away(q, forms):
    """Does the question hold one of its own accepted answers as whole words?"""
    w = " " + clean(q) + " "
    return any(" " + clean(f) + " " in w for f in forms if clean(f))


def near(a, b):
    """Two questions that share more than four fifths of their words count as the same question."""
    a, b = set(clean(a).split()), set(clean(b).split())
    return len(a & b) / max(1, len(a | b)) > .8


def awkward(q, most):
    """What the trainer finds wrong with a question by rule alone: too long, either-or, or two questions in one."""
    n = len(q.split())
    if n > most: return "too long"
    if _EITHER.search(q): return "either-or"
    if q.count("?") > 1: return "two questions"
    return ""


def found(text, words):
    """Where these words begin in the text. None unless they are there exactly once, as whole words."""
    w = words.strip().lower()
    at = [m.start() for m in re.finditer(r"(?<!\w)" + re.escape(w) + r"(?!\w)", text.lower())] if w else []
    return at[0] if len(at) == 1 else None


# ---------------------------------------------------------------------------------------------------------
# Reading a task safely: every field may be missing or of the wrong kind.
# ---------------------------------------------------------------------------------------------------------
def text_of(v): return v if isinstance(v, str) else ""
def list_of(v): return v if isinstance(v, list) else []
def texts_of(v): return [x for x in list_of(v) if isinstance(x, str) and x.strip()]
def dicts_of(v): return [x for x in list_of(v) if isinstance(x, dict)]


def word_limit(task):
    """The longest question allowed. The trainer says it in its note about the learner ("never more than 22")."""
    for k in ("reading_level", "learner"):
        m = re.search(r"never more than (\d+)", text_of(task.get(k)))
        if m: return max(8, min(60, int(m.group(1))))
    return MOST_WORDS


def numbers_asked(ask, names, default):
    """"For every idea: 6 ordinary, 0 matching, 5 checking." -> {"ordinary": 6, ...}. Capped, so a strange task can't ask for thousands."""
    out = {}
    for n in names:
        m = re.search(r"(\d+)\s+" + n, ask)
        out[n] = min(40, int(m.group(1))) if m else default[n]
    return out


# ---------------------------------------------------------------------------------------------------------
# Turning one statement into questions.
# A statement in a chapter is one of four things, and each is asked in its own way:
#   "ask"      it already asks for the name ("... What is that change called?", "Name this.")
#   "subject"  one sentence that begins with the name ("A producer makes its own food.")
#   "gap"      the name stands somewhere else in it; it is taken out and a gap is left
#   "clue"     a true line that does not hold the name ("a living thing that makes its own food")
# The accepted names are always taken out first, so no question can hold its own answer.
# ---------------------------------------------------------------------------------------------------------
_ASKS = re.compile(r"(^|[.!?]\s+)(name|give|say|tell|write|identify|state)\b", re.I)
GAP = "____"


def _form_pattern(forms):
    """One pattern for every accepted name, longest first, with a plain plural allowed and an article in front taken along."""
    alts = []
    for f in sorted({clean(f) for f in forms if clean(f)}, key=len, reverse=True):
        alts.append(r"[^A-Za-z0-9]+".join(re.escape(t) for t in f.split()))
    if not alts: return None
    return re.compile(r"(?<![A-Za-z0-9])(?:(?:the|an|a)\s+)?(?:" + "|".join(alts) + r")(?:e?s)?(?![A-Za-z0-9])", re.I)


def is_prompt(text):
    """Does this line ask for something, as a question or as "Name it."?"""
    return "?" in text or bool(_ASKS.search(text))


def sentence(text):
    """The line as a full sentence: first letter large, a full stop at the end."""
    t = " ".join(text.split())
    if not t: return t
    t = t[0].upper() + t[1:]
    return t if t[-1] in ".!?" else t + "."


def bases(statement, forms):
    """The plain ways to ask for the name from this one statement, and whether each is the statement itself."""
    st = " ".join(text_of(statement).split())
    if len(st) < 4: return []
    pat = _form_pattern(forms)
    hits = list(pat.finditer(st)) if pat else []
    if not hits:
        if is_prompt(st): return [(st, True)]
        t = sentence(st)
        return [(t + " " + tail, False) for tail in ("What is this called?", "What is the name for this?", "Which name is meant?", "Name it.")]
    first = hits[0]
    one_sentence = not re.search(r"[.!?]\s+\S", st)
    if first.start() == 0 and one_sentence and "?" not in st:
        rest = pat.sub("it", st[first.end():]).strip().rstrip(".!").strip()
        if len(rest.split()) >= 2 and rest[0].islower():
            m = re.match(r"(is|are|was|were)\s+(.+)", rest)
            out = []
            if m and len(m.group(2).split()) >= 2:
                out += [(f"What is the name for {m.group(2)}?", False), (f"What do we call {m.group(2)}?", False)]
            else:
                out += [(f"What {rest}?", False)]
            out += [(f"Something {rest}. What is it called?", False), (f"It {rest}. What is its name?", False)]
            return out
    gapped = sentence(pat.sub(GAP, st))
    return [(f"{gapped} Which name goes in the gap?", False), (f"Fill in the missing name. {gapped}", False),
            (f"A name is left out here. {gapped}", False), (f"{gapped} What belongs in the gap?", False)]


# Sentence frames: (put in front, put behind). None of them holds a question mark, and none uses a word that
# would make the trainer take a question for a name as a request to explain ("explain", "describe", "why").
FRAMES = dict(
    ordinary=[("Here is a question.", ""), ("", "Say the exact name."), ("Think about this.", ""), ("", "Answer with the name only."),
              ("Listen closely.", ""), ("", "One short answer, please."), ("A teacher asks you this.", ""), ("", "Give just the name."),
              ("Try this one.", ""), ("", "Name it in a word or two."), ("Quiz time.", ""), ("", "Use the proper name."),
              ("Now a question for you.", ""), ("", "Reply with its name."), ("Ready for the next one.", ""), ("", "Keep it to the name.")],
    matching=[("Pick the right name.", ""), ("", "Choose the name that fits."), ("Match a name to this.", ""), ("", "Use one of your new names."),
              ("Sort this one.", ""), ("", "Say which name it belongs to."), ("Decide between your new names.", ""), ("", "Pick one name from the lesson.")],
    checking=[("Check yourself.", ""), ("", "Be exact."), ("One more to be sure.", ""), ("", "Just the right name, nothing else."),
              ("Last check.", ""), ("", "Keep your answer short."), ("Show that you know it.", ""), ("", "The exact name is enough."),
              ("Make sure of this one.", ""), ("", "Only its proper name counts.")],
    easy=[("Easy one.", ""), ("", "Just name it."), ("Quick.", ""), ("", "Only the name."), ("Simple one.", ""), ("", "Name it."), ("Short one.", ""), ("Go on.", "")])

# The exam writer's frames share no word at all with the teacher's frames above, not even "the" or "name". The trainer refuses an
# exam question that shares more than four fifths of its words with a taught one, and a taught one is a statement in a teacher's
# frame. So an exam question has to bring enough words of its own: at least a quarter as many as the meaning line has.
EXAM_FRONT = ["Final exam.", "Exam day has come.", "Sealed test paper.", "Points are at stake.", "Graded task ahead.", "Test begins."]
EXAM_BACK = ["Write down whichever term applies.", "Full marks need correct spelling.", "Graders expect clearly printed labels.",
             "Marks reward correct terms.", "Print each letter neatly.", "Scores reward accuracy.", "Spelling matters.", "Write clearly."]

# Long-answer lessons: the question asks for an explanation and names the idea, in quotes, so that any term fits the sentence.
LONG_FRAMES = dict(
    ordinary=['What does "{t}" mean?', 'Explain "{t}" in one short sentence.', 'What is meant by "{t}"?', 'Tell me about "{t}".',
              'In your own words, what does "{t}" mean?', 'Describe "{t}" in a sentence or two.', 'A friend asks what "{t}" means. What do you say?',
              'How would you explain "{t}" to a child?', 'What should a second grader know about "{t}"?', 'Say in one sentence what "{t}" is about.',
              'Give a short explanation of "{t}".', 'What can you tell me about "{t}"?', 'Someone has never heard of "{t}". Explain it to them.',
              'Write one or two short sentences about "{t}".', 'Sum up "{t}" for a classmate.', 'What does "{t}" mean, said simply?'],
    matching=['What is the main thing to know about "{t}"?', 'Explain "{t}" to a new student.', 'What is "{t}" all about?', 'Tell a friend what "{t}" means.',
              'In a sentence, what does "{t}" mean?', 'Give the meaning of "{t}".', 'Say briefly what "{t}" means.', 'What would you write about "{t}"?'],
    checking=['Your teacher says "{t}". What does that mean?', 'You read "{t}" in a book. What does it mean?', 'At dinner someone says "{t}". Explain it.',
              'A little sister asks about "{t}". What do you tell her?', 'On a walk you talk about "{t}". How do you explain it?',
              'A sign says "{t}". What does it mean?', 'In class the term "{t}" comes up. Explain it.', 'A letter asks about "{t}". What do you answer?'],
    easy=['What does "{t}" mean?', 'Say what "{t}" means.', 'What is "{t}"?', 'Tell me about "{t}".', 'Explain "{t}".', 'What is "{t}" about?'],
    exam=['For the test: what does "{t}" mean?', 'Write one sentence that explains "{t}".', 'Exam question. What is meant by "{t}"?',
          'On the test you must explain "{t}". What do you write?', 'Test time. Say what "{t}" means.', 'Put the meaning of "{t}" into one sentence.',
          'The final test asks about "{t}". Explain it briefly.', 'For a point, tell what "{t}" means.', 'Write down what you know about "{t}".',
          'The exam says: explain "{t}".', 'Answer for the test. What is "{t}" about?', 'Sealed question. Explain what "{t}" means.',
          'In the exam hall you read "{t}". What does it mean?', 'Finish the test with this. What does "{t}" mean?'])


def frame(pair, base): return " ".join(x for x in (pair[0], base, pair[1]) if x)


class Picker:
    """Hands out questions for one idea and refuses any that the trainer would refuse, or that was given before."""
    def __init__(s, forms, most, already=(), long=False):
        s.forms, s.most, s.long = forms, most, long
        s.taken = {clean(q) for q in already if isinstance(q, str)}

    def ok(s, q):
        if not 8 < len(q) < 300 or clean(q) in s.taken or awkward(q, s.most): return False
        return s.long or not gives_away(q, s.forms)

    def take(s, candidates, n, apart=()):
        """The first n that pass. `apart`: questions each new one must also be clearly different from."""
        out = []
        for q in candidates:
            if len(out) >= n: break
            if s.ok(q) and not any(near(q, x) for x in apart) and not any(near(q, x) for x in out if apart):
                out.append(q); s.taken.add(clean(q))
        return out


def spread(per_statement, frames, identity_too=True):
    """Every statement in every frame, ordered so that neighbours differ in both. A statement that already asks is never sent back unchanged."""
    out, seen = [], set()
    if not per_statement: return out
    rounds = (len(frames) + 1) * max(len(b) for b in per_statement)
    for r in range(rounds):
        for i, bs in enumerate(per_statement):
            base, is_own = bs[r % len(bs)]
            k = (r + i) % (len(frames) + 1)
            if k == len(frames):
                if is_own or not identity_too: continue
                q = base
            elif frames[k][1] and frames[k][1].split()[0].lower() == re.split(r"(?<=[.!?])\s+", base)[-1].split()[0].lower(): continue   # not "Name the process. Name it."
            else: q = frame(frames[k], base)
            if q not in seen: seen.add(q); out.append(q)
    return out


def idea_parts(x):
    """What the task says about one idea, with the term always among its accepted names."""
    term = text_of(x.get("term")).strip()
    forms = list(dict.fromkeys([f for f in [term] + texts_of(x.get("accepted")) if f.strip()]))
    return term, forms, texts_of(x.get("statements")), texts_of(x.get("already"))


# ---------------------------------------------------------------------------------------------------------
# Teacher
# ---------------------------------------------------------------------------------------------------------
def facts_from(statements, term):
    """Three true sentences for a long-answer lesson, taken from the statements. A statement that is a question is turned into
    a sentence with its answer, by a few safe patterns; any other question is quoted with its answer."""
    out = []
    def add(f):
        f = " ".join(f.split())
        if 12 < len(f) < 240 and not f.endswith("?") and f not in out: out.append(f)
    for st in statements:
        if not is_prompt(st): add(sentence(st))
    for st in statements:
        if len(out) >= 3: break
        if not is_prompt(st): continue
        parts = re.split(r"(?<=[.!?])\s+", " ".join(st.split())); lead, last = " ".join(parts[:-1]), parts[-1]
        m = re.match(r"What (is|are) (that|this|it|they|these|those)((?: [A-Za-z-]+){0,3}?) called\?$", last)
        n = re.match(r"Name (this|that|the)((?: [A-Za-z-]+){0,4})\.$", last)
        if m: tail = f"{m.group(2).capitalize()}{m.group(3)} {m.group(1)} called {term}."
        elif last == "What is it?": tail = f"It is {term}."
        elif n: tail = f"{'This' if n.group(1) == 'the' and not n.group(2) else n.group(1).capitalize()}{n.group(2)} is {term}."
        elif last in ("Name it.", "Name this."): tail = f"This is {term}."
        else: tail = None
        if tail and lead and "?" not in lead: add(lead + " " + tail)
        else: add(f'The answer to "{" ".join(st.split())}" is {term}.')
    return out[:3]


def teacher(task, long):
    ask = text_of(task.get("ask")); ideas = dicts_of(task.get("ideas")); most = word_limit(task)
    easier = "easier" in ask.lower()
    want = numbers_asked(ask, ("ordinary", "matching", "checking"), dict(ordinary=8, matching=2 if len(ideas) > 1 else 0, checking=0 if easier else 3))
    out, made = [], 0
    for x in ideas:
        term, forms, statements, already = idea_parts(x)
        hard = dicts_of(x.get("too_hard")); P = Picker(forms, most, already + statements, long)
        if long:
            name = term or "this"; fill = lambda key: [f.format(t=name) for f in LONG_FRAMES[key]]
            first = P.take(fill("easy"), min(want["ordinary"], len(hard)) if not easier else want["ordinary"])
            row = dict(id=text_of(x.get("id")), facts=facts_from(statements, name), matching=P.take(fill("matching"), want["matching"]),
                       ordinary=first + P.take(fill("ordinary"), want["ordinary"] - len(first)), checking=P.take(fill("checking"), want["checking"]))
        else:
            per = [b for b in (bases(st, forms) for st in statements) if b]
            short = sorted(per, key=lambda b: len(b[0][0].split()))[:3]          # the shortest statements are the plainest clues this stand-in has
            first = P.take(spread(short, FRAMES["easy"]), want["ordinary"] if easier else min(want["ordinary"], len(hard)))
            # matching: the same frame for every idea, so only the clue differs from one idea to the next
            match = []
            for m in range(want["matching"]):
                if not per: break
                tries = [frame(FRAMES["matching"][(m + j) % len(FRAMES["matching"])], per[(m + j) % len(per)][0][0]) for j in range(len(FRAMES["matching"]))]
                match += P.take(tries, 1)
            row = dict(id=text_of(x.get("id")), ordinary=first + P.take(spread(per, FRAMES["ordinary"]), want["ordinary"] - len(first)),
                       matching=match, checking=P.take(spread(per, FRAMES["checking"], identity_too=False), want["checking"]))
        made += sum(len(row[k]) for k in ("ordinary", "matching", "checking")); out.append(row)
    return dict(ideas=out), f"{len(ideas)} ideas, {made} questions"


def easy(task):
    """Short questions for an idea the learner is stuck on. In a naming lesson the answer is the idea's name; in a long-answer
    lesson each asks for the last word of one true sentence, and that word is the answer."""
    ask = text_of(task.get("ask")); limit = word_limit(task); most = min(limit, 12); small_facts = "copied from" in ask
    m = re.search(r"Write (\d+)", ask); n = min(12, int(m.group(1))) if m else 5
    out, made = [], 0
    for x in dicts_of(task.get("ideas")):
        term, forms, statements, already = idea_parts(x); rows = []
        if small_facts:
            had = {clean(q) for q in already}
            for st in statements:
                for s_ in re.split(r"(?<=[.!?])\s+", " ".join(st.split())):
                    w = s_.rstrip(".!").split()
                    if s_.endswith("?") or '"' in s_ or len(w) < 4 or len(rows) >= n: continue
                    answer = w[-1].strip(",;:()"); lead = w[:-1]
                    if lead[-1].lower() in _ARTICLES: lead = lead[:-1]
                    q = " ".join(lead) + " what?"
                    if len(clean(answer)) < 3 or clean(q) in had or len(q.split()) > 10 or gives_away(q, [answer]) or awkward(q, most): continue
                    had.add(clean(q)); rows.append(dict(question=q, answers=[answer]))
        else:
            per = sorted((b for b in (bases(st, forms) for st in statements) if b), key=lambda b: len(b[0][0].split()))[:3]
            P = Picker(forms, min(limit, max(most, min(len(b[0][0].split()) for b in per) + 2)) if per else most, already + statements)   # twelve words at most, or the shortest statement and two more
            qs = sorted(P.take(spread(per, FRAMES["easy"]), 3 * n), key=lambda q: len(q.split()))[:n]
            rows = [dict(question=q, answers=forms) for q in reversed(qs)]          # the shortest come last
        made += len(rows); out.append(dict(id=text_of(x.get("id")), short=rows))
    return dict(ideas=out), f"{len(out)} ideas, {made} short questions"


# ---------------------------------------------------------------------------------------------------------
# Exam writer: sees each idea's term, accepted names and meaning, and the exam questions used before.
# ---------------------------------------------------------------------------------------------------------
def examiner(task, long):
    ask = text_of(task.get("ask")); most = word_limit(task); already = texts_of(task.get("already"))
    m = re.search(r"Write (\d+)", ask); n = min(40, int(m.group(1))) if m else 6
    out, made = [], 0
    for x in dicts_of(task.get("ideas")):
        term, forms, _, _ = idea_parts(x); meaning = " ".join(text_of(x.get("meaning")).split())
        P = Picker(forms, most, already + [meaning], long)
        if long:
            qs = P.take([f.format(t=term or "this") for f in LONG_FRAMES["exam"]], n, apart=already)
        else:
            bs = bases(meaning, forms); plain = [b for b, _ in bs]
            # every frame alone, then every front with every back; the picker keeps those that are neither too long nor too like another
            order = [f for pair in zip([(a, "") for a in EXAM_FRONT], [("", b) for b in EXAM_BACK]) for f in pair] + [("", b) for b in EXAM_BACK[len(EXAM_FRONT):]]
            order += [(EXAM_FRONT[i], EXAM_BACK[(i + k) % len(EXAM_BACK)]) for k in range(len(EXAM_BACK)) for i in range(len(EXAM_FRONT))]
            cands = [frame(f, bs[(j + i) % len(bs)][0]) for i in range(len(bs)) for j, f in enumerate(order)] if bs else []
            # a new exam question must differ clearly from the meaning line itself (it may be a taught question) and from every earlier exam question
            qs = P.take(cands, n, apart=already + plain + [meaning])
        made += len(qs); out.append(dict(id=text_of(x.get("id")), questions=qs))
    return dict(ideas=out), f"{len(out)} ideas, {made} questions"


# ---------------------------------------------------------------------------------------------------------
# Grader
# ---------------------------------------------------------------------------------------------------------
def first_words(reply, n=3):
    """The first three words of the reply, copied exactly. The trainer compares them with the reply, both cleaned, and throws a
    verdict away when they differ. In the rare reply where three words do not pass that check (a lone article in front of signs),
    more words are copied, and when nothing passes the field is left empty, which the trainer accepts."""
    words = reply.split(); said = clean(reply).split()
    for k in range(min(n, len(words)), len(words) + 1):
        got = clean(" ".join(words[:k])).split()
        if got and said[:len(got)] == got: return " ".join(words[:k])
    return ""


def spans(text):
    """The reply as cleaned words with their places, the leading article left out as the trainer leaves it out."""
    t = [(m.group().lower(), m.start(), m.end()) for m in re.finditer(r"[A-Za-z0-9]+", text)]
    return t[1:] if len(t) > 1 and t[0][0] in _ARTICLES else t


def match_at(toks, i, form):
    """Does this accepted name stand at word i? Its last word may be a plain plural."""
    f = form.split()
    if not f or i + len(f) > len(toks): return False
    got = [t[0] for t in toks[i:i + len(f)]]
    return got[:-1] == f[:-1] and got[-1] in (f[-1], f[-1] + "s", f[-1] + "es")


def unique_from(text, start):
    """The words of the reply from this place on, as few as appear only once in it. Empty when no such quote can be made."""
    for m in re.finditer(r"\S+", text):
        if m.end() <= start: continue
        quote = " ".join(text[start:m.end()].split())
        if len(quote) > 280: break
        if found(text, quote) == start: return quote
    return ""


def name_in_reply(reply, accepted, look_alikes):
    """What the words alone show: is an accepted name in it, does it begin with one, is a look-alike in it, is a "not" in it."""
    toks = spans(reply); forms = [clean(f) for f in accepted if clean(f)]
    fs = set(forms) | {f + "s" for f in forms}
    has = any(match_at(toks, i, f) for f in forms for i in range(len(toks)))
    lead = next((len(f.split()) for f in sorted(forms, key=len, reverse=True) if match_at(toks, 0, f)), 0)
    rivals = [clean(r) for r in look_alikes if clean(r) and clean(r) not in fs and not any(clean(r) in f for f in fs)]   # the answer key's own rule
    rival = any(match_at(toks, i, r) for r in rivals for i in range(len(toks)))
    neg = bool(_NEG & {t[0] for t in toks}) or bool(_NT.search(reply))
    return toks, has, lead, rival, neg


def capital(t): return t[:1].upper() + t[1:] if t else t


def read_names(task):
    """Short answers. "right": an accepted name stands in the reply as whole words, and neither a look-alike nor a "not" does.
    "part": the reply begins with the name and then a look-alike or a "not" follows; everything after the name is marked, and the
    corrected reply is the name alone. "wrong": anything else; the corrected reply is the plain name. Never "fair"."""
    out = []
    for e in dicts_of(task.get("replies")):
        if not isinstance(e.get("n"), int) or isinstance(e.get("n"), bool): continue
        reply = text_of(e.get("reply")); accepted = texts_of(e.get("accepted")) or texts_of([e.get("idea")])
        toks, has, lead, rival, neg = name_in_reply(reply, accepted, texts_of(e.get("look_alikes")))
        v = dict(n=e["n"], starts=first_words(reply), verdict="wrong", why="", first_false="", corrected="", clearer="")
        if has and not rival and not neg: v.update(verdict="right", why="it names the idea")
        elif lead and len(toks) > lead:
            v.update(verdict="part", why="it starts right, then names something else" if rival else "it starts right, then says not",
                     first_false=unique_from(reply, toks[lead][1]), corrected=reply[:toks[lead - 1][2]].strip() + ".")
        else:
            v.update(why="it also names a look-alike idea" if has and rival else "it says not, so it may mean something else" if has else "it does not name the idea",
                     first_false=unique_from(reply, toks[0][1]) if toks else "", corrected=capital(accepted[0].strip()) + "." if accepted else "")
        out.append(v)
    return dict(replies=out), f"{len(out)} replies, " + ", ".join(f"{sum(v['verdict'] == k for v in out)} {k}" for k in ("right", "part", "wrong"))


_STOP = set("""a an the and or but if so of in on at to for by from with as is are was were be been being it its this that these those they them their
there here what which who whom whose when where why how do does did has have had can could will would should may might must than then also very
just only you your we our i me my he she his her not no""".split())


def content(text):
    """The words that carry meaning: no little words, a plain plural counted as the same word."""
    return {w[:-1] if len(w) > 3 and w.endswith("s") else w for w in clean(text).split() if w not in _STOP and len(w) > 2}


def true_sentences(text):
    """The sentences of a text. A sentence is not cut inside double quotes."""
    out = []
    for p in re.split(r"(?<=[.!?])\s+", " ".join(text.split())):
        if out and out[-1].count('"') % 2: out[-1] += " " + p
        elif p: out.append(p)
    return out


def read_explanations(task):
    """Long answers, judged sentence by sentence by word overlap with the true sentences in "meaning".
    A sentence of the reply passes when at least 60% of its content words stand in the true sentences (LONG_OVERLAP), at least two
    of them do (one, when it has only one), and it has no "not" that the true sentences lack. A sentence with no content word is
    passed over.
      right  every sentence passes, and the reply holds a true word that the question did not already give it
      part   the first sentence passes and a later one does not: everything from that sentence on is marked, and the corrected
             reply is the reply up to there
      wrong  anything else: the corrected reply is the true sentence that shares most words with the question"""
    out = []
    for e in dicts_of(task.get("replies")):
        if not isinstance(e.get("n"), int) or isinstance(e.get("n"), bool): continue
        reply = text_of(e.get("reply")); q = text_of(e.get("question")); meaning = text_of(e.get("meaning")); idea = text_of(e.get("idea"))
        true = true_sentences(meaning)
        M = content(meaning + " " + idea + " " + " ".join(texts_of(e.get("accepted")))); Q = content(q)
        neg_ok = bool(_NEG & set(clean(meaning).split())) or bool(_NT.search(meaning))
        def passes(t):
            R = content(t); both = R & M
            if len(both) < min(2, len(R)) or len(both) / len(R) < LONG_OVERLAP: return False
            return neg_ok or not (_NEG & set(clean(t).split()) or _NT.search(t))
        sents = [m for m in re.finditer(r"[^.!?]+[.!?]*", reply) if content(m.group())]
        good = 0
        while good < len(sents) and passes(sents[good].group()): good += 1
        kept = reply[:sents[good].start()] if good < len(sents) else reply
        new = bool((content(kept) & M) - Q) if good else False
        v = dict(n=e["n"], starts=first_words(reply), asks_for=" ".join(("an explanation of " + (idea or "the idea")).split()[:7]), answers_question=True,
                 verdict="right", why="its words match the true sentences", first_false="", corrected="", corrected_answers=False)
        if new and good < len(sents):
            first = re.search(r"\w", reply[sents[good].start():])
            v.update(verdict="part", why="it starts right, then goes on with other things", first_false=unique_from(reply, sents[good].start() + first.start()),
                     corrected=kept.strip().rstrip(".!?") + ".", corrected_answers=True)
        elif not new:
            best = max(true, key=lambda s_: (len(content(s_) & Q), -true.index(s_))) if true else ""
            first = re.search(r"\w", reply)
            v.update(verdict="wrong", answers_question=False, why="its words do not match the true sentences" if not good else "it only gives the question's words back",
                     first_false=unique_from(reply, first.start()) if first else "", corrected=best, corrected_answers=bool(best and (content(best) & Q or not Q)))
        out.append(v)
    return dict(replies=out), f"{len(out)} replies, " + ", ".join(f"{sum(v['verdict'] == k for v in out)} {k}" for k in ("right", "part", "wrong"))


# ---------------------------------------------------------------------------------------------------------
# Reviewer
# ---------------------------------------------------------------------------------------------------------
def reviewer(task, long):
    """Nothing is dropped unless a question for a name holds that name. Such a question cannot be saved by rule, so "reworded" stays
    empty and the trainer leaves it out. "everyday" is always empty: this stand-in knows no everyday questions.
    The sheet has one entry for each idea asked for, because the trainer asks again at every review until it has one:
    "not_right" lists the idea's look-alikes (a bare look-alike is then marked wrong without a call), and the rest is empty, so
    nothing is added to the lesson and no other answer is approved by this stand-in's word."""
    drop = []
    for x in dicts_of(task.get("questions")):
        if not isinstance(x.get("n"), int) or isinstance(x.get("n"), bool): continue
        answer = text_of(x.get("answer")); also = texts_of(x.get("also_accepted"))
        naming = not long and (clean(answer) in {clean(f) for f in also} if also else len(clean(answer).split()) < 5)   # an explanation's "answer" is whole sentences, never one of the names
        if naming and gives_away(text_of(x.get("question")), also + [answer]):
            drop.append(dict(n=x["n"], why="the answer stands in the question", reworded=""))
    sheet = []
    for x in dicts_of(task.get("sheet_for")):
        names = {clean(f) for f in texts_of(x.get("accepted")) + [text_of(x.get("term"))]}
        no = [r.strip() for r in texts_of(x.get("look_alikes")) if clean(r) not in names and len(clean(r).split()) < 6]
        sheet.append(dict(id=text_of(x.get("id")), also_right=[], not_right=list(dict.fromkeys(no))[:6], easier=[], details=[]))
    n = len(dicts_of(task.get("questions")))
    return dict(drop=drop, everyday=[], sheet=sheet), f"{n} questions, {len(drop)} dropped, {len(sheet)} sheets"


# ---------------------------------------------------------------------------------------------------------
# Question checker
# ---------------------------------------------------------------------------------------------------------
def checker(task):
    """The checker sees the questions and nothing else, and is asked which name each one wants. A program without the lesson
    cannot know that, so the honest answer is no name at all: "answer" is left empty. The trainer treats an empty answer as
    "said nothing against it" (its check for a question taken the wrong way returns nothing when the answer is empty), whereas
    any guessed word that is not the idea would have the question thrown out. "clear" and "fits" are true: the trainer already
    applies its own rules for length, either-or and double questions before and after this call, and this stand-in has nothing to
    add to them. So no question leaves the lesson because of the stand-in, and none is called too hard on its word."""
    out = [dict(n=x["n"], answer="", clear=True, fits=True, why="") for x in dicts_of(task.get("questions")) if isinstance(x.get("n"), int) and not isinstance(x.get("n"), bool)]
    return dict(questions=out), f"{len(out)} questions, none turned down"


# ---------------------------------------------------------------------------------------------------------
# Little stories (trainer version 11). The stand-in can't invent a scene that shows an idea. A "story" here is one of the
# idea's own statements, told about one person in one place, with the statement's own question for the name at the end.
# That is enough to carry a lesson through the story steps; it proves the path, not the teaching.
# ---------------------------------------------------------------------------------------------------------
PEOPLE = ["Mia", "Ben", "Nora", "Sam", "Lena", "Tom", "Ada", "Leo", "Ruth", "Max", "Ivy", "Carl"]
PLACES = ["at the pond", "in the garden", "on the farm", "at the market", "in the kitchen", "on a walk", "at the library", "by the river", "in the park", "on the bus"]
DOES = ["wonders about this", "hears this", "reads this", "thinks about this"], ("wonders", "asks")
LATER = ["is told this", "notices this", "sees this", "learns this"], ("looks up", "stops")          # after an exam: no story is ever the same as one written before the lesson


def scenes(skip=0, does=DOES):
    """Story openings: first a person doing something in a place, then the person alone, for a statement that leaves little room."""
    full = [f"{PEOPLE[(i + skip) % len(PEOPLE)]} {does[0][i % len(does[0])]} {PLACES[(i * 3 + skip) % len(PLACES)]}." for i in range(2 * len(PEOPLE))]
    return full + [f"{p} {d}." for d in does[1] for p in PEOPLE[skip % len(PEOPLE):] + PEOPLE[:skip % len(PEOPLE)]]


def told_as_stories(statements, forms, skip, does=DOES):
    """Every statement that can end in a question for the name, behind every opening; neighbours differ in both."""
    base = list(dict.fromkeys(b for st in statements for b, _ in bases(st, forms) if b.endswith("?")))
    fronts = scenes(skip, does)
    return [f"{fronts[i]} {base[(i + r) % len(base)]}" for r in range(len(base)) for i in range(len(fronts))] if base else []


def storyteller(task):
    """Before a lesson: so many little stories for each idea, each ending with a question whose answer is the idea's name."""
    ask = text_of(task.get("ask")); most = word_limit(task); m = re.search(r"Write (\d+)", ask); n = min(40, int(m.group(1))) if m else 20
    out, made = [], 0
    for k, x in enumerate(dicts_of(task.get("ideas"))):
        term, forms, statements, already = idea_parts(x)
        P = Picker(forms, most, already + statements); qs = [q for q in P.take(told_as_stories(statements, forms, 5 * k), 3 * n) if 15 < len(q) < 300][:n]
        made += len(qs); out.append(dict(id=text_of(x.get("id")), stories=qs))
    return dict(ideas=out), f"{len(out)} ideas, {made} little stories"


# After a missed exam question was put right: new wordings with the same answer, and little stories that end with it.
# The frames are its own, so a new wording is never the same sentence as a taught question or an exam question.
AGAIN = [("Once more, another way.", ""), ("", "Its usual label will do."), ("Asked afresh.", ""), ("", "Same reply as before, said plainly."),
         ("Another way to put it.", ""), ("", "Say that label once more.")]
AGAIN_LONG = ['Once more, another way: what does "{t}" mean?', 'Asked afresh, what is "{t}" about?', 'Say again in plain words what "{t}" means.',
              'Another way to put it: what is meant by "{t}"?', 'Tell a friend once more what "{t}" means.', 'Put "{t}" into one plain sentence again.']
TALES = ['{p} hears "{t}" {w} and asks an older friend about it. What does "{t}" mean?', '{p} reads "{t}" {w} and stops to think. What is "{t}" about?',
         '{p} is asked about "{t}" {w} by a small child. What should {p} say it means?', '{p} sees "{t}" written down {w}. What is meant by it?']


def echo_writer(task):
    """For each missed exam question: new wordings with the same answer, and little stories with their answer. In a naming lesson
    the answer is the idea's name; in a long-answer lesson it is the first true sentence the task gives for the idea."""
    ask = text_of(task.get("ask")); most = word_limit(task); long = "one fact" in ask; m = re.search(r"(\d+) new plain questions", ask); n = min(8, int(m.group(1))) if m else 3
    tale = re.search(r"(\d+) words in all", ask); size = max(most, min(80, int(tale.group(1)))) if tale else most
    out, w_made, s_made, one = [], 0, 0, {}          # one: two missed questions of the same idea in a call never get the same wording or story
    for k, x in enumerate(dicts_of(task.get("items"))):
        if not isinstance(x.get("n"), int) or isinstance(x.get("n"), bool): continue
        term, forms, statements, already = idea_parts(x); missed = text_of(x.get("missed"))
        P, S = one.setdefault(clean(term), (Picker(forms, most, (), long), Picker(forms, size, (), long)))
        for p in (P, S): p.taken |= {clean(q) for q in already + statements + [missed]}
        if long:
            name = term or "this"; fact = (facts_from(statements, name) or [""])[0]
            words = P.take([f.format(t=name) for f in AGAIN_LONG], n, apart=[missed])
            tales = [dict(story=q, answer=fact) for q in S.take([f.format(p=PEOPLE[(i + 3 * k) % len(PEOPLE)], w=PLACES[(i + 2 * k) % len(PLACES)], t=name) for i, f in enumerate(TALES * 2)], n) if fact]
        else:
            per = [b for b in (bases(st, forms) for st in statements) if b]
            words = [q for q in P.take(spread(per, AGAIN, identity_too=False), 3 * n, apart=[missed]) if q.endswith(("?", "."))][:n]
            tales = [dict(story=q, answer=term) for q in S.take(told_as_stories(statements, forms, 7 + 3 * k, LATER), 3 * n, apart=[missed]) if 15 < len(q) < 300][:n]
        w_made += len(words); s_made += len(tales); out.append(dict(n=x["n"], wordings=words, stories=tales))
    return dict(items=out), f"{len(out)} missed questions, {w_made} new wordings, {s_made} little stories"


# ---------------------------------------------------------------------------------------------------------
# Any other schema: the smallest object that fits it.
# ---------------------------------------------------------------------------------------------------------
def empty_for(schema, depth=0):
    if not isinstance(schema, dict) or depth > 12: return None
    if isinstance(schema.get("enum"), list) and schema["enum"]: return schema["enum"][0]
    t = schema.get("type"); t = t[0] if isinstance(t, list) and t else t
    if t == "object":
        props = schema.get("properties") if isinstance(schema.get("properties"), dict) else {}
        need = schema.get("required") if isinstance(schema.get("required"), list) else list(props)
        return {k: empty_for(props.get(k, {}), depth + 1) for k in need if isinstance(k, str)}
    return {"array": [], "string": "", "integer": 0, "number": 0, "boolean": False}.get(t)


def job_of(schema):
    """Which helper job this is, read from the schema's property names."""
    props = schema.get("properties") if isinstance(schema, dict) and isinstance(schema.get("properties"), dict) else {}
    def inner(k):
        """The property names of the items of the list under this key."""
        items = props[k].get("items") if isinstance(props.get(k), dict) else None
        p = items.get("properties") if isinstance(items, dict) else None
        return p if isinstance(p, dict) else {}
    if "ideas" in props:
        i = inner("ideas")
        if "short" in i: return "EASY"
        if "questions" in i: return "EXAM"
        if "stories" in i: return "STORIES"
        if "ordinary" in i: return "WORDS_LONG" if "facts" in i else "WORDS"
    if "replies" in props and "verdict" in inner("replies"): return "READ_LONG" if "asks_for" in inner("replies") else "READ"
    if "items" in props and {"wordings", "stories"} <= set(inner("items")): return "ECHO"
    if "drop" in props: return "DROP"
    if "questions" in props and {"clear", "fits"} <= set(inner("questions")): return "BLIND_READ"
    return "OTHER"


WHO = dict(WORDS="teacher", WORDS_LONG="teacher", EASY="teacher", EXAM="examiner", READ="grader", READ_LONG="grader", DROP="reviewer", BLIND_READ="checker", STORIES="teacher", ECHO="teacher", OTHER="unknown")


def answer(schema, task, system=""):
    """(job, reply object, short note for the log). Never raises: when a rule breaks on a strange task, the smallest object that fits the schema goes back."""
    job = job_of(schema); long = LONG_MARK in system; task = task if isinstance(task, dict) else {}
    try:
        if job == "WORDS": out, note = teacher(task, False)
        elif job == "WORDS_LONG": out, note = teacher(task, True)
        elif job == "EASY": out, note = easy(task)
        elif job == "EXAM": out, note = examiner(task, long)
        elif job == "READ": out, note = read_names(task)
        elif job == "READ_LONG": out, note = read_explanations(task)
        elif job == "DROP": out, note = reviewer(task, long)
        elif job == "BLIND_READ": out, note = checker(task)
        elif job == "STORIES": out, note = storyteller(task)
        elif job == "ECHO": out, note = echo_writer(task)
        else: out, note = empty_for(schema), "schema not known, empty reply"
        if job in ("READ", "READ_LONG") and "side" in ((((schema.get("properties") or {}).get("replies") or {}).get("items") or {}).get("properties") or {}):
            for v in out["replies"]: v.setdefault("side", "")          # a false detail beside a right answer (version 11): the stand-in never names one
        if job in ("READ", "READ_LONG") and "kindest_passes" in ((((schema.get("properties") or {}).get("replies") or {}).get("items") or {}).get("properties") or {}):
            for v in out["replies"]:                                   # the kindest reading (version 11): the stand-in reads by rule, so it has no kinder reading to offer,
                v.setdefault("kindest", ""); v.setdefault("kindest_passes", v["verdict"] == "right")   # and every reply it does not call right has its plain reason in "why"
    except Exception as e:          # the type only: a task's text never goes to the log
        out, note = empty_for(schema), f"rule failed ({type(e).__name__}), empty reply"
    return job, out, note


# ---------------------------------------------------------------------------------------------------------
# The web service
# ---------------------------------------------------------------------------------------------------------
_TASK, _SCHEMA = "Task:\n", "\n\nReturn JSON matching this schema:\n"
COUNT = {}; _lock = threading.Lock()


class BadRequest(Exception):
    pass


def unpack(body):
    """The schema, the task and the system message out of one chat-completions request."""
    if not isinstance(body, dict): raise BadRequest("the body must be a JSON object")
    msgs = body.get("messages")
    if not isinstance(msgs, list) or not msgs: raise BadRequest("no messages")
    said = lambda role: next((m["content"] for m in reversed(msgs) if isinstance(m, dict) and m.get("role") == role and isinstance(m.get("content"), str)), "")
    user, system = said("user"), said("system")
    a, b = user.find(_TASK), user.rfind(_SCHEMA)
    if a < 0 or b < a: raise BadRequest("the user message holds no task")
    try: task = json.loads(user[a + len(_TASK):b])
    except ValueError: raise BadRequest("the task is not JSON")
    rf = body.get("response_format"); schema = ((rf or {}).get("json_schema") or {}).get("schema") if isinstance(rf, dict) and isinstance((rf or {}).get("json_schema"), dict) else None
    if not isinstance(schema, dict):          # a request for plain JSON still carries the schema at the end of the user message
        try: schema = json.loads(user[b + len(_SCHEMA):])
        except ValueError: raise BadRequest("no schema")
    if not isinstance(schema, dict): raise BadRequest("no schema")
    return schema, task, system


class Handler(BaseHTTPRequestHandler):
    server_version = "standin-helper"          # HTTP/1.0: one request to a connection, so a bad request can never upset the next one

    def log_message(self, *a): pass          # one line per call is written below, and nothing else

    def send(self, code, obj):
        data = json.dumps(obj).encode()
        self.send_response(code); self.send_header("Content-Type", "application/json"); self.send_header("Content-Length", str(len(data))); self.end_headers(); self.wfile.write(data)

    def do_GET(self):
        if self.path.split("?")[0].rstrip("/") in ("", "/v1", "/health", "/v1/models"):
            with _lock: return self.send(200, dict(ok=True, what="stand-in helper for trying the trainer out", calls=dict(COUNT), data=[dict(id="standin", object="model")]))
        self.send(404, dict(error="nothing here"))

    def do_POST(self):
        try:
            if not self.path.split("?")[0].rstrip("/").endswith("/chat/completions"): return self.send(404, dict(error="post to /v1/chat/completions"))
            try: n = int(self.headers.get("Content-Length") or "")
            except ValueError: return self.send(400, dict(error="a body with its length is needed"))
            if not 0 < n <= MAX_BODY: return self.send(400, dict(error="the body is empty or too large"))
            raw = self.rfile.read(n)
            try: body = json.loads(raw.decode("utf-8"))
            except (ValueError, UnicodeDecodeError): return self.send(400, dict(error="the body is not JSON"))
            try: schema, task, system = unpack(body)
            except BadRequest as e: return self.send(400, dict(error=str(e)))
            job, out, note = answer(schema, task, system)
            with _lock: COUNT[WHO[job]] = COUNT.get(WHO[job], 0) + 1; total = sum(COUNT.values())
            print(f"[standin] call {total}: {WHO[job]} ({job}): {note}", file=sys.stderr, flush=True)
            self.send(200, dict(id=f"standin-{total}", object="chat.completion", model=body.get("model") if isinstance(body.get("model"), str) else "standin",
                                choices=[dict(index=0, message=dict(role="assistant", content=json.dumps(out, ensure_ascii=False)), finish_reason="stop")],
                                usage=dict(prompt_tokens=0, completion_tokens=0, total_tokens=0)))
        except (BrokenPipeError, ConnectionResetError): pass
        except Exception as e:          # whatever else goes wrong, the service stays up and says so briefly
            try: self.send(400, dict(error="this request could not be answered (" + type(e).__name__ + ")"))
            except Exception: pass


def make_server(port=DEFAULT_PORT):
    """The service, bound to this machine only. Port 0 picks a free one (server.server_address[1] says which)."""
    ThreadingHTTPServer.daemon_threads = True
    return ThreadingHTTPServer(("127.0.0.1", port), Handler)


def main(argv):
    if len(argv) > 1 and argv[1] in ("-h", "--help"): print(__doc__); return 0
    try: port = int(argv[1]) if len(argv) > 1 else DEFAULT_PORT
    except ValueError: print("usage: python tools/standin_helper.py [port]", file=sys.stderr); return 2
    try: srv = make_server(port)
    except OSError as e: print(f"could not open port {port} on 127.0.0.1: {e.strerror or e}", file=sys.stderr); return 1
    print(f"stand-in helper on http://127.0.0.1:{srv.server_address[1]}/v1  (for trying out and tests only; it grades by matching words, not meaning)", file=sys.stderr, flush=True)
    try: srv.serve_forever()
    except KeyboardInterrupt: pass
    finally:
        srv.server_close()
        with _lock: print("[standin] calls answered: " + (", ".join(f"{k} {v}" for k, v in sorted(COUNT.items())) or "none"), file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
