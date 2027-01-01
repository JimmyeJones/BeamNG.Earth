"""Tunnels (2026-10-17, the user: "tunnels through terrain need to be added"): the floor profile, the tube mesh and the
terrain block's holes at the portals."""
import math
import sys
import types
import unittest
from unittest import mock
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import grading  # noqa: E402
import roadmesh  # noqa: E402
import roads  # noqa: E402

Spec = roads.Spec


def line(x0, x1, step=4.0, y=0.0):
    xs = np.arange(x0, x1 + 1e-9, step)
    return np.c_[xs, np.full(len(xs), y)]


def hill(xy):
    """A mountain over a 1 km tunnel: steep portal faces (1:1) up to 80 m over the line, the portals at 100 m and
    110 m."""
    x = np.asarray(xy, np.float64)[:, 0]
    return 100.0 + 0.01 * x + np.minimum(80.0, np.minimum(x, 1000.0 - x))


class Profile(unittest.TestCase):
    def test_mountain_tunnel_is_straight_between_the_portals(self):
        ln = line(0, 1000)
        z = roads.tunnel_profile([ln], hill)[0]
        self.assertAlmostEqual(z[0], 100.0, places=3)
        self.assertAlmostEqual(z[-1], 110.0, places=3)
        mid = len(z) // 2
        self.assertLess(abs(z[mid] - 105.0), 0.5)               # the straight line, not the ridge
        self.assertTrue((np.diff(z) > -1e-6).all())             # rising steadily

    def test_split_tunnel_is_one_chain(self):
        a, b = line(0, 500), line(500, 1000)
        za, zb = roads.tunnel_profile([a, b], hill)
        self.assertAlmostEqual(za[-1], zb[0], places=6)        # the joint is not a portal at the ridge's height
        self.assertLess(abs(za[-1] - 105.0), 0.5)

    def test_under_a_hollow_it_dips_no_steeper_than_the_grade(self):
        def bay(xy):            # flat land at 5 m, a 1.5 km bay at -10 m in the middle
            x = np.asarray(xy, np.float64)[:, 0]
            return np.where((x > 300) & (x < 1700), -10.0, 5.0)
        ln = line(0, 2000)
        z = roads.tunnel_profile([ln], bay)[0]
        self.assertAlmostEqual(z[0], 5.0, places=3)
        self.assertLess(z[len(z) // 2], -10.0 - roads.TUNNEL_COVER + 1.0)     # under the bed with cover
        s = np.r_[0, np.cumsum(np.hypot(*np.diff(ln, axis=0).T))]
        self.assertTrue((z >= 5.0 - roads.TUNNEL_GRADE * np.minimum(s, s[-1] - s) - 0.5).all())


class Holes(unittest.TestCase):
    def test_a_cut_into_a_cliff_opens(self):
        # GitHub #403 (Malibu Canyon Road): the road at the cliff's foot, the next sample far over the vault: no sample
        # between floor and vault, yet the square from the road up the cliff stood across the opening. The squares
        # crossing the opening are cut, the road in front stays, the rock over the vault stays.
        n, sq = 64, 2.0
        x0 = -n * sq / 2
        xs = x0 + np.arange(n) * sq
        X, Y = np.meshgrid(xs, xs)
        u = np.where(X <= 0, 10.0, 40.0)
        part = ("t", Spec(7.0, "paved", False, "primary", False), line(0, 40), np.full(11, 10.0), 0.0)
        m = roads.tunnel_hole_mask([part], u, 0.0, 0.0, sq)
        ix0 = int(np.flatnonzero(xs == 0.0)[0])
        on = np.abs(xs + sq / 2) <= 3.5          # squares across the carriageway
        self.assertTrue(m[on, ix0].all())         # the square from x 0 (the road) to 2 (the cliff): cut
        self.assertFalse(m[:, :ix0 - 1].any())    # the road in front: kept
        self.assertFalse(m[:, ix0 + 1:].any())    # the rock over the vault: kept

    def test_level_ground_beside_a_mouth_is_no_opening(self):
        # The Chesapeake Channel Tunnel's mouths (2026-12-23): the cut before them is wider than the tube, its ground at
        # the floor's height beside the walls: the squares cut there had no mesh over them, a slot beside the headwall
        n, sq = 64, 1.0
        x0 = -n * sq / 2
        xs = x0 + np.arange(n) * sq
        X, Y = np.meshgrid(xs, xs)
        part = ("t", Spec(7.0, "paved", False, "primary", False), line(0, 30), np.full(len(line(0, 30)), 10.0), 0.0)
        hw = 3.5 + roadmesh.TUNNEL_SHOULDER
        mid = xs + sq / 2                                       # (a square's middle)
        u = np.where((X > 6.0) & (np.abs(Y) < 9.0), 14.0, 10.0)     # the hill's foot 6 m in from the mouth
        u = np.where(np.abs(Y) >= 9.0, 20.0, u)                 # the cut's banks
        m = roads.tunnel_hole_mask([part], u, 0.0, 0.0, sq)
        near = (mid > -2.0) & (mid < roads.LEVEL_GROUND_IN)
        beside = np.abs(mid) > hw + sq / 2 - 1e-9
        self.assertFalse(m[np.ix_(beside, near)].any(), "level ground beside the walls stays")
        self.assertTrue(m[np.ix_(np.abs(mid) < 3.5, (mid > 0.0) & (mid < roads.LEVEL_GROUND_IN))].all(), "the lanes: cut")
        bank = np.where(np.abs(Y) > hw, 13.0, u)                # a bank beside the lanes: an opening, as before
        mb = roads.tunnel_hole_mask([part], bank, 0.0, 0.0, sq)
        self.assertTrue(mb[np.ix_((np.abs(mid) > 3.5) & (np.abs(mid) < hw), (mid > 1.0) & (mid < 5.0))].all())
        # another tube beside it, its room over that ground: left cut
        other = ("o", Spec(7.0, "paved", False, "primary", False), line(0, 30) + [0.0, 9.0],
                 np.full(len(line(0, 30)), 10.0), 0.0)
        both = roads.tunnel_hole_mask([part, other], u, 0.0, 0.0, sq)
        alone = roads.tunnel_hole_mask([other], u, 0.0, 0.0, sq)
        lanes = np.ix_((mid > 5.6) & (mid < 12.4), (mid > 1.0) & (mid < roads.LEVEL_GROUND_IN))
        np.testing.assert_array_equal(both[lanes] & alone[lanes], alone[lanes])

    def test_portal_opening_only(self):
        n, sq = 256, 2.0
        cx = cy = 0.0
        x0 = -n * sq / 2
        xs = x0 + np.arange(n) * sq
        X, Y = np.meshgrid(xs, xs)
        u = np.where(X < 0, 10.0, 10.0 + (X / 2.0))             # flat, then a hillside rising 1 m per 2 m
        part = ("t", Spec(7.0, "paved", False, "primary", False), line(0, 200), np.full(51, 10.0), 0.0)
        m = roads.tunnel_hole_mask([part], u, cx, cy, sq)
        hit = np.argwhere(m)
        self.assertTrue(len(hit) > 0)
        hx = xs[hit[:, 1]] + sq / 2         # (a hole sample cuts the engine square it is the south-west corner of)
        hy = xs[hit[:, 0]] + sq / 2
        self.assertTrue((hx >= -2.0).all() and (hx <= 2 * (roadmesh.TUNNEL_H + 1.0)).all())   # the mouth only
        self.assertTrue((np.abs(hy) <= 7.0 / 2 + roadmesh.TUNNEL_SHOULDER + 1.0).all())        # the tube's width
        self.assertFalse(m[:, xs > 40].any())                    # rock over the vault stays


class Mesh(unittest.TestCase):
    def test_tube_and_portal(self):
        pts = np.c_[line(0, 40), np.full(11, 5.0)]
        ch = roads._chunk({**roads.TUNNEL, "deck": True, "tunnel": True}, 7.0, pts)
        ch.update(fixed=True, deck=True, tunnel=True, portal=[True, False])
        P, T, UV, mats, M = roadmesh.tunnel([ch], (0.0, 0.0, 0.0))
        self.assertEqual(mats, [roadmesh.TUNNEL_SIDE, roadmesh.TUNNEL_LIGHT, roadmesh.TUNNEL_INNER])   # (the inside darker)
        lamp = T[M == 1]
        self.assertGreater(len(lamp), 0)                          # the lamps: on both walls, faced into the tube
        self.assertTrue((P[lamp][:, :, 2] < 5.0 + roadmesh.TUNNEL_WALL_H).all())
        ln = np.cross(P[lamp[:, 1]] - P[lamp[:, 0]], P[lamp[:, 2]] - P[lamp[:, 0]])
        cy = P[lamp].mean(1)[:, 1]
        self.assertTrue((ln[:, 1] * cy < 0).all())               # towards the axis (y = 0)
        self.assertTrue((cy > 0).any() and (cy < 0).any())
        self.assertAlmostEqual(P[:, 2].max(), 5.0 + roadmesh.TUNNEL_H + roadmesh.PORTAL_FRAME, places=3)
        tube = P[P[:, 0] > 1.0]                                   # past the portal face
        self.assertAlmostEqual(tube[:, 2].max(), 5.0 + roadmesh.TUNNEL_H, places=3)
        self.assertAlmostEqual(np.abs(tube[:, 1]).max(), 3.5 + roadmesh.TUNNEL_SHOULDER, places=3)
        # tube faces look inward: towards the axis
        tri = T[(P[T[:, 0], 0] > 1.0) & (P[T[:, 1], 0] > 1.0) & (P[T[:, 2], 0] > 1.0)]
        nrm = np.cross(P[tri[:, 1]] - P[tri[:, 0]], P[tri[:, 2]] - P[tri[:, 0]])
        cen = P[tri].mean(axis=1)
        to_axis = np.c_[np.zeros(len(cen)), -cen[:, 1], 5.0 + roadmesh.TUNNEL_H / 2 - cen[:, 2]]
        self.assertTrue(((nrm * to_axis).sum(1) > -1e-9).all())

    def test_no_tunnel_no_mesh(self):
        ch = roads._chunk(roads.DECK, 7.0, np.c_[line(0, 40), np.full(11, 5.0)])
        self.assertIsNone(roadmesh.tunnel([ch], (0.0, 0.0, 0.0)))


class OpenUnderpass(unittest.TestCase):
    def chunks(self, elev):
        from test_roads import features, FRAME, M_LAT
        f = features([[(-100, 0), (100, 0)]], ["residential"], flags=[(0, "is_tunnel")])
        tp = roads.TunnelProfiles(FRAME, lambda key: f, elev)
        return roads._tunnel_chunks(tp, [f], (-128.0, -128.0, 128.0, 128.0))

    def test_flat_ground_is_a_road_in_the_open(self):
        # a 'tunnel' under a park bridge in a trench: the ground over it never rises TUNNEL_OPEN_COVER over the road
        ch = self.chunks(lambda la, lo: np.full(np.shape(la), 10.0))
        self.assertTrue(ch)
        self.assertFalse(any(c.get("tunnel") for c in ch), "no tube or portals")
        self.assertTrue(any(c["m"] == roads.LOOK["paved"]["m"] for c in ch), "the road on the ground")

    def test_under_a_hill_keeps_its_tube(self):
        from test_roads import LON, M_LON

        def hill(la, lo):
            e = (np.asarray(lo) - LON) * M_LON
            return 10.0 + np.maximum(0.0, 40.0 - np.abs(e) * 0.4)
        ch = self.chunks(hill)
        self.assertTrue(any(c.get("tunnel") for c in ch))


class LowArch(unittest.TestCase):
    @mock.patch.object(roads, "MAPPED_RANGES", lambda: False)     # (the default mode's arch: t1k's clearance rule aside)
    def test_a_park_bridge_is_a_low_stone_arch(self):
        # 5 m of ground over a short 'tunnel' (Central Park's West Drive over the 86th Street Transverse): a tube that
        # fits under it (ground - TUNNEL_SOIL_M), of stone, straight between its portals; no lamps
        from test_roads import features, FRAME, LON, M_LON
        f = features([[(-20, 0), (20, 0)]], ["residential"], flags=[(0, "is_tunnel")])

        def arch(la, lo):
            e = (np.asarray(lo) - LON) * M_LON
            return 10.0 + np.where(np.abs(e) < 15.0, 5.0, 0.0)
        tp = roads.TunnelProfiles(FRAME, lambda key: f, arch)
        ch = roads._tunnel_chunks(tp, [f], (-128.0, -128.0, 128.0, 128.0))
        tube = [c for c in ch if c.get("tunnel")]
        self.assertTrue(tube)
        h = tube[0]["tunnel_h"]
        self.assertAlmostEqual(h, 5.0 - roads.TUNNEL_SOIL_M, delta=0.3)
        zs = np.concatenate([np.asarray(c["n"])[:, 2] for c in tube])
        self.assertLess(np.ptp(zs), 0.1, "straight, no dip")
        for c in tube:
            c["portal"] = [True, True]
        P, T, UV, mats, M = roadmesh.tunnel(tube, (0.0, 0.0, 0.0))
        self.assertIn(roadmesh.TUNNEL_STONE, mats)
        self.assertNotIn(1, set(M.tolist()), "no lamps under an arch")
        # its face to just over the ground over the portal (15 m here; the entrance's headwall a parapet over it,
        # portals.LOOKS), its top stone under that
        import portals
        self.assertLess(P[:, 2].max(), 15.0 + max(roads.PORTAL_GROUND_M, portals.LOOKS[3][4] if portals.ON else 0) + 0.01)


    def test_a_motorway_s_low_arch_is_concrete(self):
        # the Gotthard road tunnel's portal at Goeschenen (a cut-and-cover box under a meadow) stood as a park's stone arch
        from test_roads import features, FRAME, LON, M_LON
        f = features([[(-20, 0), (20, 0)]], ["motorway"], flags=[(0, "is_tunnel")])

        def arch(la, lo):
            e = (np.asarray(lo) - LON) * M_LON
            return 10.0 + np.where(np.abs(e) < 15.0, 5.0, 0.0)
        tp = roads.TunnelProfiles(FRAME, lambda key: f, arch)
        tube = [c for c in roads._tunnel_chunks(tp, [f], (-128.0, -128.0, 128.0, 128.0)) if c.get("tunnel")]
        self.assertTrue(tube and all(c.get("concrete") for c in tube))
        for c in tube:
            c["portal"] = [True, True]
        _P, _T, _UV, mats, M = roadmesh.tunnel(tube, (0.0, 0.0, 0.0))
        used = {mats[i] for i in set(M.tolist())}
        self.assertFalse(used & {roadmesh.TUNNEL_STONE, roadmesh.TUNNEL_STONE_IN}, used)


class PortalCover(unittest.TestCase):
    def test_a_major_road_s_shallow_open_end_is_covered_a_park_road_s_is_not(self):
        # the Gotthard road tunnel's north portal: a cut-and-cover box under ~3 m of meadow, then the mountain
        kinds = np.array([0, 0, 0, 0, 2, 2, 2, 2, 0])
        cover = np.array([3.0, 3.0, 2.5, 3.5, 50.0, 80.0, 60.0, 9.0, 0.2])
        trunk = Spec(9.0, "paved", False, "trunk")
        got = roads.portal_cover(kinds, cover, trunk)
        self.assertEqual(got[:4].tolist(), [1, 1, 1, 1])
        self.assertEqual(got[-1], 0, "no ground over it: an open approach stays open")
        park = Spec(7.0, "paved", False, "secondary")
        self.assertEqual(roads.portal_cover(kinds, cover, park).tolist(), kinds.tolist())
        self.assertEqual(roads.portal_cover(np.zeros(5, np.int64), np.full(5, 3.0), trunk).tolist(), [0] * 5)

    def test_a_ramp_out_of_a_street_is_covered_only_where_the_ground_over_it_is(self):
        # I-395's ramp in Washington: it leaves a street at grade, the ground over it rising to the tube; covered whole
        # (the run's median) its box stood 5 m out of the street it leaves
        trunk = Spec(9.0, "paved", False, "motorway")
        kinds = np.array([0, 0, 0, 0, 0, 0, 0, 0, 1, 1])
        cover = np.array([0.0, 0.5, 1.0, 1.6, 1.8, 2.0, 2.4, 3.0, 5.0, 6.0])
        s = np.arange(10) * 4.0
        with mock.patch.object(roads, "PORTAL_RUN_ON", True):
            self.assertEqual(roads.portal_cover(kinds, cover, trunk, s).tolist(), [0, 0, 0, 1, 1, 1, 1, 1, 1, 1])
        with mock.patch.object(roads, "PORTAL_RUN_ON", False):
            self.assertEqual(roads.portal_cover(kinds, cover, trunk, s).tolist(), [1] * 10)

    def test_a_short_end_run_is_the_tube_it_leads_into(self):
        # CA-1's northbound Tom Lantos bore: a 4 m low arch before the full tube, a notch of sky over its short face
        trunk = Spec(5.8, "paved", False, "trunk")
        kinds = np.array([0, 2, 2, 2, 2])
        cover = np.array([3.0, 20.0, 50.0, 60.0, 40.0])
        self.assertEqual(roads.portal_cover(kinds, cover, trunk, np.array([0.0, 4.0, 8.0, 12.0, 16.0])).tolist(),
                         [2, 2, 2, 2, 2])
        self.assertEqual(roads.portal_cover(kinds, cover, trunk, np.array([0.0, 30.0, 34.0, 38.0, 42.0]))[0], 1,
                         "a long one stays a low arch")



class ArchRaise(unittest.TestCase):
    def test_ground_over_a_low_arch_stays_over_its_vault(self):
        xy = np.array([[0.0, 0.0], [30.0, 0.0]])
        part = ("a", Spec(7.0, "paved", False, "residential"), xy, np.array([10.0, 10.0]), 0.0)
        px = np.array([1.0, 15.0, 15.0, 15.0, 40.0])
        py = np.array([0.0, 0.0, 4.0, 20.0, 0.0])
        z = np.array([10.0, 12.0, 12.0, 12.0, 12.0])
        out = roads.arch_raise([part], {"a": 4.0}, px, py, z)
        self.assertAlmostEqual(out[0], 9.98, msg="the mouth: flat at the floor (cut away)")
        wet = roads.arch_raise([part], {"a": 4.0}, px, py, z, handover_parts={"a"})
        self.assertAlmostEqual(wet[0], 10.0)
        self.assertAlmostEqual(out[1], 10.0 + 4.0 + roads.ARCH_SOIL_MIN)
        self.assertAlmostEqual(out[2], 10.0 + 4.0 + roads.ARCH_SOIL_MIN, msg="beside the vault too")
        self.assertEqual(out[3], 12.0, "away from it as it was")
        self.assertEqual(out[4], 12.0, "past its portal as it was")
        self.assertTrue(np.array_equal(roads.arch_raise([part], {}, px, py, z), z), "a full tunnel: nothing")

    def test_adjacent_box_fill_keeps_the_graded_lane_at_a_box_mouth(self):
        sp = Spec(7., "paved", False, "motorway")
        road = ("a", sp, np.array([[0., 0.], [30., 0.]]), np.zeros(2), 0.)
        cross = ("b", sp, np.array([[-1., -20.], [-1., 20.]]), np.zeros(2), 0.)
        x = np.array([-0.5, -0.5])
        y = np.array([0., 10.])
        heights = {"a": 5., "b": 5.}
        mouths = {"a": (True, False), "b": (False, False)}
        for parts in ([road, cross], [cross, road]):
            z = roads.arch_raise(parts, heights, x, y, np.zeros(2), mouths, {"a", "b"})
            self.assertEqual(z[0], 0.)
            self.assertEqual(z[1], 5. + roads.ARCH_SOIL_MIN)

class Sections(unittest.TestCase):
    """A long 'tunnel' cut by its cover (Central Park's 79th Street Transverse, 683 m in the map: a sunken road with
    arches and a short rock tunnel, drawn as one concrete tube, 2026-10-17)."""

    def ground(self):
        s = np.arange(0.0, 400.0 + 1e-9, 4.0)
        g = np.full(len(s), 10.0)
        g[(s > 60) & (s < 100)] = 15.5           # a park bridge: a low arch
        g[(s > 200) & (s < 300)] = 25.0          # a hill: a full tunnel
        return s, g

    def test_kinds(self):
        s, g = self.ground()
        floor, k = roads.tunnel_sections(s, g)
        self.assertTrue(np.allclose(floor, 10.0))
        self.assertTrue((k[(s > 64) & (s < 96)] == 1).all())
        self.assertTrue((k[(s > 204) & (s < 296)] == 2).all())
        self.assertTrue((k[(s < 56) | ((s > 104) & (s < 196)) | (s > 304)] == 0).all())

    def test_short_gaps_merge(self):
        s, g = self.ground()
        g[(s > 240) & (s < 246)] = 11.0          # a dip under a full tunnel's cover: one tunnel still
        _f, k = roads.tunnel_sections(s, g)
        self.assertTrue((k[(s > 204) & (s < 296)] == 2).all())

    @mock.patch.object(roads, "MAPPED_RANGES", lambda: False)     # (the default mode's arch: t1k's clearance rule aside)
    def test_one_line_three_parts(self):
        from test_roads import features, FRAME, LON, M_LON
        f = features([[(-200, 0), (200, 0)]], ["residential"], flags=[(0, "is_tunnel")])
        s0, g0 = self.ground()

        def elev(la, lo):
            e = (np.asarray(lo) - LON) * M_LON + 200.0
            return np.interp(e, s0, g0)
        tp = roads.TunnelProfiles(FRAME, lambda key: f, elev)
        box = (-256.0, -256.0, 256.0, 256.0)
        ch = roads._tunnel_chunks(tp, [f], box)
        tube = [c for c in ch if c.get("tunnel")]
        hs = sorted({round(c["tunnel_h"], 2) for c in tube})
        self.assertEqual(len(hs), 2, "a low arch and a full tube")
        self.assertAlmostEqual(hs[0], 5.5 - roads.TUNNEL_SOIL_M, delta=0.3)
        self.assertEqual(hs[1], roadmesh.TUNNEL_H)
        self.assertTrue(any(c["m"] == roads.LOOK["paved"]["m"] for c in ch), "open road between them")
        parts = tp.parts([f], box)
        self.assertEqual(len(parts), 2)
        self.assertTrue(all(tp.mouth(p[0]) == (True, True) for p in parts))

    def test_no_hole_where_an_arch_meets_a_tunnel(self):
        # a low arch running straight on into a full tunnel: no mouth inside the hill
        xy = np.array([[0.0, 0.0], [30.0, 0.0]])
        part = ("a", Spec(7.0, "paved", False, "residential"), xy, np.array([10.0, 10.0]), 0.0)
        sq, n = 1.0, 64
        u = np.full((n, n), 15.0)
        u[:, :] = 10.0 + 0.0 * u                 # ground at the floor: a mouth would be cut
        m_both = roads.tunnel_hole_mask([part], u, 15.0, 0.0, sq, {"a": 4.0})
        m_one = roads.tunnel_hole_mask([part], u, 15.0, 0.0, sq, {"a": 4.0}, {"a": (True, False)})
        xs = 15.0 - n * sq / 2 + np.arange(n) * sq
        # (the squares from the flat mouth band, LOW_HOLE_M, up to the soil: about LOW_HOLE_M in from each portal)
        self.assertTrue(m_both[:, xs > 25].any())
        self.assertFalse(m_one[:, xs > 25].any())
        self.assertTrue(m_one[:, xs < 4].any())

    def test_no_wall_where_a_merging_arch_reaches_farther_out(self):
        # (I-75 in Atlanta, 33.76278, -84.38223, 2027-01-01) the soil over a ramp's arch began across the lanes at the
        # mouth of the wider arch it merges into: the squares from that mouth's floor up to the soil are cut
        sq, n = 1.0, 64
        spec = Spec(14.0, "paved", False, "motorway")
        xs = np.arange(n) * sq - n * sq / 2
        gx, gy = np.meshgrid(xs, xs)
        for turn in (0.0, 0.7):                 # (and off the lattice's axes)
            c, s = np.cos(turn), np.sin(turn)
            rot = np.array([[c, s], [-s, c]])

            def parts(z_b):
                return [("b#0", spec, np.array([[-28.0, 9.0], [12.3, 9.0]]) @ rot, np.array([z_b, z_b]), 0.0),
                        ("a#0", spec, np.array([[-28.0, 0.0], [0.3, 0.0]]) @ rot, np.array([10.0, 10.0]), 0.0)]
            h = {"a#0": 5.0, "b#0": 5.0}
            px, py = gx.ravel(), gy.ravel()
            u = roads.arch_raise(parts(10.0), h, px, py, np.full(n * n, 10.0)).reshape(n, n)
            m = roads.tunnel_hole_mask(parts(10.0), u, 0.0, 0.0, sq, h)
            along, lat = (gx + sq / 2) * c + (gy + sq / 2) * s, -(gx + sq / 2) * s + (gy + sq / 2) * c
            g = [u[v:n - 1 + v, w:n - 1 + w] for v in (0, 1) for w in (0, 1)]
            steep = np.zeros(u.shape, bool)
            steep[:-1, :-1] = np.maximum.reduce(g) - np.minimum.reduce(g) > 2.0
            lanes = (np.abs(along) < 2.0) & (lat > 3.0) & (lat < 6.0)       # (both roads' own)
            self.assertTrue((steep & lanes).any())
            self.assertFalse((steep & lanes & ~m).any(), turn)
            with mock.patch.object(roads, "_cut_merged_mouths", lambda *a: None):
                was = roads.tunnel_hole_mask(parts(10.0), u, 0.0, 0.0, sq, h)
                deep = roads.tunnel_hole_mask(parts(4.0), u, 0.0, 0.0, sq, h)
            self.assertTrue((steep & lanes & ~was).any(), "a wall without it")
            self.assertFalse((m & ~was & ((np.abs(along) > 5.0) | (lat < 0.0) | (lat > 9.0))).any(), "nothing else")
            np.testing.assert_array_equal(roads.tunnel_hole_mask(parts(4.0), u, 0.0, 0.0, sq, h), deep,
                                          "another floor below: none of it")

    def test_a_low_arch_s_mouth_cuts_no_square_past_its_portal(self):
        # GitHub #450 (Malaga): a portal facing +x had the squares of its last samples cut, reaching a grid step out
        # past the face into the open road in front (a hole cars fell through)
        for sq in (1.0, 2.0):
            xy = np.array([[0.0, 0.0], [30.0, 0.0]])
            part = ("a", Spec(7.0, "paved", False, "residential"), xy, np.array([10.0, 10.0]), 0.0)
            n = 64
            u = np.full((n, n), 10.0)
            m = roads.tunnel_hole_mask([part], u, 15.0, 0.0, sq, {"a": 4.0})
            xs = 15.0 - n * sq / 2 + np.arange(n) * sq
            iy, ix = np.nonzero(m)
            self.assertTrue(len(ix))
            self.assertLessEqual((xs[ix] + sq).max(), 30.0 + 1e-6, sq)      # (a square spans [x, x + sq])
            self.assertGreaterEqual(xs[ix].min(), 0.0 - 1e-6, sq)

    def test_an_underwater_box_s_mouth_band_is_cut_but_never_past_its_portal_or_beside_it(self):
        # (BNE_ROADSYS=surface, earthfast 640) an underwater tunnel's box: its flat mouth band, level with its floor, was
        # terrain under the box's floor (Fort McHenry, 2026-11-26); cut with band, only the squares wholly on the arch
        sq, n = 1.0, 64
        xy = np.array([[0.0, 0.0], [30.0, 0.0]])
        part = ("p.0#0", Spec(7.0, "paved", False, "motorway"), xy, np.array([10.0, 10.0]), 0.0)
        u = np.full((n, n), 10.0 - 0.02)            # (arch_raise: the band 2 cm under the floor; the rest too here)
        xs = 15.0 - n * sq / 2 + np.arange(n) * sq
        ys = -n * sq / 2 + np.arange(n) * sq
        with mock.patch.object(roads, "UNDERWATER_BOX", True), mock.patch.object(roads, "MOUTH_HANDOVER", False):
            plain = roads.tunnel_hole_mask([part], u, 15.0, 0.0, sq, {"p.0#0": 5.0})
            other = roads.tunnel_hole_mask([part], u, 15.0, 0.0, sq, {"p.0#0": 5.0}, None, {"q.0"})
            cut = roads.tunnel_hole_mask([part], u, 15.0, 0.0, sq, {"p.0#0": 5.0}, None, {"p.0"})
        # (t1i, MOUTH_HANDOVER: the band keeps its terrain, lowered under the slab and handed over on the lattice)
        with mock.patch.object(roads, "UNDERWATER_BOX", True), mock.patch.object(roads, "MOUTH_HANDOVER", True):
            np.testing.assert_array_equal(
                roads.tunnel_hole_mask([part], u, 15.0, 0.0, sq, {"p.0#0": 5.0}, None, {"p.0"}), plain)
        with mock.patch.object(roads, "UNDERWATER_BOX", False):
            off = roads.tunnel_hole_mask([part], u, 15.0, 0.0, sq, {"p.0#0": 5.0}, None, {"p.0"})
        np.testing.assert_array_equal(plain, other)        # (not a solved underwater part: as before)
        np.testing.assert_array_equal(plain, off)          # (off: as before)
        self.assertTrue((cut & ~plain).any(), "the band cut")
        self.assertFalse((plain & ~cut).any())
        iy, ix = np.nonzero(cut & ~plain)           # (the band's own squares)
        self.assertLessEqual((xs[ix] + sq).max(), 30.0 + 1e-6)         # (never past the portal: GitHub #450)
        self.assertGreaterEqual(xs[ix].min(), 0.0 - 1e-6)
        hw = 3.5 + roadmesh.TUNNEL_SHOULDER + roads.TUNNEL_HOLE_MARGIN
        self.assertLessEqual(np.abs(np.r_[ys[iy], ys[iy] + sq]).max(), hw + 1e-6)    # (never beside the tube)
        # the band itself: the squares wholly within LOW_HOLE_M of the west portal, across the floor
        band = (xs[ix] >= 0.0) & (xs[ix] + sq <= roads.LOW_HOLE_M) & (np.abs(ys[iy] + sq / 2) < 3.5)
        self.assertGreaterEqual(int(band.sum()), 2 * 6)


class TwinTunnels(unittest.TestCase):
    """GitHub #84: two carriageways 9.5 m apart, each an 11 m road in its own tube, the tubes through each other."""

    def parts(self, gap=9.5, length=220.0, dz=0.0):
        a = ("a", Spec(11.0, "paved", False, "trunk"), np.array([[0.0, 0.0], [length, 0.0]]), np.array([10.0, 11.0]), 0.0)
        b = ("b", Spec(11.0, "paved", False, "trunk"), np.array([[length, gap], [0.0, gap]]),
             np.array([11.0 + dz, 10.0 + dz]), 0.0)
        return [a, b]

    def test_found_with_a_midline_and_a_width_round_both(self):
        tw = roads.twin_tunnels(self.parts())
        self.assertEqual(len(tw), 1)
        i, j, mid, width = tw[0]
        self.assertEqual((i, j), (0, 1))
        self.assertTrue(np.allclose(mid[:, 1], 4.75))
        self.assertAlmostEqual(width, 9.5 + 11.0)
        self.assertAlmostEqual(float(mid[0, 2]), 10.0, places=6)
        self.assertEqual(roads.twin_tunnels(self.parts(gap=40.0)), [], "apart: two tubes")
        self.assertEqual(roads.twin_tunnels(self.parts(dz=5.0)), [], "one over the other: two tubes")

    def test_underwater_twin_shoulders_follow_each_floor_between_axis_samples(self):
        # The two floors bend in opposite directions, leaving the shared axis level.
        sp = Spec(7.0, "paved", False, "motorway")
        x = np.arange(0.0, 21.0, 2.0)
        dz = np.maximum(0.0, 0.10 - np.abs(x - 6.0) * 0.025)
        parts = [("a.0#0", sp, np.c_[x, x * 0], -dz, 0.0),
                 ("b.0#0", sp, np.c_[x, x * 0 + 9.0][::-1], dz[::-1], 0.0)]
        tunnels = types.SimpleNamespace(subsea={"a.0", "b.0"}, parts=lambda cells, box: parts)
        with mock.patch.object(roads, "UNDERWATER_BOX", True):
            chunks = roads._tunnel_chunks(tunnels, [], (-1.0, -20.0, 21.0, 20.0))
        shell, = [c for c in chunks if c.get("tube_only")]
        verts = roadmesh.tunnel([shell], (0.0, 0.0, 0.0))[0]
        at = verts[np.isclose(verts[:, 0], 6.0, atol=0.05)]
        for left, height in ((True, 0.10), (False, -0.10)):
            shoulder = at[(at[:, 1] > 4.5) == left]
            self.assertTrue(np.any(np.isclose(shoulder[:, 2], height, atol=0.002)))
        self.assertAlmostEqual(float(at[:, 2].max()), roadmesh.TUNNEL_H, places=3)

    def test_a_short_piece_beside_a_long_bore_leaves_it_its_tube(self):
        # (TWIN_BOTH, Fort McHenry, 2026-12-21: a 4 m piece of one bore beside its neighbour's 1.6 km part made them
        # twins, the long one's floor no_tube end to end and the tube round both 8 m long)
        sp = Spec(14.0, "paved", False, "motorway")
        piece = ("a.0#0", sp, np.array([[0.0, 0.0], [8.0, 0.0]]), np.array([10.0, 10.0]), 0.0)
        bore = ("b.0#0", sp, np.array([[-5.0, 15.0], [1600.0, 15.0]]), np.array([10.0, 30.0]), 0.0)
        self.assertEqual(roads.twin_tunnels([piece, bore]), [])
        with mock.patch.object(roads, "TWIN_BOTH", False):
            self.assertEqual(len(roads.twin_tunnels([piece, bore])), 1, "as before")
        a, b = self.parts()
        self.assertEqual(len(roads.twin_tunnels([a, b])), 1, "twins of one length still")

    def test_staggered_twins_each_keep_a_tube_past_the_shared_one(self):
        # (TWIN_OVERHANG, Shuto Ukishima / Ted Williams / Fort McHenry, 2026-12-21: where one twin's portal stands
        # past the other's, its floor ran on without a tube (the pair's floors are built without one, the shared tube
        # only where both run side by side): the ground cut away round it showed the void, 50-100 open squares a mouth)
        a, b = self.parts()
        b = ("b", b[1], np.array([[200.0, 9.5], [-40.0, 9.5]]), np.array([10.9, 9.8]), 0.0)
        T = types.SimpleNamespace(parts=lambda cells, box: [a, b])

        def bare(fid):
            xy = {"a": a, "b": b}[fid][2]
            q = np.c_[np.linspace(xy[0, 0], xy[-1, 0], 121), np.linspace(xy[0, 1], xy[-1, 1], 121)]
            tubes = [c for c in roads._tunnel_chunks(T, [], (-60.0, -30.0, 240.0, 40.0))
                     if c.get("tunnel") and not c.get("no_tube")]
            hit = np.zeros(len(q), bool)
            for c in tubes:
                n = np.asarray(c["n"], np.float64)
                for p0, p1 in zip(n[:-1, :2], n[1:, :2]):
                    d = p1 - p0
                    t = np.clip(((q - p0) @ d) / max(float(d @ d), 1e-9), 0.0, 1.0)
                    hit |= np.hypot(*(q - p0 - t[:, None] * d).T) <= float(c["w"]) / 2 - 5.5 + 1e-6
            return q[~hit]

        self.assertEqual(len(bare("a")), 0, bare("a"))
        self.assertEqual(len(bare("b")), 0, bare("b"))
        with mock.patch.object(roads, "TWIN_OVERHANG", False):
            self.assertGreater(len(bare("b")), 10, "as before: b's 40 m past a's portal open")
        # (a piece twinned all its length: none)
        self.assertEqual(roads.twin_overhangs(np.c_[a[2], a[3]], [np.c_[a[2], a[3]]]), [])
        runs = roads.twin_overhangs(np.c_[b[2], b[3]], [np.array([[0.0, 4.75, 10.0], [200.0, 4.75, 11.0]])])
        self.assertEqual(len(runs), 1)
        self.assertTrue(np.allclose(runs[0][[0, -1], :2], [[0.0, 9.5], [-40.0, 9.5]]), runs[0])

    def test_twins_mouths_a_step_apart_share_one_portal(self):
        # (TWIN_EVEN, the Monitor-Merrimac tunnel's north end, 2026-12-23: one bore 2 m farther out than the other,
        # 13 m beside it: its own 2 m tube's headwall stood in the other's outer lane)
        sp = Spec(14.0, "paved", False, "motorway")

        def tubes(step, gap=13.0, mouths=None):
            a = ("a", sp, np.array([[0.0, 0.0], [200.0, 0.0]]), np.array([10.0, 9.0]), 0.0)
            b = ("b", sp, np.array([[200.0, gap], [-step, gap]]), np.array([9.0, 10.0]), 0.0)
            T = types.SimpleNamespace(parts=lambda cells, box: [a, b])
            if mouths:
                T.mouth = lambda fid: mouths[fid]
            return [c for c in roads._tunnel_chunks(T, [], (-60.0, -30.0, 240.0, 40.0))
                    if c.get("tunnel") and not c.get("no_tube")]

        for step in (2.3, 2.5):
            one, = tubes(step)
            n = np.asarray(one["n"], np.float64)
            self.assertAlmostEqual(float(n[:, 0].min()), -step, delta=0.25)      # (to the farther mouth, straight on)
            self.assertTrue(np.allclose(n[:, 1], 6.5, atol=0.01), n)
            self.assertEqual(list(one["portal"]), [True, True])
        for step in (4.4, 30.0):        # (4.4: the south end's, clear with a portal of its own)
            self.assertEqual(len(tubes(step)), 2, "well past the other's mouth: a tube of its own")
        self.assertEqual(len(tubes(2.5, mouths={"a": (False, True), "b": (True, True)})), 2, "the other goes on inside")
        with mock.patch.object(roads, "TWIN_EVEN", False):
            self.assertEqual(len(tubes(2.5)), 2, "as before")

    def test_twins_sharing_the_farther_mouth_leave_the_nearer_roads_ground(self):
        # (even_mouths, 2026-12-23: the shared tube goes on to b's mouth beside a, whose road lies on its approach's ground
        # there. b's own walls cut a 1 m slot into a's lane, the Monitor-Merrimac's north end; a square with a corner up
        # on the hillside stays a hole, no wall in the lane)
        sp = Spec(14.0, "paved", False, "motorway")
        a = ("a", sp, np.array([[0.0, 0.0], [200.0, 0.0]]), np.array([-5.0, -5.0]), 0.0)
        b = ("b", sp, np.array([[200.0, 13.0], [-2.5, 13.0]]), np.array([-5.0, -5.0]), 0.0)
        x = np.arange(-64.0, 64.0)
        X, Y = np.meshgrid(x, x)
        lane = (Y > -7.0) & (Y < 5.9) & (X >= -2.0) & (X < -1.0)        # (a's, less b's floor from y 6 on)
        u = np.where(X <= 0.0, -5.0, 0.0)
        self.assertFalse((roads.tunnel_hole_mask([a, b], u, 0.0, 0.0, 1.0) & lane).any(), "a slot in a's lane")
        u = np.where((X <= 0.0) & (Y < 6.0), -5.0, 0.0)                  # (the hill stands from b's floor on)
        hole = roads.tunnel_hole_mask([a, b], u, 0.0, 0.0, 1.0)
        wall = lane & (Y + 1.0 >= 6.0)
        self.assertTrue(wall.any() and hole[wall].all(), "a wall in a's lane")
        self.assertFalse((hole & lane & ~wall).any())

    def test_unequal_twins_tube_reaches_both_outer_edges(self):
        # (TWIN_SPAN, the Ted Williams Tunnel, 2026-12-21: a 30 m wide carriageway and a 13 m ramp 1.5 m off its line
        # got a 23 m tube round them, 7 m of the wider's lanes outside it)
        wide = ("a", Spec(30.0, "paved", False, "motorway"), np.array([[0.0, 0.0], [200.0, 0.0]]),
                np.array([10.0, 11.0]), 0.0)
        ramp = ("b", Spec(13.0, "paved", False, "motorway"), np.array([[200.0, 1.5], [0.0, 1.5]]),
                np.array([11.0, 10.0]), 0.0)
        (i, j, mid, width), = roads.twin_tunnels([wide, ramp])
        lo, hi = mid[:, 1] - width / 2, mid[:, 1] + width / 2
        self.assertTrue((lo <= -15.0 + 1e-6).all() and (hi >= 15.0 - 1e-6).all(), (lo, hi))
        self.assertAlmostEqual(width, 30.0)
        # (side by side, 10 m and 20 m wide, 18 m apart: from -5 to 28)
        wb = ("b", Spec(20.0, "paved", False, "motorway"), np.array([[200.0, 18.0], [0.0, 18.0]]),
              np.array([11.0, 10.0]), 0.0)
        na = ("a", Spec(10.0, "paved", False, "motorway"), wide[2], wide[3], 0.0)
        (_i, _j, mid, width), = roads.twin_tunnels([na, wb])
        self.assertAlmostEqual(width, 33.0)
        self.assertTrue(np.allclose(mid[:, 1], 11.5))
        with mock.patch.object(roads, "TWIN_SPAN", False):
            (_i, _j, mid, width), = roads.twin_tunnels([na, wb])
            self.assertAlmostEqual(width, 33.0)
            self.assertTrue(np.allclose(mid[:, 1], 9.0), "as before: halfway between the lines")
        tw = roads.twin_tunnels(self.parts())
        self.assertTrue(np.allclose(tw[0][2][:, 1], 4.75), "twins of one width as before")

    def test_converging_twins_tube_widens_to_both_floors(self):
        # (TWIN_TAPER, the Shuto Expressway's Ukishima junction, 2026-12-22: two ramps 13.1 m and 15.5 m wide meeting
        # at one joint 65 m inside, 10.6 m apart at their mouths, got one 18.1 m tube (the median of their spans): each
        # floor's outer edge 1.2 m through its wall, the ground cut round it open to the void, 18 squares a mouth)
        a = ("a", Spec(13.0, "paved", False, "motorway"), np.array([[0.0, 0.0], [120.0, 0.0]]),
             np.array([10.0, 11.0]), 0.0)
        b = ("b", Spec(15.0, "paved", False, "motorway"), np.array([[120.0, 0.5], [0.0, 10.0]]),
             np.array([11.0, 10.0]), 0.0)
        T = types.SimpleNamespace(parts=lambda cells, box: [a, b])
        (_i, _j, _mid, width), = roads.twin_tunnels([a, b])

        def outside(chunks):
            """The floors' outer edge points (every 2 m) farther from the tube's line than its walls."""
            shell, = [c for c in chunks if c.get("tube_only")]
            verts = roadmesh.tunnel([shell], (0.0, 0.0, 0.0))[0]
            bad = 0
            for x in np.arange(2.0, 110.0, 2.0):
                at = verts[np.abs(verts[:, 0] - x) < 1.0]
                lo, hi = float(at[:, 1].min()), float(at[:, 1].max())
                yb = 10.0 - 9.5 * x / 120.0
                bad += (-6.5 - roadmesh.TUNNEL_SHOULDER < lo - 0.05) + (yb + 7.5 + roadmesh.TUNNEL_SHOULDER > hi + 0.05)
            return bad
        box = (-10.0, -30.0, 130.0, 40.0)
        self.assertEqual(outside(roads._tunnel_chunks(T, [], box)), 0)
        with mock.patch.object(roads, "TWIN_TAPER", False):
            self.assertGreater(outside(roads._tunnel_chunks(T, [], box)), 5, "as before: the edges through its walls")
        shell, = [c for c in roads._tunnel_chunks(T, [], box) if c.get("tube_only")]
        self.assertGreaterEqual(min(shell["ws"]), width - 1e-6, "never narrower than its width")
        # (twins running parallel: no taper, as before)
        p, q = self.parts()
        T2 = types.SimpleNamespace(parts=lambda cells, box: [p, q])
        shell, = [c for c in roads._tunnel_chunks(T2, [], (-10.0, -30.0, 210.0, 40.0)) if c.get("tube_only")]
        self.assertNotIn("ws", shell)

    def test_own_sections_and_continuations_not_twins(self):
        # CA-1's northbound Tom Lantos bore: a 4 m low-arch section at its portal, then the 1.3 km tube, paired as
        # twins, the tube left out (2026-11-09)
        sp = Spec(5.8, "paved", False, "trunk")
        stub = ("w.0#0", sp, np.array([[0.0, 0.0], [4.0, 0.0]]), np.array([10.0, 10.1]), 0.0)
        tube = ("w.0#1", sp, np.array([[4.0, 0.0], [600.0, 0.0]]), np.array([10.1, 22.0]), 0.0)
        self.assertEqual(roads.twin_tunnels([stub, tube]), [], "one tunnel's own sections")
        other = ("v.0#0", sp, np.array([[0.0, 0.0], [4.0, 0.0]]), np.array([10.0, 10.1]), 0.0)
        self.assertEqual(roads.twin_tunnels([other, tube]), [], "another segment going on from its end")
        # (twin bores still pair when one is mapped as several sections)
        a, b = self.parts()
        self.assertEqual(len(roads.twin_tunnels([("a.0#1",) + a[1:], ("b.0#0",) + b[1:]])), 1)

    def test_a_twin_tubes_mouth_keeps_the_ground_over_its_vault(self):
        # (TWIN_MOUTH_CAP, the Ted Williams Tunnel's south mouths, 2026-12-21: the shared tube's mouth band was cut
        # whatever the height, the ground over the vault behind its portal face cut away up to 4.5 m in: the void seen
        # from above)
        parts = self.parts(length=60.0)
        n, sq = 80, 1.0

        def holes(ground):
            u = np.full((n, n), ground)
            return roads.tunnel_hole_mask(parts, u, 0.0, 0.0, sq)
        self.assertFalse(holes(25.0).any(), "the hill over the vault stays")
        self.assertTrue(holes(13.0).any(), "the opening's ground between floor and vault is cut still")
        with mock.patch.object(roads, "TWIN_MOUTH_CAP", False):
            self.assertTrue(holes(25.0).any(), "as before")

    def test_chunks_one_tube_round_both(self):
        class T:
            def __init__(self, parts):
                self._p = parts

            def parts(self, cells, exact):
                return self._p
        ch = roads._tunnel_chunks(T(self.parts()), [], (-50.0, -50.0, 300.0, 300.0))
        tubes = [c for c in ch if c.get("tunnel") and not c.get("no_tube")]
        self.assertTrue(tubes and all(c.get("tube_only") and not c.get("deck") for c in tubes))
        floors = [c for c in ch if c.get("no_tube")]
        self.assertEqual(len({round(c["n"][0][1], 1) for c in floors}), 2, "both carriageways' floors")
        self.assertTrue(all(c.get("deck") for c in floors))
        mesh = roadmesh.tunnel(ch, (0.0, 0.0, 0.0))
        self.assertIsNotNone(mesh)
        P = mesh[0]
        self.assertLess(float(P[:, 1].min()), -5.5)     # the walls outside both carriageways
        self.assertGreater(float(P[:, 1].max()), 9.5 + 5.5)

    def test_a_row_of_four_underwater_bores_one_tube(self):
        # (t1g, UNDERWATER_BOX) Fort McHenry's four 14 m bores 11-15 m apart: twin_tunnels paired two and two, the
        # inner tubes' walls in the neighbouring bores' lanes; a row of solved underwater bores is one tube round all
        sp = Spec(14.0, "paved", True, "motorway")
        ys, x0s = (0.0, 11.3, 25.9, 36.6), (0.0, 4.5, 9.0, 13.5)
        parts = [(f"w{k}.0#0", sp, np.array([[x0, y], [400.0, y]]), np.array([-3.0, -3.0]), 0.0)
                 for k, (y, x0) in enumerate(zip(ys, x0s))]

        class T:
            subsea = frozenset(f"w{k}.0" for k in range(4))

            def parts(self, cells, exact):
                return parts
        with mock.patch.object(roads, "UNDERWATER_BOX", True):
            ch = roads._tunnel_chunks(T(), [], (-50.0, -50.0, 450.0, 100.0))
            rows = roads.bore_rows(parts, T.subsea)
            self.assertEqual(roads.bore_rows(parts, frozenset()), [], "not solved underwater: none")
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0][0], [0, 1, 2, 3])
        tubes = [c for c in ch if c.get("tunnel") and not c.get("no_tube")]
        self.assertTrue(tubes and all(c.get("tube_only") for c in tubes))
        self.assertEqual({round(float(c["w"]), 3) for c in tubes}, {36.6 + 14.0})
        floors = [c for c in ch if c.get("no_tube")]
        self.assertEqual(len({round(c["n"][0][1], 1) for c in floors}), 4)
        self.assertTrue(all(c.get("twin_floor") for c in floors))
        # off (the default mode): paired two and two as before
        ch0 = roads._tunnel_chunks(T(), [], (-50.0, -50.0, 450.0, 100.0))
        self.assertGreater(len({round(float(c["w"]), 3) for c in ch0 if c.get("tube_only")}), 0)
        self.assertFalse(any(c.get("twin_floor") for c in ch0))

    def test_holes_round_both_and_their_mouths(self):
        parts = self.parts()
        n, sq = 128, 2.0
        u = np.full((n, n), 30.0)                       # a hill over them: the tubes' insides are not cut ...
        xs = 110.0 - n * sq / 2 + np.arange(n) * sq
        m = roads.tunnel_hole_mask(parts, u, 110.0, 0.0, sq)
        ys = 0.0 - n * sq / 2 + np.arange(n) * sq
        mid_row = int(np.argmin(np.abs(ys - 4.75)))
        self.assertFalse(m[mid_row, (xs > 20) & (xs < 200)].any())
        # ... but the shared mouth is, between them too: the ground left there up to the vault (TWIN_MOUTH_CAP; before
        # it, whatever the height)
        u2 = u.copy()
        u2[:, xs < 6] = 13.0
        m = roads.tunnel_hole_mask(parts, u2, 110.0, 0.0, sq)
        self.assertTrue(m[mid_row, (xs > 0) & (xs < 4)].any(), "... but the shared mouth is, between them too")
        with mock.patch.object(roads, "TWIN_MOUTH_CAP", False):
            m = roads.tunnel_hole_mask(parts, u, 110.0, 0.0, sq)
        self.assertTrue(m[mid_row, (xs > 0) & (xs < 4)].any(), "as before: whatever the height")


