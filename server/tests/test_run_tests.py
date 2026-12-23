"""tools/run_tests.py says how a module that ended without a result ended (its exit code, the test it was in)."""
import importlib.util
import os
import tempfile
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
spec = importlib.util.spec_from_file_location("bnge_run_tests", os.path.join(ROOT, "tools", "run_tests.py"))
run_tests = importlib.util.module_from_spec(spec)
spec.loader.exec_module(run_tests)


class ExitCodeTest(unittest.TestCase):
    def run_module(self, body):
        with tempfile.TemporaryDirectory() as d:
            with open(os.path.join(d, "test_ends.py"), "w") as fh:
                fh.write("import os, unittest\nclass T(unittest.TestCase):\n    def test_x(self):\n        " + body + "\n")
            said = []
            with mock.patch.object(run_tests, "TESTS", d):
                r = run_tests.Runner(["test_ends"], 1, 60, d, {})
                r.say = said.append
                m, res, _dt = r.run("test_ends")
            with open(os.path.join(d, "test_ends.log"), encoding="utf-8") as fh:
                return res, "\n".join(said), fh.read()

    def test_a_module_that_just_ends(self):
        res, said, log = self.run_module("os._exit(7)")
        self.assertEqual(res, "FAIL")
        for text in (said, log):
            self.assertIn("ended without a result: exit code 7,", text)
            self.assertIn("in T.test_x", text)

    def test_a_module_with_a_result_says_nothing_more(self):
        res, said, log = self.run_module("pass")
        self.assertEqual(res, "OK")
        self.assertNotIn("exit code", said + log)

    def test_windows_status_codes(self):
        self.assertEqual(run_tests.exit_text(1), "1")
        self.assertEqual(run_tests.exit_text(None), "unknown")
        self.assertEqual(run_tests.exit_text(3221225477), "3221225477 (0xc0000005, access violation)")


if __name__ == "__main__":
    unittest.main()
