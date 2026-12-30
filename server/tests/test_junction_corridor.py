"""A side road joining a wide road keeps that road's height across its carriageway and shoulder."""
import os
import sys
import unittest
from unittest import mock

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import grading  # noqa: E402
import roads  # noqa: E402

TRUNK = roads.Spec(13.2, "paved", False, "trunk", False)
TRACK = roads.Spec(3.5, "paved", False, "track", False)
STREET = roads.Spec(3.5, "paved", False, "residential", False)


def main_road(z=lambda x: 10.0 + 0 * x, step=4.0):
    x = np.arange(-200, 201, step)
    return grading.Plan(np.stack([x, 0 * x], 1), z(x), 8, road_half=6.6)           # a trunk, 13.2 m wide


def side_road(y, z=11.8, x=50.0, abut=(False, False)):
    y = np.asarray(y, np.float64)
    return grading.Plan(np.stack([0 * y + x, y], 1), z + 0 * y, 2, abut=abut, road_half=1.75)   # the field above it


class JunctionCorridorTest(unittest.TestCase):
    Y = [0.7, 4.14, 7.44, 20.0, 40.0, 80.0]          # a track's vertices: two inside the main road's corridor

    def test_the_side_road_holds_the_main_height_across_the_main_road(self):
        for reverse in (False, True):
            main, side = main_road(), side_road(self.Y)
            if reverse:
                side = grading.Plan(side.xy[::-1].copy(), side.z[::-1].copy(), 2, road_half=1.75)
            grading.snap_junctions([main, side], [TRUNK, TRACK])
            d = np.abs(side.xy[:, 1])
            inside = d <= 6.6 + 1.0                                   # carriageway and shoulder
            self.assertTrue(inside.sum() >= 2)
            np.testing.assert_allclose(side.z[inside], 10.0, atol=0.01, err_msg=f"reverse={reverse}")
            self.assertAlmostEqual(float(side.z[d.argmax()]), 11.8, places=2, msg="its own height again far out")
            np.testing.assert_allclose(main.z, 10.0)                  # the main road keeps its profile

    def test_back_to_its_own_profile_without_a_dip_or_a_steep_ramp(self):
        main, side = main_road(), side_road(np.arange(0.0, 120.0, 2.0), 15.0)        # 5 m above the main road
        grading.snap_junctions([main, side], [TRUNK, TRACK])
        dz = np.diff(side.z) / 2.0
        self.assertTrue(np.all(dz >= -1e-9), "rising from the main road to the field")
        self.assertLessEqual(float(dz.max()), grading.JUNCTION_HOLD_GRADE + 1e-9)

    def test_a_street_down_a_hill_meets_the_junction_on_a_vertical_curve(self):
        """An 8 % street held 0.2 m under its own height at the road it joins: level across that road, then back up on a
        curve bending no tighter than JUNCTION_HOLD_R_M, not a 12 % ramp straight off the level hold (a 17 m kink; at a
        T in Shockoe Bottom, Richmond, a 13 % street held 0.35 m low bent ~35 m in radius: a 0.2 m sag, 2026-12-20).
        Catching up from level it is at most JUNCTION_HOLD_CATCH steeper than the ramp; a second call changes nothing.
        Streets alone (JUNCTION_HOLD_R_CLASSES): a track keeps the ramp."""
        def run(spec, reverse=False):
            y = np.arange(0.0, 120.0, 2.0)
            main = main_road(lambda x: 10.0 + 0 * x)
            side = grading.Plan(np.stack([0 * y + 50.0, y], 1), 10.2 + 0.08 * y, 2, road_half=1.75)
            if reverse:
                side = grading.Plan(side.xy[::-1].copy(), side.z[::-1].copy(), 2, road_half=1.75)
            grading.snap_junctions([main, side], [TRUNK, spec])
            return main, side

        for reverse in (False, True):
            y = np.arange(0.0, 120.0, 2.0)
            main, side = run(STREET, reverse)
            order = np.argsort(side.xy[:, 1])
            z = side.z[order]
            k = np.abs(np.diff(z, 2)) / 4.0                                  # 1 / radius at each vertex (2 m apart)
            self.assertLessEqual(float(k.max()), 1.0 / grading.JUNCTION_HOLD_R_M + 1e-6,
                                 f"reverse={reverse}: bends at {1 / max(float(k.max()), 1e-9):.0f} m")
            inside = side.xy[order, 1] <= 6.6 + 1.0
            np.testing.assert_allclose(z[inside], 10.0, atol=0.01, err_msg="still level across the main road")
            self.assertAlmostEqual(float(z[-1]), 10.2 + 0.08 * 118.0, places=6, msg="its own profile far out")
            self.assertLessEqual(float(np.diff(z).max()) / 2.0,
                                 grading.JUNCTION_HOLD_GRADE + grading.JUNCTION_HOLD_CATCH + 1e-9)
            first = side.z.copy()
            grading.snap_junctions([main, side], [TRUNK, STREET])
            np.testing.assert_allclose(side.z, first, atol=1e-9, err_msg="a second call")
        _main, track = run(TRACK)
        k = np.abs(np.diff(track.z, 2)) / 4.0
        self.assertGreater(float(k.max()), 0.05, "a track: the 12 % ramp straight off the level, as before")

    def test_a_fast_road_keeps_some_of_its_slope_across_the_road_it_joins(self):
        """A 5 % secondary road held dead level across a wide road went back to its slope at 12 %: a lip 0.46 m high that
        threw the car at 60 mph (Tanyard Road, bug 64). It may tilt by JUNCTION_HOLD_TILT there; a slip road, which
        lies long beside the road it leaves, and a street may not."""
        y = np.arange(0.0, 160.0, 4.0)

        def run(cls, link=False, tilt=grading.JUNCTION_HOLD_TILT, twice=False, reverse=False):
            main = main_road()
            side = grading.Plan(np.stack([0 * y + 50.0, y], 1), 10.02 - 0.05 * y, 4, road_half=3.5)
            if reverse:
                side = grading.Plan(side.xy[::-1].copy(), side.z[::-1].copy(), 4, road_half=3.5)
            specs = [TRUNK, roads.Spec(7.0, "paved", False, cls, False, link=link)]
            with mock.patch.object(grading, "JUNCTION_HOLD_TILT", tilt):
                for _ in range(1 + twice):
                    grading.snap_junctions([main, side], specs)
            np.testing.assert_allclose(main.z, 10.0)
            return side.z[::-1] if reverse else side.z

        def bend(z):
            return float(np.abs(np.diff(z, 2)).max())
        level, z = run("secondary", tilt=0.0), run("secondary")
        self.assertAlmostEqual(float(level[2]), 10.0, places=6)
        self.assertGreater(bend(level), 0.25)
        self.assertLess(bend(z), 0.6 * bend(level))
        self.assertAlmostEqual(float(z[0]), 10.0, places=6, msg="the end meets the road")
        self.assertAlmostEqual(float(z[2]), 10.0 - 8.0 * grading.JUNCTION_HOLD_TILT, places=6)
        self.assertTrue((np.abs(z - (10.02 - 0.05 * y)) <= np.abs(level - (10.02 - 0.05 * y)) + 1e-9).all())
        np.testing.assert_allclose(run("secondary", reverse=True), z, atol=1e-9)
        np.testing.assert_allclose(run("secondary", twice=True), z, atol=1e-9, err_msg="a second call")
        for cls, link in (("residential", False), ("secondary", True)):
            np.testing.assert_array_equal(run(cls, link), run(cls, link, tilt=0.0))

    def test_an_end_that_rides_no_rougher_level_stays_level(self):
        """_tilt_holds: the tilt is for a smoother ride (kept level where it is no rougher so: Lynn Garden Drive)."""
        y = np.arange(0.0, 160.0, 4.0)
        main = main_road()
        side = grading.Plan(np.stack([0 * y + 50.0, y], 1), 10.02 - 0.05 * y, 4, road_half=3.5)
        with mock.patch.object(grading, "_ride", return_value=1.0):
            grading.snap_junctions([main, side], [TRUNK, roads.Spec(7.0, "paved", False, "secondary", False)])
        np.testing.assert_allclose(side.z[:3], 10.0)

    def test_a_second_call_changes_nothing(self):
        main, side = main_road(), side_road(self.Y)
        grading.snap_junctions([main, side], [TRUNK, TRACK])
        first = side.z.copy()
        grading.snap_junctions([main, side], [TRUNK, TRACK])
        np.testing.assert_allclose(side.z, first, atol=1e-9)

    def test_a_link_leaving_at_a_shallow_angle_follows_the_main_road_up_a_grade(self):
        """Held at the main road's height at the nearest point of it, not at its height at the end: a link at 5 degrees
        stays beside the road for 100 m (6 m off on a 6 % grade when held flat)."""
        grade, a = 0.06, np.radians(5.0)
        main = main_road(lambda x: 10.0 + grade * x)
        s = np.arange(0.0, 200.0, 2.0)
        xy = np.stack([s * np.cos(a), -s * np.sin(a)], 1)
        link = grading.Plan(xy, 10.0 + grade * xy[:, 0], 4, road_half=3.5)
        grading.snap_junctions([main, link], [TRUNK, roads.Spec(7.0, "paved", False, "trunk_link", False)])
        np.testing.assert_allclose(link.z, 10.0 + grade * xy[:, 0], atol=0.02)

    def test_an_abutment_a_ramp_and_a_short_road_are_left_to_the_snap(self):
        """Where the snap leaves an end (a bridge abutment, a gap over JUNCTION_MAX_M: a ramp to an overpass) or the road
        is too short for a corridor, the result is the snap's own."""
        y = [0.0, 2.0, 4.0, 6.0, 8.0, 10.0]
        cases = {"abutment": dict(z=11.8, abut=(True, False), y=y), "overpass ramp (8 m up)": dict(z=18.0, y=y),
                 "short road": dict(z=11.8, y=[0.0, 3.0, 6.0, 9.0])}
        for name, kw in cases.items():
            main, side = main_road(), side_road(kw["y"], kw["z"], abut=kw.get("abut", (False, False)))
            grading.snap_junctions([main, side], [TRUNK, TRACK])
            main0, side0 = main_road(), side_road(kw["y"], kw["z"], abut=kw.get("abut", (False, False)))
            with mock.patch.object(grading, "_hold_junction_corridors", return_value=False):
                grading.snap_junctions([main0, side0], [TRUNK, TRACK])
            np.testing.assert_allclose(side.z, side0.z, atol=1e-9, err_msg=name)


