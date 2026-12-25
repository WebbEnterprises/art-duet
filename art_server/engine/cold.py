"""Clean-process check: load the starting weights, apply the saved edited matrices, answer and grade a list.
usage: python -m art_server.engine.cold <model folder> <state folder or -> <in.json> <out.json> <threads> <suffix json>"""
import sys, json
from .learner import Learner
from . import artcore as A

if __name__ == "__main__":
    base, state, inp, out, nthreads, suffix = sys.argv[1:7]
    L = Learner(base, suffix=json.loads(suffix), nthreads=int(nthreads) or None)
    ed = A.load_state(L, state) if state != "-" else []
    rows = L.ask(json.load(open(inp)))
    json.dump(dict(edited=ed, rows=rows), open(out, "w"))
