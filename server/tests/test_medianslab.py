"""A narrow median or traffic island as one raised strip (bugs 57, 55: server/medianslab.py)."""
import os
import sys
import unittest

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import medianslab  # noqa: E402
import roads  # noqa: E402
import sidewalks  # noqa: E402


def half(x0, x1, side, fid, y0=0.0, y1=60.0, slab=3.0, open_=(True, True)):
    """A median half's band, its curb from (x0, y0) to (x1, y1); side -1: its median to the right (east)."""
    y = np.linspace(y0, y1, 13)
    x = x0 + (x1 - x0) * (y - y0) / (y1 - y0)
    return {"pts": np.c_[x - side * medianslab.BAND_M / 2, y, np.zeros(13)], "side": side, "w": medianslab.BAND_M,
            "fid": fid, "j": (True, True), "open": open_, "median": True, "slab": slab}


def width(r):
    return np.hypot(r["sec"][:, 2] - r["sec"][:, 0], r["sec"][:, 3] - r["sec"][:, 1])


class HalvesTest(unittest.TestCase):
    def test_halves_meet_in_the_middle_of_a_narrowing_gap(self):
        a, b = medianslab.halves([half(-2.5, -1.0, -1, "a"), half(2.5, 1.0, 1, "b")], sidewalks.run_geometry)
        for r in (a, b):
            self.assertLess(np.abs(r["sec"][:, 2]).max(), 0.02)             # the gap's middle is x = 0
            self.assertFalse(r["lone"].any())
        mid = np.abs(a["sec"][:, 1] - 30.0) < 20.0
        want = 2.5 - 1.5 * a["sec"][mid, 1] / 60.0
        self.assertLess(np.abs(width(a)[mid] - want).max(), 0.05)

    def test_both_ends_are_one_rounded_nose(self):
        # the one half 5 m longer than the other: they end together
        a, b = medianslab.halves([half(-1.5, -1.5, -1, "a", y1=65.0), half(1.5, 1.5, 1, "b")], sidewalks.run_geometry)
        for r in (a, b):
            self.assertLess(width(r)[0], 1e-6)
            self.assertLess(width(r)[-1], 1e-6)
            self.assertAlmostEqual(float(r["sec"][:, 1].max()), 60.0, delta=0.05)
        self.assertAlmostEqual(float(width(a).max()), 1.5, delta=0.01)

    def test_a_road_split_in_the_map_is_no_end(self):
        runs = [half(-1.5, -1.5, -1, "a"), half(1.5, 1.5, 1, "b", y1=30.0), half(1.5, 1.5, 1, "c", y0=30.0)]
        a, b, c = medianslab.halves(runs, sidewalks.run_geometry)
        self.assertGreater(width(b)[np.argmax(b["sec"][:, 1])], 1.4)
        self.assertGreater(width(c)[np.argmin(c["sec"][:, 1])], 1.4)
        self.assertGreater(width(a)[np.abs(a["sec"][:, 1] - 30.0) < 5.0].min(), 1.4)

    def test_a_half_alone_keeps_its_width_and_gets_a_back(self):
        a, = medianslab.halves([half(-1.5, -1.5, -1, "a")], sidewalks.run_geometry)
        self.assertTrue(a["lone"].all())
        self.assertAlmostEqual(float(width(a).max()), 1.5, delta=0.01)

    def test_other_walks_stay(self):
        walk = {"pts": np.zeros((2, 3)), "side": 1, "w": 2.5, "fid": "s"}
        self.assertIs(medianslab.halves([walk, half(-1.5, -1.5, -1, "a")], sidewalks.run_geometry)[0], walk)

    def test_corners_at_its_ends_go_others_stay(self):
        at = {"corner": {"arc": np.array([[-1.4, 0.0, 0.0], [3.0, -4.0, 0.0]])}}
        far = {"corner": {"arc": np.array([[20.0, 0.0, 0.0], [24.0, 4.0, 0.0]])}}
        self.assertEqual(medianslab.without_corners([at, far], [half(-1.5, -1.5, -1, "a")], 1.5), [far])


