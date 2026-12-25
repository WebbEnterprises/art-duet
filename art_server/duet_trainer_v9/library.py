"""The 57 test-subject chapters that come with the trainer. Each is put into the site's training data once; a file already there is never touched, and
one that was removed by hand stays removed."""
import os, shutil
from .. import runs as RU

HERE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "chapters")

GROUP = "Study MMLU"   # the test these subjects come from; every question in them is our own


def names(): return {n for n in os.listdir(HERE) if n.endswith(".json")}


def put_in():
    """Returns the names added now."""
    RU.ensure(); mark = RU.root("duet-chapters.json"); seen = set(RU.read_json(mark, []) or []); new = []
    for n in sorted(names()):
        to = os.path.join(RU.data_dir(), n)
        if n in seen: continue
        if not os.path.exists(to): tmp = RU.root("chapter.part"); shutil.copyfile(os.path.join(HERE, n), tmp); os.replace(tmp, to); new.append(n)
        seen.add(n)
    if new or not os.path.exists(mark): RU.write_json(mark, sorted(seen))
    return new
