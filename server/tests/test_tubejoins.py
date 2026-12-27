"""Tunnels that merge or split underground (tubejoins, 2026-12-23): no wall of one tube in the lanes of the other, the
room they make closed all round, a tube that joins none as it was."""
import math
import sys
import unittest
import unittest.mock
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import roadmesh  # noqa: E402
import roads  # noqa: E402
import tubejoins  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
import floorholes  # noqa: E402

BOX = (-256.0, -256.0, 256.0, 256.0)


def line(*pts, step=10.0):
    p = np.asarray(pts, float)
    s = np.r_[0, np.cumsum(np.hypot(*np.diff(p[:, :2], axis=0).T))]
    q = np.unique(np.r_[np.linspace(0, s[-1], int(s[-1] / step) + 2), s])
    return np.stack([np.interp(q, s, p[:, k]) for k in range(3)], 1)


def part(fid, pts, w=7.0, cls="motorway"):
    return fid, SimpleNamespace(**{**vars_of(cls), "width": w}), pts[:, :2], pts[:, 2], 0.0


def vars_of(cls):
    from test_roads import features
    sp = roads.road_specs(features([[(0, 0), (50, 0)]], [cls]))[0]
    return {k: getattr(sp, k) for k in dir(sp) if not k.startswith("_") and not callable(getattr(sp, k))}


def tunnels(parts, opened=(), h=None):
    return SimpleNamespace(parts=lambda cells, box: list(parts), open_parts=lambda cells, box: list(opened),
                           height=lambda fid: (h or {}).get(fid, roadmesh.TUNNEL_H), mouth=lambda fid: (False, False))


def chunks(t, box=BOX):
    with mock.patch.object(roads, "extras", lambda *a, **k: []):
        return [c for c in roads._tunnel_chunks(t, [], box) if c.get("tunnel")]


def mesh(ch):
    P, T = roadmesh.tunnel(ch, (0.0, 0.0, 0.0))[:2]
    return np.asarray(P)[np.asarray(T)]


def scan(parts, cut=None, tris=None):
    """A recording (tools/roadhits.py --dump) of the tunnels parts under level ground 30 m up; cut (iy, ix): its hole."""
    t = tunnels(parts)
    ch = chunks(t)
    if tris is None:
        got = [m(ch, (0.0, 0.0, 0.0)) for m in (roadmesh.deck, roadmesh.tunnel)]
        tris = np.concatenate([np.asarray(g[0])[np.asarray(g[1])] for g in got])
    at = np.arange(-100.0, 101.0)
    holes = np.zeros((201, 201), bool)
    if cut is not None:
        holes[cut] = True
    return {"lat": 0.0, "lon": 0.0, "tris": tris, "what": ["tunnel"] * len(tris),
            "terrain": (at, at, np.full((201, 201), 30.0), holes),
            "roads": [{"kind": "tunnel", "id": str(p[0]), "xy": p[2], "z": p[3], "half": np.full(len(p[3]), p[1].width / 2)}
                      for p in parts]}


def hits(tris, p, d, reach):
    """m along each direction d (r, 3) (unit) from p (r, 3) to the first triangle within reach (r,), inf: none."""
    lo, hi = tris.min(1), tris.max(1)
    q = p + d * reach[:, None]
    a, b = np.minimum(p, q), np.maximum(p, q)
    i, j = [], []
    for k in range(len(p)):
        t = np.flatnonzero(((lo <= b[k]) & (hi >= a[k])).all(1))
        i.append(np.full(len(t), k))
        j.append(t)
    i, j = np.concatenate(i), np.concatenate(j)
    V, w = tris[j], d[i]
    e1, e2 = V[:, 1] - V[:, 0], V[:, 2] - V[:, 0]
    h = np.cross(w, e2)
    det = (e1 * h).sum(1)
    ok = np.abs(det) > 1e-12
    f = 1.0 / np.where(ok, det, 1.0)
    s = p[i] - V[:, 0]
    u = f * (s * h).sum(1)
    c = np.cross(s, e1)
    v, t = f * (c * w).sum(1), f * (e2 * c).sum(1)
    m = ok & (u >= -1e-6) & (v >= -1e-6) & (u + v <= 1 + 1e-6) & (t > 1e-6) & (t <= reach[i])
    out = np.full(len(p), np.inf)
    np.minimum.at(out, i[m], t[m])
    return out


