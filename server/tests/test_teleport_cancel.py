"""A road tile or block of a place a teleport left gives up inside its cell's planning, not only before it starts
(xproc.check_cancel per road chain part, per cell of a plan set, per tunnel part): a teleport from Baltimore's Inner
Harbor kept the four road processes on its cells' plans for up to 4 minutes while the new place's road under the car
waited (tools/routeprobe.py --pre, 2026-12-21)."""
import json
import os
import sys
import tempfile
import threading
import types
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import blockworker  # noqa: E402
import grading  # noqa: E402
import pools  # noqa: E402
import roads  # noqa: E402
import xproc  # noqa: E402


class _Untouchable:
    """A stand-in that fails any use: the cancel must come before the work touches anything."""

    def __getattr__(self, name):
        raise AssertionError(f"worked on after the teleport: {name}")


class CancelTest(unittest.TestCase):
    def setUp(self):
        self.addCleanup(xproc.set_thread_cancel, None)

    def test_parts_todo_gives_up_on_a_place_left(self):
        xproc.set_thread_cancel(lambda: True)
        with self.assertRaises(pools.Abandoned):
            roads.BridgeProfiles.parts_todo(_Untouchable(), [(("w1", 0), None, 0)])

    def test_parts_todo_goes_on_while_wanted(self):
        xproc.set_thread_cancel(lambda: False)
        self.assertEqual(roads.BridgeProfiles.parts_todo(_Untouchable(), []), [])
        with self.assertRaises(AssertionError):     # (the stand-in reached: worked on)
            roads.BridgeProfiles.parts_todo(_Untouchable(), [(("w1", 0), None, 0)])

    def test_plan_set_gives_up_between_cells(self):
        pl = types.SimpleNamespace(lock=threading.Lock(), _plan_missing=lambda keys: None,
                                   _short_read=lambda keys: None)
        pl.__dict__["_plan_sets"] = {}
        calls = []

        def plans(key):
            calls.append(key)
            return []
        pl._cell_road_plans = pl._cell_plans = plans
        xproc.set_thread_cancel(lambda: len(calls) >= 1)    # (a teleport after the first cell)
        with self.assertRaises(pools.Abandoned):
            grading._Planner._plan_set(pl, [(14, 1, 1), (14, 1, 2), (14, 1, 3)], False)
        self.assertEqual(calls, [(14, 1, 1)])



class TreesBatchTest(unittest.TestCase):
    """blockworker.veg_geo_many: a trees batch of a place a teleport left gives up whole, not tile after tile: such a
    batch held all four road processes for minutes and the new place's road under the car queued behind it."""

    def setUp(self):
        self.addCleanup(xproc.set_cancel, None)
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.out = d.name
        self.calls = []
        real = blockworker.veg_geo
        self.addCleanup(setattr, blockworker, "veg_geo", real)
        blockworker.veg_geo = lambda aid, la, lo, z, gx, gy, *a: (self.calls.append((gx, gy)), ("/p", 1))[1]

    def left(self, *aids):
        with open(os.path.join(self.out, blockworker.ABANDONED_FILE), "w") as f:
            json.dump(list(aids), f)

    def test_a_place_left_gives_up_the_batch(self):
        self.left(1)
        with self.assertRaises(pools.Abandoned):
            blockworker.veg_geo_many(1, 39.0, -76.0, 16, [(1, 1), (1, 2)], self.out, "/v")
        self.assertEqual(self.calls, [])

    def test_a_place_left_midway_gives_up_the_rest(self):
        def one(aid, la, lo, z, gx, gy, *a):
            self.calls.append((gx, gy))
            self.left(1)                    # (the teleport while the first tile builds)
            return "/p", 1
        blockworker.veg_geo = one
        with self.assertRaises(pools.Abandoned):
            blockworker.veg_geo_many(1, 39.0, -76.0, 16, [(1, 1), (1, 2), (1, 3)], self.out, "/v")
        self.assertEqual(self.calls, [(1, 1)])

    def test_the_place_kept_builds_every_tile(self):
        self.left(2)                        # (another anchor left, not this one)
        got = blockworker.veg_geo_many(1, 39.0, -76.0, 16, [(1, 1), (1, 2)], self.out, "/v")
        self.assertEqual(got, [("/p", 1), ("/p", 1)])
        self.assertEqual(self.calls, [(1, 1), (1, 2)])


if __name__ == "__main__":
    unittest.main()
