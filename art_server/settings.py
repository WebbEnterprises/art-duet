"""Run settings: defaults are the method Little Quinn is taught with (Dec 20, runner v39). Every value can be changed on the page;
each run saves the settings it used next to its results."""

DEFAULTS = dict(
    # pass rule
    pass_threshold=90,            # % of a fresh sealed set answered right after a cold reload
    protected_must_hold=True,     # every protected answer must still be right for a pass
    max_rounds=8,                 # rounds per chapter before it stops (open if still under the threshold)
    # writing (API roles)
    wordings_per_statement=3,     # question wordings written for each statement of truth
    scenes_per_concept=4,         # everyday example scenes per concept (each written in the same number of wordings)
    practice_per_concept=2,
    sealed_sets=9,                # unseen question sets written per chapter
    sealed_per_concept=2,         # questions per concept in each sealed set
    concepts_per_chapter=16,      # chapter builder's upper limit
    level="second grade",        # reading level the writers aim at
    # the fold
    passes_per_round=3,
    meaning_fold_first_pass=True,
    general_prompts=0,            # untaught prompts held still in every fold (0 = off; under test, e.g. 400)
    protect_everyday=60,          # everyday questions the model already answers, protected from the start (0 = off)
    capped_blocks="",             # comma list of blocks that take no new fixes, e.g. "23"
    auto_cap_rel=0.0,             # cap a block once it has moved this share of its own size (0 = off), e.g. 0.15
    contest=True,                 # let candidate blocks compete on held-out wordings
    # grading and overseeing
    grade_by_meaning=True,        # the grader may credit replies that mean the right answer
    overseer_audits_credits=True,
    max_round_minutes=180,        # overseer pauses a run if one round takes longer
    max_ram_percent=90,           # overseer pauses a run above this memory use
    # output
    export_full_model=True,
    export_gguf=False,
    gguf_type="q8_0",
    threads=0,                    # 0 = every processor
)