class Joins(unittest.TestCase):
    def setUp(self):
        if not tubejoins.ON:
            self.skipTest("BNE_TUBE_JOINS=off")

    def lanes_clear(self, tris, pts, w):
        s = np.r_[0, np.cumsum(np.hypot(*np.diff(pts[:, :2], axis=0).T))]
        q = np.arange(1.0, s[-1] - 1.0, 1.0)
        X = np.stack([np.interp(q, s, pts[:, k]) for k in range(3)], 1)
        t = np.gradient(X[:, :2], axis=0)
        t /= np.hypot(*t.T)[:, None]
        for off in np.linspace(-(w / 2 - 1.0), w / 2 - 1.0, 5):
            Y = X + np.c_[-t[:, 1] * off, t[:, 0] * off, np.zeros(len(X))]
            for up in (0.35, 1.4, 3.5):
                d = np.diff(Y, axis=0)
                L = np.linalg.norm(d, axis=1)
                bad = np.isfinite(hits(tris, Y[:-1] + [0, 0, up], d / L[:, None], L))
                self.assertFalse(bad.any(), (off, up, Y[:-1][bad][:3].round(1).tolist()))

    def closed(self, tris, pts, reach=60.0):
        """Every way out from over the line's points hits the tubes (the ways nearly along the line aside)."""
        rays, at = [], []
        for p, n in zip(pts[1:-1], pts[2:]):
            if abs(p[0]) > 85.0:            # (the tubes' own ends are open)
                continue
            ax = math.atan2(*(n - p)[1::-1])
            for a in np.arange(0.0, 360.0, 11.0):
                if abs(math.sin(math.radians(a) - ax)) < 0.45:
                    continue
                for el in (2.0, 25.0, 70.0):
                    a_, e_ = math.radians(a), math.radians(el)
                    d = np.array([math.cos(a_) * math.cos(e_), math.sin(a_) * math.cos(e_), math.sin(e_)])
                    rays.append(np.r_[p + [0.0, 0.0, 1.0], d])
                    at.append((p.round(1).tolist(), float(a), el))
        rays = np.array(rays)
        out = np.flatnonzero(np.isinf(hits(tris, rays[:, :3], rays[:, 3:], np.full(len(rays), reach))))
        self.assertFalse(len(out), [at[i] for i in out[:3]])

    def split(self, grade=0.0, w0=11.0, w1=7.5, w2=7.5, at=0.0):
        a = line((-120, 0, 0), (at, 0, 0))
        b = line((at, 0, 0), (130, 0, 0))
        c = line((at, 0, 0), (at + 60, 9, grade * 60), (130, 30, grade * 130))
        return [part("a.0#0", a, w0), part("b.0#0", b, w1), part("c.0#0", c, w2)], (a, b, c)

    def test_a_split_has_no_wall_in_any_lane_and_is_closed(self):
        for grade in (0.0, 0.02, -0.02):
            parts, ls = self.split(grade)
            tris = mesh(chunks(tunnels(parts)))
            for p, ln in zip(parts, ls):
                self.lanes_clear(tris, ln, p[1].width)
                self.closed(tris, ln)

    def test_it_was_walled_before(self):
        parts, (_a, b, _c) = self.split()
        with mock.patch.object(tubejoins, "ON", False):
            tris = mesh(chunks(tunnels(parts)))
        with self.assertRaises(AssertionError):
            self.lanes_clear(tris, b, 7.5)

    def test_a_ramp_joining_midway_along_a_tunnel(self):
        a, c = line((-130, 0, 0), (130, 0, 0)), line((0, 0, 0), (60, 9, 0), (130, 30, 0))
        tris = mesh(chunks(tunnels([part("a.0#0", a, 11.0), part("c.0#0", c)])))
        self.lanes_clear(tris, a, 11.0)
        self.closed(tris, a)
        self.closed(tris, c)

    def test_the_same_over_a_tile_s_edge(self):
        parts, ls = self.split()
        for x in (20.0, 41.0, 63.5):
            t = tunnels(parts)
            tris = np.concatenate([mesh(chunks(t, (-256.0, -256.0, x, 256.0))), mesh(chunks(t, (x, -256.0, 256.0, 256.0)))])
            for p, ln in zip(parts, ls):
                self.lanes_clear(tris, ln, p[1].width)
                self.closed(tris, ln)

    def test_a_low_box_section_and_a_full_tube(self):
        parts, ls = self.split()
        tris = mesh(chunks(tunnels(parts, h={"c.0#0": 5.0})))
        for p, ln in zip(parts, ls):
            self.lanes_clear(tris, ln, p[1].width)
            self.closed(tris, ln)

    def test_an_open_section_beside_a_tube(self):
        parts, (a, b, c) = self.split()
        tris = mesh(chunks(tunnels([parts[0], parts[1]], [parts[2]])))
        self.lanes_clear(tris, c, 7.5)
        self.lanes_clear(tris, b, 7.5)

    def test_the_road_out_of_a_mouth_beside_another_tunnel(self):
        # (Pittsburgh's 072c4cb5: out of its portal 14 m before the ramp's tube beside it ends)
        a, c = line((-120, 0, 0), (40, 0, 0)), line((-60, 0, 0), (20, 7.5, 0), (90, 12, 0))
        out = line((40, 0, 0.02), (120, 0, 0.02))
        t = tunnels([part("a.0#0", a, 14.0), part("c.0#0", c)])
        with mock.patch.object(roads, "_tunnel_approaches", lambda *k: [(out, 14.0)]):
            got = chunks(t)
        self.assertTrue(any(q["open"] for ch in got for q in ch.get("joins", ())))
        tris = mesh(got)
        self.lanes_clear(tris, out, 14.0)
        self.lanes_clear(tris, c, 7.5)
        # a floor under the road's lanes where the tube is cut away, none over the tube's own
        p = np.array([[60.0, 5.5, 1.0], [80.0, 6.0, 1.0]])
        d = np.tile([0.0, 0.0, -1.0], (2, 1))
        self.assertTrue(np.isfinite(hits(tris, p, d, np.full(2, 1.2))).all())

    def test_the_roads_that_go_on_from_a_mouth(self):
        far = np.array([[100.0, 0.0], [130.0, 0.0]])
        got = tubejoins.approaches([line((0, 0, 0), (100, 0, 0))], [
            (4.0, far[::-1]), (4.0, np.array([[130.0, 0.0], [400.0, 0.0]])), (4.0, np.array([[100.0, 5.0], [130.0, 5.0]]))])
        self.assertEqual(len(got), 2)
        self.assertEqual({g[0] for g in got}, {0})
        self.assertAlmostEqual(max(float(g[2][:, 0].max()) for g in got), 178.0, delta=4.1)

    def test_floors_that_merge_between_their_ends_lie_at_one_height(self):
        def road(a, b, z, free=(True, True), ends=(0, 1), level=-1, w=8.0):
            x = np.linspace(0, 1, 61)[:, None]
            xy = np.asarray(a, float) * (1 - x) + np.asarray(b, float) * x
            return {"xy": xy, "z": np.full(61, z), "shut": np.ones(61, bool), "w": w, "level": level, "ends": ends,
                    "free": free}
        a = road((-150, 0), (150, 0), 0.0, (False, False), ("a", "b"))
        # beside it from x = 0 on, its end inside the hill, another going on from there; 1 m higher
        c = road((-150, 60), (0, 3), 1.0, (False, True), ("c", "m"))
        e = road((0, 3), (150, 60), 1.0, (True, False), ("m", "d"))
        la, lc, le = tubejoins.lowered([a, c, e])
        self.assertEqual(float(la.max()), 0.0)
        self.assertAlmostEqual(float(lc[-1]), 1.0, delta=0.02)
        self.assertAlmostEqual(float(le[0]), float(lc[-1]), places=9)
        self.assertEqual((float(lc[0]), float(le[-1])), (0.0, 0.0))
        for q, v in ((c, lc), (e, le)):
            ds = np.hypot(*np.diff(q["xy"], axis=0).T)
            self.assertLessEqual(float((np.abs(np.diff(v)) / ds).max()), tubejoins.TIE_GRADE + 1e-9)
        # one passing over it, one of another level, one whose ends are both at portals right there: as they were
        for q in (road((0, -60), (0, 60), 6.0, ends=("x", "y")), road((0, -60), (0, 60), 1.0, ends=("x", "y"), level=-2)):
            self.assertTrue(all(float(v.max()) == 0.0 for v in tubejoins.lowered([a, q])))

    def test_the_ground_over_the_tube_beside_a_road_out_of_a_mouth_is_cut_from_its_lanes(self):
        # (Pittsburgh's ba39f86a: the slope from the road up to the soil over the tube beside it, 5 m high in its lanes)
        n = 64
        x, y = np.meshgrid(np.arange(n) - 32.0, np.arange(n) - 32.0)
        road, tube = line((-30, 0, 0), (30, 0, 0)), line((-30, 7, 0), (30, 7, 0))
        u = np.interp(y, [-6, -5, 1, 3], [3.0, 0.0, 0.0, 6.0])
        iy, ix = tubejoins.curtain(u, road, 5.0, tube, 5.0, -32.0, -32.0, 1.0)
        got = np.zeros((n, n), bool)
        got[iy, ix] = True
        self.assertTrue(got[32 + 1:32 + 3, 5:60].all())     # the slope in the lanes
        self.assertFalse(got[:32 + 1].any())                # not the road's own ground, nor the bank beyond the tube's reach
        self.assertFalse(got[32 + 5:].any())                # not outside the lanes
        self.assertEqual(len(tubejoins.curtain(u, road + [0, 0, 4.0], 5.0, tube, 5.0, -32.0, -32.0, 1.0)[0]), 0)

    def test_the_blocks_view_has_the_road_stage(self):
        # (without it no bake read the roads' own height: the view passes on only the settings it names)
        class Store:
            stage = staticmethod(lambda la, lo: la)

        class Chains:
            cls, cell_fn, elev, stores = roads.TunnelProfiles, None, None, {0: Store()}
        self.assertIs(roads.ChainView(Chains, None).stage, Store.stage)

    def test_a_bank_between_roads_is_told_from_a_roads_surface(self):
        class Frame:
            enu_to_geodetic = staticmethod(lambda e, n, u: (n, e, u))
            geodetic_to_enu = staticmethod(lambda la, lo, z: (lo, la, z))

        class View:
            frame, stage = Frame, staticmethod(lambda la, lo: np.full(np.shape(la), 10.0))
        u = np.full((8, 8), 10.2)
        u[:, 4:] = 13.0
        iy, ix = np.array([2, 2, 2]), np.array([1, 3, 5])       # the surface, a square rising from it, the bank
        own, below = line((-9, 2, 10), (20, 2, 10)), line((-9, 2, 7), (20, 2, 7))
        got = [roads._no_roads_ground(View, u, iy, ix, (0, 0, 8, 8), 1.0, ln).tolist() for ln in (own, below)]
        self.assertEqual(got[0], [False, True, True])       # the stage there is the tunnel's road
        self.assertEqual(got[1], [False, False, True])      # ... or a street's 3 m over it: its edge stays
        View.stage = None
        self.assertFalse(roads._no_roads_ground(View, u, iy, ix, (0, 0, 8, 8), 1.0, own).any())

    def test_a_lifted_islands_bank_is_no_roads_surface(self):
        # (the Monitor-Merrimac tunnel's south island, 2026-12-23: the stage leaves the island's lift out, the terrain
        # has it, 5 m high in the lanes; read as a street 5 m over the tunnel, or as nothing, it stayed)
        class Frame:
            enu_to_geodetic = staticmethod(lambda e, n, u: (n, e, u))
            geodetic_to_enu = staticmethod(lambda la, lo, z: (lo, la, z))

        class View:
            frame, raw, water = Frame, staticmethod(lambda la, lo: np.zeros(np.shape(la))), staticmethod(lambda la, lo: None)
            stage = staticmethod(lambda la, lo: np.where(np.asarray(lo) > 6.0, 5.2, 0.0))     # (a road at 5.2 past x = 6)
        u = np.full((8, 8), 5.0)
        u[:, :3] = 0.2                                      # (beside the tube the ground is down at the elevation's 0 m)
        iy, ix = np.array([2, 2]), np.array([2, 6])         # the bank's edge, the road's surface
        own = line((-9, 2, -5.5), (20, 2, -5.5))
        with mock.patch("seaislands.lift", lambda water, la, lo, z: np.asarray(z) + 20.0):
            got = roads._no_roads_ground(View, u, iy, ix, (0, 0, 8, 8), 1.0, own)
        self.assertEqual(got.tolist(), [True, False])       # (only the ground no road is on takes the lift)
        with mock.patch("seaislands.lift", lambda water, la, lo, z: z):
            self.assertFalse(roads._no_roads_ground(View, u, iy, ix, (0, 0, 8, 8), 1.0, own)[0])
        View.water = None                                   # (no water test, no islands)
        self.assertFalse(roads._no_roads_ground(View, u, iy, ix, (0, 0, 8, 8), 1.0, own)[0])

    def test_the_blocks_view_has_the_water_test(self):
        class Store:
            water = staticmethod(lambda la, lo: la)

        class Chains:
            cls, cell_fn, elev, stores = roads.TunnelProfiles, None, None, {0: Store()}
        self.assertIs(roads.ChainView(Chains, None).water, Store.water)

    def test_no_hole_where_three_floors_meet(self):
        # (the Porte Maillot, 48.878164, 2.280169: 8 m2 of three tunnels' lanes had none of their floors, each one's edge
        # pulled in for another; tools/floorholes.py on a recorded scan)
        for turn, dz, w in ((6.0, 0.4, 13.0), (10.0, 1.0, 13.0), (10.0, 1.9, 8.0), (16.0, 1.0, 13.0), (16.0, 1.9, 13.0)):
            a, b = math.radians(turn), math.radians(turn / 2)
            parts = [part("a", line((-90, 0, 0), (90, 0, 0)), 13.0),
                     part("b", line((-90 * math.cos(a), -90 * math.sin(a), dz), (90 * math.cos(a), 90 * math.sin(a), dz)), w),
                     part("c", line((-90 * math.cos(b), 90 * math.sin(b), dz / 2), (90 * math.cos(b), -90 * math.sin(b), dz / 2)), 8.0)]
            with self.subTest(turn=turn, dz=dz, w=w):
                self.assertEqual(floorholes.holes(scan(parts)), [])

    def test_the_bed_lies_under_every_floor(self):
        rows = line((0, 0, 5.0), (40, 0, 5.0))
        got = tubejoins.bed(rows, np.full(len(rows), 7.0), [(line((-9, 8, 4.0), (60, 8, 4.0)), 7.0),
                                                            (line((-9, 0, 0.0), (60, 0, 0.0)), 7.0)])
        z = {round(p[2], 3) for q in got for p in q}
        self.assertEqual(z, {4.0 - tubejoins.BED_UNDER_M})      # (not down to the road 5 m under it)
        self.assertEqual(tubejoins.bed(rows, np.full(len(rows), 7.0), [(line((-9, 40, 5.0), (60, 40, 5.0)), 7.0)]), [])

    def test_the_check_finds_a_hole(self):
        parts = [part("a", line((-90, 0, 0), (90, 0, 0)), 13.0)]
        whole = scan(parts)
        self.assertEqual(floorholes.holes(whole), [])
        keep = ~((whole["tris"][:, :, 0].max(1) > 0.0) & (np.abs(whole["tris"][:, :, 2]).max(1) < 2.0))
        torn = scan(parts, tris=whole["tris"][keep])
        got = floorholes.holes(torn)
        self.assertEqual([h[0] for h in got], ["lane"])
        self.assertGreater(got[0][1], 500.0)
        self.assertEqual(floorholes.holes(torn, before=floorholes.open_cells(torn)), [])
        # a square of the ground cut away: over the tunnel its floor is under it, beside it nothing is
        self.assertEqual(floorholes.holes(scan(parts, cut=(100, 100))), [])
        got = floorholes.holes(scan(parts, cut=(150, 100)))
        self.assertEqual([(h[0], h[1], round(h[2], 3), round(h[3], 3)) for h in got], [("ground", 1.0, 0.5, 50.5)])

    def test_a_ramp_in_a_buried_tunnel_s_lanes_comes_down_to_its_floor(self):
        x = np.arange(0., 401., 5.)
        ramp = {"xy": np.c_[x, np.full(len(x), 9.)], "z": np.zeros(len(x)), "shut": np.ones(len(x), bool), "w": 8.,
                "level": -1, "ends": (0, 1), "free": (True, True)}
        main = {**ramp, "xy": np.c_[x, np.zeros(len(x))], "z": np.full(len(x), -3.5), "w": 30., "ends": (2, 3)}
        self.assertAlmostEqual(float(tubejoins.lowered([ramp, {**main, "deep": True}])[0][40]), 3.5, delta=0.05)
        self.assertEqual(float(tubejoins.lowered([ramp, main])[0].max()), 0.0, "one passing over the other")

    def test_tubes_that_join_none_are_as_they_were(self):
        cases = {
            "one going on": [part("a.0#0", line((-100, 0, 0), (0, 0, 0)), 11.0), part("b.0#0", line((0, 0, 0), (100, 12, 0)))],
            "side by side, their walls in no lane": [part("a.0#0", line((-100, 0, 0), (100, 0, 0))),
                                                     part("b.0#0", line((-100, 9.5, 2.5), (100, 9.5, 2.5)))],
            "one over the other": [part("a.0#0", line((-100, 0, 0), (100, 0, 0))),
                                   part("b.0#0", line((0, -100, -9), (0, 100, -9)))]}
        for name, parts in cases.items():
            with self.subTest(name):
                got = chunks(tunnels(parts))
                self.assertFalse([c for c in got if c.get("joins") or c.get("cap")])
                with mock.patch.object(tubejoins, "ON", False):
                    was = chunks(tunnels(parts))
                self.assertEqual(mesh(got).tobytes(), mesh(was).tobytes())


