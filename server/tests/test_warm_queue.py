"""blockworker._read_warm: the empty first item earthd.main puts (to start the queue's feeder thread before the event
loop runs: the first warm_roads stalled the loop 3.4 s on a loaded machine) is skipped; a real list is planned."""
import os
import queue
import sys
import threading
import time
import types
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import blockworker  # noqa: E402


class _Q:
    """queue.Queue's get / get_nowait, then EOFError (the queue closed: the reader ends)."""

    def __init__(self, items):
        self.items = list(items)

    def get(self):
        if not self.items:
            raise EOFError
        return self.items.pop(0)

    def get_nowait(self):
        raise queue.Empty


class ReadWarmTest(unittest.TestCase):
    def run_reader(self, items):
        asked = []
        st = types.SimpleNamespace(cv=threading.Condition(), want=None,
                                   anchor=lambda aid, la, lo: (asked.append(aid) or "grader", None))
        with mock.patch.object(blockworker, "_s", st):
            blockworker._read_warm(_Q(items))
        return asked, st.want

    def test_empty_first_item_skipped(self):
        asked, want = self.run_reader([(None, 0.0, 0.0, [])])
        self.assertEqual(asked, [])
        self.assertIsNone(want)

    def test_real_list_after_it(self):
        asked, want = self.run_reader([(None, 0.0, 0.0, []), (3, 40.0, -74.0, [(15, 1, 2)])])
        self.assertEqual(asked, [3])
        self.assertEqual(want, [("grader", (15, 1, 2))])

    def test_read_only_mark(self):
        st = types.SimpleNamespace(cv=threading.Condition(), want=None, anchor=lambda aid, la, lo: ("grader", None))
        with mock.patch.object(blockworker, "_s", st):
            blockworker._read_warm(_Q([(3, 40.0, -74.0, [(15, 1, 2)], True)]))
        self.assertTrue(st.warm_read_only)
        with mock.patch.object(blockworker, "_s", st):
            blockworker._read_warm(_Q([(3, 40.0, -74.0, [(15, 1, 2)])]))       # (a list without the mark: planned)
        self.assertFalse(st.warm_read_only)


class _Shared:
    def __init__(self, has=(), busy=()):
        self._has, self._busy = set(has), set(busy)

    def has(self, k):
        return k in self._has

    def busy(self, k):
        return k in self._busy


class _G:
    def __init__(self, shared, planned=()):
        self.shared, self._planned = shared, set(planned)

    def planned(self, k):
        return k in self._planned


class WarmNextTest(unittest.TestCase):
    """blockworker._warm_next: which cell a block process's warm thread takes next."""

    def test_skips_the_cells_another_process_is_planning(self):
        g = _G(_Shared(busy={"a"}), planned={"p"})
        self.assertEqual(blockworker._warm_next([(g, "p"), (g, "a"), (g, "b")], False), (g, "b"))

    def test_reads_what_is_planned_even_read_only(self):
        g = _G(_Shared(has={"b"}))
        self.assertEqual(blockworker._warm_next([(g, "a"), (g, "b")], True), (g, "b"))      # ("a" is not planned here)
        self.assertEqual(blockworker._warm_next([(g, "a"), (g, "b")], False), (g, "a"))

    def test_nothing_left(self):
        g = _G(_Shared(busy={"a"}))
        self.assertIsNone(blockworker._warm_next([(g, "a")], False))
        self.assertIsNone(blockworker._warm_next([(g, "a")], True))

    def test_without_a_plan_cache_as_before(self):
        g = _G(None)
        self.assertEqual(blockworker._warm_next([(g, "a")], True), (g, "a"))


class WarmLeftTest(unittest.TestCase):
    """The warm thread gives up a cell of the place a teleport left, and goes on with the new place's list."""

    def test_the_place_left_is_given_up(self):
        import json
        import tempfile
        import xproc
        with tempfile.TemporaryDirectory() as d:
            def left(*aids):
                with open(os.path.join(d, blockworker.ABANDONED_FILE), "w") as f:
                    json.dump(list(aids), f)
            left()
            started, done, ended = threading.Event(), threading.Event(), []

            class G:
                def __init__(self, name):
                    self.name, self.shared, self.have = name, None, False

                def planned(self, k):
                    return self.have

                def warm(self, k):
                    if self.name == "old":
                        started.set()
                        for _ in range(500):
                            try:
                                xproc.check_cancel()
                            except BaseException:
                                ended.append("old given up")
                                raise
                            time.sleep(0.01)
                    self.have = True
                    ended.append(self.name)
                    done.set()
            graders = {1: G("old"), 2: G("new")}
            st = types.SimpleNamespace(cv=threading.Condition(), want=[], anchor=lambda aid, la, lo: (graders[aid], None))
            with mock.patch.object(blockworker, "_s", st), mock.patch.object(blockworker, "_ABANDON_DIR", [d]), \
                    mock.patch.object(xproc, "_cancel_proc", [lambda: True]):    # (a job of a place left runs meanwhile)
                threading.Thread(target=blockworker._warm_loop, daemon=True).start()
                blockworker._take_warm(1, 0.0, 0.0, ["k"], [])
                self.assertTrue(started.wait(10))
                left(1)
                blockworker._take_warm(2, 0.0, 0.0, ["k"], [])
                self.assertTrue(done.wait(10))
            self.assertEqual(ended, ["old given up", "new"])


if __name__ == "__main__":
    unittest.main()
