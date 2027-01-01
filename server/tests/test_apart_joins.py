"""Dry tunnels that merge underground in one network with an underwater bore solved on its own (subsea._apart): their
floors at one height where they run into each other, as with that bore left out (tubejoins.lowered)."""
import sys
import unittest
from pathlib import Path
from unittest import mock

import numpy as np

sys.path[:0] = [str(Path(__file__).resolve().parents[1]), str(Path(__file__).resolve().parent)]
import roads  # noqa: E402
import subsea  # noqa: E402
import tubejoins  # noqa: E402

A, B, W = ("a", 0), ("b", 0), ("w", 0)


class ApartJoinsTest(unittest.TestCase):
    def step(self, answer):
        """m between the floors of two dry tunnels where they share their lanes (x = 40), subsea answering so."""
        from test_roads import FRAME, features
        spec = roads.road_specs(features([[(0, 0), (50, 0)]], ["motorway"]))[0]
        x = np.arange(-200.0, 201.0, 10.0)
        pool = {A: (spec, np.c_[x, np.zeros(len(x))], None, -1, len(x)),
                B: (spec, np.c_[x, np.where(x < 0, 0.15 * x, 0.0) - 2.0], None, -1, len(x)),
                W: (spec, np.c_[x, np.full(len(x), 60.0)], None, -1, len(x))}

        def ground(la, lo):
            e, n, _ = FRAME.geodetic_to_enu(np.asarray(la), np.asarray(lo), np.zeros(np.shape(la)))
            return 10.0 + np.where(np.abs(e) < 180.0, 40.0, 0.0) + np.where((n < -20.0) & (e < 0), 4.0, 0.0)
        tp = roads.TunnelProfiles(FRAME, lambda key: None, ground)
        tp.water = lambda la, lo: (np.zeros(np.shape(la)), np.full(np.shape(la), np.nan))
        tp._mark_drowned = lambda comp, pool: tp._drowned.update({tp._part_id(k): True for k in comp})
        with mock.patch.object(subsea, "profiles", lambda *a: answer):
            z = dict(zip([A, B, W], tp._solve([A, B, W], pool, {})))
        return abs(float(z[A][x == 40.0][0] - z[B][x == 40.0][0]))

    @unittest.skipUnless(tubejoins.ON, "BNE_TUBE_JOINS=off")
    def test_dry_tunnels_beside_a_bore_solved_alone(self):
        self.assertLess(self.step(subsea.LEFT_OUT), 0.1)
        wet = {W: np.full(41, -20.0)}
        member = {A: False, B: False, W: True}
        self.assertLess(self.step((subsea.Floors(wet, (), True), member)), 0.1)

    def joint(self, wet_y):
        """The floors of two dry tunnels at their joint (x = 0) under flat ground at 10 m, an underwater network solved
        as a whole beside them, its line at y = wet_y (from their joint on where that is 0)."""
        from test_roads import FRAME, features
        spec = roads.road_specs(features([[(0, 0), (50, 0)]], ["motorway"]))[0]
        x = np.arange(-400.0, 401.0, 10.0)
        west, east = x[x <= 0], x[x >= 0]
        pool = {A: (spec, np.c_[west, np.zeros(len(west))], None, -1, len(west)),
                B: (spec, np.c_[east, np.zeros(len(east))], None, -1, len(east)),
                W: (spec, np.c_[east, wet_y + 0.2 * east], None, -1, len(east))}
        tp = roads.TunnelProfiles(FRAME, lambda key: None, lambda la, lo: np.full(np.shape(la), 10.0))
        tp.water = lambda la, lo: (np.zeros(np.shape(la)), np.full(np.shape(la), np.nan))
        tp._mark_drowned = lambda comp, pool: tp._drowned.update({tp._part_id(k): True for k in comp})
        answer = (subsea.Floors({W: np.full(len(east), -20.0)}), {A: False, B: False, W: True})
        with mock.patch.object(subsea, "profiles", lambda *a: answer):
            z = dict(zip([A, B, W], tp._solve([A, B, W], pool, {})))
        return float(z[A][-1]), float(z[B][0])

    def test_a_dry_network_beside_an_underwater_one_keeps_its_joints(self):
        """Washington's I-395: the southbound tunnel's joints came up to the street beside the underwater one."""
        a, b = self.joint(60.0)
        self.assertAlmostEqual(a, b, delta=0.05)
        self.assertLess(a, 10.0 - roads.BURY_NEED_M + 0.5)

    def test_networks_without(self):
        line = lambda *p: (None, np.array(p, np.float64))  # noqa: E731
        pool = {A: line((0, 0), (10, 0)), B: line((10.5, 0), (20, 0)), W: line((20, 1), (30, 0)),
                ("d", 0): line((0, 50), (10, 50))}
        self.assertEqual(roads._networks_without([A, B, ("d", 0)], {W: None}, pool), [("d", 0)])

    def buried(self, streets):
        """subsea._buried for a tunnel under flat ground at 5 m in the open for 110 m from s = 200, deep elsewhere."""
        s = np.arange(0.0, 601.0, 5.0)
        c = dict(xy=np.c_[s, np.zeros(len(s))], s=s, ground=np.full(len(s), 5.0), wet=np.zeros(len(s), bool))
        z = np.where((s >= 200) & (s <= 310), 3.0, -5.0)
        ends = {subsea.node(c["xy"][0]): [(0, 0)], subsea.node(c["xy"][-1]): [(0, -1)]}
        return s, subsea._buried([z], [c], [0], ends, {(0, 0): 5.0, (0, -1): 5.0}, [0], [z.copy()],
                                 [np.full(len(s), 0.2)], lambda c: np.ones(len(s), bool), streets)

    def test_a_street_over_a_short_open_stretch_buries_it(self):
        """Constitution Avenue over I-395's northbound tunnel: 110 m in the open at the street's height."""
        street = {("st", "g"): [np.array([(250.0, -50.0), (250.0, 50.0)])]}
        s, got = self.buried(street)
        on = (s >= 200) & (s <= 310)
        np.testing.assert_allclose(got[0][0][on], 5.0 - roads.BURY_NEED_M)
        np.testing.assert_allclose(got[3][0][on], 5.0 - roads.BURY_OPEN_M)
        self.assertFalse(np.isfinite(got[3][0][~on]).any())
        for other in (None, {("st", "g"): [np.array([(100.0, -50.0), (100.0, 50.0)])]},        # none there
                      {("st", "g"): [np.array([(200.0, 12.0), (310.0, 12.0)])]}):              # beside it
            self.assertIsNone(self.buried(other)[1])

    def test_a_buried_parts_ramp_leaves_its_box_room(self):
        """The part up from a buried joint: its hull had 5 m over it under flat ground, its box 6 m high."""
        s = np.arange(0.0, 451.0, 5.0)
        gc = np.where(s < 250, 4.0, 10.0)
        g = gc.copy()
        g[0], g[-1] = -2.5, 3.5
        sides = (gc.copy(), gc.copy())
        least = lambda nb: float((gc - roads.tunnel_sections(  # noqa: E731
            s, g, cover_g=gc, sides=sides, portals=(False, True), net_buried=nb)[0])[:50].min())
        self.assertLess(least(False), 5.0)
        self.assertGreaterEqual(least(True), roads.BURY_OPEN_M)

    def test_a_full_tube_only_where_it_fits(self):
        s = np.arange(0.0, 401.0, 5.0)
        full = np.full(len(s), 2)
        tight = np.where(s < 200, 6.5, 11.0)
        self.assertEqual(set(roads._full_where_it_fits(s, tight, full)), {1})
        self.assertEqual(set(roads._full_where_it_fits(s, np.where(s < 5, 5.6, 9.0), full)), {2})      # its mouth
        self.assertEqual(set(roads._full_where_it_fits(s, np.where(s < 200, 6.5, 30.0), full)), {2})    # under a hill
        self.assertEqual(set(roads._full_where_it_fits(s, tight, full * 0)), {0})


if __name__ == "__main__":
    unittest.main()