class FloorAt(unittest.TestCase):
    def test_in_the_tube_and_beside_it(self):
        # a teleport into a park arch: the car on its floor, not the soil over it
        part = ("a", Spec(7.0, "paved", False, "residential"), np.array([[-20.0, 0.0], [20.0, 0.0]]),
                np.array([10.0, 12.0]), 0.0)
        self.assertAlmostEqual(roads.tunnel_floor_at([part], 0.0, 1.0), 11.0)
        self.assertIsNone(roads.tunnel_floor_at([part], 0.0, 3.5 + roadmesh.TUNNEL_SHOULDER + 0.5))
        self.assertIsNone(roads.tunnel_floor_at([part], 25.0, 0.0), "past its portal")


class SegmentalArch(unittest.TestCase):
    def test_low_vault_is_a_shallow_arc(self):
        sec = roadmesh._tunnel_section(6.0, 5.0, low=True)
        top = sec[:, 1].max()
        self.assertAlmostEqual(top, 5.0)
        vault = sec[2:-2]
        self.assertAlmostEqual(vault[0, 1], 5.0 * (1 - roadmesh.LOW_RISE))
        self.assertAlmostEqual(abs(vault[0, 0]), 6.0)
        # a circular arc: one radius from one centre on the axis
        r = (36 + (5.0 * roadmesh.LOW_RISE) ** 2) / (2 * 5.0 * roadmesh.LOW_RISE)
        d = np.hypot(vault[:, 0], vault[:, 1] - (5.0 - r))
        self.assertTrue(np.allclose(d, r))

