"""Preparing a chapter before it runs: build it from a topic, write lessons and sealed sets, check it, have the overseer review it.

The sealed-question writer is given only id, term, forms and meaning, never the statements' wordings or example scenes (SKILL.md)."""
import copy
from . import roles as R
from . import data as D


def build_chapter(topic, s, model_note, role):
    task = dict(topic=topic, reading_level=s["level"], max_concepts=s["concepts_per_chapter"], learner=model_note,
                ask="Plan one chapter that teaches this topic to the learner.")
    out = role.call(task, R.BUILD)
    ch = D.normalize(dict(title=out.get("title") or topic, level=s["level"], concepts=out["concepts"], note=out.get("note", "")))
    return ch


def _brief(c): return dict(id=c["id"], term=c["term"], forms=c["forms"], meaning=c["meaning"])


def write_lessons(ch, s, role, log, only=None):
    others = [dict(id=c["id"], term=c["term"], meaning=c["meaning"]) for c in ch["concepts"]]
    for c in ch["concepts"]:
        if only is not None and c["id"] not in only: continue
        need_t = not c["teach"]; need_l = len(c["lessons"]) < s["scenes_per_concept"]; need_p = len(c["practice"]) < s["practice_per_concept"]
        if not (need_t or need_l or need_p): continue
        task = dict(reading_level=s["level"], wordings_per_statement=s["wordings_per_statement"], scenes_per_concept=s["scenes_per_concept"],
                    practice_per_concept=s["practice_per_concept"],
                    concept=dict(id=c["id"], term=c["term"], forms=c["forms"], rivals=c["rivals"], meaning=c["meaning"], statements=c["statements"]),
                    chapter_concepts=others,
                    ask=f"Write teach (one list of {s['wordings_per_statement']} wordings for each of the {len(c['statements'])} statements, in order), "
                        f"lessons ({s['scenes_per_concept']} scenes, each a list of {s['wordings_per_statement']} wordings) and practice ({s['practice_per_concept']} questions).")
        out = role.call(task, R.LESSONS)
        if need_t: c["teach"] = [list(w)[:s["wordings_per_statement"]] for w in out.get("teach", []) if w][:len(c["statements"])]
        if need_l: c["lessons"] = c["lessons"] + [list(w)[:s["wordings_per_statement"]] for w in out.get("lessons", []) if w][:s["scenes_per_concept"] - len(c["lessons"])]
        if need_p: c["practice"] = (c["practice"] + list(out.get("practice", [])))[:s["practice_per_concept"]]
        log(f"lessons written for {c['term']}: {sum(len(w) for w in c['teach'])} wordings, {len(c['lessons'])} scenes")
    return ch


def write_sealed(ch, s, role, log, n_sets=None, avoid=None):
    """Write n_sets new sealed sets (default: up to the setting). Returns {cid: [[q..], ...]} and appends them to the chapter."""
    n = n_sets if n_sets is not None else max(0, s["sealed_sets"] - min(len(c["sealed"]) for c in ch["concepts"]))
    if n <= 0: return {}
    task = dict(reading_level=s["level"], sets=n, questions_per_concept_per_set=s["sealed_per_concept"],
                concepts=[_brief(c) for c in ch["concepts"]],
                already_used=sorted({q for c in ch["concepts"] for st in c["sealed"] for q in st})[:400] if avoid is None else avoid,
                ask=f"Write {n} new sealed sets: for every concept, {n} lists of {s['sealed_per_concept']} questions.")
    out = role.call(task, R.SEALED)
    got = {x["id"]: [list(q)[:s["sealed_per_concept"]] for q in x.get("sets", []) if len(q) >= s["sealed_per_concept"]] for x in out.get("concepts", [])}
    add = min(len(got.get(c["id"], [])) for c in ch["concepts"])
    new = {}
    for c in ch["concepts"]:
        new[c["id"]] = got[c["id"]][:add]; c["sealed"] = c["sealed"] + new[c["id"]]
    log(f"sealed sets written: {add} new sets, {sum(len(c['sealed']) for c in ch['concepts'][:1])} in all")
    return new


def overseer_review(ch, s, model_note, role):
    view = dict(title=ch["title"], reading_level=s["level"], learner=model_note, concepts=[
        dict(id=c["id"], term=c["term"], forms=c["forms"], rivals=c["rivals"], statements=c["statements"], teach=c["teach"],
             lessons=c["lessons"], practice=c["practice"], sealed=c["sealed"]) for c in ch["concepts"]])
    return role.call(dict(chapter=view, ask="Review this chapter before it runs."), R.REVIEW)


def _drop_items(ch, issues):
    """Remove the exact questions the overseer marked blocking, so the writers can replace them."""
    bad = {i["text"].strip() for i in issues if i.get("blocking") and i.get("text")}
    redo_l, redo_s = set(), set()
    for c in ch["concepts"]:
        for k in ("teach", "lessons"):
            for w in c[k]:
                if any(q.strip() in bad for q in w): redo_l.add(c["id"])
        if any(q.strip() in bad for st in c["sealed"] for q in st): redo_s.add(c["id"])
        if c["id"] in redo_l: c["teach"] = []; c["lessons"] = []
    return redo_l, redo_s


def prepare(ch, s, model_note, roles, log, review_rounds=2):
    """Fill in whatever the chapter is missing, check it, review it. Returns (chapter, report)."""
    ch = D.normalize(copy.deepcopy(ch)); rep = dict(written=[], review=None, problems=[])
    need = D.needs_writing(ch, s)
    if need & {"teach", "lessons", "practice"}:
        write_lessons(ch, s, roles["LESSON"], log); rep["written"].append("lessons")
    if "sealed" in need:
        write_sealed(ch, s, roles["SEALED"], log); rep["written"].append("sealed")
    for r in range(review_rounds):
        probs = D.check(ch, s)
        rv = None
        if roles["OVERSEER"].available:
            rv = overseer_review(ch, s, model_note, roles["OVERSEER"]); rep["review"] = rv
            log(f"overseer review: {'approved' if rv.get('ok') else 'changes asked'}: {rv.get('summary', '')[:300]}")
        blocking = [i for i in (rv or {}).get("issues", []) if i.get("blocking")]
        rep["problems"] = probs
        if not blocking and not D.blocking(probs): break
        if r == review_rounds - 1: break
        redo_l, redo_s = _drop_items(ch, blocking)
        for p in D.blocking(probs):       # program problems: rewrite that concept's lessons
            if p.startswith("[") and "]" in p: redo_l.add(p[1:p.index("]")])
        if redo_l and roles["LESSON"].available:
            for c in ch["concepts"]:
                if c["id"] in redo_l: c["teach"] = []; c["lessons"] = []; c["practice"] = []
            write_lessons(ch, s, roles["LESSON"], log, only=redo_l)
        if redo_s and roles["SEALED"].available:
            for c in ch["concepts"]: c["sealed"] = []
            write_sealed(ch, s, roles["SEALED"], log)
    return ch, rep
