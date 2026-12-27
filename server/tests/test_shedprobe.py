"""Bug 144: blockworker._heap_census sums the process's Python-visible memory by type, for the BNGE_SHED_PROBE
after-shed log. The point the delegator caught: gc.get_objects() returns NO numpy array, str, bytes or number (none is
a gc-tracked container), and a tuple or dict of only-immutables is untracked too -- so a plain pass over gc.get_objects
reads 0 MB of arrays. The census must instead follow gc.get_referents through tracked AND untracked containers to
reach them. These checks use known amounts and confirm the totals match.

Run before the drive (quiet.sh, the project venv -- numpy)."""
import gc
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import numpy as np  # noqa: E402

import blockworker  # noqa: E402


class HeapCensusTest(unittest.TestCase):
    def test_a_numpy_array_is_not_gc_tracked(self):
        # the premise: so the walk, not gc.get_objects(), is what must find arrays
        self.assertFalse(gc.is_tracked(np.zeros(8, dtype=np.float64)))

    def test_reaches_arrays_bytes_and_strings_through_untracked_containers(self):
        arr = np.zeros(1_000_000, dtype=np.float64)     # exactly 8 MB
        blob = b"x" * (4 * 1024 * 1024)                 # exactly 4 MB
        big_str = "y" * (2 * 1024 * 1024)               # ~2 MB
        # arr is reachable ONLY through a tuple (untracked) inside a dict, and a dict of tuples of ints is also here:
        root = {"arr": (arr,), "blob": blob, "s": big_str, "pairs": {i: (i, i + 1) for i in range(1000)}}
        by, total = blockworker._heap_census([root])
        self.assertEqual(by["ndarray"], arr.nbytes, "the array is found through the untracked tuple, not missed")
        self.assertEqual(by["bytes"], len(blob))
        self.assertGreaterEqual(by["str"], sys.getsizeof(big_str), "the big string is counted (plus the small keys)")
        self.assertGreaterEqual(total, arr.nbytes + len(blob) + sys.getsizeof(big_str))
        # the dict-of-tuples was reached and sized, not skipped
        self.assertGreater(by["tuple"], 0)
        self.assertGreater(by["dict"], 0)

    def test_each_id_counted_once(self):
        arr = np.zeros(500_000, dtype=np.float64)       # 4 MB
        root = [arr, arr, (arr,), {"x": arr}]           # the same array four ways
        by, _ = blockworker._heap_census([root])
        self.assertEqual(by["ndarray"], arr.nbytes, "counted once, not four times")

    def test_a_view_counts_only_its_base(self):
        base = np.zeros(1_000_000, dtype=np.float64)    # 8 MB
        view = base[:400_000]
        self.assertIsNotNone(view.base)
        by, _ = blockworker._heap_census([base, view])
        self.assertEqual(by["ndarray"], base.nbytes, "the base once; the view's data is the same bytes")

    def test_type_and_module_are_not_walked(self):
        # walking a module or type would reach the whole program; the census must not
        by, total = blockworker._heap_census([os, int, HeapCensusTest])
        self.assertEqual(total, 0)

    def test_whole_heap_runs_and_is_positive(self):
        by, total = blockworker._heap_census()          # roots=None -> all gc-tracked objects
        self.assertGreater(total, 0)
        self.assertIn("dict", by)


if __name__ == "__main__":
    unittest.main()