class PortalClearTest(unittest.TestCase):
    """GitHub #2: an underpass under the E6 in Norway mapped to end 0.7 m off the carriageway: its floor rose to the
    road's level at that end and its portal stood across the lanes."""

    def ends(self, lines, classes, flags):
        from test_roads import features, LAT, LON, M_LAT, M_LON
        f = features(lines, classes, flags=flags)
        out = []
        for ring in roads.tunnel_parts(f, 0):
            out.append([((p[0] - LON) * M_LON, (p[1] - LAT) * M_LAT) for p in (ring[0], ring[-1])])
        return out

    def test_end_under_a_road_carried_past_it(self):
        with mock.patch.object(roads, "MAPPED_RANGES", lambda: False):     # (the default mode's rule)
            (a, b), = self.ends([[(0, -40), (0, 7)], [(-200, 0), (200, 0)]], ["service", "trunk"], [(0, "is_tunnel")])
        hw = roads.carriageway("trunk", "paved", False) / 2
        self.assertAlmostEqual(a[1], -40.0, delta=0.1, msg="the far end stays")
        self.assertGreaterEqual(b[1], hw + grading.T_MAX - 0.1, "past the road's graded ground")
        self.assertLessEqual(b[1], 7.0 + roads.PORTAL_EXTEND_MAX_M + 0.1)
        self.assertAlmostEqual(b[0], 0.0, delta=0.1, msg="straight on")

    def test_road_beside_it_not_over_it(self):
        (a, b), = self.ends([[(0, -60), (0, -10)], [(8, -100), (8, 100)]], ["service", "trunk"], [(0, "is_tunnel")])
        self.assertAlmostEqual(a[1], -60.0, delta=0.1)
        self.assertAlmostEqual(b[1], -10.0, delta=0.1)

    def test_mapped_ranges_keep_the_mapped_end(self):
        """(t1k) BNE_ROADSYS=surface (roads.MAPPED_RANGES: the map's tag strictly): the end under the road stays where
        it is mapped (it was carried 11 m on over the road beside it, Mysen's E18 underpass)."""
        with mock.patch.object(roads, "MAPPED_RANGES", lambda: True):
            (a, b), = self.ends([[(0, -40), (0, 7)], [(-200, 0), (200, 0)]], ["service", "trunk"], [(0, "is_tunnel")])
        self.assertAlmostEqual(a[1], -40.0, delta=0.1)
        self.assertAlmostEqual(b[1], 7.0, delta=0.1)


