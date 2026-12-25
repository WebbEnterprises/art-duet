"""Cross-process queue leases. One scheduler owns all jobs. POSIX lock is inherited by children to avoid replacement-worker
overlap if a scheduler process dies while its model remains resident."""
import contextlib,os
try:import fcntl
except ImportError:fcntl=None
SUPPORTED=fcntl is not None

@contextlib.contextmanager
def file_lock(path,*,blocking=True):
    if not SUPPORTED:
        raise RuntimeError("shared POSIX queue lock unavailable")
    fd=os.open(path,os.O_CREAT|os.O_RDWR,0o600)
    acquired=False
    try:
        try:
            fcntl.flock(fd,fcntl.LOCK_EX|(0 if blocking else fcntl.LOCK_NB))
            acquired=True
        except BlockingIOError:
            yield None
            return
        yield fd
    finally:
        # Do not explicitly LOCK_UN: a spawned worker may still share this
        # open file description. Last close releases it, including after SIGKILL.
        os.close(fd)

def pid_start(pid):
    if type(pid) is not int or pid<=1:return None
    try:
        # /proc stat is identity/timing metadata only, not command arguments.
        with open(f"/proc/{pid}/stat") as f:text=f.read()
        return text[text.rfind(")")+2:].split()[19]
    except (OSError,IndexError):return None