def _curtain_whole(u, line, half, tube, reach, x0, y0, square):
    """curtain as it was until 2026-12-27: every square of the road's box against every segment."""
    T = tubejoins
    n = u.shape[0]
    lo, hi = line[:, :2].min(0) - half - square, line[:, :2].max(0) + half + square
    i0 = np.maximum(np.floor((lo - (x0, y0)) / square), 0).astype(int)
    i1 = np.minimum(np.ceil((hi - (x0, y0)) / square), n - 2).astype(int)
    if (i1 < i0).any():
        return np.zeros(0, np.int64), np.zeros(0, np.int64)
    ix, iy = (v.ravel() for v in np.meshgrid(np.arange(i0[0], i1[0] + 1), np.arange(i0[1], i1[1] + 1)))
    q = np.c_[x0 + (ix + 0.5) * square, y0 + (iy + 0.5) * square]
    d, z, beside = T._onto_some(q, line)
    k = np.flatnonzero(beside & (d < half + T.OPEN_SIDE_M - 0.71 * square))
    if not len(k):
        return np.zeros(0, np.int64), np.zeros(0, np.int64)
    dt, zt, bt = T._onto_some(q[k], tube)
    k = k[bt & (dt < reach + T.FILL_REACH_M - 1.5 * square) & (z[k] - zt < T.OPEN_OVER_M) & (zt - z[k] < T.OPEN_OVER_M)]
    c = np.stack([u[iy[k] + a, ix[k] + b] for a in (0, 1) for b in (0, 1)])
    k = k[(c.max(0) > z[k] + T.CURTAIN_M) & (c.min(0) < z[k] + T.OPEN_H)]
    return iy[k], ix[k]


