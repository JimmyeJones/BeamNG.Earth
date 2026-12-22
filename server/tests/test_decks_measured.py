"""Bridge decks after the lidar: ramps measured before they were built (Houston's I-610 / I-69), joints of hidden decks
(the Fort Pitt Bridge), the two directions of one bridge and the ramp joining them (the West Seattle Bridge).
Each fix has its switch: off, the bug is back."""
import os
import sys
import types
import unittest
from unittest import mock

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import roads  # noqa: E402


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

    def test_off_the_bug(self):
        _l, _z, out = self.run_cap(on=False)
        self.assertEqual(float(out[0][-1]), 243.3)

    def test_a_joint_a_ground_road_goes_on_from_stays(self):
        _l, _z, out = self.run_cap(pins=np.array([[300.0, 0.0]]))
        self.assertEqual((float(out[0][-1]), float(out[1][0])), (243.3, 243.3))


class TiePastEndTest(unittest.TestCase):
    """A deck going on end to end from a wider one is not beside it: its last 20 m were held level at the wider one's end
    height, then stepped down to its own slope."""

    def tied(self, on):
        wide, on_ = flat((0, 0), (200, 0)), flat((200, 0), (400, 0))
        zw, z = np.full(len(wide), 33.6), 33.6 - 0.065 * (on_[:, 0] - 200.0)
        with mock.patch.object(roads, "TIE_PAST_END_ON", on):
            return z, roads._tie_beside([wide, on_], [zw, z], [spec(22.0), spec(18.0)], [True, True])[1]

    def test_its_own_slope_from_the_joint(self):
        z, got = self.tied(True)
        np.testing.assert_allclose(got, z, atol=1e-9)

    def test_off_the_bug(self):
        z, got = self.tied(False)
        self.assertGreater(float(np.abs(got - z).max()), 0.3)


    def test_not_pulled_off_the_joint_to_a_third_deck(self):
        # (Fort Pitt's north forks: a ramp going on from the wide deck, beside a third deck 0.6 m lower at its joint)
        third = flat((150, 6), (400, 6))
        wide, on_ = flat((0, 0), (200, 0)), flat((200, 0), (400, 0))
        z = [np.full(len(wide), 37.5), np.full(len(on_), 37.5), np.full(len(third), 36.9)]
        with mock.patch.object(roads, "TIE_PAST_END_ON", True):
            got = roads._tie_beside([wide, on_, third], z, [spec(22.0), spec(8.0, link=True), spec(13.0)])
        self.assertAlmostEqual(float(got[1][0]), 37.5)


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


if __name__ == "__main__":
    unittest.main()
