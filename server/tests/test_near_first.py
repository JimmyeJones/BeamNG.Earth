"""What a car needs next is made before what is far (earthd.NEAR_FIRST): a teleport's loading boost that went on for a
whole drive (its end is not taken while a player waits) kept all ten far-tile processes at work while the car stood
for its roads (Baltimore, 2026-12-28)."""
import os
import sys
import time
import types
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import earthd  # noqa: E402
import pools  # noqa: E402


def server(boost=True, **conn):
    c = types.SimpleNamespace(**conn)
    return types.SimpleNamespace(far_max=10, far_drive=3, boost_on=boost, connections=[c],
                                 road_pool=types.SimpleNamespace(workers=4))


class FarTiles(unittest.TestCase):
    limit = staticmethod(earthd.Server.far_limit)

    def test_a_boost_that_never_ended_does_not_feed_the_far_field(self):
        self.assertEqual(self.limit(server(catchup=False, wait_now=-1, vel=(30.0, 0.0))), earthd.FAR_DRIVE)
        self.assertEqual(self.limit(server(catchup=False, wait_now=2, vel=(0.0, 0.0))), earthd.FAR_WAIT_N)
        self.assertEqual(self.limit(server(catchup=False, wait_now=1, vel=(30.0, 0.0))), earthd.FAR_WAIT_N)

    def test_all_of_it_when_nobody_waits_or_drives(self):
        self.assertEqual(self.limit(server(wait_now=-1, vel=(0.0, 0.0))), 10)

    def test_the_landing_and_the_map_as_before(self):
        on_its_way = dict(arrive_seq=4, _prep_running={4}, wait_now=2)
        self.assertEqual(self.limit(server(**on_its_way)), 10)
        self.assertEqual(self.limit(server(map_open=True, wait_now=2)), 10)

    def test_the_switch(self):
        with mock.patch.object(earthd, "NEAR_FIRST", False):
            self.assertEqual(self.limit(server(wait_now=2, vel=(30.0, 0.0))), 10)


class Trees(unittest.TestCase):
    def test_one_road_process_while_a_car_waits(self):
        self.assertEqual(earthd.Server.low_roads(server(wait_now=2)), 1)
        self.assertEqual(earthd.Server.low_roads(server(wait_now=-1, vel=(30.0, 0.0))), 3)
        self.assertIsNone(earthd.Server.low_roads(server(wait_now=-1)))


class FarBuildings(unittest.TestCase):
    def pool(self, **kw):
        with mock.patch.object(pools.RespawningPool, "_THREAD", False), \
                mock.patch.object(pools, "ProcessPoolExecutor", lambda *a, **k: types.SimpleNamespace(
                    _max_workers=1, shutdown=lambda **k: None)):
            p = pools.RespawningPool("far building", 1, **kw)
        self.addCleanup(lambda: setattr(p, "_state", pools.SHUT))
        return p

    def test_its_queue_stays_where_a_hold_reaches_it(self):
        p = self.pool(over_limit_gate=True, paced=True)
        now = time.monotonic()
        for i in range(2):
            self.assertTrue(p._open(now))
            p._hand(now)
        self.assertFalse(p._open(now), "one more than its process at once")

    def test_held_it_goes_on_slowly_and_the_hold_ends_by_itself(self):
        p = self.pool(over_limit_gate=True, paced=True)
        p.hold_for(5.0, 2.0)
        now = time.monotonic()
        self.assertTrue(p._open(now))
        token = p._hand(now)
        self.assertFalse(p._open(now + 3.0), "one at a time")
        with pools._L:
            p._unhand(token)
        self.assertFalse(p._open(now + 1.0), "not before the gap")
        self.assertTrue(p._open(now + 2.5), "never stopped for good")
        self.assertTrue(p._open(now + 6.0))

    def test_other_pools_as_before(self):
        p = self.pool(over_limit_gate=True)
        now = time.monotonic()
        for i in range(50):
            self.assertTrue(p._open(now))
            p._hand(now)


class Wait(unittest.TestCase):
    def test_a_waiting_car_holds_the_far_buildings(self):
        for step, arriving, held in ((1, False, 1), (2, True, 0), (-1, False, 0)):
            calls = []
            s = types.SimpleNamespace(boost_on=True, connections=[], lend=lambda *a: None, boost_full=True,
                                      far_bld_pool=types.SimpleNamespace(hold_for=lambda *a: calls.append(a)),
                                      road_pool=None)
            c = types.SimpleNamespace(s=s, catchup=False, wait_now=-1)
            with mock.patch.object(earthd.Connection, "wait_step", lambda *a: (step, "")), \
                    mock.patch.object(earthd.Connection, "arriving", lambda *a: arriving), \
                    mock.patch.object(earthd.Connection, "lend_steps", lambda *a: [None] * 3):
                earthd.Connection.catch_up(c, 20.0)
            self.assertEqual(len(calls), held, (step, arriving))


if __name__ == "__main__":
    unittest.main()
