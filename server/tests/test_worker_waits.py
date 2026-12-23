"""A worker that waits for a download, its own or that of the process whose lock it waits for, is not a hung one; a hung
one still is restarted, and alone. A first load over a slow connection, 2026-12-22: one road geotile 300 s in, its
process waiting for another's elevation download without CPU, was taken for hung and all six road processes killed at
once with what they had loaded. Real processes, the server's shared block (netstate) and a real lock (xproc.once)."""
import multiprocessing
import os
import sys
import tempfile
import time
import unittest
from concurrent.futures.process import BrokenProcessPool
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import netstate  # noqa: E402
import pools  # noqa: E402

SPAWN = multiprocessing.get_context("spawn")
HUNG_S = 5.0             # (long beside a busy machine's hiccups)


def download(s):
    """A job with one request out for s seconds."""
    import netstate as ns
    ns.begin()
    time.sleep(s)
    ns.end(1000)
    return "downloaded"


def hold(lock, how, s):
    """A job that holds lock for s seconds: downloading, computing, or stuck."""
    import netstate as ns
    import xproc
    got, mine = xproc.once(lock, lambda: None, 1.0)
    assert mine
    open(lock + ".held", "w").close()
    if how == "download":
        ns.begin()
    end = time.monotonic() + s          # (s: the process's own time from here, whatever its start took)
    while time.monotonic() < end:
        if how != "compute":
            time.sleep(0.1)
    if how == "download":
        ns.end(1000)
    open(lock + ".done", "w").close()
    xproc.release(lock)


def wait_for(lock):
    """A job that needs what the holder makes."""
    import xproc
    return xproc.once(lock, lambda: "got it" if os.path.exists(lock + ".done") else None, 600.0)[0]


def held_job(begun, gate):
    """A job that runs until the file gate is there (5 minutes at most)."""
    open(begun, "w").close()
    end = time.monotonic() + 300
    while not os.path.exists(gate) and time.monotonic() < end:
        time.sleep(0.05)
    return "ran on"


class WorkerWaitsTest(unittest.TestCase):
    def setUp(self):
        if not netstate.init():
            self.skipTest("no shared memory here")
        self.addCleanup(os.environ.pop, netstate.ENV, None)
        self.addCleanup(netstate.close)
        self.dir = tempfile.TemporaryDirectory(prefix="bne_waits_", ignore_cleanup_errors=True)
        self.addCleanup(self.dir.cleanup)
        self.lock = os.path.join(self.dir.name, "work.lock")

    def pool(self, name, hung_s=HUNG_S, cls=pools.RespawningPool, **kw):
        with mock.patch.object(pools.RespawningPool, "WATCH_S", 0.2):
            p = cls(name, 1, mp_context=SPAWN, hung_s=hung_s, **kw)
        p.WATCH_S = 0.2
        p.cpu = pools.CpuWatch(every=0.2, window=4.0)
        self.addCleanup(p.shutdown)
        self.assertEqual(p.submit(abs, -3).result(timeout=300), 3)       # (its process started)
        return p

    def held(self, how, s):
        holder = self.pool("holder", hung_s=None)
        fut = holder.submit(hold, self.lock, how, s)
        end = time.monotonic() + 300
        while not os.path.exists(self.lock + ".held") and time.monotonic() < end:
            time.sleep(0.02)
        return fut

    def test_a_slow_download_is_waited_for(self):
        p = self.pool("road")
        fut = p.submit(download, 2.2 * HUNG_S)
        with self.assertLogs("earthd.pools", "WARNING") as logs:
            self.assertEqual(fut.result(timeout=300), "downloaded")
        self.assertEqual(p.respawns, 0)
        self.assertEqual(len(logs.output), 1, "said once")
        self.assertIn("waiting for downloads, not hung", logs.output[0])

    def test_a_download_that_never_ends_is_not_waited_for_without_end(self):
        p = self.pool("road")
        with self.assertLogs("earthd.pools", "WARNING"), self.assertRaises(BrokenProcessPool):
            p.submit(download, 600).result(timeout=300)
        self.assertEqual(p.respawns, 1)

    def test_the_process_it_waits_for_downloads_or_computes(self):
        for how in ("download", "compute"):
            with self.subTest(how):
                for n in (".held", ".done"):
                    if os.path.exists(self.lock + n):
                        os.remove(self.lock + n)
                holder = self.held(how, 2.2 * HUNG_S)
                p = self.pool("road")
                self.assertEqual(p.submit(wait_for, self.lock).result(timeout=300), "got it")
                self.assertEqual(p.respawns, 0)
                holder.result(timeout=300)

    def test_waiting_for_a_stuck_process_is_hung(self):
        self.held("stuck", 45.0)
        p = self.pool("road")
        t0 = time.monotonic()
        with self.assertLogs("earthd.pools", "WARNING"), self.assertRaises(BrokenProcessPool):
            p.submit(wait_for, self.lock).result(timeout=300)
        self.assertLess(time.monotonic() - t0, HUNG_S * pools.HUNG_CEILING_X, "before the ceiling")

    def test_a_hung_job_ends_its_own_process_alone(self):
        road = pools.SlotPool(None, "road", 2, mp_context=SPAWN)
        self.addCleanup(road.shutdown)
        gate, begun = os.path.join(self.dir.name, "gate"), [os.path.join(self.dir.name, n) for n in "ab"]
        good = road.submit(held_job, begun[0], gate)
        hung = road.submit(held_job, begun[1], gate)
        end = time.monotonic() + 300
        while not all(map(os.path.exists, begun)) and time.monotonic() < end:
            time.sleep(0.02)
        self.assertTrue(road.recycle("hung", fut=hung))
        with self.assertRaises(BrokenProcessPool):
            hung.result(timeout=300)
        open(gate, "w").close()
        self.assertEqual(good.result(timeout=300), "ran on", "the other process works on")
        self.assertEqual(road.respawns, 1)
        self.assertFalse(road.recycle("hung", fut=hung), "a job that ended: no process is its own any more")
        self.assertEqual(road.respawns, 1)


if __name__ == "__main__":
    unittest.main()
