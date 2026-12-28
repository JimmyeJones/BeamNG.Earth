"""What is far runs below what a car waits for, on Windows too (2026-12-28).

Windows has no niceness: every worker had the server's "below normal" class, so the order earthd.NICE_ROADS / NICE_FAR
mean did nothing there. A job marked low (job: the far tiles, the far buildings, the skyline, the trees, the
pre-builds, the full photo of a block no car waits for) puts its process in the "idle" class while it runs: Windows gives it only what no
"below normal" thread wants, and other programs of the player's go before it too. Between jobs the process is back in
its class (its results sent, the executor's queue locks taken there). Three rules keep a full PC from stopping things:

- one far-tile process stays in its class (LANE, a named mutex, let go by Windows with a process that dies), so the far
  tiles, which are started nearest first and which a block's commit waits for, always go on;
- a process that holds something another one may wait for is back in its class from before it takes it until it has let
  it go (hold / unhold / held): a holder that gets no CPU would stall a road or a block (priority inversion). What
  can be held: every xproc lock (the plans, regions, map cells, elevation, lidar parts, archives, facts ...) and its
  guards, the road stages' claims (plancache), the elevation packs' and mirror's claims (dem), the paint lists'
  markers (paintlist), the missing-tile lists' byte lock (missindex), the request gates' bucket lock and slots
  (netfetch: the bucket's is waited for without a limit, by the server's own process too);
- a low process that got next to no CPU for STARVED_LOOKS looks is lifted by the server until its job ends, one a look
  (Rescue): in 1.6.0 the "idle" far workers of a 6-core PC got nothing at all ("distant land 5/514").

Elsewhere os.nice weights the share already (budget.lower_priority): all of this does nothing there. BNGE_LOW_FAR=off:
as before."""
import contextlib
import functools
import logging
import os
import sys
import threading

log = logging.getLogger("earthd.lowprio")

ON = sys.platform == "win32" and os.environ.get("BNGE_LOW_FAR", "on").lower() not in ("off", "0", "false", "no")
IDLE, BELOW_NORMAL = 0x40, 0x4000       # IDLE_PRIORITY_CLASS, BELOW_NORMAL_PRIORITY_CLASS
LOOK_S = 3.0            # s between the server's looks at its low processes (Rescue)
STARVED_SHARE = 0.05    # of one CPU: less than this between two looks counts as nothing
STARVED_LOOKS = 2       # looks in a row


class _Win:
    """The priority classes and the far tiles' lane by kernel32 (the tests: a stand-in)."""

    def __init__(self):
        import ctypes
        from ctypes import wintypes
        k = self.k = ctypes.WinDLL("kernel32", use_last_error=True)
        k.GetCurrentProcess.restype = k.OpenProcess.restype = k.CreateMutexW.restype = wintypes.HANDLE
        k.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
        k.GetPriorityClass.argtypes = k.CloseHandle.argtypes = k.ReleaseMutex.argtypes = (wintypes.HANDLE,)
        k.GetPriorityClass.restype = wintypes.DWORD
        k.SetPriorityClass.argtypes = (wintypes.HANDLE, wintypes.DWORD)
        k.SetPriorityClass.restype = wintypes.BOOL
        k.CreateMutexW.argtypes = (ctypes.c_void_p, wintypes.BOOL, wintypes.LPCWSTR)
        k.WaitForSingleObject.argtypes = (wintypes.HANDLE, wintypes.DWORD)
        k.WaitForSingleObject.restype = wintypes.DWORD
        self.lane = None

    def get(self, pid=None):
        """A process's class (this one's without pid), 0 when it cannot be read."""
        if pid is None:
            return self.k.GetPriorityClass(self.k.GetCurrentProcess())
        h = self.k.OpenProcess(0x1000, False, int(pid))         # PROCESS_QUERY_LIMITED_INFORMATION
        if not h:
            return 0
        try:
            return self.k.GetPriorityClass(h)
        finally:
            self.k.CloseHandle(h)

    def set(self, cls, pid=None):
        if pid is None:
            return bool(self.k.SetPriorityClass(self.k.GetCurrentProcess(), cls))
        h = self.k.OpenProcess(0x0200, False, int(pid))         # PROCESS_SET_INFORMATION
        if not h:
            return False
        try:
            return bool(self.k.SetPriorityClass(h, cls))
        finally:
            self.k.CloseHandle(h)

    def lane_take(self):
        """The far tiles' lane of this server for this thread, or False (another of its processes has it)."""
        if self.lane is None:
            self.lane = self.k.CreateMutexW(None, False, "Local\\bnge-far-lane-%d" % os.getppid()) or 0
        return bool(self.lane) and self.k.WaitForSingleObject(self.lane, 0) in (0, 0x80)     # (0x80: its holder died)

    def lane_free(self):
        self.k.ReleaseMutex(self.lane)