HELP = {
    "pass_threshold": ("Pass threshold", "How many fresh, never-seen questions the model must get right after the taught copy is reloaded from disk. Quinn's rule is 90%, shooting for 100.",
                       "16 concepts x 2 questions = 32. At 90% the chapter passes with 29 right."),
    "protected_must_hold": ("Protected answers must hold", "Answers the model already got right (everyday questions and earlier chapters) are checked every pass. With this on, a chapter only passes when none of them broke.",
                            "If 'What do bees make?' stops answering 'Honey', the chapter keeps going and repairs it."),
    "max_rounds": ("Max rounds", "A round is: fix the misses in memory, bake them into the weights once, reload cold, test on a new sealed set. The chapter stops here even if it is under the threshold, and can be continued later.",
                   "Quinn's chapters have passed in 3 to 4 rounds; 8 is the ceiling."),
    "wordings_per_statement": ("Wordings per statement", "Each statement of truth is taught as several different questions that all mean the same thing, so the fix lands on the meaning, not one phrasing. More wordings cost more writing and more asking each round.",
                               "Statement: a cat is a mammal. 1) 'What kind of animal is a cat?' 2) 'Cats belong to which animal group?' 3) 'A cat feeds its babies milk. What group is it in?'"),
    "scenes_per_concept": ("Example scenes per concept", "Short everyday stories the learner can picture, each ending in a question whose answer is the concept. At least one puts the concept next to a look-alike. These are what lift a stuck chapter.",
                           "'A sunflower makes its own food from sunlight. What is it called in a food chain?' / 'A rabbit eats clover that makes food from sunlight. What is the clover?'"),
    "practice_per_concept": ("Practice questions per concept", "Extra taught wordings asked every round.", "'Which living things make their own food?'"),
    "sealed_sets": ("Sealed question sets", "Sets of unseen test questions, written by a writer who never sees the lessons. One set is used per round, then it joins the teaching pool. More are written automatically if a chapter runs past them.",
                    "9 sets covers 8 rounds plus the old score."),
    "sealed_per_concept": ("Questions per concept per set", "How many sealed questions each concept gets in every set.", "2 x 16 concepts = 32 questions per test."),
    "concepts_per_chapter": ("Concepts per chapter", "Upper limit for the chapter builder. Short chapters keep repairs from piling into one place.", "16"),
    "level": ("Reading level", "How simple the writers keep the wording.", "second grade: 'What do bees make?'"),
    "passes_per_round": ("Fix passes per round", "Inside one round, the fix is repeated on what is still wrong, up to this many times, before the single bake.", "3"),
    "meaning_fold_first_pass": ("Meaning-only first fix", "The first fix of a chapter only moves the weights in the directions where different statements differ, not where wordings of one statement differ. It beat the plain fix on Quinn's chapters 6, 11 and 12.", "On"),
    "general_prompts": ("Held-still general prompts", "Untaught prompts whose answers are held still in every fix, so repairs don't leak into everything else. 0 turns it off. Off by default while it's under test: on Quinn's chapter 11 it, together with a capped block, left protected answers broken.",
                        "Without it Quinn began answering unrelated questions with 'Sur...' from a surplus lesson."),
    "protect_everyday": ("Everyday answers to protect", "Simple everyday questions the model already answers right are added to the protected list at the start, so teaching must not break them. Ones it gets wrong are left out.", "'What color is the sky on a clear day?' -> Blue"),
    "capped_blocks": ("Capped blocks", "Blocks (layers) listed here take no new fixes. Use it when one block has taken too much change and starts leaking. Empty by default while it's under test: capping block 23 on Quinn's chapter 11 piled fixes into block 20 and broke protected answers.", "23"),
    "auto_cap_rel": ("Auto-cap after", "The overseer caps a block automatically once its weights have moved this share of their size. 0 = off.", "0.15 caps a block at 15% change."),
    "contest": ("Block contest", "Candidate blocks are each tried on a copy in memory and must earn the edit on held-out wordings, against a random-direction control.", "On"),
    "grade_by_meaning": ("Grade by meaning", "A grader model reads near-misses like a teacher of a third grader: if the reply means the right answer, it counts. Every credit is logged.", "'Makes own food' for producer can be credited; 'producer and consumer' is not."),
    "overseer_audits_credits": ("Overseer audits credits", "A second model must agree before a by-meaning credit counts.", "On"),
    "max_round_minutes": ("Round time limit", "The overseer pauses the run if a round takes longer than this.", "180"),
    "max_ram_percent": ("Memory limit", "The overseer pauses the run if memory use goes above this.", "90"),
    "export_full_model": ("Save full taught model", "Writes a complete Hugging Face folder with the taught weights, ready to share or quantize.", "On"),
    "export_gguf": ("Make a GGUF", "Also writes a GGUF file for llama.cpp and similar apps. Optional; anyone can quantize the full model later.", "Off"),
    "gguf_type": ("GGUF type", "q8_0 kept every lesson on Quinn; q4 types lost many.", "q8_0"),
    "threads": ("CPU threads", "0 uses every processor.", "0"),
}


def merge(user):
    s = dict(DEFAULTS)
    for k, v in (user or {}).items():
        if k not in DEFAULTS: continue
        d = DEFAULTS[k]
        try:
            s[k] = (v if isinstance(v, bool) else str(v).lower() in ("1", "true", "on", "yes")) if isinstance(d, bool) else type(d)(v)
        except (TypeError, ValueError):
            pass
    s["pass_threshold"] = min(100, max(1, s["pass_threshold"]))
    s["wordings_per_statement"] = min(10, max(1, s["wordings_per_statement"]))
    s["scenes_per_concept"] = min(12, max(0, s["scenes_per_concept"]))
    s["max_rounds"] = min(50, max(1, s["max_rounds"]))
    return s


def capped(s):
    return {int(x) for x in str(s.get("capped_blocks", "")).replace(" ", "").split(",") if x.isdigit()}


def estimate(s, n_concepts=16, statements_per_concept=3, secs_per_question=0.6):
    """Rough cost of the writing and of one round, so the page can show what a setting changes."""
    w = s["wordings_per_statement"]; sc = s["scenes_per_concept"]
    taught = n_concepts * (statements_per_concept * w + sc * w + s["practice_per_concept"])
    sealed = n_concepts * s["sealed_per_concept"] * s["sealed_sets"]
    out_tokens = int(taught * 28 + sealed * 22 + n_concepts * 120)   # ~words per question as tokens, plus overhead
    asked = taught + n_concepts * s["sealed_per_concept"] * 5          # pool grows with used sealed sets
    return dict(taught_questions=taught, sealed_questions=sealed, writer_output_tokens=out_tokens,
                round_minutes=round(asked * secs_per_question * 2.2 / 60, 1))