class TrimmedBankTest(unittest.TestCase):
    """A side road trimmed at its mouth (merge_plan_set) has its bank and widen cut with its line: left as long as the
    untrimmed line, every later plan in the pack read shifted bank values (2026-11-11)."""

    def plans(self, reverse=False):
        main = main_road()
        y = np.array([0.0, 3.0, 5.0, 8.0, 20.0, 40.0])
        side = side_road(y, 10.0)
        side.bank = np.array([0.01, 0.02, 0.03, 0.04, 0.05, 0.06])
        grading.set_widen(side, np.array([0.5, 0.4, 0.3, 0.2, 0.1, 0.0]))
        if reverse:
            q = grading.Plan(side.xy[::-1].copy(), side.z[::-1].copy(), 2, road_half=1.75)
            q.bank = side.bank[::-1].copy()
            grading.set_widen(q, side.widen[::-1].copy())
            side = q
        far = side_road(np.arange(0.0, 30.0, 5.0) + 100.0, 12.0, x=150.0)
        far.bank = np.full(len(far.xy), 0.5)
        main.rank, side.rank, far.rank = grading.grade_rank(TRUNK), grading.grade_rank(TRACK), grading.grade_rank(TRACK)
        main.rid, side.rid, far.rid = 1, 2, 3
        return [main, side, far]

    def test_bank_and_widen_follow_the_trimmed_line(self):
        for reverse in (False, True):
            ps = self.plans(reverse)
            n0 = len(ps[1].xy)
            pack = grading.merge_plan_set(ps)
            side = ps[1]
            self.assertLess(len(side.xy), n0, "the side road's mouth trimmed")
            self.assertEqual(len(side.bank), len(side.xy))
            self.assertEqual(len(side.widen), len(side.xy))
            ys = side.xy[:, 1]
            # (the bank / widen at each vertex where the untrimmed line had it there, interpolated at the new end)
            np.testing.assert_allclose(side.bank, np.interp(ys, [0, 3, 5, 8, 20, 40], [.01, .02, .03, .04, .05, .06]),
                                       atol=1e-12, err_msg=f"reverse={reverse}")
            np.testing.assert_allclose(side.widen, np.interp(ys, [0, 3, 5, 8, 20, 40], [.5, .4, .3, .2, .1, 0]),
                                       atol=1e-12)
            pad = side.half + float(np.max(side.widen)) + grading.T_MAX
            self.assertAlmostEqual(side.bbox[1], float(ys.min()) - pad)
            # the plan after it reads its own bank in the pack
            far = pack.rid == 3
            self.assertTrue(far.any())
            np.testing.assert_allclose(pack.ba[far], 0.5)
            np.testing.assert_allclose(pack.bb[far], 0.5)


