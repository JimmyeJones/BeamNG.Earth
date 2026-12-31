"""roads.GeoTracker way_next (bug 327): tiles waiting for their plans do not keep the next one on the car's way from
being asked for."""
import os
import sys
import unittest
from types import SimpleNamespace as NS
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import numpy as np

import earthd
import geodesy
import geotiles
import roads
import test_needfirst


class Places(test_needfirst.TrackerTest):
    """The same tracker with its four places taken."""
    for _n in dir(test_needfirst.TrackerTest):
        if _n.startswith("test"):
            locals()[_n] = None         # (its own tests run there)
    del _n

    def next_ones(self, n):
        return [k for k in sorted(self.tr.car) if k not in self.first][:n]

    def test_none_while_the_places_move_on(self):
        self.tr.way_next = self.next_ones(3)
        self.pose(dt=roads.SLOW_S - 5.0)
        self.assertEqual(len(self.tr.building), roads.BUILD_PER_POSE)

    def test_the_next_on_the_way_starts_beside_waiting_ones(self):
        way = self.tr.way_next = self.next_ones(4)
        self.pose(dt=roads.SLOW_S + 1.0)
        self.assertEqual([k for k in way if k in self.loop.jobs], way[:roads.WAY_EXTRA])
        for _ in range(5):
            self.pose()
        self.assertEqual(len(self.tr.building), roads.BUILD_PER_POSE + roads.WAY_EXTRA, "bounded")

    def test_as_many_as_wait(self):
        self.land(*self.first[:3])
        self.pose()                     # (three fresh ones in their places)
        way = self.tr.way_next = [k for k in sorted(self.tr.car) if k not in self.loop.jobs and k not in self.tr.sent][:3]
        self.loop.now_s = self.tr.started[self.first[3]] + roads.SLOW_S - 0.5
        for k in self.tr.building - {self.first[3]}:
            self.tr.started[k] = self.loop.now_s
        self.pose()
        self.assertEqual([k for k in way if k in self.loop.jobs], way[:1])

    def test_at_speed_the_next_ones_are_asked_for_at_once(self):
        """Bug 79: the four places counted the tiles waiting in the queue."""
        speed = roads.FAST_MS + 15.0
        for _ in range(4):
            self.pose(dt=0.5, vel=(speed, 0.0))
        self.assertEqual(len(self.tr.building), roads.BUILD_PER_POSE + roads.WAY_EXTRA)
        self.assertEqual(len(self.loop.jobs), len(set(self.loop.jobs)))

    def test_a_held_bridge_still_starts(self):
        self.tr.way_next = self.next_ones(2)
        self.pose(dt=roads.SLOW_S + 1.0)
        bridges = [k for k in sorted(self.tr.car) if k not in self.loop.jobs][:roads.DECK_EXTRA]
        self.tr.deck_first = bridges
        self.pose()
        for k in bridges:
            self.assertIn(k, self.loop.jobs)

    def test_they_take_no_place(self):
        self.tr.way_next = self.next_ones(2)
        self.pose(dt=roads.SLOW_S + 1.0)
        self.tr.way_next = []
        self.land(*self.first)
        self.pose()
        self.assertEqual(len(self.tr.building), roads.BUILD_PER_POSE + roads.WAY_EXTRA)


class Way(unittest.TestCase):
    def conn(self, route, vel=(0.0, 0.0)):
        c = object.__new__(earthd.Connection)
        c.s = NS(anchors={1: NS(frame=geodesy.EnuFrame(39.27, -76.65))})
        c.focus, c.vel = (0.0, 0.0), vel
        c.route_xy = lambda aid: route
        return c

    def test_along_the_route_from_the_car_standing_too(self):
        got = self.conn(np.array([(0.0, 0.0), (5000.0, 0.0)])).way_tiles(1, None)
        fr = geodesy.EnuFrame(39.27, -76.65)
        la, lo, _ = fr.enu_to_geodetic(np.array([0.0, earthd.WAY_TILES_M]), np.array([0.0, 0.0]), 0.0)
        gx, gy = geotiles.tile_of(la, lo)
        self.assertEqual((got[0], got[-1]), ((gx[0], gy[0]), (gx[1], gy[1])))
        self.assertEqual(len(got), gx[1] - gx[0] + 1)

    def test_without_a_route(self):
        self.assertEqual(self.conn(None).way_tiles(1, None), [])
        self.assertGreater(len(self.conn(None, (40.0, 0.0)).way_tiles(1, None)), 2)


if __name__ == "__main__":
    unittest.main()
