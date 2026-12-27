"""What a car waits for goes first (bug 125, 2026-12-26).

Hampton Roads, 23:29-23:32: the two request threads and the one request process were first come, first served. A block
behind the car (7,-256,512) ran while the ground the car was held for waited 61.6 s and was dropped; a replaced request
sat in the process executor's call queue, counted as running there, so it could not be cancelled and was built for
another 130 s; a requested block that was already a queued prefetch stayed in the prefetch lane's order; and the
stand-in ground for it waited behind another block's in the photos' one process.

Here each queue asks for the need of what waits at the moment a worker is free, not when it was queued:
  NeedThreads   a thread pool whose free thread takes the most needed waiting job (ties: first come);
  NeedSlotPool  a pools.SlotPool that does the same for its processes, and whose idle process takes a job a car is
                waiting for (need HELD) from another pool that may lend it (lend_to): a promoted prefetch, a stand-in.
Need is a number, smaller first (HELD .. UNWANTED), given by earthd (Server.block_need, Server.road_need). It is asked
under the queue's lock: a plain read of the connections, no waiting.

Order only: a job's function and arguments are never changed. Imported by earthd alone (outside revisit.source_closure:
the kept places stay). BNGE_NEED_FIRST=off: the pools as before."""
import json
import logging
import os
import queue
import threading
import weakref

import jobtrace
import pools as poolsmod
from runtimeprofiler import ThreadPoolExecutor

log = logging.getLogger("earthd.need")

ON = os.environ.get("BNGE_NEED_FIRST", "on").strip().lower() not in ("off", "0", "false", "no")

HELD = 0        # a car waits for it: the block the mod asked for and has not got, the bridge tile ahead, a first block
NEXT = 1        # the next predicted block, the block in use built again; anything of unknown need
AHEAD = 2       # predicted further ahead
UNWANTED = 3    # nobody's block any more: last (its own check then drops it)


def least(need, args, default=NEXT):
    """need(*args), or default when it raises (an order, never a reason to fail a job)."""
    try:
        return need(*args)
    except Exception as e:
        log.debug("need: %s: %s", type(e).__name__, e)
        return default


class _NeedQueue:
    """ThreadPoolExecutor's work queue, its get the waiting item of least need (None, the shutdown's wake: last)."""

    def __init__(self, need, args_of):
        self._need, self._args_of = need, args_of
        self._items = []
        self._cv = threading.Condition()

    def put(self, item):
        with self._cv:
            self._items.append((item, self._args_of() if item is not None else None))
            self._cv.notify()

    def _pop(self):
        best = None
        for i, (item, args) in enumerate(self._items):
            n = UNWANTED + 1 if item is None else least(self._need, args or ())
            if best is None or n < best[0]:
                best = (n, i)
                if n <= HELD:
                    break
        return self._items.pop(best[1])[0]

    def get(self, block=True, timeout=None):
        with self._cv:
            if not self._items and (not block or not self._cv.wait_for(lambda: self._items, timeout)):
                raise queue.Empty
            return self._pop()

    def get_nowait(self):
        return self.get(block=False)

    def qsize(self):
        return len(self._items)

    def empty(self):
        return not self._items


class NeedThreads(ThreadPoolExecutor):
    """A thread pool whose free thread takes the waiting job of least need(*the job's arguments)."""

    def __init__(self, n, need, thread_name_prefix=""):
        super().__init__(n, thread_name_prefix=thread_name_prefix)
        self._now = threading.local()       # (the arguments of the submit under way: the profiler wraps the job)
        self._work_queue = _NeedQueue(need, lambda: getattr(self._now, "args", ()))

    def submit(self, fn, /, *args, **kwargs):
        self._now.args = args
        try:
            return super().submit(fn, *args, **kwargs)
        finally:
            self._now.args = ()