if __name__ == "__main__":
    unittest.main()

class LinkYieldTest(unittest.TestCase):
    """A slip road gives way to the street it ends at (grading.LINK_YIELD_ON)."""
    STREET = roads.Spec(10.0, "paved", False, "primary", False)
    RAMP = roads.Spec(14.0, "paved", False, "motorway", False, link=True)

    def setUp(self):
        on = mock.patch.object(grading, "LINK_YIELD_ON", True)
        on.start()
        self.addCleanup(on.stop)

    def street(self):
        """One street mapped in two parts that meet at x = 0, falling 3 % all along."""
        x = np.arange(0.0, 61.0, 4.0)
        return [grading.Plan(np.stack([s, 0 * s], 1), 100.0 - 0.03 * s, 6.0, road_half=5.0) for s in (x - 60.0, x)]

    def ramp(self, y):
        return grading.Plan(np.stack([0 * y, y], 1), 100.4 + 0 * y, 8.0, road_half=7.0)

    def test_a_street_keeps_its_profile_where_a_ramp_ends(self):
        for y in (np.arange(0.0, 81.0, 4.0), np.arange(80.0, -1.0, -4.0)):
            a, b = self.street()
            ramp = self.ramp(y)
            za, zb = a.z.copy(), b.z.copy()
            grading.snap_junctions([a, b, ramp], [self.STREET, self.STREET, self.RAMP])
            np.testing.assert_allclose(a.z, za, atol=1e-9)
            np.testing.assert_allclose(b.z, zb, atol=1e-9)
            self.assertAlmostEqual(float(ramp.z[np.abs(y).argmin()]), 100.0, places=2, msg="the ramp meets the street")

    def test_off_the_street_is_bent_to_the_ramp_as_before(self):
        with mock.patch.object(grading, "LINK_YIELD_ON", False):
            a, b = self.street()
            zb = b.z.copy()
            grading.snap_junctions([a, b, self.ramp(np.arange(0.0, 81.0, 4.0))], [self.STREET, self.STREET, self.RAMP])
            self.assertGreater(float(np.abs(b.z - zb).max()), 0.3)

    def test_a_street_ending_on_a_ramp_still_meets_it(self):
        s = np.arange(7.0, 80.0, 4.0)
        side = grading.Plan(np.stack([s, 0 * s + 40.0], 1), 101.0 + 0 * s, 6.0, road_half=5.0)
        ramp = self.ramp(np.arange(0.0, 81.0, 4.0))
        grading.snap_junctions([ramp, side], [self.RAMP, self.STREET])
        self.assertAlmostEqual(float(side.z[0]), 100.4, places=2)
        np.testing.assert_allclose(ramp.z, 100.4)

    def test_a_ramp_still_meets_its_motorway(self):
        main, ramp = main_road(), self.ramp(np.arange(0.0, 81.0, 4.0))
        grading.snap_junctions([main, ramp], [roads.Spec(13.2, "paved", False, "motorway", False), self.RAMP])
        np.testing.assert_allclose(main.z, 10.0)

    def test_the_street_keeps_its_ground_under_the_ramps_wide_end(self):
        """The driven ground: the ramp's flat cross section does not cut into the sloping street."""
        a, b = self.street()
        ramp = self.ramp(np.arange(0.0, 81.0, 4.0))
        specs = [self.STREET, self.STREET, self.RAMP]
        for i, (p, sp) in enumerate(zip((a, b, ramp), specs)):
            p.rank, p.rid = grading.grade_rank(sp), i + 1
        grading.snap_junctions([a, b, ramp], specs)
        self.assertEqual(ramp.rank, grading.grade_rank(self.STREET) - 1)
        x = np.arange(-40.0, 41.0, 1.0)
        got = grading.grade_points(x, 0 * x, 100.0 - 0.03 * x, [a, b, ramp])
        np.testing.assert_allclose(got, 100.0 - 0.03 * x, atol=0.05)

    def test_the_pieces_of_one_ramp_share_the_lowest_rank(self):
        """A ramp in two pieces: the one that touches no street does not stand over the one that does."""
        a, b = self.street()
        near, far = self.ramp(np.arange(0.0, 41.0, 4.0)), self.ramp(np.arange(40.0, 121.0, 4.0))
        beside, apart = (grading.Plan(far.xy + [dx, dy], far.z, 8.0, road_half=7.0) for dx, dy in ((9.0, 5.0), (0.0, 500.0)))
        rank = grading.junction_ranks([a, b, near, far, apart, beside], [self.STREET] * 2 + [self.RAMP] * 4)
        self.assertEqual(rank[2], grading.road_rank(self.STREET) - 1)
        self.assertEqual(rank[3], rank[2])
        self.assertEqual(rank[5], rank[2], "nor the ramp beside it")
        self.assertEqual(rank[4], grading.road_rank(self.RAMP) - 1, "a ramp apart keeps its own")

    def test_the_plans_are_keyed_by_the_switch(self):
        import plancache
        on = plancache.plans_format()
        with mock.patch.object(grading, "LINK_YIELD_ON", False):
            self.assertNotEqual(on, plancache.plans_format())


