"""How many processors this lesson may really use. A container often reports the whole machine's processors, not its own share, and
starting more threads than its share makes every step several times slower."""
import math, os

USUAL = 4   # The Crow's plan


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
