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

    def test_nothing_carried_over_a_gap(self):
        z = self.z.copy()
        z[6] = np.nan
        self.assertEqual(roads._own_under(z, self.cov, np.full(10, 238.0), self.xy).tolist(), [False] * 6 + [True] * 4)

    def test_tops_over(self):
        sp = lambda w: type("S", (), {"width": w})()
        ln = np.array([[0., 2.], [40., 2.]])
        pool = {"a": (sp(8.), self.xy, 0., 1.0), "b": (sp(12.), ln, 0., 2.0), "c": (sp(12.), ln, 0., 3.0)}
        zs = {"b": np.array([238., 242.]), "c": np.array([250., 250.])}
        got = roads._tops_over(self.xy, 4., 1.0, "a", pool, zs.get)
        np.testing.assert_allclose(got, 238. + self.xy[:, 0] / 10)
        zs["c"] = None
        self.assertTrue(np.isnan(roads._tops_over(self.xy, 4., 1.0, "a", pool, zs.get)).all())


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


if __name__ == "__main__":
    unittest.main()