class WeldContinuationsTest(unittest.TestCase):
    """Pieces of one road meet at one height (grading.weld_continuations): no dip across a junction."""

    def test_the_lower_piece_rises_to_its_neighbour_at_the_joint(self):
        a = grading.Plan(np.array([[-20.0, 0.0], [0.0, 0.0]]), np.full(2, 100.0), 4.0, road_half=3.5)
        b = grading.Plan(np.array([[0.0, 0.0], [20.0, 0.0]]), np.full(2, 100.2), 4.0, road_half=3.5)
        ps = [("a", a), ("b", b)]
        grading.weld_continuations(ps, [roads.Spec(6.0, "paved", False, "residential"),
                                        roads.Spec(6.0, "paved", False, "residential")])
        a, b = [p for _f, p in ps]
        self.assertAlmostEqual(float(a.z[-1]), 100.2, places=6)
        self.assertAlmostEqual(float(b.z[0]), 100.2, places=6)
        self.assertAlmostEqual(float(a.z[0]), 100.0, places=6, msg="the far end keeps its profile")
        self.assertAlmostEqual(float(b.z[-1]), 100.2, places=6)

    def test_different_classes_are_not_welded(self):
        a = grading.Plan(np.array([[-20.0, 0.0], [0.0, 0.0]]), np.full(2, 100.0), 4.0, road_half=3.5)
        b = grading.Plan(np.array([[0.0, 0.0], [20.0, 0.0]]), np.full(2, 100.2), 4.0, road_half=3.5)
        ps = [("a", a), ("b", b)]
        grading.weld_continuations(ps, [roads.Spec(10.0, "paved", False, "primary"),
                                        roads.Spec(6.0, "paved", False, "residential")])
        self.assertAlmostEqual(float(ps[0][1].z[-1]), 100.0, places=6)
        self.assertAlmostEqual(float(ps[1][1].z[0]), 100.2, places=6)

    def test_a_plan_set_is_welded_in_place(self):
        a = grading.Plan(np.array([[-20.0, 0.0], [0.0, 0.0]]), np.full(2, 100.0), 4.0, road_half=3.5)
        b = grading.Plan(np.array([[0.0, 0.0], [20.0, 0.0]]), np.full(2, 100.2), 4.0, road_half=3.5)
        a.rank = b.rank = 114
        plans = [a, b]
        grading.weld_continuations(plans)
        self.assertAlmostEqual(float(plans[0].z[-1]), 100.2, places=6)
        self.assertAlmostEqual(float(plans[1].z[0]), 100.2, places=6)