class FloorPadTest(unittest.TestCase):
    def test_a_padded_floor_slab_is_wider_than_its_carriageway(self):
        """(t1k) roads.BOX_FLOOR_PAD_M: a tunnel floor's slab ("slab_pad") reaches that far past its carriageway each
        side (a crack along the lanes where its edge stood short of the tube's shoulders or the next section's)."""
        c = {"m": "asphalt", "w": 7.0, "tl": 10.0, "p": 0, "deck": True, "fixed": True,
             "n": [[0.0, 0.0, 1.0], [20.0, 0.0, 1.0]]}
        (l0, r0, *_), = [r for r in roadmesh.ribbons([c])]
        (l1, r1, *_), = [r for r in roadmesh.ribbons([{**c, "slab_pad": roads.BOX_FLOOR_PAD_M}])]
        self.assertTrue(np.allclose(l0[:, 1] - r0[:, 1], 7.0))
        self.assertTrue(np.allclose(l1[:, 1] - r1[:, 1], 7.0 + 2 * roads.BOX_FLOOR_PAD_M))


class KeepEdgesTest(unittest.TestCase):
    def test_a_floor_in_its_own_tube_keeps_its_width_under_a_deck_over_it(self):
        """(t1k) roadmesh.trim_overlaps: a tunnel floor in its own tube ("keep_edges") is not pulled in under another
        deck running along it 1.5 m over it (its tube is built at its whole width); that deck still is."""
        lo = {"m": "asphalt", "w": 8.0, "tl": 10.0, "p": 0, "deck": True, "fixed": True, "fid": "lo",
              "n": [[0.0, 0.0, 1.0], [40.0, 0.0, 1.0]]}
        hi = {**lo, "fid": "hi", "n": [[0.0, 6.0, 2.5], [40.0, 6.0, 2.5]]}

        def widths(chunks):
            got = roadmesh.trim_overlaps(roadmesh.ribbon_pairs(chunks))
            return [float(np.max(np.hypot(*(r[0] - r[1]).T))) for r, _c in got]
        w_lo, w_hi = widths([lo, hi])
        self.assertLess(w_lo, 8.0 - 1e-6, "pulled in, as before")
        w_lo2, w_hi2 = widths([{**lo, "keep_edges": True}, hi])
        self.assertAlmostEqual(w_lo2, 8.0, places=6)
        self.assertAlmostEqual(w_hi2, w_hi, places=6)


class LanesInBoxTest(unittest.TestCase):
    """(t1k) The safety net: any sample of a public road's carriageway under an underwater box's roof, over its floor
    and short of the road's clearance (TunnelProfiles._lanes_in_box, earthfast tunnel_lanes_in_box), builds the network
    as without the box; one on the box's floor, on its roof, past its end or a footway does not. The ground roads at
    their built heights (the road stage's grading, not the raw terrain)."""

    def _profiles(self, ground_z, built_z=None):
        import threading
        tp = object.__new__(roads.TunnelProfiles)
        tp._tls = threading.local()
        tp._gcls = {("svc", "g"): "service", ("walk", "g"): "footway", ("st", "g"): "residential"}
        tp._hw = {("svc", "g"): 1.75, ("walk", "g"): 1.0, ("st", "g"): 3.5}
        tp._ground = lambda xy: np.full(len(xy), ground_z)
        if built_z is not None:         # (a grading: the road stage's heights, the terrain under them raw)
            tp.stage = lambda la, lo: None
            tp.raw = lambda la, lo: None
            tp._stage_ground = lambda xy: np.full(len(xy), built_z)
            tp._raw_ground = lambda xy: np.full(len(xy), ground_z)
        return tp

    def _net(self, tp, th):
        main = roads.Spec(7.0, "paved", False, "motorway", False)
        bore = ("bore", 0)
        pool = {bore: (main, np.array([[0.0, 0.0], [50.0, 0.0], [100.0, 0.0]]))}
        tp._tls.staged = {bore: ([(0, 2, 2 if th > 6 else 1)], {0: (1, th, None, (True, True), None)}, True, {}, None,
                                 True)}
        return [bore], pool, {bore: np.array([-5.0, -5.0, -5.0])}, [np.array([-5.0, -5.0, -5.0])]

    def _check(self, tp, ground, th=roadmesh.TUNNEL_H):
        # (a full tube by default, its roof 1.8 m: the blocks raise no ground over it)
        comp, pool, uwf, zs = self._net(tp, th)
        return tp._lanes_in_box(comp, pool, uwf, zs, ground)

    def test_a_lane_under_the_roof_falls_back_one_over_it_or_on_foot_not(self):
        beside = {("svc", "g"): [np.array([[10.0, 3.0], [60.0, 3.0]])]}
        for gz, want in ((-1.0, True), (2.0, False), (-4.9, False)):
            self.assertEqual(self._check(self._profiles(gz), beside), want, gz)
        tp = self._profiles(-1.0)
        self.assertFalse(self._check(tp, {("walk", "g"): [np.array([[10.0, 3.0], [60.0, 3.0]])]}),
                         "a footway is no public road's lane")
        self.assertFalse(self._check(tp, {("svc", "g"): [np.array([[106.0, 0.0], [140.0, 0.0]])]}),
                         "a road going on from the box's end, past its roof, is no lane under it")

    def test_a_skew_crossing_clipping_the_box_s_corner(self):
        # (a service road at 45 degrees over the box's far corner: under 3 m of its centre line under the roof)
        tp = self._profiles(-1.0)
        self.assertTrue(self._check(tp, {("svc", "g"): [np.array([[93.0, 10.0], [108.0, -5.0]])]}))

    def test_an_edge_only_intrusion(self):
        # (a 7 m street beside the box: its centre line 7 m off, outside the roof's 5 m span, its edge 3.5 m off)
        half = 3.5 + 1.2 + roads.TunnelProfiles.LANE_BOX_WALL_M
        self.assertGreater(7.0, half)
        self.assertTrue(self._check(self._profiles(-1.0), {("st", "g"): [np.array([[10.0, 7.0], [60.0, 7.0]])]}))
        self.assertFalse(self._check(self._profiles(-1.0), {("st", "g"): [np.array([[10.0, 9.0], [60.0, 9.0]])]}),
                         "its edge 5.5 m off: outside")

    def test_the_built_height_not_the_raw_terrain(self):
        # (the raw terrain over the roof, the road stage's cut taking the street under it)
        street = {("svc", "g"): [np.array([[10.0, 3.0], [60.0, 3.0]])]}
        self.assertFalse(self._check(self._profiles(2.0), street), "on the raw terrain: over the roof")
        self.assertTrue(self._check(self._profiles(2.0, built_z=-1.0), street), "as built: under it")

    def test_a_lane_between_a_row_s_bores_is_under_the_tube_round_them(self):
        # (t1k, Codex round 2: the meshes build one tube round a row of three side-by-side underwater bores, tube_groups;
        # a lane in the gap between two bores' own spans (10.3 m apart: 0.3 m, the row's widest) lies under that tube's
        # roof, and the net checks it there)
        tp = self._profiles(-2.0)               # (3 m over the floors, the row tube's vault 3.5 m over it there)
        main = roads.Spec(7.0, "paved", False, "motorway", False)
        x = np.arange(0.0, 101.0, 10.0)
        comp, pool, uwf, zs = [], {}, {}, []
        for j, y in enumerate((0.0, 10.3, 20.6)):
            k = (f"bore{j}", 0)
            comp.append(k)
            pool[k] = (main, np.c_[x, np.full(len(x), y)])
            uwf[k] = np.full(len(x), -5.0)
            zs.append(np.full(len(x), -5.0))
        tp._tls.staged = {k: ([(0, len(x) - 1, 2)], {0: (2, roadmesh.TUNNEL_H, None, (True, True), None)}, True, {},
                              None, True) for k in comp}
        own = 3.5 + roadmesh.TUNNEL_SHOULDER + roads.TunnelProfiles.LANE_BOX_WALL_M
        self.assertLess(own, 5.07)                  # (the lane's edges 5.07 m and 5.23 m off the first bore's line)
        self.assertLess(5.23, 10.3 - own)
        gap = {("svc", "g"): [np.array([[20.0, 5.15], [80.0, 5.15]])]}
        tp._hw[("svc", "g")] = 0.08
        self.assertEqual(len(roads.tube_groups([(f"bore{j}.0#0", main, pool[k][1], zs[j], None)
                                                for j, k in enumerate(comp)],
                                               {f"bore{j}.0" for j in range(3)})[0]), 1, "one row")
        self.assertTrue(tp._lanes_in_box(comp, pool, uwf, zs, gap), "under the row's tube between the bores")
        self.assertFalse(tp._lanes_in_box(comp, pool, uwf, zs, {("svc", "g"): [np.array([[20.0, 60.0],
                                                                                       [80.0, 60.0]])]}))

    def test_diverging_member_meets_the_shared_wall_at_floor_height(self):
        tp = self._profiles(10.0)
        comp, pool, uwf, zs = self._net(tp, 5.0)
        k = ("second", 0)
        sp, axis = pool[comp[0]]
        second = axis + [0.0, 8.0]
        pool[k] = (sp, second)
        uwf[k] = zs[0].copy()
        tp._tls.staged[k] = tp._tls.staged[comp[0]]
        comp.append(k)
        zs.append(uwf[k])
        # Isolate the clearance check on the same shared tube in both cases.
        shell = np.c_[axis + [0.0, 4.0], zs[0]]
        with mock.patch.object(roads, "tube_groups", return_value=([], [(0, 1, shell, 15.0)])):
            self.assertFalse(tp._lanes_in_box(comp, pool, uwf, zs, {}))
            second[-1, 1] += 5.0
            with mock.patch.object(roads, "_shell_lines", return_value=[(0, True, 15., shell, shell)]):
                self.assertTrue(tp._lanes_in_box(comp, pool, uwf, zs, {}))
            self.assertTrue(tp._lanes_in_box(comp, pool, uwf, zs, {}), "the outside branch cannot clear both walls")

    def test_shared_box_ends_at_a_diverging_lane_and_the_next_box_survives(self):
        tp = self._profiles(10.0)
        sp = Spec(7.0, "paved", False, "motorway")
        x = np.arange(0.0, 101.0, 5.0)
        paths = [np.c_[x, x * 0], np.c_[x, x * 0 + 9],
                 np.array([[60., 9.], [100., 21.]]), np.array([[100., 0.], [170., 0.]])]
        comp = [(fid, 0) for fid in ("a", "b", "ramp", "continuation")]
        zs = [np.full(len(xy), -5.0) for xy in paths]
        pool = {k: (sp, xy) for k, xy in zip(comp, paths)}
        tp._tls.staged = {k: ([(0, len(xy) - 1, 1)], {0: (1, 5.0, None, (True, False), None)},
                              True, {}, None, True) for k, xy in zip(comp, paths)}
        self.assertTrue(tp._lanes_in_box(comp, pool, dict(zip(comp, zs)), zs, {}),
                        "the candidate has a gap on the ramp despite the surviving mainline and continuation")
        parts = [(tp._part_id(k) + "#0", sp, xy, z, 0.) for k, xy, z in zip(comp, paths, zs)]
        view = types.SimpleNamespace(parts=lambda cells, box: parts, subsea={tp._part_id(k) for k in comp},
                                     height=lambda fid: 5., mouth=lambda fid: (True, False))
        with mock.patch.object(roads, "UNDERWATER_BOX", True):
            chunks = roads._tunnel_chunks(view, [], (-5., -30., 175., 30.))
        shell = [c for c in chunks if c.get("tube_only") and c["w"] > sp.width]
        self.assertTrue(shell)
        end = max(c["n"][-1][0] for c in shell if c["n"][0][0] == 0.)
        self.assertGreater(end, 40.)
        self.assertLessEqual(end, 70.)
        self.assertFalse(any(c["portal"][-1] for c in shell if c["n"][-1][0] == end))
        self.assertTrue(any(c.get("tube_only") and c["w"] == sp.width and c["n"][0][0] >= end
                            and c["n"][0][1] == 0. for c in chunks), "the clear branch resumes in its own tube")
        floors = [c for c in chunks if c.get("deck") and c.get("twin_floor")]
        self.assertEqual(sum(c["n"][-1][0] == 100. for c in floors if c.get("no_tube")), 2)
        self.assertTrue(any(c["n"][-1][0] == 170. and not c.get("no_tube") for c in floors))
        self.assertTrue(all(p[2] == -5. for c in floors for p in c["n"]))

    def test_cut_roofs_cover_every_closed_lane_between_mismatched_vertices(self):
        tp = self._profiles(10.)
        sp = Spec(4., "paved", False, "residential")
        comp = [(name, 0) for name in ("left", "right", "approach")]
        paths = [np.array([[0., y], [50., y], [100., y]]) for y in (-4., 4.)]
        paths.append(np.array([[85., 8.], [85., 12.]]))  # an open lane crosses the outer shared wall only
        zs = [np.full(len(xy), -5.) for xy in paths]
        pool = {k: (sp if i < 2 else Spec(0.2, "paved", False, "service"), paths[i])
                for i, k in enumerate(comp)}
        closed = ([(0, 2, 1)], {0: (1, 5., None, (False, False), None)}, True, {}, None, True)
        tp._tls.staged = {comp[0]: closed, comp[1]: closed, comp[2]: ([(0, 1, 0)], {}, False, {}, None, False)}
        floors = dict(zip(comp[:2], zs[:2]))
        shell = np.array([[0., 0., -5.], [60., 0., -5.], [100., 0., -5.]])
        parts = [(tp._part_id(k) + "#0", pool[k][0], xy, z, 0.) for k, xy, z in zip(comp, paths, zs)]
        view = types.SimpleNamespace(parts=lambda *_: parts[:2], open_parts=lambda *_: parts[2:],
                                     subsea={tp._part_id(k) for k in floors}, height=lambda _: 5.,
                                     mouth=lambda _: (False, False))
        with mock.patch.object(roads, "tube_groups", return_value=([], [(0, 1, shell, 16.)])):
            self.assertFalse(tp._lanes_in_box(comp, pool, floors, zs, {}))
            with mock.patch.object(roads, "UNDERWATER_BOX", True):
                chunks = roads._tunnel_chunks(view, [], (-1., -20., 101., 20.))
            emitted = [np.asarray(c["n"]) for c in chunks if c.get("tube_only")]
            for y in (-4., 4.):
                intervals = sorted((r[0, 0], r[-1, 0]) for r in emitted if r[0, 1] in (0., y))
                self.assertEqual(intervals, [(0., 60.), (60., 100.)])
            # A 1 cm gap between samples on just the right lane rejects the entire cut.
            shells = roads._shell_lines
            def gap(*args):
                for owner, shared, w, original, run in shells(*args):
                    if owner == 1 and not shared:
                        run = run.copy()
                        run[0, 0] += 0.01
                    yield owner, shared, w, original, run
            with mock.patch.object(roads, "_shell_lines", gap):
                self.assertTrue(tp._lanes_in_box(comp, pool, floors, zs, {}))

    def test_packed_row_closes_the_missing_span_when_individual_walls_do_not_fit(self):
        x = np.array([0., 30., 60., 100.])
        z = np.full(len(x), -5.)
        shell = np.c_[x, 0. * x, z]
        sp = Spec(6., "paved", False, "motorway")
        parts = [(str(i), sp, np.c_[x, i * np.array([6., 6., 8., 8.])], z, None) for i in (-1, 0, 1)]
        runs = list(roads._shell_lines(parts, (0, 1, 2), shell, 17.2, 1, roads._shell_lanes(parts),
                                       lambda _: 5., lambda _: (0., 0.)))
        self.assertEqual([(shared, w) for _, shared, w, _, _ in runs], [(True, 17.2), (True, 22.)])
        np.testing.assert_array_equal(runs[0][-1][-1], runs[1][-1][0])
        roofs = roads._roof_arrays([(r, w, 5.) for _, _, w, _, r in runs])
        for _, _, xy, z, _ in parts:
            self.assertTrue(roads.fast._ef.tunnel_roofs_cover(np.c_[xy, z], *roofs, [0., 0.], roads.TWIN_DZ_M))

    def test_short_terminal_branch_uses_only_its_own_mouth_transition(self):
        sp = Spec(4., "paved", False, "residential")
        axis = np.array([[0., 0., -5.], [50., 0., -5.], [61., 0., -5.]])
        shell = axis.copy()
        shell[1, 0] = 60.
        parts = [(str(i), sp, axis[:, :2] + [0., y], axis[:, 2], None) for i, y in enumerate((-4., 4.))]
        crossing = ("open", Spec(.2, "paved", False, "service"), np.array([[60.5, 8.], [60.5, 12.]]),
                    np.full(2, -5.), None)
        runs = list(roads._shell_lines(parts, (0, 1), shell, 16., 0, roads._shell_lanes([*parts, crossing]),
                                       lambda _: 5., lambda q: (0., 3.) if q == 0 else (3., 0.)))
        self.assertEqual([(owner, shared, run[0, 0], run[-1, 0]) for owner, shared, _, _, run in runs],
                         [(0, True, 0., 60.), (1, False, 60., 61.)])

    def test_coverage_requires_the_lane_floor_and_an_actual_mouth_band(self):
        lane = np.array([[0., 0., -5.], [50., 0., -5.]])
        roof = lane.copy()
        roof[0, 0] = 3.
        packed = roads._roof_arrays([(roof, 7., 5.)])
        cover = roads.fast._ef.tunnel_roofs_cover
        self.assertTrue(cover(lane, *packed, [3., 0.], roads.TWIN_DZ_M))
        self.assertFalse(cover(lane, *packed, [0., 3.], roads.TWIN_DZ_M))
        self.assertFalse(cover(lane + [0., 0., -8.], *packed, [3., 0.], roads.TWIN_DZ_M))
        r, _, w, h = packed
        for invalid in ((r[:, :2], [0, 2], w), (r, [0, 3], w), (r, [0, 2], [np.nan])):
            with self.assertRaises(ValueError):
                cover(lane, invalid[0], np.array(invalid[1]), np.array(invalid[2]), h, [0., 0.], 2.)
        with self.assertRaises(ValueError):
            cover(lane * np.nan, *packed, [0., 0.], 2.)

    def test_over_a_low_box_the_blocks_raise_the_ground_over_its_roof(self):
        # (arch_raise: ARCH_SOIL_MIN over a low box's roof, cut to its floor at its mouths: no lane under it)
        street = {("svc", "g"): [np.array([[10.0, 3.0], [60.0, 3.0]])]}
        self.assertFalse(self._check(self._profiles(-1.0), street, th=5.0))