class NeedSlotPool(poolsmod.SlotPool):
    """pools.SlotPool (local route) whose free process takes the waiting job of least need(fn, args); submit_low's jobs
    after all the others, at most low_max() of them at once (None: no limit), so a process stays free for a tile the
    car needs. lend_to(pool): pool's idle processes may take this pool's HELD jobs."""

    def __init__(self, name, n, need, *args, low_max=None, **kwargs):
        self._need, self._low_max = need, low_max
        self._low_running = 0
        self._borrow_from = ()          # (the pools whose HELD jobs an idle process here may take)
        self._lenders_of = ()           # (the pools that may take ours: poked when one is queued)
        self._poked = 0
        self._lent = weakref.WeakKeyDictionary()    # a lent job's future -> (the pool it runs in, [its slot])
        super().__init__(None, name, n, *args, **kwargs)

    def lend_to(self, pool):
        self._lenders_of += (pool,)
        pool._borrow_from += (self,)

    def poke(self):
        """The needs changed (a request for a block already queued): idle processes look again, here and in the pools
        that may take this one's jobs. Any thread; no lock held by the caller."""
        for p in (self, *self._lenders_of):
            with p._queue_cv:
                p._poked += 1
                p._queue_cv.notify_all()

    def _submit(self, fn, args, kwargs, make_args, low, first=False):
        fut = super()._submit(fn, args, kwargs, make_args, low, first)
        if self._lenders_of and not low and least(self._need, (fn, args)) <= HELD:
            self.poke()
        return fut

    def _pick(self, held_only=False):
        """(_queue_cv held) (item, low) of the waiting job to start now, taken out of the queue, or None."""
        q = self._queue[0]
        best = None
        for i, it in enumerate(q):
            if it[0].cancelled():       # (dropped while it waited: out at once, whatever its need)
                n = HELD - 1
            else:
                n = least(self._need, (it[1], it[2]))
            if best is None or n < best[0]:
                best = (n, i)
                if n <= HELD:
                    break
        if best is not None and (best[0] <= HELD or not held_only):
            it = q[best[1]]
            del q[best[1]]
            return it, False
        if not held_only and self._queue[1] and self._low_ok():
            return self._queue[1].popleft(), True
        return None

    def _low_ok(self):
        if self._low_max is None or self._closing:
            return True
        n = least(self._low_max, (), None)
        return n is None or self._low_running < n

    def _borrow(self):
        """(no lock held) a HELD job of a pool that lends them: (its pool, item), or None."""
        for p in self._borrow_from:
            with p._queue_cv:
                got = p._pick(held_only=True) if not p._closing else None
            if got is not None:
                return p, got[0]
        return None

    def _local_loop(self):
        while True:
            low, owner = False, self
            with self._queue_cv:
                seen = self._poked
                got = self._pick()
                if got is None and self._closing and not (self._queue[0] or self._queue[1]):
                    return
                if got is not None:
                    item, low = got
                    self._low_running += low
            if got is None:
                lent = self._borrow()
                if lent is None:
                    with self._queue_cv:
                        if self._poked == seen and not self._queue[0] and not self._closing:
                            # (a low job held back by low_max: looked at again soon, its limit is the caller's)
                            if not (self._queue[1] and self._low_ok()):
                                self._queue_cv.wait(0.5 if self._queue[1] else None)
                    continue
                owner, item = lent
            fut, fn, args, kwargs, make_args, where = item
            try:
                if not fut.set_running_or_notify_cancel():
                    continue
                if owner is not self:
                    where = []
                    owner._lent[fut] = (self, where)
                    if jobtrace.ON:
                        jobtrace.emit("lent", pool=owner.name, to=self.name, kind=jobtrace.kind_of(fn),
                                      key=jobtrace.key(args))
                    log.info("%s: a job a car waits for goes to an idle process of %s", owner.name, self.name)
                try:
                    fut.set_result(self._run(fn, args, kwargs, make_args, where))
                except BaseException as e:
                    fut.set_exception(e)
            finally:
                if low:
                    with self._queue_cv:
                        self._low_running -= 1
                        self._queue_cv.notify()

    def _slot_of(self, fut):
        lent = self._lent.get(fut) if fut is not None else None
        if lent is not None:
            pool, w = lent
            return pool.slots[w[0]] if w else None
        return super()._slot_of(fut)


class Unwanted:
    """The running blocks nobody needs, told to the worker processes (blockworker.UNWANTED_FILE: they give up at their
    next check, as for a place left). set(keys): the list written when it changed; False when the write must be tried
    again (Windows: a reader holds the rename off), at the next call."""

    def __init__(self, path):
        self.path, self.keys = path, frozenset()
        self._n = 0

    def set(self, keys):
        keys = frozenset(keys)
        if keys == self.keys:
            return True
        self._n += 1
        tmp = f"{self.path}.{os.getpid()}-{self._n}.tmp"
        try:
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(sorted([int(a), float(x), float(y)] for a, x, y in keys), f)
            os.replace(tmp, self.path)
        except OSError as e:
            log.debug("unwanted blocks file: %s (tried again)", e)
            try:
                os.remove(tmp)
            except OSError:
                pass
            return False
        self.keys = keys
        return True
