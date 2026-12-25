"""Chapter files: the documented training-data format, a markdown shorthand, and the program checker.

JSON chapter (one file per chapter, e.g. 01-food-chains.json):
{
  "title": "Food chains",
  "level": "second grade",                       optional
  "concepts": [
    {"id": "producer",                           short unique id
     "term": "producer",                         the answer the model should give
     "forms": ["producer", "autotroph"],         other accepted answers (optional; the term is always accepted)
     "rivals": ["consumer", "decomposer"],       look-alike answers that make a reply wrong (optional)
     "meaning": "a living thing that makes its own food",   one line, given to writers who must not see the lessons
     "statements": ["A producer makes its own food from sunlight.", "..."],   statements of truth (required)
     -- written by the server's writers when missing, or supplied by you --
     "teach": [["question wording 1", "wording 2", "wording 3"], ...],   one list per statement
     "lessons": [["scene wording 1", "wording 2", "wording 3"], ...],    everyday example scenes
     "practice": ["...", "..."],
     "sealed": [["set 1 q1", "set 1 q2"], ["set 2 q1", "set 2 q2"], ...] }
  ]
}

Markdown shorthand (same thing, easier to type):
# Food chains
## producer
forms: producer, autotroph
rivals: consumer, decomposer
meaning: a living thing that makes its own food
- A producer makes its own food from sunlight.
- Plants and algae are producers.
"""
import json, re, os
from .engine.learner import clean

REQUIRED = ("id", "term", "statements")


def slug(s): return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")[:40] or "concept"


def parse_markdown(text):
    ch = dict(title="", concepts=[]); cur = None
    for line in text.splitlines():
        s = line.strip()
        if not s: continue
        if s.startswith("## "):
            term = s[3:].strip(); cur = dict(id=slug(term), term=term, forms=[term], rivals=[], meaning="", statements=[]); ch["concepts"].append(cur)
        elif s.startswith("# "): ch["title"] = s[2:].strip()
        elif cur is not None and re.match(r"^(forms|rivals|meaning|id|term)\s*:", s, re.I):
            k, v = s.split(":", 1); k = k.strip().lower(); v = v.strip()
            if k in ("forms", "rivals"): cur[k] = [x.strip() for x in v.split(",") if x.strip()]
            else: cur[k] = v
        elif cur is not None and s[:2] in ("- ", "* "): cur["statements"].append(s[2:].strip())
        elif s.lower().startswith("level:"): ch["level"] = s.split(":", 1)[1].strip()
    return ch


def load_chapter(path):
    text = open(path, encoding="utf-8").read()
    ch = json.loads(text) if path.endswith(".json") else parse_markdown(text)
    return normalize(ch, default_title=os.path.splitext(os.path.basename(path))[0])


def normalize(ch, default_title="chapter"):
    ch = dict(ch); ch.setdefault("title", default_title); ch["concepts"] = [dict(c) for c in ch.get("concepts", [])]
    terms = [c.get("term", "") for c in ch["concepts"]]
    for c in ch["concepts"]:
        c.setdefault("id", slug(c.get("term", "")))
        c["forms"] = list(dict.fromkeys([c["term"]] + list(c.get("forms") or [])))
        if not c.get("rivals"): c["rivals"] = [t for t in terms if t and clean(t) != clean(c["term"])]
        c.setdefault("meaning", (c.get("statements") or [""])[0])
        for k in ("teach", "lessons", "sealed"): c[k] = [list(x) for x in (c.get(k) or [])]
        c["practice"] = list(c.get("practice") or [])
        c["statements"] = list(c.get("statements") or [])
    return ch


def needs_writing(ch, s):
    """Which parts the writers still have to produce for this chapter under these settings."""
    need = set()
    for c in ch["concepts"]:
        if not c["teach"]: need.add("teach")
        if s["scenes_per_concept"] and len(c["lessons"]) < s["scenes_per_concept"]: need.add("lessons")
        if len(c["practice"]) < s["practice_per_concept"]: need.add("practice")
        if len(c["sealed"]) < s["sealed_sets"]: need.add("sealed")
    return need


def _words(q): return set(clean(q).split())


def check(ch, s=None, published=()):
    """Program checker (SKILL.md): answer never inside its question, no repeats, set counts equal, sealed never overlaps
    what is taught, no either-or wording. Returns plain-words problems; lines starting 'warning:' don't block a run."""
    probs = []; seen = {}
    pub = {clean(p) for p in published}
    if not ch["concepts"]: return ["The chapter has no concepts."]
    ids = [c["id"] for c in ch["concepts"]]
    if len(set(ids)) != len(ids): probs.append("Two concepts share an id.")
    nsets = {len(c["sealed"]) for c in ch["concepts"]}
    if len(nsets) > 1: probs.append(f"Concepts have different numbers of sealed sets: {sorted(nsets)}.")
    for c in ch["concepts"]:
        for k in REQUIRED:
            if not c.get(k): probs.append(f"Concept '{c.get('id', '?')}' is missing {k}.")
        fs = {clean(f) for f in c["forms"] if clean(f)}
        taught = [q for w in c["teach"] for q in w] + [q for w in c["lessons"] for q in w] + c["practice"]
        sealed = [q for st in c["sealed"] for q in st]
        for q in taught + sealed:
            w = " " + clean(q) + " "
            if any(" " + f + " " in w for f in fs): probs.append(f"[{c['id']}] answer inside the question: {q}")
            if re.match(r"^\s*(is|are|does|do|was|were|can|should)\b", q, re.I) and " or " in q.lower(): probs.append(f"warning: [{c['id']}] either-or wording: {q}")
            key = clean(q)
            if key in seen and seen[key] != c["id"] + ("s" if q in sealed else "t"): probs.append(f"[{c['id']}] repeated question: {q}")
            seen[key] = c["id"] + ("s" if q in sealed else "t")
            if key in pub: probs.append(f"warning: [{c['id']}] already published: {q}")
        tw = [_words(q) for q in taught]
        for q in sealed:
            a = _words(q)
            if any(len(a & b) / max(1, len(a | b)) > 0.8 for b in tw): probs.append(f"warning: [{c['id']}] sealed question very close to a taught one: {q}")
        if s:
            if len({len(x) for x in c["sealed"]}) > 1: probs.append(f"[{c['id']}] sealed sets have different sizes.")
    return probs


def from_quinn(path):
    """Convert one of Little Quinn's chNN.py chapter files (plus chNN_teach.py beside it) to the JSON format."""
    ns = {}; exec(open(path).read(), ns)
    teach_p = path.replace(".py", "_teach.py"); T = {}
    if os.path.exists(teach_p):
        ns2 = {}; exec(open(teach_p).read(), ns2); T = ns2.get("TEACH", {})
    cons = []
    for c in ns["C"]:
        cons.append(dict(id=c["id"], term=c["term"], forms=c["forms"], rivals=c["rivals"], meaning=c["teach"][0][0],
                         statements=[w[0] for w in c["teach"]], teach=c["teach"], lessons=T.get(c["id"], []),
                         practice=c["practice"], sealed=c["quiz"]))
    return dict(title=ns.get("SUBJECT", os.path.basename(path)), level="second grade", concepts=cons)


def blocking(probs): return [p for p in probs if not p.startswith("warning:")]
