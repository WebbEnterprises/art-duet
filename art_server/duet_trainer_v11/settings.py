"""What the page can set. Everything has a tested starting value."""
import calendar, time
JOBS = ("teacher", "examiner", "grader", "reviewer", "checker")
NO_LIMIT = 1_000_000    # this many helper calls or more means no limit: they are counted, never held back
DEFAULTS = dict(rounds=8, exam_questions=4, family_weights=10000, protect_everyday=100, protect_chapters=150, max_calls=NO_LIMIT, threads=0, short_lesson=True, general=False, prerun=False, short_ideas=3, step_minutes=30, reading_level="as the chapter says", way="one", answers="short", longest=120, fixing="strategic", protect="asked", deep=False, cache=True, paths=True, finish=100, stories=True, exam_in_ram=False, prove=1, echo=True, echo_words=1, echo_story="short")
CHOICES = dict(way=("one", "together"), fixing=("strategic", "grouped"), protect=("asked", "wide"), answers=("short", "long", "both"), echo_story=("short", "long"), reading_level=("as the chapter says", "second grade", "fifth grade", "eighth grade", "high school", "college"))
LIMITS = dict(rounds=(1, 20), exam_questions=(3, 6), family_weights=(500, 40000), protect_everyday=(20, 100), protect_chapters=(0, 600), max_calls=(0, NO_LIMIT), threads=(0, 64), short_ideas=(1, 4), echo_words=(1, 3), step_minutes=(5, 240), longest=(40, 200), finish=(80, 100), prove=(1, 3))
MARKS = (100, 95, 90, 85, 80)    # what an exam must reach for a lesson to finish, as Admin offers it
HELP = dict(answers="Short asks for the name of an idea. Long asks it to explain in a sentence or two, and the grader reads every answer. It can be changed while a lesson works, from the next question on.", longest="Where a long answer is cut if it never ends, in word pieces. A long answer normally ends by itself well before this.", way="One question at a time repairs every miss as soon as it happens. Together teaches related ideas in one lesson and is faster to finish.", rounds="Most rounds for one chapter. A chapter passes at 90% on a new sealed exam, or at the finish mark set under Admin when that is lower.", finish="What a sealed exam must get for the lesson to finish. Misses are still fixed first. Set under Admin.", exam_questions="New exam questions for each idea. Four lets it slip once in twelve and still pass.", family_weights="Weights one family lesson may change, before repairs.",
            protect_everyday="Everyday questions it already answers, held as protected answers.", protect_chapters="Questions from your other chapters to ask first. The ones it already answers are protected too.", max_calls="Most helper calls for one lesson. Every try counts. It is set under Admin, and starts with no limit.", threads="Processor threads. 0 uses this server's own share, which is the fastest.",
            fixing="Strategic fixes one question at a time and never a group. Grouped fixes the missed wordings of one idea together.",
            protect="Which old answers are held. Asked: every question asked in a quiz, an exam or a repair, and three everyday ones that are always the same. Wide: everyday questions and other chapters too, which takes longer.",
            deep="After an exam with a miss, ask every question of the lesson again and add new wordings of the missed ideas. Off: only the missed exam questions join the list, get fixed, and a new exam follows.",
            stories="Before its first question, each idea is learned from about 16 little stories and 16 plain questions from the lesson, so that it knows the idea in a story it never saw. It works with Short answers. It adds about ten minutes for three ideas. None of them is asked in an exam.",
            echo="Every missed exam question that was fixed must get a new wording with the same answer right by itself, and is then asked it once more at the end of a little story. A missed one is repaired too. Only then comes the next exam.",
            echo_words="How many new wordings a fixed exam question must get right by itself before the next exam.",
            echo_story="Short: one scene and a question, 22 words at most or so. Long: a story of three or four sentences that ties the idea to one beside it.",
            paths="Keep each answer word's path through the blocks at every fix and adjustment, before and after, and every held answer's path when a chapter ends. They are saved with the lesson and change nothing in it. Off: no paths are kept.",
            exam_in_ram="Sit each sealed exam on the weights in memory, right after they are saved, asked the way the clean process asks: full precision, no help, one question at a time. An exam that reaches the pass mark is then sat once more by the saved file in a clean process before it counts, and so is the end of the lesson. If the file ever answers differently from memory it is said loudly and the file's answers count. Off: every exam reloads the saved weights in a clean process, as before.",
            prove="How many wordings it has never seen an idea must get right in a row, by itself, after a repair, before the lesson moves on. 1: one, and only before the first exam, as always. 2 or 3: that many in a row, after the repairs that follow an exam too. A missed one is repaired where it is met and the count starts again. When no unseen wording is left and the teacher has no new one, the lesson goes on as it does with 1.",
            cache="Keep the old answers' halfway results in memory, so a check only reruns the part of the model after the edit. Off: every check runs the whole model. The results are the same, off is slower and uses less memory.",
            prerun="Ask every question of the lesson once before the first repair. Off: it goes straight to the first question, fixes a miss the moment it is met, and protects each answer once it is right.",
            general="Ask everyday questions, questions from your other chapters and small puzzles before the lesson. Off: the lesson starts with its own first question.",
            short_lesson="Teach only the few ideas it misses most in each chapter. A missed exam question is fixed and a new exam follows, up to the most rounds set here.", reading_level="How plain the agents keep new questions.", short_ideas="How many ideas a short lesson teaches.", step_minutes="Longest any one repair step may take. One that runs over is dropped, the model stays as it was, and the lesson goes on.")


def reach(of, mark): return -(-of * mark // 100)   # how many of so many questions that mark takes


def hours(m, st):
    """How long a lesson has worked. One ended from outside never wrote its own end, so its time runs to the moment its status last changed."""
    if not m.get("open"): return m.get("wall_hours", 0.) or 0.
    began, before = m["open"]
    try: end = calendar.timegm(time.strptime(st.get("updated") or "", "%Y-%m-%dT%H:%M:%SZ"))
    except ValueError: end = began
    return max(m.get("wall_hours", 0.) or 0., round(before + max(0, end - began) / 3600, 4))


def merge(raw, fork="art"):
    from .forks import FORKS
    out = dict(DEFAULTS, **FORKS[fork]["defaults"])
    if raw is None: raw = {}
    if not isinstance(raw, dict): raise ValueError("Settings must be a set of names and values.")
    for k, v in raw.items():
        if k not in DEFAULTS: raise ValueError(f"Unknown setting: {str(k)[:40]}")
        if k in CHOICES:
            if v not in CHOICES[k]: raise ValueError(f"{k} must be one of: {', '.join(CHOICES[k])}.")
        elif isinstance(DEFAULTS[k], bool):
            if not isinstance(v, bool): raise ValueError(f"{k} must be on or off.")
        else:
            if isinstance(v, bool) or not isinstance(v, int): raise ValueError(f"{k} must be a whole number.")
            a, b = LIMITS[k]
            if not a <= v <= b: raise ValueError(f"{k} must be between {a} and {b}.")
            if k == "finish" and v not in MARKS: raise ValueError(f"finish must be one of: {', '.join(map(str, MARKS))}.")
        out[k] = v
    return out