class RoadStageSamplerTest(unittest.TestCase):
    """(t1k, Codex round 2) The tunnels' stores read the road stage point by point (grading.roads_ground_points): a
    point's height the same whatever other points it is asked with, and on either side of a planning region's edge."""

    def test_the_same_heights_alone_or_together_across_a_region_edge(self):
        class Planner:
            def __init__(self, off):
                self.off = off

            def apply(self, la, lo, base, lift, roads_only=False):
                # (a batch's plans are every cell its points reach: here the height moves with the batch's size)
                return np.asarray(base, np.float64) + self.off + 0.01 * len(base)

        class Store:
            planners = {0: Planner(1.0), 1: Planner(2.0)}

            def planners_of(self, la, lo):
                return [(self.planners[int(float(np.asarray(lo).ravel()[0]) > 0.0)], None)]

        g = types.SimpleNamespace(store=Store())
        la = np.array([10.0, 10.0, 10.0, 10.0])
        lo = np.array([-0.002, -0.001, 0.001, 0.002])
        base = np.array([5.0, 6.0, 7.0, 8.0])
        together = grading.roads_ground_points(g, la, lo, base)
        alone = np.array([grading.roads_ground_points(g, la[q:q + 1], lo[q:q + 1], base[q:q + 1])[0] for q in range(4)])
        np.testing.assert_array_equal(together, alone)
        np.testing.assert_array_equal(together, base + np.array([1.0, 1.0, 2.0, 2.0]) + 0.01)

    def test_the_stores_reach_one_fallback_decision(self):
        # (the grading's store reads the road stage through its planner (_roads_ground), a block's or a tile's through
        # the grader over the store (TunnelProfiles.stage): both roads_ground_points, so a lane across a region's edge
        # gets the same heights, asked in any grouping, and the same verdict whichever store solved the network)
        import threading
        from test_roads import FRAME, LON

        class Planner:
            def __init__(self, off, store=None):
                self.off, self.store = off, store

            def apply(self, la, lo, base, lift, roads_only=False):
                return np.asarray(base, np.float64) + self.off - 0.01 * len(base)

        class Store:
            def __init__(self):
                self.p = {0: Planner(-4.0, self), 1: Planner(-3.5, self)}

            def planners_of(self, la, lo):
                return [(self.p[int(float(np.asarray(lo).ravel()[0]) > LON)], None)]

        store = Store()
        grader = types.SimpleNamespace(store=store)     # (the blocks' and the tiles' g: the grader over the store)
        raw = lambda la, lo: np.full(np.shape(la), 3.0)      # noqa: E731
        stages = {"grading": lambda la, lo: grading.roads_ground_points(store.p[0], la, lo, raw(la, lo)),
                  "block": lambda la, lo: grading.roads_ground_points(grader, la, lo, raw(la, lo))}
        xy = np.c_[np.linspace(-40.0, 40.0, 81), np.full(81, 3.0)]
        got, verdicts = {}, {}
        for name, stage in stages.items():
            tp = object.__new__(roads.TunnelProfiles)
            tp.frame, tp.stage, tp.raw = FRAME, stage, raw
            got[name] = (tp._stage_ground(xy), np.concatenate([tp._stage_ground(xy[:30]), tp._stage_ground(xy[30:])]))
            tp._tls = threading.local()
            tp._gcls, tp._hw = {("svc", "g"): "service"}, {("svc", "g"): 1.75}
            comp, pool, uwf, zs = LanesInBoxTest()._net(tp, roadmesh.TUNNEL_H)
            pool[comp[0]] = (pool[comp[0]][0], np.array([[-50.0, 0.0], [0.0, 0.0], [50.0, 0.0]]))
            verdicts[name] = tp._lanes_in_box(comp, pool, uwf, zs, {("svc", "g"): [xy]})
        np.testing.assert_array_equal(got["grading"][0], got["grading"][1])
        np.testing.assert_array_equal(got["grading"][0], got["block"][0])
        np.testing.assert_array_equal(got["block"][0], got["block"][1])
        self.assertEqual(verdicts["grading"], verdicts["block"])
        self.assertTrue(verdicts["grading"], "the lane east of the edge (0.5 m higher) is under the roof too")


class DipForCrossingsTest(unittest.TestCase):
    """(t1k) A low tube's floor goes down by what every road crossing over it lacks, wholly under each crossing (a
    crossing in the dip's eased stretch near a mouth too), and the final floor and vault are checked against each:
    else the section is open road (TunnelProfiles._dip_for)."""

    def _tp(self, road_z):
        tp = object.__new__(roads.TunnelProfiles)
        tp._ground = lambda pts: np.full(len(pts), road_z)
        return tp

    def test_a_crossing_in_the_eased_stretch_gets_the_whole_dip(self):
        s = np.arange(0.0, 241.0, 1.0)
        xy = np.c_[s, np.zeros(len(s))]
        floor = np.full(len(s), 0.0)
        cover = np.full(len(s), 20.0)
        a, b = 80, 160                       # (the section; the crossing 2 m inside its start: ARCH_SIZE_SKIP_M)
        ground = {("x", "g"): [np.array([[82.0, -20.0], [82.0, 20.0]])]}
        need = 4.5
        tp = self._tp(4.0)                   # (the road over it 4 m over the floor: 1.2 m short for a 4.5 m tube)
        got = tp._dip_for(s, floor, cover, a, b, 1, need, math.inf, (False, False), xy, ground)
        self.assertIsNotNone(got)
        self.assertLessEqual(float(np.interp(82.0, s, got)) + need + roads.BORE_FIT_M, 4.0 + 1e-6,
                             "the vault under the crossing by BORE_FIT_M")
        # (a crossing the floor cannot go down for, the section's start a joint: open road)
        self.assertIsNone(tp._dip_for(s, floor, cover, a, b, 1, need, math.inf, (True, False), xy, ground))

    def test_a_later_section_reads_each_crossing_at_its_own_floor(self):
        # (BORE_FIT_ARC, 2026-12-21: the crossings' arcs from the section's start against the part's s: a section past
        # the part's first read every crossing at its first floor, here 0 m for the 8 m under the road)
        s = np.arange(100.0, 201.0, 1.0)
        xy = np.c_[s, np.zeros(len(s))]
        floor = (s - 100.0) / 10.0
        ground = {("x", "g"): [np.array([[180.0, -20.0], [180.0, 20.0]])]}
        tp = self._tp(15.0)
        self.assertAlmostEqual(tp._bore_fit(xy, s, floor, ground), 15.0 - 8.0 - roads.BORE_FIT_M, places=6)
        self.assertAlmostEqual(tp._bore_fit(xy, s - 100.0, floor, ground), 15.0 - 8.0 - roads.BORE_FIT_M, places=6)
        with mock.patch.object(roads, "BORE_FIT_ARC", False):
            self.assertAlmostEqual(tp._bore_fit(xy, s, floor, ground), 15.0 - 0.0 - roads.BORE_FIT_M, places=6,
                                   msg="as before")

    def test_the_cover_s_room_below_zero_is_lowered_by_all_of_it(self):
        s = np.arange(0.0, 501.0, 1.0)
        xy = np.c_[s, np.zeros(len(s))]
        floor = np.zeros(len(s))
        cover = np.full(len(s), 0.5)
        tp = self._tp(100.0)
        got = tp._dip_for(s, floor, cover, 200, 300, 1, 4.5, 0.5 - roads.TUNNEL_SOIL_M, (False, False), xy, {})
        self.assertIsNotNone(got)
        self.assertGreaterEqual(float((cover + floor - got)[205:296].min()) - roads.TUNNEL_SOIL_M, 4.5 - 1e-6,
                                "lowered by the whole lack (5.0 m), not the room clamped at 0 (4.5 m)")


class RoadLidTest(unittest.TestCase):
    """(ROAD_LID) A mapped tunnel the bare ground shows open is covered where a ground road passes over it, its floor
    down for that road where it is short of room (TunnelProfiles._road_lids): Paris's Tunnel Grand-Maillot under Voie
    AR/16, 2026-12-22."""

    CLS = "service"
    NEED = roads.TUNNEL_LOW_H + roads.BORE_FIT_M

    def lids(self, crossings, cls=None, n=61, kinds=None, cover=3.0, dip=True):
        """_road_lids of a level 240 m tunnel along +x with crossings [(x, half width, height, fid)] over it."""
        s = np.arange(n) * 4.0
        xy = np.c_[s, np.zeros(n)]
        tp = object.__new__(roads.TunnelProfiles)
        ground = {(f, "g"): [np.array([[x, -30.0], [x, 30.0]])] for x, _h, _z, f in crossings}
        tp._hw = {(f, "g"): h for _x, h, _z, f in crossings}
        tp._stage_ground = lambda pts: np.array(
            [min(crossings, key=lambda c: abs(c[0] - p[0]))[2] for p in np.asarray(pts)], np.float64)
        spec = types.SimpleNamespace(cls=cls or self.CLS, width=6.0)
        kinds = np.zeros(n, np.int64) if kinds is None else kinds
        return s, tp._road_lids(("t.1", 0), xy, s, np.zeros(n), kinds, np.full(n, cover), spec, ground, dip=dip)[:4]

    def test_a_road_with_room_roofs_the_tunnel_under_it_and_its_approaches_stay_open(self):
        s, (floor, kinds, lid, arcs) = self.lids([(120.0, 4.0, 7.0, "r")])
        np.testing.assert_array_equal(floor, 0.0)
        under = np.abs(s - 120.0) <= 7.0                        # (both half widths)
        self.assertTrue((kinds[under] == 1).all(), "a tube under the road")
        self.assertTrue((kinds[np.abs(s - 120.0) > 7.0 + roads.ROAD_LID_CLEAR_M + 4.0] == 0).all(), "open on both sides")
        np.testing.assert_allclose(lid[under], 7.0)
        self.assertGreaterEqual(float(arcs.min()), 113.0 - 1e-6)
        self.assertLessEqual(float(arcs.max()), 127.0 + 1e-6)

    def test_a_road_at_the_tunnel_s_level_keeps_it_open(self):
        _s, (floor, kinds, lid, _a) = self.lids([(120.0, 4.0, 0.3, "r")])
        self.assertTrue((kinds == 0).all())
        self.assertIsNone(lid)
        np.testing.assert_array_equal(floor, 0.0)

    def test_the_tunnel_s_own_road_is_no_road_over_it(self):
        _s, (_f, kinds, lid, _a) = self.lids([(120.0, 4.0, 7.0, "t.1")])
        self.assertTrue((kinds == 0).all())
        self.assertIsNone(lid)

    def test_the_floor_goes_down_for_a_road_short_of_room(self):
        s, (floor, kinds, _lid, _a) = self.lids([(120.0, 4.0, 3.0, "r")])
        under = np.abs(s - 120.0) <= 7.0
        self.assertLessEqual(float(floor[under].max()), 3.0 - self.NEED + 2 * roads.ROAD_LID_TOL_M)
        self.assertTrue((kinds[under] == 1).all())
        self.assertEqual((float(floor[0]), float(floor[-1])), (0.0, 0.0), "the portals keep their heights")
        grade, _c = roads.lid_dip_limits(types.SimpleNamespace(cls=self.CLS))
        self.assertLessEqual(float(np.abs(np.diff(floor)).max() / 4.0), grade + 1e-6)

    def test_no_dip_without_the_length_for_it(self):
        # (a motorway's grade and curve: 2.7 m down needs more than the 60 m there are)
        _s, (floor, kinds, lid, _a) = self.lids([(60.0, 4.0, 3.0, "r")], cls="motorway", n=31)
        np.testing.assert_array_equal(floor, 0.0)
        self.assertTrue((kinds == 0).all(), "as before")
        self.assertIsNone(lid)

    def test_no_deeper_cut_through_a_road_it_cannot_clear(self):
        # (a street at the tunnel's level 24 m on: the floor there never goes down for the road over it)
        s, (floor, _k, _l, _a) = self.lids([(120.0, 4.0, 3.0, "r"), (150.0, 4.0, 0.2, "low")])
        self.assertGreaterEqual(float(floor[np.abs(s - 150.0) <= 3.0].min()), -1e-9)

    def test_an_underwater_tunnel_s_floor_stays(self):
        _s, (floor, kinds, lid, _a) = self.lids([(120.0, 4.0, 3.0, "r")], dip=False)
        np.testing.assert_array_equal(floor, 0.0)
        self.assertTrue((kinds == 0).all())
        self.assertIsNone(lid)

    def test_no_slit_between_two_streets_where_the_ground_covers_the_tube(self):
        # (Boston's Sumner Tunnel, 7 m under the North End, open for want of TUNNEL_COVER)
        two = [(80.0, 4.0, 7.0, "r"), (160.0, 4.0, 7.0, "q")]
        s, (_f, kinds, _l, _a) = self.lids(two, cover=7.0)
        between = (s >= 73.0) & (s <= 167.0)
        self.assertTrue((kinds[between] == 1).all())
        self.assertTrue((kinds[(s < 60.0) | (s > 180.0)] == 0).all(), "past the outer streets as before")
        _s, (_f, kinds, _l, _a) = self.lids(two, cover=3.0)
        self.assertTrue((kinds[(s >= 100.0) & (s <= 140.0)] == 0).all(), "too little ground: open between them")

    def test_covered_sections_stay_as_they_are(self):
        kinds = np.full(61, 2, np.int64)
        _s, (_f, got, lid, _a) = self.lids([(120.0, 4.0, 7.0, "r")], kinds=kinds)
        np.testing.assert_array_equal(got, kinds)
        self.assertIsNone(lid)


