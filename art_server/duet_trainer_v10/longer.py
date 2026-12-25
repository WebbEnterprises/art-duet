"""Long answers: the learner explains in a sentence or two instead of naming the idea. A long question is asked in its own way, without "in a few words",
and keeps that way for good: in the lesson, in the exam, in the reload check and later as an old answer. Every other question is asked as it always was."""
WAY = " Answer in one or two short sentences."


def mark(L, items):
    """These questions are asked the long way from now on. A question already held as a short answer stays short."""
    new = [x for x in items if x.get("long")]
    if not new: return
    if not hasattr(L, "_duet_long"):
        L._duet_long = {}; own = L.encode
        def encode(q):
            if q not in L._duet_long: return own(q)
            was = L.suffix; L.suffix = WAY
            try: return own(q)
            finally: L.suffix = was
        L.encode = encode
    for x in new: L._duet_long[x["q"]] = int(x["long"])


def most(items, usual):
    """How far a reply may run before it is cut. A long answer ends by itself; this is only the safety limit."""
    return max([usual] + [int(x["long"]) for x in items if x.get("long")])