class State:
    """This process's: is a low job running, does it have the lane, what is held."""

    def __init__(self, win):
        self.win = win
        self.lock = threading.Lock()
        self.job = self.lane = self.low = self.lifted = False
        self.holds = set()

    def _apply(self):
        """(under lock) The class this process should have now."""
        want = self.job and not self.lane and not self.lifted and not self.holds
        if want == self.low:
            return
        if self.low and self.win.get() != IDLE:
            self.low, self.lifted = False, True         # (Rescue lifted it: so it stays until the job ends)
            return
        if self.win.set(IDLE if want else BELOW_NORMAL):
            self.low = want

    def begin(self, lane):
        """A low job starts; False when it is none (another runs, or the server is not in the "below normal" class)."""
        with self.lock:
            if self.job or self.win.get() != BELOW_NORMAL:
                return False
            self.lane = bool(lane) and self.win.lane_take()
            self.job, self.lifted = True, False
            self._apply()
            return True

    def end(self):
        with self.lock:
            self.job = False
            self._apply()
            if self.win.get() == IDLE:          # (never left there between jobs)
                self.win.set(BELOW_NORMAL)
            self.low = self.lifted = False
            if self.lane:
                self.lane = False
                self.win.lane_free()

    def hold(self, key):
        with self.lock:
            self.holds.add(key)
            self._apply()

    def unhold(self, key):
        with self.lock:
            self.holds.discard(key)
            self._apply()


_STATE = None           # this worker process's State (setup); None: nothing here is ever low


def setup(on=True):
    """(blockworker.init) A worker process whose low jobs may run low: not the block processes (the plans ahead run
    beside their jobs), never the server's own."""
    global _STATE
    _STATE = None
    if ON and on:
        try:
            _STATE = State(_Win())
        except Exception as e:
            log.info("the far work keeps the server's priority: %s: %s", type(e).__name__, e)


def job(lane=False, when=None):
    """Decorates a worker's job: low while it runs. lane: it may take the far tiles' lane; when(kwargs): only then
    (asked in every process: it may take a keyword of its own out)."""
    def wrap(fn):
        @functools.wraps(fn)
        def run(*a, **kw):
            st, wanted = _STATE, when is None or when(kw)
            try:
                low = st is not None and wanted and st.begin(lane)
            except Exception:
                low = False
            if not low:
                return fn(*a, **kw)
            try:
                return fn(*a, **kw)
            finally:
                st.end()
        return run
    return wrap


def hold(key):
    """This process is about to take key, which others may wait for (unhold(key): given back, or not had)."""
    st = _STATE
    if st is not None:
        st.hold(key)


def unhold(key):
    st = _STATE
    if st is not None:
        st.unhold(key)


@contextlib.contextmanager
def _held(st):
    key = object()
    st.hold(key)
    try:
        yield
    finally:
        st.unhold(key)


_NONE = contextlib.nullcontext()


def held():
    """with held(): something others may wait for is taken and given back in here."""
    st = _STATE
    return _NONE if st is None else _held(st)


class Rescue:
    """The server's look at its low processes (LOOK_S): one that got no CPU for STARVED_LOOKS looks lifted."""

    def __init__(self, win, pids, cpu_s):
        self.win, self.pids, self.cpu_s = win, pids, cpu_s
        self.seen = {}          # pid -> (when, CPU s, looks in a row without any)
        self.lifted = 0

    def look(self, now):
        """One look; the process lifted, or None."""
        seen, worst = {}, None
        for pid in self.pids():
            if self.win.get(pid) != IDLE:
                continue
            c = self.cpu_s(pid)
            if c is None:
                continue
            t0, c0, n = self.seen.get(pid, (now, c, 0))
            if now > t0:
                n = n + 1 if c - c0 < STARVED_SHARE * (now - t0) else 0
            seen[pid] = (now, c, n)
            if n >= STARVED_LOOKS and (worst is None or n > seen[worst][2]):
                worst = pid
        self.seen = seen
        if worst is None or not self.win.set(BELOW_NORMAL, worst):
            return None
        del seen[worst]
        self.lifted += 1
        return worst


def watch():
    """(the server, once its loop runs) Rescue on a thread of its own; None where nothing runs low."""
    if not ON:
        return None

    def run():
        import multiprocessing
        import time

        import pools
        r = Rescue(_Win(), lambda: [p.pid for p in multiprocessing.active_children() if p.pid], pools.process_cpu_s)
        said = 0
        while True:
            time.sleep(LOOK_S)
            try:
                if r.look(time.monotonic()) is not None and r.lifted >= 2 * said:
                    said = r.lifted
                    log.info("far work without CPU lifted to the server's priority: %d so far", r.lifted)
            except Exception as e:
                log.debug("lowprio: %s: %s", type(e).__name__, e)
    t = threading.Thread(target=run, name="low-rescue", daemon=True)
    t.start()
    return t