class LidApproachTest(unittest.TestCase):
    """(LID_APPROACH) Near the portal of a tunnel under ground roads its floor and the road going on from it are one
    profile (TunnelProfiles._lid_approach): Porte Maillot's ab1594ff, shut 10 m behind its mouth by the street over it,
    and ea7bf85b, its portal 9 m over its floor (2026-12-22)."""

    NEED = roads.TUNNEL_LOW_H + roads.BORE_FIT_M

    def solve(self, over, end_z=0.0, road=lambda d: 0.0 * d, length=60.0, extra=(), free=(1,), n=26, floor=None, **kw):
        """_road_lids of a level tunnel of (n - 1) * 4 m along +x, its end's height end_z, the road going on from it
        (length m, its surface road(d) at d m out) and the crossings over [(m before the end, half width, height)]."""
        s = np.arange(n) * 4.0
        L = float(s[-1])
        xy = np.c_[s, np.zeros(n)]
        tp = object.__new__(roads.TunnelProfiles)
        ground = {(f"r{i}", "g"): [np.array([[L - d, -30.0], [L - d, 30.0]])] for i, (d, _h, _z) in enumerate(over)}
        tp._hw = {(f"r{i}", "g"): h for i, (_d, h, _z) in enumerate(over)}
        ground[("t.1", "g")] = [np.array([[L, 0.0], [L + length, 0.0]])]
        tp._hw[("t.1", "g")] = 3.0
        for i, ln in enumerate(extra):
            ground[(f"x{i}", "g")] = [np.asarray(ln, np.float64) + [L, 0.0]]
            tp._hw[(f"x{i}", "g")] = 3.0
        tp._stage_ground = lambda pts: np.array(
            [min(over, key=lambda c: abs(L - c[0] - p[0]))[2] for p in np.asarray(pts)], np.float64)
        tp._ends_ground = lambda pts: road(np.asarray(pts)[:, 0] - L)
        if floor is None:
            floor = np.zeros(n)
            floor[-1] = end_z
        spec = types.SimpleNamespace(cls="service", width=6.0)
        return s, tp._road_lids(("t.1", 0), xy, s, floor, np.zeros(n, np.int64), np.full(n, 3.0), spec, ground, free=free,
                                 **kw)

    def check(self, s, floor, outs, end_road):
        """One profile through the portal, no steeper than the grades allow, at the road's height at its far end."""
        (e, pts, z, own), = outs
        self.assertEqual(e, 1)
        self.assertAlmostEqual(float(z[0]), float(floor[-1]), places=6, msg="the portal's height on both sides")
        self.assertTrue((z[1:] <= own[1:] + 1e-9).all(), "the road is only ever lowered")
        self.assertAlmostEqual(float(z[-1]), end_road, delta=0.1)
        d = np.r_[0.0, np.cumsum(np.hypot(*np.diff(pts, axis=0).T))]
        steep = max(np.abs(np.diff(floor) / np.diff(s)).max(), np.abs(np.diff(z) / np.diff(d)).max())
        self.assertLessEqual(float(steep), roads.LID_APPROACH_GRADES[-1] + 0.01)

    def test_a_street_just_inside_the_mouth_is_cleared_with_the_road_outside(self):
        s, (floor, kinds, lid, _a, outs) = self.solve([(10.0, 3.0, 3.6)])
        under = np.abs(s - (s[-1] - 10.0)) <= 6.0
        self.assertLessEqual(float(floor[under].max()), 3.6 - self.NEED + 3 * roads.ROAD_LID_TOL_M)
        self.assertTrue((kinds[under] == 1).all())
        self.check(s, floor, outs, 0.0)
        with mock.patch.object(roads, "LID_APPROACH_ON", False):
            _s, (floor, kinds, lid, _a, outs) = self.solve([(10.0, 3.0, 3.6)])
        self.assertEqual((lid, outs), (None, []), "without it there is no length for the dip")
        self.assertTrue((kinds == 0).all())

    def test_a_portal_graded_with_the_streets_over_the_tunnel_is_no_wall(self):
        road = lambda d: np.maximum(9.0 - 0.05 * d, 6.0)      # noqa: E731
        s, (floor, kinds, _l, _a, outs) = self.solve([(16.0, 4.0, 9.5)], end_z=9.0, road=road)
        self.check(s, floor, outs, 6.0)
        self.assertLess(float(floor[-1]), 7.5)
        under = np.abs(s - (s[-1] - 16.0)) <= 7.0
        self.assertTrue((kinds[under] == 1).all())
        self.assertLessEqual(float(floor[under].max()), 9.5 - self.NEED + 3 * roads.ROAD_LID_TOL_M)

    def test_nothing_wrong_at_the_mouth_changes_nothing(self):
        _s, (floor, _k, lid, _a, outs) = self.solve([(50.0, 3.0, 7.0)])
        np.testing.assert_array_equal(floor, 0.0)
        self.assertIsNotNone(lid)
        self.assertEqual(outs, [])

    def test_no_road_to_lower_or_a_junction_at_the_mouth_leaves_it(self):
        side = [[6.0, 0.0], [6.0, 40.0]]                        # (a side road 6 m out of the mouth keeps its height)
        for kw in ({"free": ()}, {"length": 5.0}, {"extra": [side]}):
            _s, (floor, kinds, lid, _a, outs) = self.solve([(10.0, 3.0, 3.6)], **kw)
            np.testing.assert_array_equal(floor, 0.0)
            self.assertEqual((lid, outs), (None, []), str(kw))

    def test_the_road_is_lowered_only_up_to_the_next_junction(self):
        side = [[30.0, 0.0], [30.0, 40.0]]
        s, (floor, _k, _l, _a, outs) = self.solve([(10.0, 3.0, 3.6)], extra=[side])
        self.check(s, floor, outs, 0.0)
        self.assertLessEqual(float(outs[0][1][-1, 0] - s[-1]), 30.0)

    def test_an_underwater_tunnel_goes_down_from_its_portal_under_the_streets_near_it(self):
        # (the Fort McHenry Tunnel's west portal: 2.4 m under East McComas Street 35 m in, open for 335 m)
        n = 76
        was = -0.03 * (300.0 - np.arange(n) * 4.0)
        over = [(35.0, 4.0, 2.4), (90.0, 4.0, 2.4)]
        s, (floor, kinds, lid, _a, outs) = self.solve(over, n=n, floor=was.copy(), dip=False)
        self.check(s, floor, outs, 0.0)
        for d, _h, z in over:
            under = np.abs(s[-1] - s - d) <= 5.0
            self.assertLessEqual(float(floor[under].max()), z - self.NEED + 3 * roads.ROAD_LID_TOL_M)
            self.assertTrue((kinds[under] == 1).all())
        self.assertLessEqual(float((floor - was).max()), 0.05, "never raised")
        wet = was < 2.4 - self.NEED - 1.0
        self.assertTrue(wet.any())
        np.testing.assert_allclose(floor[wet], was[wet], atol=1e-9, err_msg="the water's own depth stays")
        inside = s[-1] - s >= 35.0
        self.assertGreaterEqual(float(np.diff(floor[inside]).min()), -0.05, "down once, not up and down again")

    def test_an_underwater_tunnel_that_never_gets_so_low_or_has_no_portal_there_stays(self):
        n = 76
        for slope, kw in ((0.001, {}), (0.03, {"free": ()})):
            was = -slope * (300.0 - np.arange(n) * 4.0)
            _s, (floor, _k, _l, _a, outs) = self.solve([(35.0, 4.0, 2.4)], n=n, floor=was.copy(), dip=False, **kw)
            np.testing.assert_array_equal(floor, was)
            self.assertEqual(outs, [])

    def test_the_next_bores_approach_is_no_street(self):
        n = 76
        was = -0.03 * (300.0 - np.arange(n) * 4.0)
        ends = np.array([[265.0, 30.0], [900.0, 30.0]])         # (its portal: where the road over this one ends)
        _s, (floor, _k, _l, _a, outs) = self.solve([(35.0, 4.0, 2.4)], n=n, floor=was.copy(), dip=False, bores=[ends])
        np.testing.assert_array_equal(floor, was)
        self.assertEqual(outs, [])


class ArchLanesTest(unittest.TestCase):
    """(ARCH_LANES) The soil raised over a low arch stays off the road out of the mouth of a shorter arch beside it:
    Pittsburgh's Crosstown Boulevard ramp ba39f86a, 5 m of bank 1 m out of its mouth (2026-12-22)."""

    # a: x 0-60 at y 0, 8 m wide; b beside it, x 0-80 at y 9, 8 m wide (its wall at y 3.8, its soil to y 2.8)
    HW = 4.0 + roadmesh.TUNNEL_SHOULDER

    def raised(self, b=((0.0, 9.0), (80.0, 9.0)), mouths=None):
        spec = types.SimpleNamespace(width=8.0)
        parts = [("a", spec, np.array([[0.0, 0.0], [60.0, 0.0]]), np.zeros(2), 0.0),
                 ("b", spec, np.asarray(b, np.float64), np.zeros(2), 0.0)]
        x, y = np.meshgrid(np.arange(-20.0, 100.0), np.arange(-20.0, 30.0))
        z = roads.arch_raise(parts, {"a": 5.0, "b": 5.0}, x.ravel(), y.ravel(), np.zeros(x.size), mouths)
        return x, y, z.reshape(x.shape)

    def test_the_road_out_of_the_shorter_one_is_clear(self):
        x, y, z = self.raised()
        lane = (x > 60.0) & (np.abs(y) <= self.HW) & (y < 9.0 - self.HW)
        self.assertEqual(float(np.abs(z[lane]).max()), 0.0)
        over_b = (np.abs(y - 9.0) <= self.HW) & (x > 4.0) & (x < 76.0)
        self.assertGreater(float(z[over_b].min()), 5.0, "b's own tube keeps its soil")
        with mock.patch.object(roads, "ARCH_LANES", False):
            x, y, z = self.raised()
        self.assertGreater(float(z[lane].max()), 5.0, "a bank in the road without it")

    def test_nothing_else_changes(self):
        for kw in ({"mouths": {"a": (True, False), "b": (True, True)}},           # (a goes on inside: no mouth there)
                   {"b": ((70.0, 0.0), (99.0, 0.0))},                             # (b before a's mouth: the same road's)
                   {"b": ((0.0, 40.0), (80.0, 40.0))}):                           # (b far off)
            got = self.raised(**kw)[2]
            with mock.patch.object(roads, "ARCH_LANES", False):
                np.testing.assert_array_equal(got, self.raised(**kw)[2], str(kw))


class TwinRoadGroundTest(unittest.TestCase):
    """(TWIN_ROAD_GROUND) A twin tube's holes leave the ground its roads go out on: the 2.5 m gap across I-664's
    northbound carriageway at the Monitor-Merrimac tunnel's north mouth (2026-12-22)."""

    def mask(self, a_end=60.0, b_end=65.0, z_out=0.05):
        spec = Spec(8.0, "paved", False, "trunk")
        parts = [(f, spec, np.array([[-100.0, y], [x1, y]]), np.zeros(2), 0.0)
                 for f, y, x1 in (("b", 9.5, b_end), ("a", 0.0, a_end))]
        n = 128
        x, y = np.meshgrid(np.arange(n) - 20.0, np.arange(n) - 64.0)
        u = np.where(x < a_end - 4.0, 30.0, z_out)              # (a hill over the tubes, the cut out of their mouths)
        m = roads.tunnel_hole_mask(parts, u, n / 2 - 20.0, 0.0, 1.0, {}, {"a": (True, True), "b": (True, True)})
        return x, y, u, m

    def test_no_hole_in_the_road_out_of_the_shorter_one(self):
        x, y, u, m = self.mask()
        road = (x >= 60.0) & (np.abs(y + 0.5) <= 4.0)
        self.assertFalse(m[road].any())
        with mock.patch.object(roads, "TWIN_ROAD_GROUND", False):
            _x, _y, _u, was = self.mask()
        self.assertTrue(was[road].any(), "a gap in the road without it")
        self.assertFalse((m & ~was).any(), "only ever fewer holes")
        self.assertTrue(((was & ~m) <= (x >= 59.0)).all(), "the tubes' own mouths as before")

    def test_ground_off_the_road_s_height_is_cut_as_before(self):
        got = self.mask(z_out=3.0)[3]
        with mock.patch.object(roads, "TWIN_ROAD_GROUND", False):
            np.testing.assert_array_equal(got, self.mask(z_out=3.0)[3])


class SpareCarriagewaysTest(unittest.TestCase):
    """roads.spare_carriageways: which roads' lanes the tunnels' terrain holes stay out of."""

    def spared(self, lines, flags, ids, part):
        from test_roads import FRAME, features
        feats = features(lines, ["motorway"] * len(lines), flags=flags, ids=ids)
        mask = np.zeros((64, 64), bool)
        mask[24:41, 32:52] = True               # x 0..19, y -8..8: the opening over the tunnel's first metres
        out = roads.spare_carriageways(mask, [part], [feats], FRAME, 0.0, 0.0, 1.0)
        return mask & ~out

    def test_the_road_into_a_tunnel_is_no_other_road_where_the_tube_starts_in_from_the_portal(self):
        # Fort Pitt Tunnel, outbound: mapped as a tunnel from x = 0, its covered section from 3.6 m in; the road out of
        # it is the same feature's: its round end over the opening kept ground there, two spikes 6-7 m high on the lanes
        x = np.arange(3.6, 100.0, 4.0)
        part = ("a.1540544#1", types.SimpleNamespace(width=14.0), np.c_[x, 0 * x], 0 * x, None)
        got = self.spared([[(-100.0, 0.0), (0.0, 0.0), (100.0, 0.0)]], [(0, "is_tunnel", 0.5, 1.0)], ["a"], part)
        self.assertEqual(int(got.sum()), 0)

    def test_a_road_beside_or_over_the_mouth_keeps_its_lanes(self):
        x = np.arange(3.6, 100.0, 4.0)
        part = ("a.1540544#1", types.SimpleNamespace(width=14.0), np.c_[x, 0 * x], 0 * x, None)
        got = self.spared([[(-100.0, 0.0), (0.0, 0.0), (100.0, 0.0)], [(10.0, -90.0), (10.0, 90.0)]],
                          [(0, "is_tunnel", 0.5, 1.0)], ["a", "b"], part)
        ix = np.nonzero(got)[1] - 32
        self.assertTrue(len(ix) and ix.min() > 2 and ix.max() < 18, ix)


class BoxCoverTest(unittest.TestCase):
    """(t1k) An underwater box's cover top lies COVER_OVER_BOX over its flat roof (portals.cover over=): 0.3 m stood
    over the ground beside Holland's mouths, where the ground lay 0.13 m over the roof."""

    def test_the_box_cover_stays_under_thin_ground(self):
        import portals
        mid = np.c_[np.arange(0, 21, 2.0), np.zeros(11)]
        left = np.c_[np.zeros(11), np.ones(11)]
        z, ground = np.zeros(11), np.full(11, 5.13)
        tops = {}
        for ov in (portals.COVER_OVER, portals.COVER_OVER_BOX):
            P = np.asarray(portals.cover(mid, left, z, ground, 4.7, 5.0, (False, False), 4.0, 4.0, None,
                                         over=ov)[0])
            tops[ov] = float(P[:, 2].max())
        self.assertAlmostEqual(tops[portals.COVER_OVER], 5.3)
        self.assertLessEqual(tops[portals.COVER_OVER_BOX], 5.13, "under the ground over the roof")

class TubeClearanceTest(unittest.TestCase):
    """(t1k) A low tube clears its way (roads.tube_clearance: the mapped maxheight, else by class) by its floor going down
    (roads.dip_floor), never by its vault going up."""

    def test_the_clearance_a_way_needs(self):
        sp = lambda cls: roads.Spec(7.0, "paved", False, cls, False)      # noqa: E731
        self.assertEqual(roads.tube_clearance(sp("primary")), roads.CLEAR_MAJOR_M)
        self.assertEqual(roads.tube_clearance(sp("residential")), roads.CLEAR_MINOR_M)
        self.assertEqual(roads.tube_clearance(sp("cycleway")), roads.CLEAR_CYCLE_M)
        self.assertEqual(roads.tube_clearance(sp("footway")), roads.CLEAR_FOOT_M)
        self.assertEqual(roads.tube_clearance(sp("residential"), 3.2), 3.2, "the mapped maxheight")

    def test_an_arch_tall_enough_for_its_edges(self):
        road = roads.Spec(4.0, "paved", False, "unclassified", False)
        h = roads.tube_height_for(road, 3.6)
        self.assertAlmostEqual(roads.arch_edge_clear(h, 4.0), roads.CLEAR_MINOR_M, places=6)
        self.assertEqual(roads.tube_height_for(road, 6.0), 6.0)

    def test_the_floor_goes_down_within_its_limits_or_not_at_all(self):
        s = np.arange(0.0, 201.0, 1.0)
        floor = np.full(len(s), 10.0)
        got = roads.dip_floor(s, floor, 90, 110, 1.0, (False, False))
        self.assertIsNotNone(got)
        self.assertEqual(float(got[0]), 10.0)
        self.assertEqual(float(got[-1]), 10.0)
        self.assertTrue(np.allclose(got[90:111], 9.0))
        self.assertLessEqual(float(np.abs(np.diff(got)).max()), roads.DIP_GRADE_MAX + 1e-9)
        self.assertIsNone(roads.dip_floor(s, floor, 5, 195, 1.0, (False, False)), "too near its portals")
        self.assertIsNone(roads.dip_floor(s, floor, 90, 110, 1.0, (True, False)), "an end a joint")


class ShallowFullTest(unittest.TestCase):
    def kinds(self, length, cover):
        s = np.arange(0.0, length + 40.0 + 1e-9, 2.0)
        g = np.full(len(s), 10.0)
        g[(s > 20) & (s < 20 + length)] = 10.0 + cover
        return roads.tunnel_sections(s, g)[1][(s > 24) & (s < 16 + length)]

    def test_short_embankment_low_arch(self):
        self.assertTrue((self.kinds(30.0, 9.0) == 1).all(), "under an embankment: a low arch")
        self.assertTrue((self.kinds(80.0, 9.0) == 2).all(), "long: a full tunnel")
        self.assertTrue((self.kinds(30.0, 20.0) == 2).all(), "deep: a full tunnel")


