"""Tunnel tubes side by side with no room for two shoulders (tubewalls, bug 304, 2026-12-28): each keeps its wall, none
stands in a lane, one section's walls go on in the next's."""
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import portals  # noqa: E402
import roadmesh  # noqa: E402
import roads  # noqa: E402
import tubewalls  # noqa: E402
from test_tubejoins import BOX, line, part, tunnels  # noqa: E402

W = 14.0            # the Fort McHenry Tunnel's carriageways (Overture), two lanes painted on each
LANE = 5.6          # m from the line to the outside of its outermost painted line


def paint(spec, pts, lon, **_k):
    """The road's two edge lines, 5.5 m from its middle."""
    d = np.gradient(pts[:, :2], axis=0)
    u = np.c_[-d[:, 1], d[:, 0]] / np.hypot(*d.T)[:, None]
    return [({"m": "line_white", "tl": 6.4, "p": 6}, 0.15, np.c_[pts[:, :2] + s * 5.5 * u, pts[:, 2]]) for s in (1, -1)]


def chunks(t, on=True):
    with mock.patch.object(tubewalls, "ON", on), mock.patch.object(roads, "extras", paint):
        return [c for c in roads._tunnel_chunks(t, [], BOX) if c.get("tunnel")]


def hits(ch, pts, h=1.5):
    """(left, right) m from each point (x, y, floor z) to the nearest face across the road (+y / -y), h m up."""
    P, T = roadmesh.tunnel(ch, (0.0, 0.0, 0.0))[:2]
    t = np.asarray(P)[np.asarray(T)]
    out = np.full((len(pts), 2), np.inf)
    for i, (x, y, z) in enumerate(pts):
        for tri in t[(t[..., 0].min(1) <= x) & (t[..., 0].max(1) >= x)
                     & (t[..., 2].min(1) <= z + h) & (t[..., 2].max(1) >= z + h)]:
            q = tri[:, [0, 2]] - (x, z + h)
            a, b, c = q
            det = (b[0] - a[0]) * (c[1] - a[1]) - (c[0] - a[0]) * (b[1] - a[1])
            if abs(det) < 1e-9:
                continue
            v = ((-a[0]) * (c[1] - a[1]) - (c[0] - a[0]) * (-a[1])) / det
            w = ((b[0] - a[0]) * (-a[1]) - (-a[0]) * (b[1] - a[1])) / det
            if v < -1e-6 or w < -1e-6 or v + w > 1 + 1e-6:
                continue
            d = tri[0, 1] + v * (tri[1, 1] - tri[0, 1]) + w * (tri[2, 1] - tri[0, 1]) - y
            out[i, 0 if d > 0 else 1] = min(out[i, 0 if d > 0 else 1], abs(d))
    return out


def bore(fid, y, z0, z1, x0=-200.0, x1=200.0):
    return part(fid, line((x0, y, z0), (x1, y, z1)), w=W)


def points(y, z0, z1, x0=-200.0, x1=200.0, step=7.3):
    x = np.arange(x0 + 3.1, x1 - 3.0, step)
    return np.c_[x, np.full(len(x), y), np.interp(x, (x0, x1), (z0, z1))]


