"""quickthread.py: a pool's submit, and cache.disk_short, never wait for a new thread to be given the processor."""
import concurrent.futures
import os
import subprocess
import sys
import threading
import time
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

import quickthread                          # noqa: E402
import runtimeprofiler                      # noqa: E402


@unittest.skipUnless(quickthread.ON, "Python 3.12's threads")
class QuickThreadTest(unittest.TestCase):
    def held(self):
        """Every new thread kept from beginning until the event is set (a PC with no processor to give it)."""
        go = threading.Event()
        boot = threading.Thread._bootstrap

        def late(t):
            go.wait(20)
            boot(t)
        p = mock.patch.object(threading.Thread, "_bootstrap", late)
        p.start()
        self.addCleanup(p.stop)
        self.addCleanup(go.set)
        return go

    def test_submit_returns_before_the_thread_begins(self):
        go = self.held()
        a, b = runtimeprofiler.ThreadPoolExecutor(2), concurrent.futures.ThreadPoolExecutor(2)
        t0 = time.monotonic()
        futs = [p.submit(lambda v=v: v * 2) for v in range(3) for p in (a, b)]
        self.assertLess(time.monotonic() - t0, 5.0)
        self.assertEqual((len(a._threads), len(b._threads)), (2, 2))
        self.assertFalse(any(f.done() for f in futs))
        go.set()
        self.assertEqual([f.result(20) for f in futs], [0, 0, 2, 2, 4, 4])
        a.shutdown()
        b.shutdown()

    def test_shutdown_waits_for_a_thread_not_begun(self):
        go = self.held()
        p, out = runtimeprofiler.ThreadPoolExecutor(1), []
        p.submit(out.append, 1)
        t = p._threads.copy().pop()
        t.join(0.05)                            # (a join timed out before it began: no error, still to come)
        self.assertEqual(out, [])
        go.set()
        p.shutdown(wait=True)
        self.assertEqual(out, [1])
        self.assertFalse(t.is_alive())

    def test_starts_once(self):
        t = quickthread.QuickThread(target=lambda: None)
        t.start()
        self.assertRaises(RuntimeError, t.start)
        t.join(20)
        self.assertFalse(t.is_alive())

    def test_a_refused_start_raises_and_leaves_nothing(self):
        with mock.patch.object(threading, "_start_new_thread", side_effect=RuntimeError("can't start new thread")):
            t = quickthread.QuickThread(target=lambda: None)
            self.assertRaises(RuntimeError, t.start)
            self.assertNotIn(t, threading._limbo)

    def test_interpreter_exit_runs_what_was_submitted(self):
        code = ("import sys; sys.path.insert(0, sys.argv[1]); import runtimeprofiler as r\n"
                "p = r.ThreadPoolExecutor(4)\n"
                "for i in range(8): p.submit(lambda i=i: (sys.stdout.write(str(i)), sys.stdout.flush()))\n")
        got = subprocess.run([sys.executable, "-c", code, os.path.dirname(HERE)], capture_output=True, text=True, timeout=120)
        self.assertEqual((got.returncode, sorted(got.stdout)), (0, list("01234567")), got.stderr)

    def test_everywhere(self):
        """Any plain thread of the server's: its start is not waited for, it counts as alive until it has run, one start.
        A subclass's is (a process pool's manager thread: pools._started, a pool taken for broken at its first job)."""
        code = ("import sys, threading, time; sys.path.insert(0, sys.argv[1]); import quickthread as q\n"
                "q.everywhere(); q.everywhere()\n"
                "go, boot, out = threading.Event(), threading.Thread._bootstrap, []\n"
                "threading.Thread._bootstrap = lambda t: (go.wait(20), boot(t))\n"
                "class Sub(threading.Thread):\n"
                "    def run(self): out.append('sub')\n"
                "ts = [threading.Thread(target=out.append, args=('plain',), daemon=True), q.QuickThread(target=out.append, args=('quick',))]\n"
                "t0 = time.monotonic()\n"
                "for t in ts: t.start()\n"
                "assert time.monotonic() - t0 < 5 and not out and all(t.is_alive() for t in ts)\n"
                "ts[0].join(0.05); assert ts[0].is_alive()\n"
                "for t in ts:\n"
                "    try: t.start()\n"
                "    except RuntimeError: out.append('twice')\n"
                "go.set()\n"
                "for t in ts: t.join(20)\n"
                "assert sorted(out) == ['plain', 'quick', 'twice', 'twice'], out\n"
                "s = Sub(); s.start(); assert s.ident is not None; s.join(20); assert out[-1] == 'sub'\n"
                "assert not any(t.is_alive() for t in ts)\n"
                "try: ts[0].start(); assert 0\n"
                "except RuntimeError: pass\n")
        got = subprocess.run([sys.executable, "-c", code, os.path.dirname(HERE)], capture_output=True, text=True, timeout=120)
        self.assertEqual(got.returncode, 0, got.stderr)

    def test_a_process_pool_after_everywhere(self):
        code = ("import sys; sys.path.insert(0, sys.argv[1])\n"
                "import quickthread, pools, concurrent.futures as cf, os\n"
                "if __name__ == '__main__':\n"
                "    quickthread.everywhere()\n"
                "    ex = cf.ProcessPoolExecutor(1); f = ex.submit(os.getpid)\n"
                "    assert pools._dispatching(ex) and f.result(60) != os.getpid(); ex.shutdown()\n")
        got = subprocess.run([sys.executable, "-c", code, os.path.dirname(HERE)], capture_output=True, text=True, timeout=120)
        self.assertEqual(got.returncode, 0, got.stderr)

    def test_disk_short_does_not_wait(self):
        import tempfile
        import cache
        with tempfile.TemporaryDirectory() as d:
            c = cache.Cache(d, start=False)
            go = self.held()
            t0 = time.monotonic()
            self.assertEqual(c.disk_short(), 0)
            self.assertLess(time.monotonic() - t0, 5.0)
            go.set()
            end = time.monotonic() + 20
            while c._disk_busy and time.monotonic() < end:
                time.sleep(0.01)
            self.assertFalse(c._disk_busy)


if __name__ == "__main__":
    unittest.main()
