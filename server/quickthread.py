"""Threads whose start() does not wait for them to run.

threading.Thread.start() returns only once the new thread has run its first lines. ThreadPoolExecutor.submit starts its
threads under a lock all the process's pools share, so on a PC at 100% one pool growing held every submit of the process for
as long as Windows left the new thread waiting: the server's event loop stood still 2-19 s at a time in submit (the far
tiles' dispatch, run_in_executor) and in cache.disk_short's Thread.start, and the game dropped the connection (Norfolk,
2026-12-22). Here start() returns when the system has made the thread; join() waits for it to have begun, as start() did.

everywhere(): every plain threading.Thread of the process so (the world server's own, earthd.main_async). One class at a time
was not enough: the event loop's own small threads (the credits' provenance reader, a stuck tile's stack dump, the road
heights' prefetch) each held it as long, up to 10.9 s, and so does a worker starting one under a lock the loop wants.
"""
import sys
import threading
import time
import weakref
from concurrent.futures import thread as _pool

# (the parts of Python 3.12 this stands on; another version: the ordinary start)
ON = sys.version_info[:2] == (3, 12) and all(hasattr(threading, n) for n in
                                             ("_start_new_thread", "_limbo", "_active_limbo_lock"))


class QuickThread(threading.Thread):
    _asked = False

    def start(self):
        if not ON:
            return super().start()
        if getattr(self, "_asked", False):
            _twice()
        self._asked = True
        with threading._active_limbo_lock:
            threading._limbo[self] = self
        try:
            threading._start_new_thread(self._bootstrap, ())
        except Exception:
            with threading._active_limbo_lock:
                del threading._limbo[self]
            self._asked = False
            raise

    def join(self, timeout=None):
        if self._asked and not self._started.wait(timeout):
            return                      # (not begun within the timeout: still alive, as a join timed out)
        super().join(timeout)


def adjust_thread_count(self):
    """ThreadPoolExecutor._adjust_thread_count of Python 3.12 with QuickThread."""
    if self._idle_semaphore.acquire(timeout=0):
        return

    def weakref_cb(_, q=self._work_queue):
        q.put(None)
    n = len(self._threads)
    if n < self._max_workers:
        t = QuickThread(name="%s_%d" % (self._thread_name_prefix or self, n), target=_pool._worker,
                        args=(weakref.ref(self, weakref_cb), self._work_queue, self._initializer, self._initargs))
        t.start()
        self._threads.add(t)
        _pool._threads_queues[t] = self._work_queue


def everywhere():
    """A plain threading.Thread starts without waiting from here on. Not its subclasses: a process pool's manager
    thread must have begun when the pool's first submit returns (pools._started: else the pool counts as broken). A thread asked to start and not begun yet is alive (Thread.is_alive says no then: "none running, start
    one" would start a second)."""
    if not ON or getattr(threading.Thread.start, "quick", False):
        return
    start, join, alive = threading.Thread.start, threading.Thread.join, threading.Thread.is_alive

    def quick_start(self):
        if type(self) is not threading.Thread or not self._initialized or self._started.is_set():
            start(self)                 # (the errors too: Thread.__init__ not called, started already)
        else:
            QuickThread.start(self)

    def quick_join(self, timeout=None):
        if getattr(self, "_asked", False) and not self._started.is_set():
            t0 = time.monotonic()
            if not self._started.wait(timeout):
                return
            timeout = None if timeout is None else max(0.0, timeout - (time.monotonic() - t0))
        join(self, timeout)

    def quick_alive(self):
        return (getattr(self, "_asked", False) and not self._started.is_set()) or alive(self)
    quick_start.quick = True
    threading.Thread.start, threading.Thread.join, threading.Thread.is_alive = quick_start, quick_join, quick_alive


def _twice():
    raise RuntimeError("threads can only be started once")


if ON:          # (every pool of the process, asyncio's own too: they share the lock)
    _pool.ThreadPoolExecutor._adjust_thread_count = adjust_thread_count
