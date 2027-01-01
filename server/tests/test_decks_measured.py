"""Bridge decks after the lidar: ramps measured before they were built (Houston's I-610 / I-69), joints of hidden decks
(the Fort Pitt Bridge), the two directions of one bridge and the ramp joining them (the West Seattle Bridge).
Each fix has its switch: off, the bug is back."""
import json
import os
import sys
import threading
import types
import unittest
from unittest import mock

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import roads  # noqa: E402
import roadz  # noqa: E402


def flat(p, q, step=4.0):
    p, q = np.asarray(p, float), np.asarray(q, float)
    n = int(np.hypot(*(q - p)) / step) + 1
    return np.c_[p + (q - p) * np.linspace(0.0, 1.0, n)[:, None], np.zeros(n)]


def spec(w, **k):
    return roads.Spec(width=w, kind="paved", urban=False, cls="motorway", oneway=True, **k)


class CrossedLevelTest(unittest.TestCase):
    """The flyover 1992fa60 over I-610 read 25.8 m where it crosses the mainline, itself 25.8 m there: its lidar is from
    before it was built."""

    def stale(self, hi_raw, lo_raw, hi_z=33.0, lo_z=25.0, ang=40.0, covered=None):
        u = np.array([np.cos(np.radians(ang)), np.sin(np.radians(ang))]) * 200.0
        lines = [flat((-200, 0), (200, 0)), flat(-u, u)]
        n = [len(ln) for ln in lines]
        raws = [None if r is None else np.broadcast_to(np.asarray(r, float), (k,)).copy() for r, k in zip((lo_raw, hi_raw), n)]
        cov = np.abs(lines[0][:, 0]) < 25.0 if covered is None else covered
        return roads._crossed_level(lines, raws, [np.full(n[0], lo_z), np.full(n[1], hi_z)], [3.0, 4.0],
                                    lambda i: cov if i == 0 else np.zeros(n[i], bool))

    def test_level_with_the_deck_it_crosses(self):
        self.assertEqual(self.stale(25.8, 25.8), [1])

    def test_clear_of_it(self):
        self.assertEqual(self.stale(32.0, 25.8), [])

    def test_a_built_deck_whose_top_the_lower_ones_lidar_read(self):
        # (under the upper deck the lower one's samples are the upper's top: its open samples either side tell)
        x = flat((-200, 0), (200, 0))[:, 0]
        self.assertEqual(self.stale(32.0, np.where(np.abs(x) < 20.0, 32.0, 25.8)), [])

    def test_a_lower_deck_with_no_open_samples_tells_nothing(self):
        x = flat((-200, 0), (200, 0))[:, 0]
        self.assertEqual(self.stale(32.0, 32.0, covered=np.ones(len(x), bool)), [])

    def test_a_fork_is_no_crossing(self):
        self.assertEqual(self.stale(25.8, 25.8, ang=8.0), [])

    def test_solved_level_too(self):
        self.assertEqual(self.stale(25.8, 25.8, hi_z=26.0), [])

    def test_a_solve_that_does_not_clear_another_deck_is_no_better(self):
        # the ramp 8a7f1709, solved 3.2 m over a slip road it crosses at 12 degrees by its abutment
        lines = [flat((-200, 0), (200, 0)), flat((-200, -150), (200, 150)), flat((-200, -90), (200, -10))]
        n = [len(ln) for ln in lines]
        raws = [np.full(k, 25.8) for k in n]
        cov = [np.abs(lines[0][:, 0]) < 25.0, np.zeros(n[1], bool), np.zeros(n[2], bool)]
        for z, want in ((29.8, []), (25.0, [1])):
            got = roads._crossed_level(lines, raws, [np.full(n[0], 25.0), np.full(n[1], 33.0), np.full(n[2], z)],
                                       [3.0, 4.0, 1.0], lambda i: cov[i])
            self.assertEqual(got, want, z)

    def test_unmeasured(self):
        self.assertEqual(self.stale(None, 25.8), [])
        self.assertEqual(self.stale(25.8, None), [])