class TubeWallsTest(unittest.TestCase):
    def test_two_bores_too_near_keep_a_wall_between_them(self):
        # (4a2ab096 and e5fb8cf8: 11.4-14.4 m apart, floors 0-2.2 m apart in height)
        for apart, dz in ((14.4, 3.0), (12.6, 3.0), (11.5, 2.5)):
            t = tunnels([bore("a", 0.0, 0.0, 0.0), bore("b", apart, dz, 1.0)])
            with self.subTest(apart=apart):
                for y, z0, z1 in ((0.0, 0.0, 0.0), (apart, dz, 1.0)):
                    got = hits(chunks(t), points(y, z0, z1))
                    self.assertGreater(got.min(), LANE, "a wall in the lanes")
                    self.assertLess(got.max(), W / 2 + roadmesh.TUNNEL_SHOULDER + 0.05, "no wall")
                before = hits(chunks(t, on=False), points(0.0, 0.0, 0.0))
                self.assertTrue(before.max() > 12.0 or before.min() < LANE, "as before: opened, or in the lanes")

    def test_a_section_goes_on_in_the_next_without_a_step(self):
        t = tunnels([bore("a#0", 0.0, 0.0, 0.0, x1=0.0), bore("a#1", 0.0, 0.0, 0.0, x0=0.0), bore("b", 13.0, 3.0, 3.0)])
        walls = {}
        for c in chunks(t):
            if c.get("tube_only") and "a" in str(c.get("fid", "a")) and abs(c["n"][0][1]) < 2.0:
                for at in (0, -1):
                    if abs(c["n"][at][0]) < 1e-6:
                        walls.setdefault(round(c["n"][at][0]), []).append((c["n"][at][1], c["ws"][at]))
        (one, two), = walls.values()
        self.assertTrue(np.allclose(one, two, atol=0.01), (one, two))

    def test_a_twin_tube_goes_on_as_the_next_one(self):
        # (64d29847 and bf895346, 13.1 m apart, their sections' ends 3 m apart: a stub of either's own tube between the
        # two twin tubes, its wall on the yellow line at 39.26318, -76.56822)
        t = tunnels([bore("a#0", 0.0, 0.0, 0.0, x1=0.0), bore("a#1", 0.0, 0.0, 0.0, x0=0.0),
                     bore("b#0", 13.1, 0.0, 0.0, x1=3.5), bore("b#1", 13.1, 0.0, 0.0, x0=3.5)])
        pts = points(0.0, 0.0, 0.0, x0=-12.0, x1=12.0, step=0.5)
        got = hits(chunks(t), pts)
        self.assertGreater(got[:, 0].min(), 13.1 + W / 2, "a wall between the two roads")
        self.assertLess(got.max(), 13.1 + W / 2 + roadmesh.TUNNEL_SHOULDER + 0.05, "no wall round them")
        self.assertLess(hits(chunks(t, on=False), pts)[:, 0].min(), 13.1, "as before")

    def test_tunnels_with_room_or_merging_are_as_they_were(self):
        far = [bore("a", 0.0, 0.0, 0.0), bore("b", 18.0, 3.0, 3.0)]
        merge = [bore("a", 0.0, 0.0, 0.0), part("b", line((-200.0, 0.0, 0.0), (0.0, 9.0, 0.0), (200.0, 60.0, 0.0)), w=W)]
        for name, p in (("far", far), ("merge", merge)):
            with self.subTest(name):
                self.assertEqual(repr(chunks(tunnels(p))), repr(chunks(tunnels(p), on=False)))

    def test_a_mouth_beside_the_next_tube_stands_in_no_lane(self):
        # (39.26361, -76.56644, bug 336: the next bore's headwall 2 m inside the left lane's line, hit at 60 mph; and its
        # outside box, the last 20 m bare, as wide as the tube is where it has room)
        t = tunnels([part("a", line((-200.0, 0.0, 0.0), (0.0, 0.0, 0.0)), w=W),
                     part("b", line((-200.0, 16.0, 2.5), (0.0, 12.2, 2.5)), w=W)])
        t.mouth = lambda fid: (False, True)
        t.frame = None
        t._ground = lambda xy: np.where(np.asarray(xy)[:, 0] > -20.0, 6.5, 20.0)
        for on in (True, False):
            with mock.patch.object(portals, "_others", lambda *a, **k: []):
                P, T = roadmesh.tunnel(chunks(t, on), (0.0, 0.0, 0.0))[:2]
            tri = np.asarray(P)[np.asarray(T)]
            q = np.linspace(0.0, 1.0, 41)
            v, w = (g[np.add.outer(q, q) <= 1.0] for g in np.meshgrid(q, q))
            c = (tri[:, None, 0] + v[None, :, None] * (tri[:, None, 1] - tri[:, None, 0])
                 + w[None, :, None] * (tri[:, None, 2] - tri[:, None, 0])).reshape(-1, 3)      # (points of its faces)
            c = c[(c[:, 0] > -30.0) & (c[:, 0] < 20.0) & (c[:, 1] > -LANE) & (c[:, 2] > 0.7) & (c[:, 2] < 4.5)]
            got = float(np.abs(c[:, 1]).min())
            if on:
                self.assertGreater(got, LANE, "in the lanes")
            else:
                self.assertLess(got, LANE, "as before")

    def test_a_service_tunnel_from_the_roads_own_line_is_no_neighbour(self):
        # (Fort Pitt, 40.43746, -80.01380, 2027-01-01: mapped from the motorway's axis 3 m before its mouth, 9 m over its
        # floor and falling: the motorway's wall stood 3 m in its lanes, its mouth turned 48 degrees)
        road = line((-200.0, 0.0, 0.0), (0.0, 0.0, 0.0))
        small = line((-4.0, 0.0, 9.2), (5.2, -7.7, -0.4), (14.0, -15.0, -1.8))
        walls, _apart = tubewalls.plan([{"line": road, "of": (0,)}], [(road, W, 1.3), (small, 3.0, 0.25)], ["a", "b"],
                                       roadmesh.TUNNEL_SHOULDER)
        self.assertEqual(walls, [None])

    def test_past_the_neighbours_end_the_wall_moves_out_again(self):
        t = SimpleNamespace(**vars(tunnels([bore("a", 0.0, 0.0, 0.0), bore("b", 13.0, 3.0, 3.0, x1=60.0)])))
        got = hits(chunks(t), points(0.0, 0.0, 0.0, step=2.0))[:, 0]
        self.assertGreater(got.min(), LANE)
        self.assertAlmostEqual(float(got[-1]), W / 2 + roadmesh.TUNNEL_SHOULDER, delta=0.03)
        self.assertLess(float(np.abs(np.diff(got)).max()), 0.25, "eased out")


if __name__ == "__main__":
    unittest.main()
