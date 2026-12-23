"""nowmi: no process of ours asks WMI through Python's platform module (its helper thread closed handles of the process:
CPython 3.12's _wmi, 2026-12-22), and platform still answers."""
import os
import platform
import subprocess
import sys
import textwrap
import unittest

SERVER = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, SERVER)
import nowmi  # noqa: E402

WIN = sys.platform == "win32"


@unittest.skipUnless(WIN and hasattr(platform, "_wmi_query"), "Windows, Python 3.12 and newer")
class NoWmiTest(unittest.TestCase):
    def child(self, body):
        """body run in a fresh process whose _wmi.exec_query notes that it was called and fails."""
        code = textwrap.dedent("""
            import sys, _wmi
            asked = []
            def exec_query(q):
                asked.append(q)
                raise OSError("asked")
            _wmi.exec_query = exec_query
            sys.path.insert(0, %r)
        """) % SERVER + textwrap.dedent(body) + "\nprint('asked', len(asked))\n"
        env = {k: v for k, v in os.environ.items() if k != "NPY_DISABLE_CPU_FEATURES"}
        r = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=120, env=env)
        self.assertEqual(r.returncode, 0, r.stderr)
        return r.stdout.split("\n")

    def test_the_server_s_first_import_asks_none(self):
        self.assertIn("asked 0", self.child("import npyguard"))

    def test_the_tls_context_asks_none(self):
        """(a worker: numpy's variable inherited, so npyguard asks nothing there; truststore's import does)"""
        self.assertIn("asked 0", self.child("import netfetch; assert netfetch.windows_ssl_context() is not None"))

    def test_the_usage_report_asks_none(self):
        self.assertIn("asked 0", self.child("import telemetry, platform; platform.system()"))

    def test_platform_still_answers(self):
        out = self.child("import nowmi, platform\nprint(platform.system(), platform.machine(), platform.version())")
        self.assertIn("asked 0", out)
        v = sys.getwindowsversion()
        self.assertEqual(out[0], "Windows %s %d.%d.%d" % (
            os.environ.get("PROCESSOR_ARCHITEW6432") or os.environ["PROCESSOR_ARCHITECTURE"], v.major, v.minor, v.build))

    def test_an_unknown_question_is_platform_s_own_no_answer(self):
        for q in (("CPU", "Architecture"), ("OS", "Caption")):
            with self.assertRaises(OSError):
                nowmi._query(*q)


@unittest.skipIf(WIN, "elsewhere than Windows")
class ElsewhereTest(unittest.TestCase):
    def test_nothing_changed(self):
        self.assertFalse(nowmi.apply())


if __name__ == "__main__":
    unittest.main()
