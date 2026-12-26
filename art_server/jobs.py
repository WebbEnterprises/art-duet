"""The one shared queue. It starts each lesson as its own process and never runs more at once than ART_WORKERS allows.

A lesson made by a trainer folder (run.json says engine "duet_trainer_v9", or a later "duet_trainer_v10", "duet_trainer_v11", ...) is run by that folder's
own worker: python -m art_server.<engine>.worker <run folder>. A run with no engine is the original loop in art_server/worker.py.
Several copies of the site may be running; only the one holding the leader lock starts lessons."""
import os, re, sys, subprocess, threading, time, contextlib
from . import runs as RU
from .queue_guard import SUPPORTED, file_lock, pid_start

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MAX = int(os.environ.get("ART_WORKERS", "1"))
TRAINER = re.compile(r"duet_trainer_v\d+")
_procs = {}; _lock = threading.RLock(); _started = False


def alive(pid, expected=None):
    if type(pid) is not int or pid <= 1: return False
    if expected is not None: return pid_start(pid) == expected
    try: os.kill(pid, 0); return True
    except PermissionError: return True
    except OSError: return False


@contextlib.contextmanager
def transition():
    """Held while a run's record changes state, so the queue never sees it half written. Windows has no shared file lock and uses the in-process one."""
    with _lock:
        if SUPPORTED:
            with file_lock(RU.root(".queue-transition.lock")): yield
        else: yield


def running_identity(rid, st):
    lease = RU.read_json(os.path.join(RU.run_dir(rid), "worker-identity.json"), {}) or {}
    pid = lease.get("pid", st.get("pid"))
    return alive(pid, lease.get("start"))


def _is_trainer(run): return bool(TRAINER.fullmatch(run.get("engine") or ""))


def recover():
    """After a restart: a run still marked running whose process is gone goes back in line, and carries on from its last save."""
    with transition():
        for r in RU.list_runs():
            st = r["status"]
            if st.get("state") == "running" and not running_identity(r["id"], st):
                RU.set_status(r["id"], state="queued", phase="resuming after a server restart")


def tick(lease_fd=None):
    with transition():
        for rid, p in list(_procs.items()):
            if p.poll() is not None:
                _procs.pop(rid)
                if RU.status(rid).get("state") == "running":
                    run = RU.read_json(os.path.join(RU.run_dir(rid), "run.json"), {}) or {}
                    if _is_trainer(run):
                        requested = os.path.exists(os.path.join(RU.run_dir(rid), "stop"))
                        RU.set_status(rid, state="stopped" if requested else "failed", busy=None,
                                      phase="stopped at your request; what it learned so far is saved" if requested else "The lesson ended unexpectedly. What it learned so far is saved: press Carry on.")
        external = sum(1 for r in RU.list_runs() if r["id"] not in _procs and r["status"].get("state") == "running" and running_identity(r["id"], r["status"]))
        if len(_procs) + external >= MAX: return
        queued = [r for r in reversed(RU.list_runs()) if r["status"].get("state") == "queued"]
        for r in queued[:MAX - len(_procs) - external]:
            rid = r["id"]; module = "art_server.worker"
            if _is_trainer(r): module = "art_server." + r["engine"] + ".worker"
            RU.clear_flags(rid); RU.set_status(rid, state="running", phase="starting a worker", stop_requested=False)
            kw = {"pass_fds": (lease_fd,)} if lease_fd is not None else {}
            try:
                with open(os.path.join(RU.run_dir(rid), "worker.out"), "a") as log:
                    p = subprocess.Popen([sys.executable, "-m", module, RU.run_dir(rid)], cwd=HERE, stdout=log, stderr=log, **kw)
                _procs[rid] = p
                RU.write_json(os.path.join(RU.run_dir(rid), "worker-identity.json"), {"pid": p.pid, "start": pid_start(p.pid)})
            except Exception:
                RU.set_status(rid, state="failed", phase="worker launch failed"); raise


def leader_loop(every, fd):
    recover()
    while True:
        try: tick(fd)
        except Exception as e: print("queue error:", type(e).__name__, file=sys.stderr)
        time.sleep(every)


def loop(every=3):
    if not SUPPORTED: leader_loop(every, None); return
    while True:
        try:
            with file_lock(RU.root(".queue-leader.lock"), blocking=False) as fd:
                if fd is not None: leader_loop(every, fd)
        except Exception as e: print("queue lease error:", type(e).__name__, file=sys.stderr)
        time.sleep(every)


def start():
    global _started
    with _lock:
        if _started: return
        _started = True
        threading.Thread(target=loop, daemon=True).start()


def running(): return list(_procs)
