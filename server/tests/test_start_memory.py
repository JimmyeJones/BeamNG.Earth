"""Auto's memory limit by what is free when the server starts (bug 372, budget.start_cap_mb)."""
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

import budget  # noqa: E402

MB = 1e9 / 2 ** 20


class StartMemory(unittest.TestCase):
    def limit(self, free_gb, ram=32.4, setting=0.0):
        env = {} if free_gb is None else {budget.START_ENV: str(free_gb * MB)}
        with mock.patch.dict(os.environ, env), mock.patch.object(budget, "total_gb", lambda: ram):
            if free_gb is None:
                os.environ.pop(budget.START_ENV, None)
            return budget.limit_mb(setting=setting)

    def test_less_when_other_programs_hold_it(self):
        full = self.limit(None)
        self.assertAlmostEqual(self.limit(17.7), budget.START_LEAST_MB)     # (the laptop with the game open)
        self.assertAlmostEqual(self.limit(20.0), (20.0 - 3.24 - budget.AUTO_KEEP_GB) * MB, delta=1)
        self.assertEqual(self.limit(30.0), full)
        self.assertEqual(self.limit(1.0), budget.START_LEAST_MB)            # (never cut below it)
        budget_mb = budget.tree_early_mb(self.limit(17.7), "desktop")
        self.assertLess(budget_mb, 0.62 * budget.tree_early_mb(full, "desktop"))
        self.assertGreaterEqual(budget_mb, budget.AUTO_GROW_MIN_MB)         # (free memory later raises it again)

    def test_untouched(self):
        for ram in (8.0, 16.0):                                             # (Auto there is under the least already)
            self.assertEqual(self.limit(2.0, ram), self.limit(None, ram))
        self.assertEqual(self.limit(5.0, setting=20.0), self.limit(None, setting=20.0))     # (the player's own)
        with mock.patch.dict(os.environ, {budget.START_ENV: "off"}):
            self.assertEqual(budget.start_cap_mb(19000.0), 19000.0)

    def test_said_once_for_all_processes(self):
        with mock.patch.dict(os.environ), mock.patch.object(budget, "free_gb", lambda: 17.7):
            os.environ.pop(budget.START_ENV, None)
            os.environ.pop("BNGE_TOTAL_GB", None)
            budget.note_start_free()
            first = os.environ[budget.START_ENV]
            self.assertAlmostEqual(float(first), 17.7 * MB, delta=1)
            with mock.patch.object(budget, "free_gb", lambda: 3.0):
                budget.note_start_free()
            self.assertEqual(os.environ[budget.START_ENV], first)


if __name__ == "__main__":
    unittest.main()