class OnCrossedRoadTest(unittest.TestCase):
    """The ramp bc06d6f1 at I-610 / I-69 in Houston read 17 m where it crosses two streets, themselves at 17 m: its lidar is
    from before it was built. It also crosses a cut 7 m deep, so it does not lie on the ground all along."""

    def stale(self, raw, z=25.0, ground=None, ang=90.0, at=0.0, half_len=60.0):
        u = np.array([np.cos(np.radians(ang)), np.sin(np.radians(ang))]) * half_len
        deck = flat((-200, 0), (200, 0))
        road = flat(np.array([at, 0.0]) - u, np.array([at, 0.0]) + u)
        n = len(deck)
        return roads._on_crossed_road([deck], [None if raw is None else np.broadcast_to(np.asarray(raw, float), (n,))],
                                      [np.broadcast_to(np.asarray(z, float), (n,))], [6.5], [road],
                                      ground or (lambda xy: np.full(len(xy), 17.0)))

    def test_level_with_the_street_it_crosses(self):
        self.assertEqual(self.stale(17.2), [0])

    def test_clear_of_it(self):
        self.assertEqual(self.stale(22.5), [])

    def test_an_elevation_that_holds_the_bridge(self):
        # (its ground under the deck is the deck: the street's own either side is lower)
        self.assertEqual(self.stale(22.5, z=29.0, ground=lambda xy: np.where(np.abs(xy[:, 1]) < 10.0, 22.5, 17.0)), [])

    def test_met_by_its_end(self):
        self.assertEqual(self.stale(17.2, at=190.0), [])

    def test_a_road_along_it_or_ending_under_it(self):
        self.assertEqual(self.stale(17.2, ang=8.0), [])
        self.assertEqual(self.stale(17.2, half_len=12.0), [])

    def test_solved_level_too_or_unmeasured(self):
        self.assertEqual(self.stale(17.2, z=18.0), [])
        self.assertEqual(self.stale(None), [])
        self.assertEqual(self.stale(np.nan), [])

    def heights(self, cls, under=False, low=0.0):
        """under: another deck, read 5 m higher, over it from end to end; low: the ground this much lower."""
        deck, street = flat((-200, 0), (200, 0)), flat((0, -60), (0, 60))
        k = ("ramp", 0)
        pool = {k: (spec(13.0), deck, 0.0, 1.0)}
        # (the cut it crosses 100 m on: 7 m over the ground there)
        ground = lambda xy: np.where(np.abs(np.asarray(xy)[:, 0] - 100.0) < 15.0, 10.0, 17.0) - low
        if under:
            pool["upper", 0] = (spec(20.0), deck, 0.0, 2.0)
        bp = roads.BridgeProfiles.__new__(roads.BridgeProfiles)
        # (a frame whose heights are 5 m off the measured ones': they are compared in one frame)
        bp.frame = types.SimpleNamespace(enu_to_geodetic=lambda x, y, z: (y, x, z),
                                         geodetic_to_enu=lambda a, o, h: (o, a, np.asarray(h) - 5.0))
        bp.wet = None
        bp._gcls = {("street", "g"): cls}
        bp._ground = ground
        s = np.abs(deck[:, 0])
        solved = 17.0 + 8.0 * np.clip((200.0 - s) / 120.0, 0.0, 1.0)
        prov = types.SimpleNamespace(enabled=True, observed=lambda f, xy, half, *a, **kw: np.full(
            len(deck), 27.2 if half == 10.0 else 22.2))
        with mock.patch.object(roadz, "PROVIDER", prov):
            return bp._observed([k], pool, [deck], [solved], pins=[], streets=[street],
                                ground={("street", "g"): [street]})[0], solved

    def test_the_decks_heights(self):
        got, solved = self.heights("secondary")
        np.testing.assert_allclose(got, solved)

    def test_a_footway_tells_nothing(self):
        got, _ = self.heights("footway")
        self.assertLess(float(got[len(got) // 2]), 18.0)

    def test_wins_over_the_storey_under_a_higher_deck(self):
        """Read 5 m under the higher deck, a storey's height (_own_runs), but level with the street: the street."""
        got, solved = self.heights("secondary", under=True)
        np.testing.assert_allclose(got, solved)
        got, _ = self.heights("secondary", under=True, low=5.0)     # (5 m over it: the storey itself, as measured,
        self.assertAlmostEqual(float(got[len(got) // 2]), 17.6, places=1)   # raised to OBS_STOREY_CLEAR_M)


class SteepJointTest(unittest.TestCase):
    """A busway under Houston's I-69, mapped in parts: the 14 m one read 27 m, something over it. Left out as too steep, it
    still set its joint's height: the parts on both sides climbed 10 m to it and fell again within 50 m. The part beside
    it had read the ground, 8 m, and was left out for that."""

    def heights(self, raws, xs=(0.0, 60.0, 74.0), z=16.0):
        lines = [flat((a, 0), (b, 0), 3.5) for a, b in zip(xs, xs[1:])]
        comp = [("part%d" % i, 0) for i in range(len(lines))]
        pool = {k: (spec(7.0), ln, 0.0, 1.0) for k, ln in zip(comp, lines)}
        raw = {ln[:, :2].tobytes(): None if r is None else np.full(len(ln), r) for ln, r in zip(lines, raws)}
        bp = roads.BridgeProfiles.__new__(roads.BridgeProfiles)
        bp.frame = types.SimpleNamespace(enu_to_geodetic=lambda x, y, z: (y, x, z), geodetic_to_enu=lambda a, o, h: (o, a, h))
        bp.wet = None
        bp._ground = lambda xy: np.full(len(xy), 8.0)
        prov = types.SimpleNamespace(enabled=True, observed=lambda fr, xy, *a, **k: raw[np.asarray(xy).tobytes()])
        with mock.patch.object(roadz, "PROVIDER", prov):
            return bp._observed(comp, pool, lines, [np.full(len(ln), z) for ln in lines], pins=[])

    def test_the_part_beside_a_reading_left_out(self):
        for z in self.heights([8.5, 27.0]):
            np.testing.assert_allclose(z, 16.0)

    def test_a_reading_the_part_beside_it_shares_is_kept(self):
        # (Seattle's SR 99: both read the same at the joint, the steep one's own end is what is off)
        a, b = self.heights([24.0, 24.0])
        self.assertAlmostEqual(float(a[-1]), 24.0)
        self.assertAlmostEqual(float(b[0]), 24.0)

    def test_one_other_that_agrees_is_enough(self):
        lines = [flat((0, 0), (60, 0)), flat((60, 0), (74, 0)), flat((60, 0), (60, 80))]
        raws = [np.full(len(ln), h) for ln, h in zip(lines, (8.5, 27.0, 26.0))]
        zs, ends = [np.full(len(ln), 16.0) for ln in lines], [(0, 1), (1, 2), (1, 3)]
        self.assertEqual(roads._alone_at_joint(lines, raws, [None] + raws[1:], zs, ends), set())
        self.assertEqual(roads._alone_at_joint(lines[:2], raws[:2], [None, raws[1]], zs[:2], ends[:2]), {1})

    def test_a_neighbours_reading_that_stops_before_the_joint(self):
        # (the busway's: the last 11 m under the flyover unread)
        lines = [flat((0, 0), (60, 0)), flat((60, 0), (74, 0))]
        for last, want in ((48.0, {1}), (30.0, set())):
            raws = [np.where(lines[0][:, 0] <= last, 14.0, np.nan), np.full(len(lines[1]), 27.0)]
            zs = [np.full(len(ln), 16.0) for ln in lines]
            self.assertEqual(roads._alone_at_joint(lines, raws, [None, raws[1]], zs, [(0, 1), (1, 2)]), want)

    def test_nor_one_with_nothing_beside_it_to_tell(self):
        self.assertAlmostEqual(float(self.heights([None, 27.0])[0][-1]), 27.0)

    def test_the_measured_part_beside_it_keeps_its_own(self):
        # (it is steep with it only: the steepest goes first)
        a, b = self.heights([17.0, 27.0])
        self.assertLess(max(float(a.max()), float(b.max())), 17.01)
        self.assertAlmostEqual(float(a[len(a) // 2]), 17.0, delta=0.01)
        self.assertAlmostEqual(float(a[-1]), 17.0)

    def test_a_good_measurement_sets_its_joint(self):
        a, b = self.heights([None, 16.5])
        self.assertAlmostEqual(float(a[-1]), 16.5)
        self.assertAlmostEqual(float(b[0]), 16.5)


class OwnUnderTest(unittest.TestCase):
    """A ramp read beside the higher deck over it (Fort Pitt's east merge) keeps its own readings."""
    def setUp(self):
        self.xy = np.c_[np.arange(0., 40., 4.), np.zeros(10)]
        self.cov = np.r_[np.zeros(5, bool), np.ones(5, bool)]
        self.z = 230.0 + 0.04 * self.xy[:, 0]

    def test_continues_below_the_higher_deck(self):
        got = roads._own_under(self.z, self.cov, np.full(10, 238.0), self.xy)
        self.assertFalse(got.any())

    def test_the_higher_decks_top_stays_out(self):
        z = np.where(self.cov, 238.0, self.z)
        np.testing.assert_array_equal(roads._own_under(z, self.cov, np.full(10, 238.0), self.xy), self.cov)

    def test_near_the_higher_deck_or_unread_stays_out(self):
        for top in (np.full(10, 233.0), np.full(10, np.nan)):
            np.testing.assert_array_equal(roads._own_under(self.z, self.cov, top, self.xy), self.cov)

    def test_over_the_higher_decks_own_top_is_no_reading_of_it(self):
        self.assertFalse(roads._own_under(self.z, self.cov, self.z - 0.5, self.xy).any())
        np.testing.assert_array_equal(roads._own_under(self.z, self.cov, self.z - 0.1, self.xy), self.cov)

    def test_nothing_carried_over_a_gap(self):
        z = self.z.copy()
        z[6] = np.nan
        self.assertEqual(roads._own_under(z, self.cov, np.full(10, 238.0), self.xy).tolist(), [False] * 6 + [True] * 4)

    def test_a_deck_covered_from_end_to_end(self):
        xy = np.c_[np.arange(0., 100., 5.), np.zeros(20)]
        z, cov, top = 14.0 - 0.03 * xy[:, 0], np.ones(20, bool), np.full(20, 18.0)
        run = lambda z, top: roads._own_runs(z, cov, top, xy)
        self.assertTrue(run(z, top).all())
        self.assertFalse(run(z - 6.0, top).any(), "the street under both")
        self.assertFalse(run(np.full(20, 17.5), top).any(), "the higher deck's girders or top")
        self.assertFalse(run(z, np.full(20, np.nan)).any())
        self.assertFalse(run(z + 2.0 * (np.arange(20) % 4 == 0), top).any(), "no smooth run of 30 m")
        z[12:] = np.nan
        self.assertEqual(run(z, top).tolist(), [True] * 12 + [False] * 8)

    def test_a_storey_keeps_its_headroom_over_a_street(self):
        xy = np.c_[np.arange(0., 200., 5.), np.zeros(40)]
        street = np.array([[50., 3.], [80., 3.]])
        at = lambda h, y=0.0: roads._over_streets(xy, np.full(40, 5.0), 5.0, [street + [0.0, y]], lambda p: np.full(len(p), h))
        got = at(0.0)
        self.assertAlmostEqual(float(got[12]), 5.6)
        self.assertLessEqual(float(np.abs(np.diff(got)).max()), 5.0 * roads.OBS_STOREY_GRADE + 1e-9)
        self.assertEqual((got[0], got[-1]), (5.0, 5.0))
        for same in (at(-2.0), at(4.0), at(0.0, 6.0)):      # (room enough; a ground model holding a deck; beside it)
            np.testing.assert_array_equal(same, np.full(40, 5.0))

    def test_tops_over(self):
        sp = lambda w: type("S", (), {"width": w})()
        ln = np.array([[0., 2.], [40., 2.]])
        pool = {"a": (sp(8.), self.xy, 0., 1.0), "b": (sp(12.), ln, 0., 2.0), "c": (sp(12.), ln, 0., 3.0)}
        zs = {"b": np.array([238., 242.]), "c": np.array([250., 250.])}
        got = roads._tops_over(self.xy, 4., 1.0, "a", pool, zs.get)
        np.testing.assert_allclose(got, 238. + self.xy[:, 0] / 10)
        ln5 = np.c_[np.arange(0., 121., 10.), np.full(13, 2.)]
        for n, known in ((4, True), (7, False)):            # (a gap of 50 m in its readings, one of 80 m)
            z = 238. + ln5[:, 0] / 10
            z[2:2 + n] = np.nan
            pool["b"], zs["b"] = (sp(12.), ln5, 0., 2.0), z
            got = roads._tops_over(self.xy, 4., 1.0, "a", pool, zs.get)
            self.assertEqual(bool(np.isfinite(got).all()), known)
            np.testing.assert_allclose(got[:2], 238. + self.xy[:2, 0] / 10)
        zs["c"] = None
        self.assertTrue(np.isnan(roads._tops_over(self.xy, 4., 1.0, "a", pool, zs.get)).all())


class TieOrderTest(unittest.TestCase):
    """Fort Pitt's forks and merges: a ramp and the road beside it one surface where their slabs overlap."""
    X = np.arange(0.0, 201.0, 4.0)

    def tie(self, lines, zs, specs, on=True, measured=None):
        with mock.patch.object(roads, "TIE_ORDER_ON", on):
            return roads._tie_beside(lines, zs, specs, measured)

    def lip(self, on):
        """The worst step between the ramp and its road where they overlap; the ramp first in the map's order, the road
        itself held at a wider one's height."""
        x, over = self.X, 0.08 * self.X < 11.0
        lines = [np.c_[x, -0.08 * x, 0 * x], np.c_[x, 0 * x, 0 * x], np.c_[x - 200.0, 0 * x, 0 * x]]
        zs = self.tie(lines, [10.0 - 0.05 * x, 10.0 - 0.05 * x, np.full(len(x), 10.0)],
                      [spec(8.0, link=True), spec(14.0), spec(18.0)], on)
        return float(np.abs(zs[0] - zs[1])[over].max())

    def test_the_road_first_then_its_ramp(self):
        self.assertLess(self.lip(True), 0.02)
        self.assertGreater(self.lip(False), 0.3, "the bug")

    def under(self, on, road_from=0.0):
        """A ramp merging with its road under another deck whose line runs nearer the ramp's."""
        x = self.X
        ramp, road, upper = np.c_[x, -0.08 * x, 0 * x], np.c_[x + road_from, 0 * x, 0 * x], np.c_[x, -0.06 * x, 0 * x]
        own = 10.0 - 0.03 * x
        zs = self.tie([ramp, road, upper], [own, np.full(len(x), 10.0), np.full(len(x), 17.0)],
                      [spec(8.0, link=True), spec(14.0), spec(14.0)], on)
        return zs[0], own

    def test_a_deck_over_the_fork_is_not_its_road(self):
        over = self.X < 85.0      # (then eased to its own end)
        np.testing.assert_allclose(self.under(True)[0][over], 10.0, atol=1e-6)
        z, own = self.under(False)
        np.testing.assert_allclose(z, own, err_msg="the bug: held at none")

    def test_nor_is_the_road_it_goes_on_from(self):
        z, own = self.under(True, road_from=-200.0)
        np.testing.assert_allclose(z, own)

    def test_a_branch_ends_at_the_height_of_the_road_it_goes_on_as(self):
        """The Downtown Connector's ramp in Atlanta (96c82503): its far end, within the wide deck's half width, went on as a
        road of its own 0.7 m higher."""
        x = np.arange(0.0, 41.0, 4.0)
        lines = [np.c_[x, 8.0 + 0.2 * x, 0 * x], np.c_[np.arange(-8.0, 81.0, 4.0), np.zeros(23), np.zeros(23)]]
        zs, specs = [10.0 + 0.0225 * x, np.full(23, 10.0)], [spec(13.0), spec(32.0)]
        road = np.array([[40.0, 16.0], [90.0, 26.0]])
        self.assertLess(roads._tie_beside(lines, zs, specs, [True, True])[0][-1], 10.1, "the bug: at the deck's height")
        got = roads._tie_beside(lines, zs, specs, [True, True], [road])[0]
        self.assertAlmostEqual(float(got[-1]), 10.9, places=6)
        self.assertLess(float(np.abs(np.diff(got)).max() / 4.0), 0.065, "no step on the way to it")
        self.assertLess(abs(float(got[0]) - 10.0), 0.02, "one surface at the fork")
        with mock.patch.object(roads, "TIE_ROADS_ON", False):
            self.assertLess(roads._tie_beside(lines, zs, specs, [True, True], [road])[0][-1], 10.1)

    def test_a_joint_moves_as_one(self):
        """A ramp held at the road beside its joint takes the part it goes on from along (Fort Pitt's 34c20325, 0.6 m)."""
        x = self.X
        lines = [np.c_[x, 3.0 + 0.08 * x, 0 * x], np.c_[x - 200.0, 3.0 + 0 * x, 0 * x], np.c_[2 * x - 200.0, 0 * x, 0 * x]]
        zs = self.tie(lines, [np.full(len(x), 9.4), np.full(len(x), 9.4), np.full(len(x), 10.0)],
                      [spec(8.0, link=True), spec(14.0), spec(14.0)], measured=[True] * 3)
        self.assertAlmostEqual(zs[0][0], 10.0)
        self.assertAlmostEqual(zs[1][-1], 10.0)
        self.assertAlmostEqual(zs[1][0], 9.4, msg="its other end as it was")
        self.assertLess(np.abs(np.diff(zs[1])).max(), 0.2, "eased")

    def alike(self, on, measured=(True, True)):
        """Two alike carriageways merging at x = 200, one solved 0.5 m lower before it."""
        x = self.X
        a = np.c_[x, np.zeros(len(x)), 0 * x]
        b = np.c_[x[25:], -0.12 * (200.0 - x[25:]), 0 * x[25:]]
        za, zb = np.full(len(x), 10.0), 10.0 - np.minimum(0.5, 0.02 * (200.0 - x[25:]))
        out = self.tie([b, a], [zb, za], [spec(14.0), spec(14.0)], on, measured)
        over = x[25:] > 124.0      # (its other end eased to its own height)
        return float(np.abs(out[0] - 10.0)[over].max()), out[1]

    def test_two_alike_merging_are_one_surface(self):
        lip, main = self.alike(True)
        self.assertLess(lip, 0.02)
        np.testing.assert_allclose(main, 10.0, err_msg="the longer one as it was")
        self.assertGreater(self.alike(False)[0], 0.4, "the bug")
        self.assertGreater(self.alike(True, (False, False))[0], 0.4, "neither measured: as solved")

    def test_alike_end_to_end_is_no_merge(self):
        x = self.X
        zs = self.tie([np.c_[x, 0 * x, 0 * x], np.c_[x + 200.0, 0 * x, 0 * x]], [np.full(len(x), 10.0), 10.0 - 0.04 * x],
                      [spec(14.0), spec(14.0)], measured=[True, True])
        np.testing.assert_allclose(zs[1], 10.0 - 0.04 * x, err_msg="going on from the other: its own slope")

    def test_a_measured_ramp_further_off_its_road(self):
        x = self.X
        lines = [np.c_[x, -0.05 * x, 0 * x], np.c_[x, 0 * x, 0 * x]]
        own = np.where(x < 4.0, 10.0, 8.6)
        got = roads._tie_beside(lines, [own, np.full(len(x), 10.0)], [spec(8.0, link=True), spec(14.0)], [True, True])[0]
        np.testing.assert_allclose(got[x < 120.0], 10.0, err_msg="one surface where the slabs overlap")


class LiftEasedTest(unittest.TestCase):
    """What the merge lifts a measured deck by comes gently (the Downtown Connector's 1120f045 in Atlanta)."""
    X = np.arange(0.0, 81.0, 4.0)

    def lifted(self, deg):
        line, was = np.c_[self.X, 0 * self.X, 0 * self.X], np.full(len(self.X), 10.0)
        lift = 0.6 * np.clip(np.minimum(self.X, self.X[-1] - self.X) / 8.0, 0.0, 1.0)
        if deg["b"] > 1:
            lift = 0.6 * np.clip(self.X / 8.0, 0.0, 1.0)
        zs = [was + lift]
        return was + lift, roads._lift_eased([line], [was], zs, [0], [("a", "b")], deg)[0]

    def test_gently_from_both_roads(self):
        had, got = self.lifted({"a": 1, "b": 1})
        grade = lambda z: float(np.abs(np.diff(np.r_[10.0, z, 10.0], 2)).max()) / 16.0
        self.assertAlmostEqual(float(got[0]), 10.0, places=6)
        self.assertAlmostEqual(float(got[-1]), 10.0, places=6)
        self.assertLess(grade(got), 0.4 * grade(had))
        self.assertGreater(float(got.max()), 10.45, "still lifted beside the ramp")

    def test_a_joint_keeps_its_height(self):
        _, got = self.lifted({"a": 1, "b": 2})
        self.assertAlmostEqual(float(got[-1]), 10.6, places=2)

    def test_no_step_beside_a_deck_touching_it(self):
        had, eased = self.lifted({"a": 1, "b": 1})
        line = np.c_[self.X, 0 * self.X, 0 * self.X]
        lines, was = [line, line + [0.0, 9.0, 0.0]], [np.full(len(self.X), 10.0), had]
        go = lambda gap: roads._lift_eased([line, line + [0.0, gap, 0.0]], was, [had, had], [0], [("a", "b"), ("c", "d")],
                                           {"a": 1, "b": 1, "c": 1, "d": 1}, [10.0, 10.0])[0]
        np.testing.assert_array_equal(go(9.0), had)
        np.testing.assert_array_equal(go(20.0), eased)

    def test_no_room_taken_from_a_street_under_it(self):
        had, eased = self.lifted({"a": 1, "b": 1})
        line, street = np.c_[self.X, 0 * self.X, 0 * self.X], np.array([[12.0, -30.0], [12.0, 30.0]])
        go = lambda z: roads._lift_eased([line], [np.full(len(self.X), 10.0)], [had], [0], [("a", "b")], {"a": 1, "b": 1},
                                         [10.0], [street], lambda q: np.full(len(q), z))[0]
        np.testing.assert_array_equal(go(5.0), had)
        np.testing.assert_array_equal(go(1.0), eased, err_msg="room enough")

    def test_a_deck_that_was_not_lifted_stays(self):
        z = 10.0 + 0.3 * np.sin(self.X / 9.0)
        line = np.c_[self.X, 0 * self.X, 0 * self.X]
        got = roads._lift_eased([line], [z], [z + 0.02], [0], [("a", "b")], {"a": 1, "b": 1})[0]
        np.testing.assert_array_equal(got, z + 0.02)


class ZakimTest(unittest.TestCase):
    """I-93's connector by the Zakim Bridge, a recorded chain with its lidar (fixtures/zakim_deck_chain.md): a ramp that
    runs down past the end of a deck of a lower layer took that deck's joint down with it, and every lane fell 3-20 m."""

    @classmethod
    def setUpClass(cls):
        with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures", "zakim_deck_chain.json"),
                  encoding="utf-8") as f:
            cls.parts = json.load(f)["parts"]
        arr = lambda v: np.array([np.nan if q is None else q for q in v], float)
        cls.lines = [np.c_[p["x"], p["y"], np.zeros(len(p["x"]))] for p in cls.parts]
        cls.solved = [arr(p["z"]) for p in cls.parts]
        cls.ground = [arr(p["ground"]) for p in cls.parts]
        cls.raw = [None if p["raw"] is None else arr(p["raw"]) for p in cls.parts]

    def heights(self):
        comp = [(p["id"], p["piece"]) for p in self.parts]
        pool = {k: (roads.Spec(width=p["width"], kind="paved", urban=False, cls=p["cls"], oneway=True, link=p["link"]),
                    ln, 0.0, p["level"]) for k, p, ln in zip(comp, self.parts, self.lines)}
        key = lambda xy: np.asarray(xy, float)[:, :2].tobytes()
        raw = {key(ln): r for ln, r in zip(self.lines, self.raw)}
        ground = {key(ln): g for ln, g in zip(self.lines, self.ground)}
        bp = roads.BridgeProfiles.__new__(roads.BridgeProfiles)
        # (the recording is in one flat frame already)
        bp.frame = types.SimpleNamespace(enu_to_geodetic=lambda x, y, z: (y, x, z), geodetic_to_enu=lambda a, o, h: (o, a, h))
        bp.depth = {k: p["depth"] for k, p in zip(comp, self.parts) if p["depth"] is not None}
        bp._obs_tl = threading.local()
        bp._obs_tl.measured = set()
        bp._ground = lambda xy: ground[key(xy)]
        prov = types.SimpleNamespace(enabled=True, observed=lambda fr, xy, half, level=1, name="":
                                     None if raw[key(xy)] is None else raw[key(xy)].copy())
        with mock.patch.object(roadz, "PROVIDER", prov):
            zs = bp._observed(comp, pool, self.lines, [z.copy() for z in self.solved], pins=[])
        return roads._tie_beside(self.lines, zs, [pool[k][0] for k in comp], [k in bp._obs_tl.measured for k in comp])

    def test_the_connectors_lanes(self):
        zs = self.heights()
        tops = {}
        for p, ln, z, r in zip(self.parts, self.lines, zs, self.raw):
            if p["id"] not in ("35030946", "4814251e", "7e8abe22", "f7308b54", "1ff96c2e"):
                continue
            self.assertTrue(np.isfinite(z).all())
            near = np.hypot(ln[:, 0], ln[:, 1]) < 150.0
            s = np.r_[0.0, np.cumsum(np.hypot(*np.diff(ln[:, :2], axis=0).T))]
            at = np.arange(0.0, s[-1], 4.0)
            if len(at) > 1:
                self.assertLess(float(np.abs(np.diff(np.interp(at, s, z))).max() / 4.0), 0.16, "%s: a drop" % p["id"])
            if near.any():
                tops[p["id"]] = float(z[near].min())
            for e in (0, -1):           # (one height at each joint: no step between two parts)
                for q, lq, zq in zip(self.parts, self.lines, zs):
                    for f in (0, -1):
                        if q is not p and np.hypot(*(lq[f, :2] - ln[e, :2])) < 0.3:
                            self.assertLess(abs(float(zq[f] - z[e])), 0.2, (p["id"], q["id"]))
        self.assertGreater(tops["35030946"], 15.0, "the deck stays up at the joint: %s" % tops)
        self.assertGreater(tops["4814251e"], 11.0, tops)


class HiddenJointTest(unittest.TestCase):
    """The Fort Pitt Bridge's lower deck forks under the upper one: solved 9.9 m under it, the lidar put the upper 6.2 m
    lower, and the joint of the lower parts stayed, 3 m under it: both slabs trimmed away."""

    def run_cap(self, on=True, pins=None, upper_to=600.0):
        lines = [flat((0, 0), (300, 0)), flat((300, 0), (600, 0)), flat((-100, 0), (upper_to, 0))]
        zs = [np.full(len(lines[0]), 243.3), np.full(len(lines[1]), 243.3), None]
        # (4 m over the joint, clear of the lower deck's far ends)
        zs[2] = 246.3 + np.maximum(0.0, np.abs(lines[2][:, 0] - 300.0) - 60.0) * 0.06
        comp = [("a", 0), ("b", 0), ("up", 0)]
        pool = {k: (types.SimpleNamespace(width=14.0), ln, 0.0, lv) for k, ln, lv in zip(comp, lines, (2.0, 2.0, 3.0))}
        with mock.patch.object(roads, "OBS_STACK_JOINTS_ON", on):
            return lines, zs, roads._cap_hidden_under(lines, zs, comp, pool, 8.0, pins=pins)

    def test_the_joint_goes_down_with_its_decks(self):
        lines, zs, out = self.run_cap()
        self.assertAlmostEqual(float(out[0][-1]), float(out[1][0]), places=6, msg="one height at the joint")
        self.assertLessEqual(float(out[0][-1]), 246.3 - roads.OBS_STACK_GAP_M + 1e-6, "out of the trim")
        self.assertEqual((float(out[0][0]), float(out[1][-1])), (243.3, 243.3), "the far ends stay")
        for ln, z in zip(lines[:2], out):
            self.assertLessEqual(float(np.abs(np.diff(z) / np.diff(ln[:, 0])).max()), roads.DECK_GRADE + 1e-6)
        np.testing.assert_array_equal(out[2], zs[2])

    def test_a_deck_kept_as_measured_goes_down_to_the_trim_only(self):
        lines = [flat((0, 0), (600, 0)), flat((300, -100), (300, 100))]
        zs = [np.full(len(lines[0]), 243.3), np.full(len(lines[1]), 247.3)]
        comp = [("a", 0), ("up", 0)]
        pool = {k: (types.SimpleNamespace(width=14.0), ln, 0.0, lv) for k, ln, lv in zip(comp, lines, (2.0, 3.0))}
        low = [float(roads._cap_hidden_under(lines, zs, comp, pool, 8.0, measured=m)[0].min()) for m in ((), {0})]
        self.assertAlmostEqual(low[0], 247.3 - 8.0, places=3)
        self.assertAlmostEqual(low[1], 247.3 - roads.OBS_STACK_GAP_M, places=3)

    def test_off_the_bug(self):
        _l, _z, out = self.run_cap(on=False)
        self.assertEqual(float(out[0][-1]), 243.3)

    def test_a_joint_a_ground_road_goes_on_from_stays(self):
        _l, _z, out = self.run_cap(pins=np.array([[300.0, 0.0]]))
        self.assertEqual((float(out[0][-1]), float(out[1][0])), (243.3, 243.3))

    def test_a_ramp_down_through_its_height_moves_no_joint(self):
        # (the Zakim Bridge's: a ramp of a higher layer, clear over the joint, runs down past the lower deck to the ground)
        lines = [flat((0, 0), (300, 0)), flat((300, 0), (600, 0)), flat((0, 0), (600, 0))]
        zs = [np.full(len(lines[0]), 243.3), np.full(len(lines[1]), 243.3),
              np.interp(lines[2][:, 0], (100., 280.), (230., 252.))]
        comp = [("a", 0), ("b", 0), ("up", 0)]
        pool = {k: (types.SimpleNamespace(width=14.0), ln, 0.0, lv) for k, ln, lv in zip(comp, lines, (2.0, 2.0, 3.0))}
        out = roads._cap_hidden_under(lines, zs, comp, pool, 8.0)
        self.assertEqual((float(out[0][-1]), float(out[1][0])), (243.3, 243.3))
        self.assertLess(float(np.abs(np.diff(out[1])).max()), 1e-6)


class OppositeTrimTest(unittest.TestCase):
    """The West Seattle Bridge's two directions, 10 m apart and 18 m wide, at nearly one height: each slab whole, 8 m into
    the other's lanes."""

    def cut(self, dz=0.1, tdir=(1, -1), on=True, gap=10.0):
        import roadmesh
        x = np.arange(0.0, 101.0, 4.0)
        rb = []
        for n, (y, z, d) in enumerate(((0.0, 40.0, tdir[0]), (gap, 40.0 + dz, tdir[1]))):
            c = {"m": "x", "w": 18.0, "tl": 10.0, "p": 20, "deck": True, "fixed": True, "fid": f"d{n}", "tdir": d,
                 "n": np.c_[x, np.full(len(x), y), np.full(len(x), z)].tolist()}
            rb.append((roadmesh.ribbons([c])[0], c))
        with mock.patch.object(roadmesh, "TRIM_OPPOSITE_ON", on):
            got = roadmesh.trim_overlaps(rb)
        return [(min(r[0][5, 1], r[1][5, 1]), max(r[0][5, 1], r[1][5, 1])) for r, _c in got]

    def test_each_direction_ends_at_the_line_between_them(self):
        for dz in (0.0, 0.1, 0.29):
            a, b = self.cut(dz)
            np.testing.assert_allclose(a, (-9.0, 5.0), atol=1e-6)     # (its outer edge where it was)
            np.testing.assert_allclose(b, (5.0, 19.0), atol=1e-6)

    def test_off_the_bug(self):
        a, b = self.cut(on=False)
        self.assertGreater(a[1] - b[0], 7.9)

    def test_one_way_decks_side_by_side_as_before(self):
        # (a merge's two decks, one surface: never cut under TRIM_DZ apart)
        self.assertEqual(self.cut(tdir=(1, 1)), self.cut(tdir=(1, 1), on=False))
        self.assertEqual(self.cut(tdir=(0, 0)), self.cut(tdir=(0, 0), on=False))

    def test_apart_in_height_or_plan_as_before(self):
        for k in ({"dz": 1.0}, {"dz": 8.0}, {"gap": 20.0}, {"gap": 16.0}):   # (16: the barrier's own overlap)
            self.assertEqual(self.cut(**k), self.cut(on=False, **k))

    def test_cut_and_median_barrier_do_not_add_up(self):
        # (Richmond's I-95: rows cut to the seam whose nearest edge, 2.4 m in, pulls the slab in for the barrier too:
        # a hole along the seam, the lane falling 8.8 m)
        import roadmesh
        x = np.arange(0.0, 101.0, 4.0)
        rb = []
        for n, (y, d) in enumerate(((0.0, 1), (15.4, -1))):         # (overlapping 2.6 m: cut 1.3 m each)
            c = {"m": "x", "w": 18.0, "tl": 10.0, "p": 20, "deck": True, "fixed": True, "fid": f"d{n}", "tdir": d,
                 "n": np.c_[x, np.full(len(x), y), np.full(len(x), 40.0)].tolist()}
            rb.append((roadmesh.ribbons([c])[0], c))
        r, c = roadmesh.trim_overlaps(rb)[0]
        k = len(r[0])
        self.assertAlmostEqual(float(r[0][k // 2, 1]), 7.7)
        g, no, yes = np.full(k, 2.4), np.zeros(k, bool), np.ones(k, bool)
        el = roadmesh._slab_edges(r, c, (g, np.zeros(k), yes, no, yes, no))[1]
        np.testing.assert_allclose(el[:, 1], 7.7, atol=1e-6)


class GoreShoulderTest(unittest.TestCase):
    """Houston's 1992fa60 comes down beside I-610, its 13.1 m deck over the mainline's shoulder: its own lanes were cut away."""

    def edges(self, sh, flip=False, y=-11.6, z=17.4):
        import roadmesh
        d = {"m": "x", "w": 13.1, "tl": 10.0, "p": 20, "deck": True, "fixed": True, "fid": "a", "dd": 1.45,
             "n": [[0.0, 0.0, 20.0], [50.0, 0.0, 20.0]]}
        n = [[-10.0, y, z], [60.0, y, z]]
        g = {"m": "x", "w": 17.9, "tl": 11.0, "p": 10, "n": n[::-1] if flip else n, **({"sh": sh} if sh else {})}
        r = roadmesh._gore_clamp([(roadmesh.ribbons([d])[0], d)], [], [g])[0][0]
        k = len(r[0]) // 2
        return round(float(max(r[0][k, 1], r[1][k, 1])), 2), round(float(min(r[0][k, 1], r[1][k, 1])), 2)

    def test_kept_off_the_lanes_not_the_shoulder(self):
        self.assertEqual(self.edges(None), (6.55, -2.15))           # (the whole carriageway, as before)
        self.assertEqual(self.edges([4.0, 1.0]), (6.55, -6.15))     # (the deck on its left, the 4 m shoulder's side)
        self.assertEqual(self.edges([1.0, 4.0]), (6.55, -3.15))
        self.assertEqual(self.edges([1.0, 4.0], flip=True), (6.55, -6.15))

    def test_whole_where_a_car_fits_under_it(self):
        self.assertEqual(self.edges(None, z=16.9), (6.55, -6.55))
        self.assertEqual(self.edges(None, z=17.0), (6.55, -2.15))
        self.assertEqual(self.edges(None, z=22.6), (6.55, -2.15))       # (a road over the deck: as before)

    def test_the_tag(self):
        s = spec(17.9, lanes=3)
        l, r = roads.shoulder_tag(s)["sh"]
        self.assertGreater(r, l)
        self.assertEqual(roads.shoulder_tag(s._replace(cls="residential")), {})


class TrimClearTest(unittest.TestCase):
    """A 6 m bridge slanting over Houston's ramp 8a7f1709: the ramp's side was cut away under it though a car fits."""

    def widths(self, dz, dd=1.45):
        import roadmesh
        rb = []
        for f, w, n, d in (("low", 13.0, [[0.0, 0.0, 20.0], [80.0, 0.0, 20.0]], 1.45),
                           ("up", 6.0, [[0.0, 7.0, 20.0 + dz], [80.0, 3.0, 20.0 + dz]], dd)):
            c = {"m": "x", "w": w, "tl": 10.0, "p": 20, "deck": True, "fixed": True, "fid": f, "dd": d, "n": n}
            rb.append((roadmesh.ribbons([c])[0], c))
        return [round(float(np.hypot(*(r[0] - r[1]).T).min()), 1) for r, _c in roadmesh.trim_overlaps(rb)]

    def test_both_whole_where_a_car_fits_under(self):
        self.assertEqual(self.widths(3.3), [13.0, 6.0])
        self.assertLess(self.widths(3.3, dd=2.2)[0], 12.0)      # (the higher one's own depth counts)
        self.assertLess(self.widths(2.0)[0], 12.0)
        self.assertLess(self.widths(-2.9)[0], 12.0)
        self.assertEqual(self.widths(-3.3, dd=2.2), [13.0, 6.0])


class PortalDeckHeightTest(unittest.TestCase):
    """The Fort Pitt Bridge's upper deck, measured level at 248.4 m to its tunnel, came down to the hill's 242.3 m."""

    def height(self, fn):
        import roads

        class Prov:
            def observed(self, frame, xy, half, level, name=""):
                return fn(np.hypot(xy[:, 0], xy[:, 1]))
        ring = np.array([[-80.0138, 40.4375], [-80.0128, 40.4375]])
        return roads.portal_deck_height(Prov(), -80.0138, 40.4375, ring, 7.0)

    def test_measured_end(self):
        self.assertAlmostEqual(self.height(lambda d: 248.4 - 0.02 * d), 248.4, places=2)

    def test_no_reading(self):
        self.assertIsNone(self.height(lambda d: None))
        self.assertIsNone(self.height(lambda d: np.where(d < 10.0, np.nan, 248.0)))     # (hidden at the portal)
        self.assertIsNone(self.height(lambda d: np.where(d < 5.0, 254.0, 248.0)))       # (the portal's own roof)

    def test_bore_holds_over_the_hollow(self):
        import roads
        s = np.arange(0.0, 81.0, 4.0)
        g = np.where(s < 9, 243.0, 255.0)
        got = roads.portal_hold(s, g, 0, 248.4)
        self.assertEqual(got[:4].tolist(), [248.4, 248.4, 248.4, 255.0])
        self.assertEqual(roads.portal_hold(s, g[::-1], 1, 248.4)[-4:].tolist(), [255.0, 248.4, 248.4, 248.4])
        low = roads.portal_hold(s, np.full(len(s), 243.0), 0, 248.4)
        self.assertEqual(int((low == 248.4).sum()), 6)          # (20 m at most)

    def test_ground_held_at_the_end_only(self):
        import roads
        st = roads.BridgeProfiles.__new__(roads.BridgeProfiles)
        st._portal_deck_z = lambda q: 248.4 if abs(q[0]) < 1e-6 else None
        g = st._portal_ground(lambda xy: np.full(len(xy), 242.3), [np.array([[0.0, 0.0], [50.0, 0.0]])])
        self.assertEqual(g(np.array([[0.0, 0.0], [4.0, 0.0], [50.0, 0.0]])).tolist(), [248.4, 242.3, 242.3])


class OverheadCapTest(unittest.TestCase):
    """Roanoke's US 220 fork: its arms raised onto the bridge over a freeway pass under I-581 25 m on."""

    def test_cap(self):
        import grading
        s = np.array([0.0, 10.0, 20.0, 26.0, 32.0, 50.0])
        z = np.full(6, 288.0)
        a = grading.overhead_cap(s, z, np.array([5.0, 4.5, 4.0, 3.5, 3.0, 2.0]), [(26.0, 288.5, 6.0)])
        np.testing.assert_allclose(a, [2.1, 1.3, 0.5, 0.5, 0.5, 0.5], atol=1e-9)
        # (a road already over the limit is not lowered)
        self.assertEqual(grading.overhead_cap(s, z + 2, np.ones(6), [(26.0, 288.5, 6.0)])[3], 0.0)


def _deck(fid, w, n, **kw):
    return {"m": "x", "w": w, "tl": 10.0, "p": 20, "deck": True, "fixed": True, "fid": fid, "dd": 1.45, "n": n, **kw}


class ParapetDropTest(unittest.TestCase):
    """West Seattle Bridge: 1.2 m from the westbound deck down to the ramp beside it, no parapet between."""

    def sides(self, dz):
        import roadmesh
        a = _deck("a", 13.0, [[x, 0.0, 30.0] for x in range(0, 101, 10)])
        b = _deck("b", 8.0, [[x, 10.6, 30.0 - dz] for x in range(0, 101, 10)])
        runs = roadmesh.parapet_runs([a, b])
        return sorted((r["deck"], round(float(r["edge"][0][1]))) for r in runs)

    def test_only_the_higher_deck_and_only_over_a_drop(self):
        self.assertEqual(self.sides(0.0), [(0, -7), (1, 15)])
        self.assertEqual(self.sides(0.4), [(0, -7), (1, 15)])
        got = self.sides(1.2)
        self.assertEqual(len(got), 3)
        self.assertEqual([d for d, _y in got].count(0), 2)
        self.assertEqual([d for d, _y in self.sides(-1.2)].count(1), 2)


class DeckStopTest(unittest.TestCase):
    """A bridge that stops over 11 m of water."""

    class Spec:
        width = 3.0

    def stops(self, *decks, ground=-11.0):
        import roads
        ds = [(str(i), self.Spec, np.asarray(p, np.float64), 0.0) for i, p in enumerate(decks)]
        return roads.deck_stops(ds, (-50, -50, 150, 150), lambda xy: np.where(xy[:, 0] < 5, 8.5, ground))

    def test_ends(self):
        self.assertEqual(self.stops([[0, 0, 9], [40, 0, 9]]), {(0, -1)})
        self.assertEqual(self.stops([[0, 0, 9], [40, 0, 9]], [[40, 0, 9], [200, 0, 9]]), set())
        self.assertEqual(self.stops([[0, 0, 9], [40, 0, 9]], [[42, -90, 9], [42, 190, 9]]), set())    # (at its side)
        self.assertEqual(self.stops([[0, 0, 9], [40, 0, 9]], ground=7.0), set())

    def test_barrier_across_the_end(self):
        import roadmesh
        run = [r for r in roadmesh.parapet_runs([_deck("a", 3.0, [[0, 0, 9], [20, 0, 9], [40, 0, 9]], stop=[False, True])])
               if abs(r["edge"][0][0] - r["edge"][1][0]) < 1e-6]
        self.assertEqual(len(run), 1)
        self.assertAlmostEqual(float(run[0]["edge"][0][0]), 40.0)
        self.assertGreater(float(run[0]["v"][1]), 3.0)
        self.assertGreater(float(run[0]["out"][0][0]), 0.99)


class LedToTheOldRoadTest(unittest.TestCase):
    """_led_to_old: the ramps of a flyover the lidar saw before it was built (Chicago, 41.8745, -87.6465)."""

    def led(self, seen_to, old_end, stale=(1,)):
        x = np.arange(0.0, 161.0, 4.0)
        ramp, fly = np.c_[x, 0.0 * x], np.c_[x + 160.0, 0.0 * x]
        raw = np.where(x <= seen_to, 183.0, np.nan)
        raw[-1] = old_end                                   # (the joint's own sample: the old road's)
        obs = np.interp(x, x[np.isfinite(raw)], raw[np.isfinite(raw)])
        return roads._led_to_old(set(stale), [ramp, fly], [raw, np.full(len(x), 176.6)], [obs, None],
                                 [np.linspace(184.0, 187.7, len(x)), np.full(len(x), 188.0)], [(0, 1), (1, 2)])

    def test_unseen_up_to_a_new_flyover_is_no_measurement(self):
        self.assertEqual(self.led(120.0, 176.6), [0])

    def test_seen_to_the_joint_it_is_one(self):
        self.assertEqual(self.led(156.0, 176.6), [])

    def test_near_the_solve_it_is_one(self):
        self.assertEqual(self.led(120.0, 186.0), [])

    def test_only_beside_a_part_from_before_it_was_built(self):
        self.assertEqual(self.led(120.0, 176.6, stale=()), [])


class MeasuredUnderTest(unittest.TestCase):
    """_crossed_level: a deck of a higher level measured well under the one it crosses, near an end of it too."""

    def stale(self, at, over, solved=188.0):
        x = np.arange(0.0, 133.0, 4.0)
        up, low = np.c_[x, 0.0 * x], np.c_[0.0 * x + 24.0, x - at]
        return roads._crossed_level([up, low], [np.full(len(x), 183.0 + over), np.full(len(x), 183.0)],
                                    [np.full(len(x), solved), np.full(len(x), 183.0)], [2.0, 1.0],
                                    lambda j: np.zeros(len(x), bool))

    def test_under_it(self):
        self.assertEqual(self.stale(60.0, -6.0), [0])
        self.assertEqual(self.stale(19.0, -6.0), [0])

    def test_level_by_an_end_is_a_fork(self):
        self.assertEqual(self.stale(19.0, 0.2), [])
        self.assertEqual(self.stale(60.0, 0.2), [0])

    def test_over_it_or_no_better_solved(self):
        self.assertEqual(self.stale(60.0, 5.5), [])
        self.assertEqual(self.stale(60.0, -6.0, solved=184.0), [])


if __name__ == "__main__":
    unittest.main()