class IslandTest(unittest.TestCase):
    def loop(self, w):
        """Two 4 m roads round an island at most w wide, 60 m long."""
        y = np.linspace(-30.0, 30.0, 31)
        x = (w / 2 + 2.0) * np.sqrt(1.0 - (y / 30.0) ** 2)
        east, west = np.c_[x, y], np.c_[-x, y][::-1]
        return np.concatenate((east[:-1], west[:-1])), [(east, 2.0), (west, 2.0)]

    def test_a_narrow_island_is_two_halves_to_the_curbs(self):
        poly, sides = self.loop(3.0)
        got = medianslab.island(poly, sides)
        self.assertEqual(len(got), 2)
        for h in got:
            clear = medianslab._clear(h["sec"][1:-1, :2] * 0.999, poly, sides)
            self.assertGreater(clear.min(), -0.02)                          # on no carriageway
            self.assertLess(np.abs(h["sec"][:, 2]).max(), 0.05)
            self.assertAlmostEqual(float(width(h).max()), 1.5, delta=0.05)

    def test_turned_the_other_way_round_the_same(self):
        poly, sides = self.loop(3.0)
        a, b = medianslab.island(poly, sides), medianslab.island(np.roll(poly[::-1], 7, 0), sides[::-1])
        for h, k in zip(a, b):
            np.testing.assert_allclose(h["sec"], k["sec"], atol=1e-6)

    def test_a_side_as_wide_all_along_or_at_each_point(self):
        poly, sides = self.loop(3.0)
        each = [(ln, np.full(len(ln), float(hw))) for ln, hw in sides]
        for a, b in zip(medianslab.island(poly, sides), medianslab.island(poly, each)):
            np.testing.assert_allclose(a["sec"], b["sec"], atol=1e-9)
        # a road 1 m narrower at one end than at the other: the clear width between goes evenly over its length
        line = np.array([[0.0, 0.0], [10.0, 0.0], [20.0, 0.0]])
        box = np.array([[-5.0, -9.0], [25.0, -9.0], [25.0, 9.0], [-5.0, 9.0]])
        got = medianslab._clear(np.array([[0.0, 5.0], [5.0, 5.0], [20.0, 5.0]]), box, [(line, np.array([3.0, 3.5, 4.0]))])
        np.testing.assert_allclose(got, [2.0, 1.75, 1.0], atol=1e-9)

    def test_a_wide_island_keeps_its_band(self):
        self.assertIsNone(medianslab.island(*self.loop(12.0)))


class MeshTest(unittest.TestCase):
    def test_one_surface_at_one_height_over_a_step_between_the_roads(self):
        runs = medianslab.halves([half(-1.5, -1.5, -1, "a"), half(1.5, 1.5, 1, "b")], sidewalks.run_geometry)
        walks = [{"pts": r["pts"], "side": r["side"], "w": r["w"], "fid": r["fid"], "median": True, "caps": (False, False),
                  "sec": r["sec"], "lone": r["lone"]} for r in runs]
        # (the eastern road 0.3 m higher)
        roads.drape_walks(None, None, walks, lambda x, y: np.where(x > 0.75, 0.3, 0.0))
        b = sidewalks.Builder((0.0, 0.0, 0.0), collision=True)
        for w in walks:
            b.add_walk(w, 2.5)
        self.assertFalse(b.empty())
        for P, T, UV, M in (b.arrays(), b.col.arrays()):
            self.assertEqual(len(P), len(UV))
            self.assertEqual(len(T), len(M))
            n = np.cross(P[T[:, 1]] - P[T[:, 0]], P[T[:, 2]] - P[T[:, 0]])
            top = n[:, 2] > 0.5 * np.linalg.norm(n, axis=1)
            self.assertTrue((n[:, 2] > -1e-9).all())                        # nothing faces down
            area = 0.5 * n[top][:, 2].sum()
            whole = 3.0 * 60.0 - (4 - np.pi) * 1.5 ** 2         # once over, no more (the collision's faces lean in 4.5 cm)
            self.assertLess(area, whole + 0.2)
            self.assertGreater(area, whole - 6.0)
            mid = P[(np.abs(P[:, 0]) < 1e-3) & (np.abs(P[:, 1] - 30.0) < 20.0)]
            self.assertLess(np.abs(mid[:, 2] - (0.15 + 0.15)).max(), 1e-6)

    def test_pieces_of_two_tiles_meet(self):
        a = medianslab.halves([half(-1.5, -1.5, -1, "a"), half(1.5, 1.5, 1, "b")], sidewalks.run_geometry)[0]
        lo = medianslab.clipped(a, lambda ln: roads.clip_polyline(ln, -50.0, -50.0, 50.0, 31.3))
        hi = medianslab.clipped(a, lambda ln: roads.clip_polyline(ln, -50.0, 31.3, 50.0, 90.0))
        self.assertEqual((len(lo), len(hi)), (1, 1))
        np.testing.assert_allclose(lo[0]["sec"][-1], hi[0]["sec"][0], atol=1e-9)


if __name__ == "__main__":
    unittest.main()