class Underwater(unittest.TestCase):
    """GitHub #128 (the Burnley Tunnel, Melbourne): an underwater tunnel split into a dry piece and a wet one is
    left out whole; the dry piece alone was built as a trench ending at the river."""

    def setup(self, wet_from_m):
        from test_roads import features, FRAME, LON, M_LON
        f = features([[(-200, 0), (0, 0)], [(0, 0), (200, 0)]], ["primary", "primary"],
                     flags=[(0, "is_tunnel"), (1, "is_tunnel")])
        tp = roads.TunnelProfiles(FRAME, lambda key: f, lambda la, lo: np.full(np.shape(la), 30.0))
        tp.wet = lambda la, lo: np.where((np.asarray(lo) - LON) * M_LON > wet_from_m, 8.0, 0.0)
        return tp, f

    def fresh(self, tp, f):
        t = roads.TunnelProfiles(tp.frame, lambda key: f, tp.elev)
        t.wet = tp.wet
        return t

    def test_the_dry_piece_of_an_underwater_tunnel_goes_too(self):
        tp, f = self.setup(20.0)                # the second piece is under water from 20 m on
        box = (-256.0, -64.0, 0.0, 64.0)
        self.assertEqual(tp.parts([f], box), [], "no piece of it on land")
        self.assertEqual(tp.open_parts([f], box), [], "no open trench either")
        self.assertTrue(self.fresh(tp, f).drowned((str(f.ids[0]), 0), roads.tunnel_parts(f, 0)[0]),
                        "the grader's question gets the same answer")

    def test_a_portal_graded_on_the_lidar_rule_leaves_its_tunnel_short(self):
        # (Fort Pitt's north portal: on a cold cache the lidar was not in within LIDAR_GAPS_WAIT_S, the roads' plans
        # took the rule, and the portal's floor sat 3.9 m under the one the measured roads give. That floor is a
        # provisional answer: the part is noted short, so every build that takes it, now or later in the session, is
        # short and never kept, and the late pool makes it again once the lidar is in)
        import revisit
        from test_roads import features, FRAME, LON, M_LON
        f = features([[(-300, 0), (300, 0)]], ["motorway"], flags=[(0, "is_tunnel")])
        mountain = lambda la, lo: 30.0 + np.maximum(0.0, 60.0 - np.abs((np.asarray(lo) - LON) * M_LON) / 4.0)
        box = (-256.0, -64.0, 256.0, 64.0)
        for rule in (True, False):
            with self.subTest(rule=rule):
                tp = roads.TunnelProfiles(FRAME, lambda key: f, mountain)

                def ends(la, lo, rule=rule):
                    if rule:
                        revisit.fault(lidar=True)
                    return mountain(la, lo)
                tp.ends = ends
                with revisit.scope() as first:
                    got = tp.parts([f], box)
                self.assertTrue(got)
                with revisit.scope() as later:
                    tp.parts([f], box)
                self.assertEqual(bool(first.lidar), rule)
                self.assertEqual(bool(later.lidar), rule, "a later build takes the part's note with it")
                self.assertEqual(bool(tp.__dict__.get("short")), rule)

    def test_a_dry_tunnel_stays(self):
        tp, f = self.setup(1000.0)              # no water near it
        box = (-256.0, -64.0, 256.0, 64.0)
        self.assertTrue(tp.parts([f], box) or tp.open_parts([f], box))
        self.assertFalse(self.fresh(tp, f).drowned((str(f.ids[0]), 0), roads.tunnel_parts(f, 0)[0]))

    def one_piece(self, wet_fn):
        from test_roads import features, FRAME
        f = features([[(-300, 0), (300, 0)]], ["motorway"], flags=[(0, "is_tunnel")])
        tp = roads.TunnelProfiles(FRAME, lambda key: f, lambda la, lo: np.full(np.shape(la), 30.0))
        tp.wet = wet_fn
        return tp, f

    def test_a_long_tunnel_under_a_river_goes(self):
        # the Burnley Tunnel: 70 m under the Yarra in 3.2 km (2 %): under the share, but under water in its middle
        from test_roads import LON, M_LON
        tp, f = self.one_piece(lambda la, lo: np.where(np.abs((np.asarray(lo) - LON) * M_LON) < 20, 6.0, 0.0))
        box = (-256.0, -64.0, 256.0, 64.0)
        self.assertEqual(tp.parts([f], box) + tp.open_parts([f], box), [])

    def test_a_mountain_lake_far_over_a_deep_tunnel_is_no_river(self):
        # the Gotthard road tunnel: one pond ~900 m over it left all 17 km out (2026-10-28)
        from test_roads import features, FRAME, LON, M_LON
        f = features([[(-300, 0), (300, 0)]], ["motorway"], flags=[(0, "is_tunnel")])
        mountain = lambda la, lo: 30.0 + np.maximum(0.0, 600.0 - 2.0 * np.abs((np.asarray(lo) - LON) * M_LON))
        tp = roads.TunnelProfiles(FRAME, lambda key: f, mountain)
        tp.wet = lambda la, lo: np.where(np.abs((np.asarray(lo) - LON) * M_LON) < 20, 3.0, 0.0)
        box = (-256.0, -64.0, 256.0, 64.0)
        self.assertTrue(tp.parts([f], box) + tp.open_parts([f], box))

    def test_a_portal_on_a_bank_stays(self):
        # Fort Pitt: one end a little "in" the river, the tunnel itself under the hill
        from test_roads import LON, M_LON
        tp, f = self.one_piece(lambda la, lo: np.where((np.asarray(lo) - LON) * M_LON > 290, 6.0, 0.0))
        box = (-256.0, -64.0, 256.0, 64.0)
        self.assertTrue(tp.parts([f], box) + tp.open_parts([f], box))

    def test_wet_run_inside(self):
        xy = np.c_[np.arange(0, 100, 2.0), np.zeros(50)]
        w = np.zeros(50, bool)
        w[20:30] = True
        self.assertAlmostEqual(roads.wet_run_inside(xy, w), 22.0)       # between the dry points either side
        w = np.zeros(50, bool)
        w[40:] = True
        self.assertEqual(roads.wet_run_inside(xy, w), 0.0)              # at an end: a portal on a bank


class PortalDecks(unittest.TestCase):
    """roads._portal_decks: a short ground gap between a tunnel's portal and a bridge of the same road is bridge (CA-1's
    northbound Tom Lantos bore: 18 m of ground between them graded as a 22 % drop onto the bridge, 2026-11-09)."""

    def feats(self, gap_m, side_road=False):
        from test_roads import features
        # 1000 m west-east: tunnel 0-0.5, then gap_m of ground, then a bridge to 0.8
        a = 0.5 + gap_m / 1000.0
        lines, classes = [[(-500, 0), (500, 0)]], ["trunk"]
        if side_road:                           # (a road ending in the gap: a junction there)
            lines.append([(gap_m / 2, 0), (gap_m / 2, 50)])
            classes.append("residential")
        return features(lines, classes, flags=[(0, "is_tunnel", 0.0, 0.5), (0, "is_bridge", a, 0.8)])

    def ranges(self, f):
        return [(round(a, 3), round(b, 3), k) for a, b, k in roads._portal_decks(f, 0, roads.tag_level_ranges(f, 0))]

    def test_a_short_gap_is_bridge(self):
        self.assertEqual(self.ranges(self.feats(18.0)), [(0.0, 0.5, "tunnel"), (0.5, 0.8, "bridge")])

    def test_a_long_gap_or_a_junction_stays_ground(self):
        self.assertEqual(self.ranges(self.feats(60.0)), [(0.0, 0.5, "tunnel"), (0.56, 0.8, "bridge")])
        self.assertEqual(self.ranges(self.feats(18.0, side_road=True)), [(0.0, 0.5, "tunnel"), (0.518, 0.8, "bridge")])


class SplitRanges(unittest.TestCase):
    """roads.tag_level_ranges joins a segment's tunnel ranges only where one source way runs on
    through the gap (2026-11-08, Potaarde under the R0 at Strombeek-Bever: three underpasses of a track, 24 m and 8 m
    of open track between them, merged into one 157 m tunnel and graded as an open cut through the R0's lanes)."""

    def feats(self, src_ways, tunnels=((0.0, 0.15), (0.25, 0.5), (0.55, 0.8))):
        from test_roads import features, rules
        # 200 m east-west; by default tunnel ranges 0-0.15, 0.25-0.5 and 0.55-0.8 (gaps of 20 m and 10 m)
        f = features([[(-100, 0), (100, 0)]], ["track"], flags=[(0, "is_tunnel", a, b) for a, b in tunnels])
        if src_ways is not None:
            f.rules["src_ways"] = rules([(0, v, a, b) for v, a, b in src_ways])
        return f

    def ranges(self, f):
        return [(round(a, 3), round(b, 3), k) for a, b, k in roads.tag_level_ranges(f, 0)]

    def test_gaps_that_are_ways_of_their_own_stay_open(self):
        f = self.feats([("w1@9", 0.0, 0.15), ("w2@8", 0.15, 0.25), ("w3@9", 0.25, 0.5), ("w4@8", 0.5, 0.55),
                        ("w5@10", 0.55, 0.8), ("w6@10", 0.8, 1.0)])
        self.assertEqual(self.ranges(f), [(0.0, 0.15, "tunnel"), (0.25, 0.5, "tunnel"), (0.55, 0.8, "tunnel")])

    def test_a_split_inside_one_way_is_one_tunnel(self):
        # (the Fort McHenry Tunnel: one OSM way per bore, its Overture range split inside it)
        f = self.feats([("w7@3", 0.0, 0.05), ("w8@12", 0.05, 0.9), ("w9@3", 0.9, 1.0)])
        self.assertEqual(self.ranges(f), [(0.0, 0.8, "tunnel")])

    def test_only_the_gap_inside_a_way_is_joined(self):
        f = self.feats([("w1@1", 0.0, 0.15), ("w2@1", 0.15, 0.25), ("w3@1", 0.25, 0.9), ("w4@1", 0.9, 1.0)])
        self.assertEqual(self.ranges(f), [(0.0, 0.15, "tunnel"), (0.25, 0.8, "tunnel")])

    def test_a_segment_of_one_way_joins_all_its_gaps(self):
        self.assertEqual(self.ranges(self.feats(None)), [(0.0, 0.8, "tunnel")])

    def test_a_long_gap_inside_one_way_is_joined_too(self):
        f = self.feats([("w7@3", 0.0, 0.05), ("w8@12", 0.05, 0.6), ("w9@3", 0.6, 1.0)], tunnels=((0.0, 0.1), (0.3, 0.5)))
        self.assertEqual(self.ranges(f), [(0.0, 0.5, "tunnel")])         # (40 m: the way's tag covers it all)


class ChainPins(unittest.TestCase):
    """A tunnel mapped as several parts: its joints inside the hill at the floor of the whole tunnel, not at the
    ground over them (GitHub #1160 #1161; Tromsø's roundabouts inside the mountain)."""

    def _profiles(self):
        import geodesy
        fr = geodesy.EnuFrame(46.6, 8.6)
        t = roads.TunnelProfiles(fr, lambda key: None, None)

        def raw(la, lo):
            e, n, _ = fr.geodetic_to_enu(np.asarray(la), np.asarray(lo), 0.0)
            return hill(np.c_[np.asarray(e), np.asarray(n)])
        t.raw = raw
        return t

    def test_a_split_tunnel_s_joint_is_at_its_floor(self):
        t = self._profiles()
        trunk = Spec(8.0, "paved", False, "trunk")
        a, b = line(0.0, 400.0), line(400.0, 1000.0)
        pool = {("A", 0): (trunk, a, 8.6, -1.0, len(a), ""), ("B", 0): (trunk, b, 8.6, -1.0, len(b), "")}
        ground = {("R1", "g"): [line(-60.0, 0.0)], ("R2", "g"): [line(1000.0, 1060.0)]}
        pins = t._chain_pins(sorted(pool), pool, ground)
        za = pins[("A", 0)]
        self.assertTrue(np.isnan(za[0]), "a portal keeps its own ground")
        # the hull through the portals (100 m and 110 m): 104 m at 400 m (the frame's z, curvature aside)
        self.assertAlmostEqual(za[1], 104.0, delta=0.1)
        self.assertAlmostEqual(pins[("B", 0)][0], za[1], places=6)
        self.assertTrue(np.isnan(pins[("B", 0)][1]))
        h0, h1 = t.part_pins(("A", 0), None)
        self.assertTrue(np.isnan(h0))
        self.assertAlmostEqual(h1, 104.0, delta=0.1)
        with mock.patch.object(roads, "CHAIN_PINS", False):
            self.assertEqual(t._chain_pins(sorted(pool), pool, ground), {})

    def test_a_lane_ending_inside_another_bore_is_a_joint_at_its_floor(self):
        # (a lane mapped as its own tunnel part, merging into the main bore inside the tunnel: its end there no road
        # meets, 3 m off the bore's line, inside its width. A joint at the bore's floor, not a portal at the ground
        # over it: the FDR Drive's lane under Sutton Place stood its end on a ramp 10 m over the tunnel)
        t = self._profiles()
        trunk = Spec(8.0, "paved", False, "trunk")
        a = line(0.0, 1000.0)
        lane = np.c_[np.linspace(400.0, 0.0, 101), np.linspace(3.0, 40.0, 101)]
        pool = {("A", 0): (trunk, a, 8.6, -1.0, len(a), ""), ("L", 0): (trunk, lane, 8.6, -1.0, len(lane), "")}
        ground = {("R1", "g"): [line(-60.0, 0.0)], ("R2", "g"): [line(1000.0, 1060.0)],
                  ("R3", "g"): [np.array([[-40.0, 40.0], [0.0, 40.0]])]}
        pins = t._chain_pins(sorted(pool), pool, ground)
        zl = pins[("L", 0)]
        self.assertAlmostEqual(zl[0], 104.0, delta=0.2)
        self.assertTrue(np.isnan(zl[1]), "its portal keeps its own ground")
        self.assertTrue(np.isnan(pins[("A", 0)][0]) and np.isnan(pins[("A", 0)][1]))

    def test_a_part_alone_keeps_its_ends(self):
        t = self._profiles()
        trunk = Spec(8.0, "paved", False, "trunk")
        a = line(0.0, 1000.0)
        pool = {("A", 0): (trunk, a, 8.6, -1.0, len(a), "")}
        self.assertEqual(t._chain_pins([("A", 0)], pool, {}), {})

    def test_sections_read_the_cover_on_the_real_ground_at_a_pinned_end(self):
        s = np.arange(0.0, 400.1, 4.0)
        g = hill(np.c_[s, np.zeros(len(s))])
        gp = g.copy()
        gp[-1] = 104.0              # (the joint's floor)
        floor, kinds = roads.tunnel_sections(s, gp, cover_g=g)
        self.assertAlmostEqual(floor[-1], 104.0)
        self.assertEqual(int(kinds[-1]), 2, "deep in the hill at the joint: the tube goes on")


class CanonicalPool(unittest.TestCase):
    """One tunnel network, the same parts whichever cell asked for it (TunnelProfiles._resolve): two map cells hold
    copies of one part whose coordinates differ (each cell's tile quantises them: I-395's copies 0.33 m apart), and the
    copy a solve took was the asker's first cell's. Wacker Drive's network was asked from two cells by two threads and
    solved from different copies; whichever published first won: two builds' tunnel and road meshes differed
    (2026-11-25). Now the home copy (the cell the part starts in) whichever cell asked, not the first in key order."""

    def test_the_home_copy_from_either_cell(self):
        import geodesy
        import mapcells
        lat0, lon0 = 41.8856, -87.6368
        a = mapcells.cell_of(lat0, lon0)
        b = mapcells.CellKey(a.z, a.x - 1, a.y)          # (west of a: first in key order)
        edge = mapcells._lon_of(a.x, 2 ** a.z)            # (a's west edge)
        frame = geodesy.EnuFrame(lat0, edge)
        spec = Spec(7.0, "paved", False, "primary", False)
        base = line(20, -20, step=-4.0)                   # (from 20 m inside a across its west edge into b)
        self.assertEqual(str(mapcells.cell_of(lat0, edge + 0.0002)), str(a))
        copies = {str(a): base + 1e-6, str(b): base - 1e-6}

        def entries(key):
            xy = copies[str(key)]
            return [((("f", 0)), (spec, xy, lon0, -1.0, len(xy), ""))], []

        got = []
        for first in (b, a):
            tp = roads.TunnelProfiles(frame, lambda key: None, lambda la, lo: np.zeros(np.shape(la)))
            tp._cell_entries = entries
            pool, ground, loaded = {}, {}, set()
            for ck in (first, a if first is b else b):  # (the asker's cell first, as _chain_solve loads its ends')
                loaded.add(str(ck))
                tp._load(ck, pool, ground)
            comp = tp._resolve(("f", 0), pool, ground, loaded)
            self.assertEqual(comp, [("f", 0)])
            got.append(np.asarray(pool[("f", 0)][1]))
        self.assertTrue(np.array_equal(got[0], got[1]), "the copy depended on the asker's cell")
        self.assertTrue(np.array_equal(got[0], copies[str(a)]), "not the home copy")