class LongTunnelMemory(unittest.TestCase):
    """A block's squares against a long tunnel took 30 GB in each of three workers (Hampton Roads, 2026-12-27)."""

    def test_onto_in_parts_is_the_whole(self):
        r = np.random.default_rng(1)
        line = np.c_[np.cumsum(r.normal(3, 4, (40, 2)), 0), r.normal(0, 3, 40)]
        q = r.uniform(-60, 200, (701, 2))
        q[5:9] = line[3, :2]                            # (ties)
        whole = tubejoins._onto_some(q, line)
        for cells in (1, 39, 40, 41, 280, 1 << 18):
            with unittest.mock.patch.object(tubejoins, "ONTO_CELLS", cells):
                for k in (0, 1, 7, 701):
                    for a, b in zip(tubejoins._onto(q[:k], line), whole):
                        self.assertEqual(a.dtype, b.dtype)
                        np.testing.assert_array_equal(a, b[:k])

    def test_onto_near_is_the_whole_within_its_limit(self):
        r = np.random.default_rng(5)
        for n in range(40):
            m = int(r.integers(2, 60))
            line = np.c_[np.cumsum(r.normal(4, 9, (m, 2)), 0), r.normal(0, 3, m)]
            q = r.uniform(line[:, :2].min(0) - 40, line[:, :2].max(0) + 40, (900, 2))
            q[:m] = line[:, :2]                         # (ties between two segments)
            limit = float(r.uniform(1, 25))
            whole, got = tubejoins._onto_some(q, line), tubejoins._onto_near(q, line, limit, (16.0, 32.0)[n % 2])
            k = whole[0] < limit
            self.assertGreater(k.sum(), 0)
            for a, b in zip(got, whole):
                np.testing.assert_array_equal(a[k], b[k])
            self.assertTrue((got[0][~k] >= limit).all())

    def test_curtain_same_squares(self):
        r = np.random.default_rng(2)
        found = 0
        for n in range(60):
            m, square = 129, (1.0, 2.0)[n % 2]
            x0, y0 = r.uniform(-300, 300, 2)
            u = r.normal(0.5, 2.5, (m, m))
            t = np.linspace(-0.2, 1.2, int(r.integers(2, 25)))[:, None]
            a, b = r.uniform(0, m * square, (2, 2)) + (x0, y0)
            line = np.c_[a + t * (b - a) + r.normal(0, 1, (len(t), 2)), r.normal(0, 0.3, len(t))]
            tube = line + np.r_[r.normal(0, 9, 2), 0.2] if n % 5 else line + [400.0, 0.0, 0.0]
            half, reach = r.uniform(2, 12, 2)
            want = _curtain_whole(u, line, half, tube, reach, x0, y0, square)
            got = tubejoins.curtain(u, line, half, tube, reach, x0, y0, square)
            for g, w in zip(got, want):
                np.testing.assert_array_equal(g, w)
            found += len(want[0]) > 0
        self.assertGreater(found, 30)

    def test_curtain_memory(self):
        import tracemalloc
        t = np.linspace(0, 1, 150)
        line = np.c_[60 + 900 * t, 50 + 880 * t, -5 + 0 * t]
        u = np.full((1025, 1025), -3.0)
        tracemalloc.start()
        try:
            iy, _ix = tubejoins.curtain(u, line, 6.0, line, 8.0, 0.0, 0.0, 1.0)
            peak = tracemalloc.get_traced_memory()[1]
        finally:
            tracemalloc.stop()
        self.assertGreater(len(iy), 1000)
        self.assertLess(peak, 200e6)                    # (7 GB)


if __name__ == "__main__":
    unittest.main()
