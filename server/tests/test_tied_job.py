"""bmplaunch.tie_to_app / end_tied on Windows, with real processes, all started here: the stop ends exactly what a tied
process started (its orphans too, which taskkill /T cannot find), by its job and not by parent process ids, and nothing
of it outlives an app that crashed."""
import os
import subprocess
import sys
import tempfile
import time
import types
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "server")]
import bmplaunch  # noqa: E402
import launcher  # noqa: E402

PYTHON = getattr(sys, "_base_executable", sys.executable)       # (a venv's python.exe is a redirector)
QUIET = dict(stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
             creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
LEAF = "import os,sys,time; open(sys.argv[1]+'.tmp','w').write(str(os.getpid())); " \
       "os.replace(sys.argv[1]+'.tmp',sys.argv[1]); time.sleep(60)"
# (tree: waits until it is tied, then starts a process that starts the leaf and ends: the leaf's parent is gone)
TREE = """
import os, subprocess, sys, time
d, flags = sys.argv[1], int(sys.argv[2])
end = time.time() + 60
while not os.path.exists(os.path.join(d, "go")) and time.time() < end:
    time.sleep(0.02)
subprocess.run([sys.executable, "-c", "import subprocess,sys; subprocess.Popen([sys.executable,'-c',sys.argv[1],"
                "sys.argv[2]],creationflags=int(sys.argv[3]),stdin=-3,stdout=-3,stderr=-3)",
                %r, os.path.join(d, "leaf"), str(flags)])
time.sleep(60)
""" % LEAF
APP = """
import os, subprocess, sys, time
sys.path.insert(0, %r)
import bmplaunch
d = sys.argv[1]
p = subprocess.Popen([sys.executable, "-c", sys.argv[2], d, "134217728"], stdin=-3, stdout=-3, stderr=-3,
                     creationflags=134217728)
assert bmplaunch.tie_to_app(p)
open(os.path.join(d, "go"), "w").close()
while not os.path.exists(os.path.join(d, "leaf")):
    time.sleep(0.02)
os._exit(3)
""" % str(ROOT)


@unittest.skipUnless(os.name == "nt", "Windows job objects")
class TiedJobTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(tmp.cleanup)
        self.dir = tmp.name
        import ctypes
        from ctypes import wintypes
        self.k32 = k = ctypes.WinDLL("kernel32")
        k.OpenProcess.restype = wintypes.HANDLE
        k.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
        k.WaitForSingleObject.argtypes = (wintypes.HANDLE, wintypes.DWORD)
        k.TerminateProcess.argtypes = (wintypes.HANDLE, wintypes.UINT)
        k.CloseHandle.argtypes = (wintypes.HANDLE,)

    def tree(self, flags=QUIET["creationflags"]):
        p = subprocess.Popen([PYTHON, "-c", TREE, self.dir, str(flags)], **QUIET)
        self.addCleanup(p.wait, 30)
        self.addCleanup(p.kill)
        return p

    def leaf(self):
        """A handle of the leaf (kept: its pid stays its own), ended after the test whatever happened."""
        path = Path(self.dir, "leaf")
        end = time.monotonic() + 60
        pid = None
        while pid is None and time.monotonic() < end:
            try:
                pid = int(path.read_text())
            except OSError:                 # (not there yet, or a virus scanner has it open)
                time.sleep(0.02)
        self.assertIsNotNone(pid, "the leaf started")
        h = self.k32.OpenProcess(0x00100001, False, pid)
        self.assertTrue(h, "the leaf's handle")
        self.addCleanup(self.k32.CloseHandle, h)
        self.addCleanup(self.k32.TerminateProcess, h, 1)
        return h

    def server(self, *flags):
        """A tree started by launcher.start_server itself, in the world server's place."""
        p, real = self.tree(*flags), subprocess.Popen
        with mock.patch.object(launcher.subprocess, "Popen", new=type("P", (real,), {"__new__": lambda c, *a, **k: p,
                                                                                     "__init__": lambda *a, **k: None})), \
                mock.patch.object(launcher.threading, "Thread"), mock.patch.object(launcher, "say"):
            got = launcher.start_server(self.dir, [], os.path.join(self.dir, "server.log"))
        self.assertTrue(got.__dict__.get("_tied_job"), "start_server tied it")
        return got

    def go(self):
        Path(self.dir, "go").touch()

    def ended(self, h, s=20):
        return self.k32.WaitForSingleObject(h, int(s * 1000)) == 0

    def test_beammp_stop_ends_exactly_its_own(self):
        other = subprocess.Popen([PYTHON, "-c", "import time; time.sleep(60)"], **QUIET)     # (tied too: its own job)
        self.addCleanup(other.wait, 30)
        self.addCleanup(other.kill)
        self.assertTrue(bmplaunch.tie_to_app(other))
        p = self.tree()
        self.assertTrue(bmplaunch.tie_to_app(p))
        with mock.patch.object(bmplaunch, "taskkill_tree", side_effect=AssertionError("by parent ids")):
            bmplaunch.stop(p)
        self.assertIsNotNone(p.poll())
        self.assertIsNone(other.poll(), "another start's process")

    def test_an_orphan_of_the_tree_ends_with_it(self):
        p = self.tree()
        self.assertTrue(bmplaunch.tie_to_app(p))
        self.go()
        h = self.leaf()
        bmplaunch.stop(p)
        self.assertTrue(self.ended(h), "the leaf, whose own parent had ended")

    def test_server_stop_ends_its_orphans(self):
        p = self.server()
        self.go()
        h = self.leaf()
        with mock.patch.object(launcher, "row"), \
                mock.patch.object(launcher, "taskkill_tree", side_effect=AssertionError("by parent ids")):
            launcher.stop_server(p)
        self.assertIsNotNone(p.poll())
        self.assertTrue(self.ended(h))

    def test_a_browser_a_page_opened_stays(self):
        p = self.server(0x01000000 | 0x08000000)        # (updates.open_page: CREATE_BREAKAWAY_FROM_JOB)
        self.go()
        h = self.leaf()
        with mock.patch.object(launcher, "row"):
            launcher.stop_server(p)
        self.assertIsNotNone(p.poll())
        self.assertFalse(self.ended(h, 1))

    def test_nothing_outlives_an_app_that_crashed(self):
        app = subprocess.Popen([PYTHON, "-c", APP, self.dir, TREE], **QUIET)
        self.addCleanup(app.wait, 30)
        self.addCleanup(app.kill)
        h = self.leaf()
        self.assertEqual(app.wait(60), 3)
        self.assertTrue(self.ended(h))

    def test_a_stand_in_never_ties_the_process_its_pid_names(self):
        """A made-up pid of a test is some program's now and then: it was put in the job, and ended with the test."""
        other = subprocess.Popen([PYTHON, "-c", "import time; time.sleep(60)"], **QUIET)
        self.addCleanup(other.wait, 30)
        self.addCleanup(other.kill)
        for fake in (mock.Mock(pid=other.pid), types.SimpleNamespace(pid=other.pid), mock.Mock()):
            self.assertFalse(bmplaunch.tie_to_app(fake))
            self.assertFalse(bmplaunch.end_tied(fake))
        self.assertIsNone(other.poll())

    def test_untied_has_no_job(self):
        self.assertFalse(bmplaunch.end_tied(mock.Mock(pid=1)))


if __name__ == "__main__":
    unittest.main()