class CrossingHoldTest(unittest.TestCase):
    """A street running through a higher road's crossing (grading._hold_crossings), and a street's end on a street of
    its own rank, hold the crossed road's height across its carriageway, eased back to the street's own grade."""
    SECONDARY = roads.Spec(8.0, "paved", False, "secondary", False)

    def _street(self, z0=10.05, grade=0.01, axis=0):
        s = np.arange(-120.0, 121.0, 3.7)
        xy = np.stack([s, 0 * s], 1) if axis == 0 else np.stack([0 * s + 0.3, s], 1)
        return grading.Plan(xy, z0 + grade * s, 3.0, road_half=2.0)

    def test_a_crossing_street_is_level_across_the_road_and_eased_back(self):
        y = np.arange(-150.0, 151.0, 4.0)
        road = grading.Plan(np.stack([0 * y + 0.4, y], 1), 10.0 + 0 * y, 6.0, road_half=4.0)
        street = self._street()
        for on in (False, True):
            st = self._street()
            with mock.patch.object(grading, "CROSS_HOLD_ON", on):
                grading.snap_junctions([road, st], [self.SECONDARY, STREET])
            near = np.abs(st.xy[:, 0] - 0.4) <= 4.0 + grading.JUNCTION_HOLD_PAD_M
            err = np.abs(st.z[near] - 10.0).max()
            if on:
                self.assertLess(err, 1e-6)
            else:
                self.assertGreater(err, 0.02)       # the centre met, its grade across the carriageway left
        np.testing.assert_allclose(road.z, 10.0)                          # the higher road as it was
        far = np.abs(st.xy[:, 0]) > 60
        np.testing.assert_allclose(st.z[far], street.z[far], atol=1e-9)   # its own profile past the ease
        self.assertLess(np.abs(np.diff(st.z) / np.diff(st.xy[:, 0])).max(), 0.01 + 0.025)

    def test_a_street_ending_on_one_of_its_rank_holds_its_height(self):
        a = self._street()                                     # through, along x
        y = np.arange(0.0, 120.0, 3.7)
        b = grading.Plan(np.stack([0 * y + 30.0, y], 1), 10.6 + 0.03 * y, 3.0, road_half=2.0)   # ends on a at x = 30
        grading.snap_junctions([a, b], [STREET, STREET])
        za = 10.05 + 0.01 * 30.0
        near = b.xy[:, 1] <= 2.0 + grading.JUNCTION_HOLD_PAD_M
        self.assertGreaterEqual(near.sum(), 2)
        np.testing.assert_allclose(b.z[near], za, atol=1e-3)
