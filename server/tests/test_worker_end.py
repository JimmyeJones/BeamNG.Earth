"""A replaced worker's end: the road plans its own threads are still making (blockworker._warm_loop "roads-ahead",
plan_ahead's "block-plans") are finished before the interpreter closes the process's thread pools. Norfolk's first load,
2026-12-22: a block process replaced by the memory watchdog ended with its last block while two cells were being planned
in it: "a fallback after RuntimeError: cannot schedule new futures after shutdown", both plans lost, the road tiles that
had waited up to 58 s for that process started them again. Real worker processes; the graders are stand-ins."""
import multiprocessing
import os
import sys
import tempfile
import threading
import time
import types
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pools  # noqa: E402

SPAWN = multiprocessing.get_context("spawn")
STEPS, STEP_S = 15, 0.1


class Grader:
    """A grader whose cell plans take STEPS submits to a pool of the process's own (as mapdata's layers, the elevation
    tiles): what came of each, written to a file of its own."""

    def __init__(self, out):
        from runtimeprofiler import ThreadPoolExecutor
        self.out, self.done, self.shared = out, set(), None
        self.pool = ThreadPoolExecutor(1, thread_name_prefix="layers")
        self.pool.submit(int).result()

    def planned(self, k):
        return k in self.done

    def warm(self, k):
        with open(os.path.join(self.out, f"{k}.begun"), "w"):
            pass
        try:
            for _ in range(STEPS):
                self.pool.submit(time.sleep, STEP_S).result()
            got = "planned"
        except RuntimeError as e:
            got = f"{type(e).__name__}: {e}"
        self.done.add(k)
        with open(os.path.join(self.out, f"{k}.{os.getpid()}"), "wb", buffering=0) as f:
            f.write(got.encode())           # (one call: the process may be at its very end)

    def prepare(self, _lat, _lon):
        self.warm("block")


class Frame:
    def enu_to_geodetic(self, x, y, z):
        return x, y, z


def start(out):
    """The worker's init: blockworker's state with the stand-in grader, its plan-ahead thread running."""
    import blockworker
    blockworker._s = types.SimpleNamespace(cv=threading.Condition(), want=[], grader=Grader(out))
    if hasattr(blockworker, "finish_plans_at_end"):     # (the base has none: blockworker.init calls it)
        blockworker.finish_plans_at_end()
    threading.Thread(target=blockworker._warm_loop, daemon=True, name="roads-ahead").start()


def want(out, *keys):
    """A job that leaves cells to plan ahead, and is done once the first one is begun."""
    import blockworker
    with blockworker._s.cv:
        blockworker._s.want = [(blockworker._s.grader, k) for k in keys]
        blockworker._s.cv.notify()
    _begun(out, keys[0])


def block(out):
    """A job whose own plan-ahead thread goes on after it (its block was left by a teleport)."""
    import blockworker
    blockworker.plan_ahead(blockworker._s.grader, Frame(), 0.0, 0.0, 100.0)
    _begun(out, "block")


def _begun(out, k, cap=60.0):
    end = time.monotonic() + cap
    while not os.path.exists(os.path.join(out, f"{k}.begun")) and time.monotonic() < end:
        time.sleep(0.01)


class WorkerEndTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory(prefix="bne_end_", ignore_cleanup_errors=True)
        self.addCleanup(self.dir.cleanup)
        self.pool = pools.RespawningPool("block", 1, mp_context=SPAWN, initializer=start, initargs=(self.dir.name,))
        self.addCleanup(self.pool.shutdown, True)

    def results(self):
        out = {}
        for n in os.listdir(self.dir.name):
            k, end = n.rsplit(".", 1)
            if end != "begun":
                with open(os.path.join(self.dir.name, n)) as f:
                    out[k] = f.read()
        return out

    def test_the_cell_planned_ahead_is_finished(self):
        self.pool.submit(want, self.dir.name, "a", "b").result(timeout=120)
        self.assertTrue(self.pool.rotate("test"))
        self.pool.shutdown(wait=True)
        self.assertEqual(self.results(), {"a": "planned"}, "the cell begun is planned, no other one begun")

    def test_the_block_plans_are_finished(self):
        self.pool.submit(block, self.dir.name).result(timeout=120)
        self.assertTrue(self.pool.rotate("test"))
        self.pool.shutdown(wait=True)
        self.assertEqual(self.results(), {"block": "planned"})


if __name__ == "__main__":
    unittest.main()
