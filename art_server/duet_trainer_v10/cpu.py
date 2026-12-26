"""How many processors this lesson may really use. A container often reports the whole machine's processors, not its own share, and
starting more threads than its share makes every step several times slower."""
import ctypes, gc, math, os

USUAL = 4   # The Crow's plan
LEAST = 1.0e9   # with less memory free than this, a lesson saves and pauses before the machine stops it


def share():
    """The container's own limit, from whichever place this machine keeps it; None when there isn't one to read."""
    try:
        a, b = open("/sys/fs/cgroup/cpu.max").read().split()[:2]
        if a != "max": return max(1, math.ceil(int(a) / int(b) - .01))
    except Exception: pass
    try:
        a, b = (int(open(f"/sys/fs/cgroup/cpu/cpu.cfs_{k}_us").read()) for k in ("quota", "period"))
        if a > 0 and b > 0: return max(1, math.ceil(a / b - .01))
    except Exception: pass
    return None


def threads(asked=0):
    """The number asked for, or this machine's real share. Never more than the processors that exist."""
    have = len(os.sched_getaffinity(0)) if hasattr(os, "sched_getaffinity") else os.cpu_count() or USUAL
    return max(1, min(have, asked or share() or USUAL))


def room():
    """Memory still free for this lesson, in bytes: the smaller of the machine's and the container's own. None when it can't be read."""
    free = []
    try: free.append(1024 * next(int(x.split()[1]) for x in open("/proc/meminfo") if x.startswith("MemAvailable:")))
    except Exception: pass
    for top, now, stat in (("memory.max", "memory.current", "memory.stat"), ("memory/memory.limit_in_bytes", "memory/memory.usage_in_bytes", "memory/memory.stat")):
        try:
            most = int(open("/sys/fs/cgroup/" + top).read()); used = int(open("/sys/fs/cgroup/" + now).read())
            spare = sum(int(x.split()[1]) for x in open("/sys/fs/cgroup/" + stat) if x.split()[0] in ("inactive_file", "total_inactive_file"))
            if most < 1 << 50: free.append(max(0, most - used + min(spare, used)))   # files kept in memory only for speed can be let go
            break
        except Exception: continue
    return min(free) if free else None


def held():
    """Memory this program holds now, in bytes. None when it can't be read."""
    try: return int(open("/proc/self/statm").read().split()[1]) * os.sysconf("SC_PAGE_SIZE")
    except Exception: return None


def give_back(grown=0, _low=[None]):
    """Memory Python has finished with stays with it until it is handed back. With grown, only once it holds that much more than after the last time."""
    now = held()
    if grown and (now is None or _low[0] is None or now - _low[0] <= grown):
        if _low[0] is None or now is not None and now < _low[0]: _low[0] = now
        return
    gc.collect()
    try: ctypes.CDLL("libc.so.6").malloc_trim(0)
    except Exception: pass
    _low[0] = held()
