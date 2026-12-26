"""Where a lesson's time goes: the seconds each kind of work took, without the work it called inside. Nothing here changes a lesson."""
import collections, functools, time

TOOK, _open = collections.Counter(), []


def timed(name):
    def wrap(f):
        @functools.wraps(f)
        def run(*a, **k):
            now = time.time()
            if _open: TOOK[_open[-1][0]] += now - _open[-1][1]
            _open.append([name, now])
            try: return f(*a, **k)
            finally:
                now = time.time(); n, t = _open.pop(); TOOK[n] += now - t
                if _open: _open[-1][1] = now
        return run
    return wrap


def report(whole):
    """Longest first, in whole seconds. What nobody timed is named too."""
    out = {k: round(v) for k, v in TOOK.most_common() if round(v)}; rest = round(whole - sum(TOOK.values())); return dict(out, **({"everything else": rest} if rest > 0 else {}))