class CanonicalNetwork(unittest.TestCase):
    """(BNE_ROADSYS=surface, TUNNEL_CANON, earthfast 640) One tunnel network, the same cells, parts and keys whichever
    part and whichever cell's copy of it asks (TunnelProfiles._resolve_canon): a piece's copies in two cells key it
    apart (mapdata's copies have their own extents: the range's start is another fraction of each) and came into one
    network twice, and a network asked from another cell held other parts (I-395's motorway: 2, 6 or 16 parts by the
    asking cell, round 5, 2026-11-26)."""

    def test_every_start_gives_one_network(self):
        import fast
        import geodesy
        import mapcells
        if getattr(fast._ef, "VERSION", 0) < 640:
            self.skipTest("earthfast < 640")
        lat0, lon0 = 41.8856, -87.6368
        a = mapcells.cell_of(lat0, lon0)
        b = mapcells.CellKey(a.z, a.x - 1, a.y)          # (west of a)
        c = mapcells.CellKey(a.z, a.x + 1, a.y)          # (east of a)
        n = 2 ** a.z
        frame = geodesy.EnuFrame(lat0, mapcells._lon_of(a.x, n))     # (x 0: the b | a edge)
        e_ac = float(np.asarray(frame.geodetic_to_enu(np.array([lat0]), np.array([mapcells._lon_of(a.x + 1, n)]),
                                                      0.0)[0])[0])  # (the a | c edge, m east)
        spec = Spec(7.0, "paved", False, "primary", False)
        p = line(20, -40, step=-4.0)                      # piece P of road f: from 20 m inside a into b
        q = line(20, e_ac + 40.0)                         # piece Q of road g: on from P's end in a into c
        far = line(e_ac + 200.0, e_ac + 300.0, y=500.0)   # another road's tunnel in c, apart (not this network)

        def ent(k, xy):
            return (k, (spec, np.ascontiguousarray(xy, np.float64), lon0, -1.0, len(xy), ""))
        cells = {str(b): [ent(("f", 100), p + [0.0, 0.2])],                 # (each cell's copy, its own key)
                 str(a): [ent(("f", 116), p), ent(("g", 0), q)],
                 str(c): [ent(("g", 32), q[q[:, 0] > e_ac - 30.0] - [0.0, 0.25]), ent(("h", 0), far)]}

        def entries(key):
            return cells[str(key)], []

        got = []
        for start, first in ((("f", 100), b), (("f", 116), a), (("g", 0), a), (("g", 32), c)):
            with mock.patch.object(roads, "TUNNEL_CANON", True):
                tp = roads.TunnelProfiles(frame, lambda key: None, lambda la, lo: np.zeros(np.shape(la)))
                tp._cell_entries = entries
                pool, ground, loaded = {}, {}, {str(first)}
                tp._load(first, pool, ground)
                comp = tp._resolve(start, pool, ground, loaded)
                self.assertIn(tp._canon_key(start), comp, start)
                got.append((comp, sorted(loaded), [np.asarray(pool[k][1]).tobytes() for k in comp]))
        for g in got[1:]:
            self.assertEqual(g, got[0], "the network depended on the asking part or cell")
        comp = got[0][0]
        self.assertEqual(len(comp), 2, "each piece once: P's two copies one part, Q's two one part")
        self.assertEqual(sorted(k[0] for k in comp), ["f", "g"])
        self.assertNotIn(("h", 0), comp)
        # (read with the store's lock held, as grading's _tunnel_sections does: its own lock, no deadlock)
        with tp.lock:
            self.assertEqual(tp._canon_key(("f", 100)), tp._canon_key(("f", 116)))


class MouthHandover(unittest.TestCase):
    """(t1i, roads.MOUTH_HANDOVER) an underwater box's mouth is a ground end of its floor slab: the ground under its
    first metres lowered as under a deck's (native/roadsys handover.rs), whatever the map's cells hold."""

    def tunnels(self, th=5.0, mouths=(True, False)):
        import types
        part = ("f.0#0", types.SimpleNamespace(width=14.0), line(0.0, 100.0), np.linspace(-2.0, -8.0, 26), 0.0)
        other = ("g.0#0", types.SimpleNamespace(width=14.0), line(0.0, 100.0, y=200.0), np.linspace(-2.0, -8.0, 26), 0.0)
        return types.SimpleNamespace(parts=lambda cells, box: [part, other], subsea=frozenset({"f.0"}),
                                     mouths={"f.0#0": mouths}, heights={} if th is None else {"f.0#0": th, "g.0#0": 5.0})

    def drop(self, tun, pts):
        import geodesy
        frame = geodesy.EnuFrame(39.26, -76.58)
        pts = np.asarray(pts, np.float64)
        la, lo, _ = frame.enu_to_geodetic(pts[:, 0], pts[:, 1], np.zeros(len(pts)))
        with mock.patch.object(roads, "MOUTH_HANDOVER", True), mock.patch.object(roads, "UNDERWATER_BOX", True):
            d = roads.mouth_drop(tun, lambda key: None, frame, la, lo, (-20.0, -20.0, 120.0, 20.0))
            z = roads.block_arch_raise(types_none(), lambda key: None, frame, la, lo, np.zeros(len(pts)), (-20.0, -20.0, 120.0, 20.0))
        return d, z

    def test_the_ground_under_the_slab_s_first_metres_is_lowered(self):
        import heightmap
        s = float(heightmap.SQUARE)
        pts = [(1.0 * s, 0.0), (3.0 * s, 0.0), (3.0 * s, 6.9), (3.0 * s, 7.5), (-3.0, 0.0), (20.0, 0.0), (97.0, 0.0),
               (3.0 * s, 200.0)]
        d, _z = self.drop(self.tunnels(), pts)
        # before 1.5 squares in: the approach's ground; then the drop within the road's half width; none past its taper,
        # at its far end (inside the tube: no mouth), nor under a box that is no underwater tunnel's
        np.testing.assert_allclose(d, [0.0, 0.3, 0.3, 0.0, 0.0, 0.0, 0.0, 0.0], atol=1e-9)

    def test_a_full_tube_or_an_end_inside_the_hill_has_none(self):
        pts = [(3.0, 0.0), (97.0, 0.0)]
        self.assertIsNone(self.drop(self.tunnels(th=None), pts)[0])                 # (a full tube: its own hole rule)
        self.assertIsNone(self.drop(self.tunnels(mouths=(False, False)), pts)[0])   # (no portal: no ground end)

    def test_the_whole_floor_is_the_hand_over_s_reference_top(self):
        import geodesy
        frame = geodesy.EnuFrame(39.26, -76.58)
        with mock.patch.object(roads, "MOUTH_HANDOVER", True), mock.patch.object(roads, "UNDERWATER_BOX", True):
            t = roads.mouth_tops(self.tunnels(), lambda key: None, frame, (-20.0, -20.0, 120.0, 20.0))
        f = t.reshape(-1, 3, 3)
        # up faces over the slab's width (the road's and BOX_FLOOR_PAD_M each side, t1k), the floor's own heights,
        # MOUTH_TOPS_M in from the mouth (not the far end)
        n = np.cross(f[:, 1] - f[:, 0], f[:, 2] - f[:, 0])
        self.assertTrue((n[:, 2] > 0).all())
        self.assertAlmostEqual(float(np.abs(f[:, :, 1]).max()), 7.0 + roads.BOX_FLOOR_PAD_M)
        self.assertAlmostEqual(float(f[:, :, 2].max()), -2.0)
        self.assertLessEqual(float(f[:, :, 0].max()), roads.MOUTH_TOPS_M + 4.0 + 1e-9)
        self.assertGreaterEqual(float(f[:, :, 0].max()), roads.MOUTH_TOPS_M)

    def test_off_nothing_is_read(self):
        tun = self.tunnels()
        tun.parts = None                # (never asked)
        with mock.patch.object(roads, "MOUTH_HANDOVER", False):
            self.assertIsNone(roads.mouth_ends(tun, lambda key: None, None, (0.0, 0.0, 1.0, 1.0)))


def types_none():
    """A tunnels object with no parts (block_arch_raise's own read)."""
    import types
    return types.SimpleNamespace(parts=lambda cells, box: [], heights={}, subsea=frozenset(), mouths={})


class NoRecordTunnels(unittest.TestCase):
    """(tq259 round 14, THE CUT, after Codex r259k-roadfix) The record-built tunnel is REMOVED from the server, not
    switched off: no server code asks the kernel for a tunnel record or reads one, every tunnel is TunnelProfiles' own
    (legacy) solve and dev's mesher, and no environment variable, setting or argument changes that. The native record
    code (roadsys tunnel.rs, earthfast tunnelrec.rs, roadsys_square's tunnels argument, roadsys_pins_legacy) stays
    compiled with no server caller until a follow-up after the roadgen merge: these tests are what keeps it unreached."""

    SERVER = Path(__file__).resolve().parents[1]
    REPO = SERVER.parent
    GONE = {"tunnelrec", "roadsys_tunnel_kinds", "roadsys_tunnel_mouths", "tunnel_record_holes", "roadsys_pins_legacy",
            "feature_legacy", "_feat_legacy", "_legacy_line", "_legacy_run", "TUNNELS_KERNEL", "LEGACY_REACH_M",
            "FOLLOW_DIP", "COVER_EDGE_M"}
    SWITCH = "BNE_ROADSYS_TUNNELS"

    def _modules(self):
        import ast
        for p in sorted(self.SERVER.glob("*.py")):
            yield p, ast.parse(p.read_text(encoding="utf-8"), str(p))

    @staticmethod
    def _docstrings(tree):
        import ast
        out = set()
        for n in ast.walk(tree):
            if isinstance(n, (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) and n.body:
                b = n.body[0]
                if isinstance(b, ast.Expr) and isinstance(b.value, ast.Constant) and isinstance(b.value.value, str):
                    out.add(id(b.value))
        return out

    def test_no_server_module_reads_a_global_it_never_binds(self):
        """(tq259 round 14, own pass) The cut's WIP commit 2cdf4fd13 deleted roadsys._square_pins beside the record helpers
        while pins_near still called it: every BNE_ROADSYS=heights pins query raised NameError, and grading._pin_field
        swallowed it (graded without pins), on a path no default test ran. A deleted name read only on a rarely run path
        is found here statically: per scope (symtable), a name read as a global that the module never binds (an
        assignment, import, def or class at its top level, or a `global` name assigned in a function) and builtins lack.
        A module with `import *` is skipped (it binds names this cannot see)."""
        import builtins
        import symtable
        known = set(dir(builtins)) | {"__file__", "__name__", "__doc__", "__builtins__", "__spec__", "__loader__",
                                      "__path__", "__annotations__", "__package__", "__cached__"}
        bad = []
        for p in sorted(self.SERVER.glob("*.py")):
            src = p.read_text(encoding="utf-8")
            if "import *" in src:
                continue
            top = symtable.symtable(src, str(p), "exec")
            bound = {s.get_name() for s in top.get_symbols() if s.is_assigned() or s.is_imported()}
            reads = []

            def walk(t, bound=bound, reads=reads, top=top):
                for s in t.get_symbols():
                    if t is not top and s.is_declared_global() and s.is_assigned():
                        bound.add(s.get_name())
                    # (is_local: a method named "top" reads its own locals as module-scope in symtable's eyes)
                    if s.is_referenced() and s.is_global() and not (t is not top and s.is_local()):
                        reads.append((s.get_name(), t.get_name(), t.get_lineno()))
                for c in t.get_children():
                    walk(c)
            walk(top)
            bad += [f"{p.name}:{line} {name} (in {scope})" for name, scope, line in reads
                    if name not in bound and name not in known and not (name.startswith("__") and name.endswith("__"))]
        self.assertEqual(sorted(set(bad)), [])

    def test_no_server_code_names_the_record(self):
        """Code, not comments or docstrings: no name, attribute, import or string of a server module (tests aside)
        names tunnelrec, the record's kernel calls or the deleted Python; no square reads tunnel_lines; the old switch's
        name is a string only in revisit.NOT_SWITCHES; server/tunnelrec.py does not exist."""
        import ast
        self.assertFalse((self.SERVER / "tunnelrec.py").exists())
        bad, switch = [], []
        for p, tree in self._modules():
            docs = self._docstrings(tree)
            for n in ast.walk(tree):
                names = []
                if isinstance(n, ast.Name):
                    names = [n.id]
                elif isinstance(n, ast.Attribute):
                    names = [n.attr]
                    if n.attr == "tunnel_lines" and not (isinstance(n.value, ast.Name) and n.value.id == "bld"):
                        bad.append((p.name, n.lineno, "tunnel_lines"))
                    if n.attr == "TUNNELS" and isinstance(n.value, ast.Name) and n.value.id == "roadsys":
                        bad.append((p.name, n.lineno, "roadsys.TUNNELS"))
                elif isinstance(n, (ast.Import, ast.ImportFrom)):
                    names = [a.name.split(".")[0] for a in n.names] + ([n.module.split(".")[0]] if getattr(n, "module", None) else [])
                elif isinstance(n, ast.FunctionDef):
                    names = [n.name]
                elif isinstance(n, ast.Constant) and isinstance(n.value, str) and id(n) not in docs:
                    names = [w for w in self.GONE if w in n.value]
                    if self.SWITCH in n.value:
                        switch.append((p.name, n.lineno))
                bad += [(p.name, getattr(n, "lineno", 0), x) for x in names if x in self.GONE]
        self.assertEqual(bad, [])
        self.assertEqual({f for f, _ in switch}, {"revisit.py"}, switch)
        import revisit
        self.assertIn(self.SWITCH, revisit.NOT_SWITCHES)

    def test_no_module_has_the_switch_or_the_record(self):
        import blockworker
        import grading
        import plancache
        import portals
        import roadsys
        for mod, names in ((roadsys, ("TUNNELS", "TUNNELS_KERNEL", "_legacy_line", "_legacy_run", "LEGACY_REACH_M")),
                           (roads.TunnelProfiles, ("feature_legacy", "_feat_legacy", "holes")),
                           (roads, ("observed_blend", "_observed_heights", "_observed_section")),
                           (portals, ("inset", "_follow", "FOLLOW_DIP", "COVER_EDGE_M")),
                           (blockworker, ("_pins_legacy",))):
            for k in names:
                self.assertFalse(hasattr(mod, k), (getattr(mod, "__name__", mod), k))
        self.assertTrue(hasattr(roads.TunnelProfiles, "_observed_floor"), "dev's one observed floor")
        import inspect
        self.assertNotIn("legacy", inspect.signature(roadsys.pins_near).parameters)
        self.assertNotIn("rec", inspect.signature(portals.cover).parameters)
        self.assertEqual(list(inspect.signature(roads.tube_groups).parameters), ["parts", "subsea"])
        self.assertEqual(list(inspect.signature(roads.twin_tunnels).parameters), ["parts"])
        del grading, plancache

    def test_the_square_is_asked_with_six_arguments(self):
        """Every roadsys_square call passes six arguments: the native seventh (tunnels, the "TUN1" record block) is
        never given, so the kernel's default (no record) is the only square the server makes."""
        import ast
        calls = []
        for p, tree in self._modules():
            for n in ast.walk(tree):
                if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr == "roadsys_square":
                    calls.append((p.name, n.lineno, len(n.args), [k.arg for k in n.keywords],
                                  any(isinstance(a, ast.Starred) for a in n.args)))
        self.assertTrue(calls)
        for c in calls:
            self.assertEqual(c[2:], (6, [], False), c)

    def test_a_leftover_switch_value_changes_no_key(self):
        """BNE_ROADSYS_TUNNELS=on (or =1) in the environment: revisit keys nothing by it, plancache's plans format is
        the unset one (no .rst part: none exists any more), whichever road system mode."""
        import os
        import plancache
        import revisit
        import roadsys
        env = {k: v for k, v in os.environ.items() if k != self.SWITCH}

        def keys(v):
            e = dict(env) if v is None else dict(env, **{self.SWITCH: v})
            with mock.patch.dict(os.environ, e, clear=True):
                revisit._switches.clear()
                try:
                    return revisit.switches_key(), revisit.keyed_env(self.SWITCH), plancache.plans_format()
                finally:
                    revisit._switches.clear()
        for heights, surface in ((False, False), (True, True)):
            with mock.patch.object(roadsys, "HEIGHTS", heights), mock.patch.object(roadsys, "SURFACE", surface):
                unset = keys(None)
                self.assertFalse(unset[1])
                self.assertNotIn(".rst", unset[2])
                for v in ("on", "1", "true", "off"):
                    self.assertEqual(keys(v), unset, (v, heights))

    def test_nothing_outside_the_server_sets_the_switch(self):
        """No launcher, mod, build, packaging, CI or tool script names BNE_ROADSYS_TUNNELS (only the server's retired
        entry and history comments, the native record's own docs, and two corpus notes quoting 2026-11 runs)."""
        import os
        allow = {"server/revisit.py", "server/experimental.py", "server/roadsys.py", "tools/gallerycorpus.json",
                 "tools/tunnelcorpus.json"}
        exts = {".py", ".lua", ".sh", ".ps1", ".bat", ".cmd", ".js", ".ts", ".json", ".toml", ".cfg", ".ini", ".yml",
                ".yaml", ".iss", ".nsi", ".spec", ".txt", ".md", ".html"}
        skip = {".git", "native", "node_modules", "__pycache__", "target", "local_models"}
        hits = []
        for root, dirs, files in os.walk(self.REPO):
            rel = os.path.relpath(root, self.REPO).replace(os.sep, "/")
            dirs[:] = [d for d in dirs if d not in skip and not (rel == "server" and d == "tests")
                       and not d.startswith(".") or d == ".github"]
            for f in files:
                if os.path.splitext(f)[1].lower() not in exts:
                    continue
                path = os.path.join(root, f)
                r = os.path.relpath(path, self.REPO).replace(os.sep, "/")
                if r in allow or os.path.getsize(path) > 50_000_000:
                    continue
                try:
                    with open(path, "rb") as fh:
                        if self.SWITCH.encode() in fh.read():
                            hits.append(r)
                except OSError:
                    continue
        self.assertEqual(hits, [])
