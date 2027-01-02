"""Underwater tunnel consumers: synthetic geography, real generated profiles and water-volume bounds."""
import sys
import json
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import patch
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import roads
import grading
import geotiles
import roadmesh
import roadz
import seaislands
from test_roads import FRAME, LON, M_LON, features
from test_server import ServerHarness


class SubseaProfileTest(unittest.TestCase):
    def setup_bay(self, reverse=False, surface=None):
        lines = [[(-1200., 0.), (-400., 0.)], [(-400., 0.), (400., 0.)], [(400., 0.), (1200., 0.)]]
        if reverse: lines[1].reverse()
        f = features(lines, ["primary"] * 3, flags=[(i, "is_tunnel") for i in range(3)],
                     surfaces=[(i, surface) for i in range(3)] if surface else ())
        def ground(lat, lon):
            x = (np.asarray(lon) - LON) * M_LON
            return np.where(np.abs(x) < 600., -30., 5.)
        def water(lat, lon):
            x = (np.asarray(lon) - LON) * M_LON
            d = np.where(np.abs(x) < 600., 30., 0.)
            return d, np.where(d > 0, 0., np.nan)
        tp = roads.TunnelProfiles(FRAME, lambda key: f, ground)
        tp.raw = ground
        tp.wet = lambda lat, lon: water(lat, lon)[0]
        tp.water = water
        return tp, f

    def test_a_dip_in_the_dry_bank_over_a_bore_is_a_box_not_two_portals(self):
        # (Tokyo's Shuto Expressway at the Ukishima junction, 2026-12-21: a bore's dry stretch with 5-7.5 m of ground
        # over its floor, short of TUNNEL_COVER, was built open between two covered stretches, a portal each side with
        # its terrain hole: blocked 8 m, holes up to 128 squares open)
        lines = [[(-1200., 0.), (-400., 0.)], [(-400., 0.), (400., 0.)], [(400., 0.), (1200., 0.)]]
        f = features(lines, ["motorway"] * 3, flags=[(i, "is_tunnel") for i in range(3)])
        def ground(lat, lon):
            x = (np.asarray(lon) - LON) * M_LON
            return np.where(np.abs(x) < 600., -30., np.where((x > 820.) & (x < 836.), -15., 5.))
        def water(lat, lon):
            x = (np.asarray(lon) - LON) * M_LON
            d = np.where(np.abs(x) < 600., 30., 0.)
            return d, np.where(d > 0, 0., np.nan)
        tp = roads.TunnelProfiles(FRAME, lambda key: f, ground)
        tp.raw, tp.water = ground, water
        tp.wet = lambda lat, lon: water(lat, lon)[0]
        tp.parts([f], (-1300., -100., 1300., 100.))
        pid = next(p for p in tp.sections if p.startswith(str(f.ids[2]) + "."))
        _sp, xy, z, _lo = tp.done[(str(f.ids[2]), 0)]
        secs = tp.sections[pid]
        dip = [n for n, (a, b, kind) in enumerate(secs) if xy[a, 0] <= 836. and xy[b, 0] >= 820.]
        self.assertTrue(dip)
        for n in dip:
            self.assertNotEqual(secs[n][2], 0, f"the dip open: {secs}")
        covered = [n for n, (a, b, kind) in enumerate(secs) if kind]
        inner = [tp.mouth(f"{pid}#{n}") for n in covered[:-1]] + [tp.mouth(f"{pid}#{covered[-1]}")[:1]]
        self.assertTrue(all(not any(m) for m in inner), f"a portal inside the tunnel: {secs} {inner}")
        self.assertTrue(tp.mouth(f"{pid}#{covered[-1]}")[1], "its own portal kept")

    def test_a_mound_over_a_box_makes_no_few_metres_of_full_tunnel(self):
        # (Fort McHenry, 39.26445, -76.58969: the last 8 m of the box a 6.8 m tube, its mouth's collar in a lane of the
        # other bore's road)
        lines = [[(-1200., 0.), (-400., 0.)], [(-400., 0.), (400., 0.)], [(400., 0.), (1200., 0.)]]
        f = features(lines, ["motorway"] * 3, flags=[(i, "is_tunnel") for i in range(3)])

        def ground(lat, lon):
            x = (np.asarray(lon) - LON) * M_LON
            return np.where(np.abs(x) < 600., -30., np.where((x > 1050.) & (x < 1070.), 8., 5.))

        def water(lat, lon):
            x = (np.asarray(lon) - LON) * M_LON
            d = np.where(np.abs(x) < 600., 30., 0.)
            return d, np.where(d > 0, 0., np.nan)

        def short(shallow):
            with patch.object(roads, "_shallow_full_low", shallow):
                tp = roads.TunnelProfiles(FRAME, lambda key: f, ground)
                tp.raw, tp.water = ground, water
                tp.wet = lambda lat, lon: water(lat, lon)[0]
                tp.parts([f], (-1300., -100., 1300., 100.))
            pid = next(p for p in tp.sections if p.startswith(str(f.ids[2]) + "."))
            xy = tp.done[(str(f.ids[2]), 0)][1]
            return [(float(xy[a, 0]), float(xy[b, 0])) for a, b, kind in tp.sections[pid]
                    if kind == 2 and abs(xy[b, 0] - xy[a, 0]) < roads.FULL_MIN_M]
        self.assertEqual(short(roads._shallow_full_low), [])
        self.assertTrue(short(lambda s, g, floor, kinds: (floor, kinds)), "(as it was)")

    def test_a_shut_dip_under_a_road_keeps_its_roof_under_that_road(self):
        # (the Shuto's bores at Ukishima and Fort McHenry's west approach, 2026-12-21: a dip shut as a motorway's box,
        # at least MAJOR_LOW_H tall, stood 0.1-0.2 m from the lanes of a road crossing over it, or through them)
        lines = [[(-1200., 0.), (-400., 0.)], [(-400., 0.), (400., 0.)], [(400., 0.), (1200., 0.)],
                 [(828., -80.), (828., 80.)]]
        f = features(lines, ["motorway"] * 3 + ["primary"], flags=[(i, "is_tunnel") for i in range(3)])
        def ground(lat, lon):
            x = (np.asarray(lon) - LON) * M_LON
            return np.where(np.abs(x) < 600., -30., np.where((x > 816.) & (x < 840.), -15., 5.))
        def water(lat, lon):
            x = (np.asarray(lon) - LON) * M_LON
            d = np.where(np.abs(x) < 600., 30., 0.)
            return d, np.where(d > 0, 0., np.nan)
        tp = roads.TunnelProfiles(FRAME, lambda key: f, ground)
        tp.raw, tp.water = ground, water
        tp.wet = lambda lat, lon: water(lat, lon)[0]
        tp.parts([f], (-1300., -100., 1300., 100.))
        pid = next(p for p in tp.sections if p.startswith(str(f.ids[2]) + "."))
        _sp, xy, z, _lo = tp.done[(str(f.ids[2]), 0)]
        secs = tp.sections[pid]
        box = [n for n, (a, b, kind) in enumerate(secs) if kind == 1 and xy[a, 0] < 828. < xy[b, 0]]
        self.assertEqual(len(box), 1, f"the dip shut: {secs}")
        a, b, _k = secs[box[0]]
        floor = float(np.interp(828., xy[a:b + 1, 0], z[a:b + 1]))
        th = tp.heights[f"{pid}#{box[0]}"]
        self.assertLessEqual(floor + th, -15. - 0.3, f"the roof {floor + th:.2f} under the road at -15")
        self.assertGreaterEqual(th, roads.TUNNEL_LOW_H - 1e-6)

    def city(self, side=5.):
        """A tunnel under a city's flat ground at 5 m and on under a bay, a ramp joining it at x = 0 (side: the ground
        20 m and more beside the tunnel): (its store, its layer)."""
        lines = [[(-1200., 0.), (0., 0.)], [(0., 0.), (1200., 0.)], [(1200., 0.), (2400., 0.)], [(0., 0.), (300., -400.)]]
        f = features(lines, ["motorway"] * 4, flags=[(i, "is_tunnel") for i in range(4)])

        def xy(lat, lon):
            e, n, _ = FRAME.geodetic_to_enu(np.asarray(lat), np.asarray(lon), np.zeros(np.shape(lat)))
            return np.asarray(e), np.asarray(n)

        def ground(lat, lon):
            x, y = xy(lat, lon)
            return np.where((x > 1500.) & (x < 2100.), -10., np.where(np.abs(y) < 15., 5., side))

        def water(lat, lon):
            x = xy(lat, lon)[0]
            d = np.where((x > 1500.) & (x < 2100.), 10., 0.)
            return d, np.where(d > 0, 0., np.nan)
        tp = roads.TunnelProfiles(FRAME, lambda key: f, ground)
        tp.raw, tp.water = ground, water
        tp.wet = lambda lat, lon: water(lat, lon)[0]
        tp.parts([f], (-1300., -500., 2500., 100.))
        return tp, f

    def open_m(self, tp, f, i):
        """m of part i's line in its open sections."""
        _sp, xy, _z, _lo = tp.done[(str(f.ids[i]), 0)]
        pid = next(p for p in tp.sections if p.startswith(str(f.ids[i]) + "."))
        s = np.r_[0., np.cumsum(np.hypot(*np.diff(xy, axis=0).T))]
        return sum(float(s[b] - s[a]) for a, b, kind in tp.sections[pid] if not kind)

    def test_a_joint_under_a_city_lies_buried_not_at_the_street(self):
        # (Boston's I-93, 42.36233, -71.05589, 2026-12-23: its floor came up under the street at every ramp's joint, an
        # open trench through the city with the streets' soil across its lanes)
        import subsea
        tp, f = self.city()
        for i, at in ((0, -1), (1, 0), (3, 0)):
            z = tp.done[(str(f.ids[i]), 0)][2]
            self.assertLess(float(z[at]), 5. - roads.BURY_OPEN_M + 0.5, f"part {i} at the joint")
        self.assertLess(self.open_m(tp, f, 0), 200., "open only down from its portal")
        self.assertLess(self.open_m(tp, f, 1), 1., "covered from joint to joint")
        with patch.object(subsea, "BURY_ON", False):
            tp, f = self.city()
        self.assertGreater(self.open_m(tp, f, 1), 200., "(as it was)")

    def test_a_tunnel_in_a_cutting_is_not_buried(self):
        tp, f = self.city(side=11.)
        self.assertGreater(float(tp.done[(str(f.ids[1]), 0)][2][0]), 4., "at the cutting's floor")

    def test_a_buried_part_is_open_only_down_from_its_portal(self):
        cover = np.r_[np.linspace(0., 6.4, 20), np.full(20, 6.5), np.full(5, 4.5), np.full(20, 6.5)]
        got = roads._uw_buried(np.zeros(len(cover), np.int64), cover, (False, True))
        self.assertTrue((got[cover < 5.7][:15] == 0).all() and (got[20:] == 1).all(), got)
        got = roads._uw_buried(np.zeros(10, np.int64), np.full(10, 4.5), (True, True))
        self.assertTrue((got == 1).all(), "from joint to joint")
        got = roads._uw_buried(np.zeros(10, np.int64), np.full(10, 2.0), (True, True))
        self.assertTrue((got == 0).all(), "no box fits")

    def test_a_short_pit_between_buried_stretches_is_tunnel_too(self):
        # (I-93 at 42.36315, -71.05720: up into a 130 m pit of the elevation, the streets over it in its lanes)
        import subsea
        s = np.arange(0., 400., 10.)
        cover = np.where((s >= 100.) & (s < 230.), 1., 7.)
        got = roads._uw_buried(np.zeros(len(s), np.int64), cover, (False, False), s)
        self.assertTrue((got == 1).all(), got)
        long = np.where((s >= 100.) & (s < 300.), 1., 7.)
        got = roads._uw_buried(np.zeros(len(s), np.int64), long, (False, False), s)
        np.testing.assert_array_equal(got, long > 6.)
        np.testing.assert_array_equal(roads._uw_buried(np.zeros(len(s), np.int64), cover, (False, False)), cover > 6.)
        self.assertTrue(subsea._over_gaps(s, cover > 6., roads.BURY_RUN_M).all())
        np.testing.assert_array_equal(subsea._over_gaps(s, long > 6., roads.BURY_RUN_M), long > 6.)

    def test_a_last_resort_floor_under_water_is_a_box_not_an_open_road(self):
        s = np.arange(0.0, 200.0, 4.0)
        depth = np.where((s >= 80.0) & (s < 160.0), 1.0, 0.0)
        level = np.where(depth > 0, 0.0, np.nan)
        floor = -0.05 * s
        full = np.where(s >= 120.0, 2, 0)
        got = roads._uw_boxed(full, s, depth, level, floor)
        self.assertTrue((got[(s >= 68.0) & (s < 120.0)] == 1).all(), got)
        self.assertTrue((got[s < 68.0] == 0).all(), "open on dry land before the water")
        np.testing.assert_array_equal(got[s >= 120.0], full[s >= 120.0])
        np.testing.assert_array_equal(roads._uw_boxed(full, s, depth * 0, level, floor), full)

    def test_a_mapped_subsea_chain_is_built_including_its_landward_parts(self):
        tp, f = self.setup_bay()
        parts = tp.parts([f], (-1300., -100., 1300., 100.))
        self.assertTrue(parts, "a mapped subsea tunnel must not be discarded solely because its chain crosses water")
        self.assertGreaterEqual(len(parts), 3)
        samples = [(xy, z) for _fid, _spec, xy, z, _lon in parts]
        inside = np.concatenate([z[np.abs(xy[:, 0]) < 500.] for xy, z in samples])
        self.assertTrue(len(inside))
        self.assertLessEqual(float(inside.max()), -30. - roads.TUNNEL_COVER + .02)

    def test_reversed_source_parts_have_one_floor_and_no_internal_portals(self):
        tp, f = self.setup_bay(reverse=True)
        tp.parts([f], (-1300., -100., 1300., 100.))
        a, b, c = [tp.done[(str(fid), 0)] for fid in f.ids]
        self.assertAlmostEqual(a[2][-1], b[2][-1], delta=1e-5)
        self.assertAlmostEqual(b[2][0], c[2][0], delta=1e-5)
        for pid, sections in tp.sections.items():
            for index, (a, b, kind) in enumerate(sections):
                if not kind: continue
                mouth = tp.mouth(f"{pid}#{index}")
                if pid.startswith(str(f.ids[1]) + "."): self.assertEqual(mouth, (False, False))
        for _sp, xy, z, _lo in tp.done.values():
            s = np.r_[0., np.cumsum(np.hypot(*np.diff(xy, axis=0).T))]
            self.assertLessEqual(np.max(np.abs(np.diff(z) / np.diff(s))), .08001)

    def test_grading_reads_the_same_region_profile_without_reentering_a_grader(self):
        tp, f = self.setup_bay()
        md = SimpleNamespace(cell=lambda *a, **kw: SimpleNamespace(layers={"roads": f}))
        pl = grading._Planner(FRAME, md, tp.raw)
        pl.wet, pl.water, pl.tunnel_raw = tp.wet, tp.water, tp.raw
        portals = {}
        sections = pl._tunnel_sections(f, portals=portals)
        self.assertTrue(sections)
        def setup(st):
            st.raw, st.water, st.wet = tp.raw, tp.water, tp.wet
        cs = roads.ChainStore(roads.TunnelProfiles, lambda _key: f, tp.raw, setup)
        mesh = roads.ChainView(cs, FRAME)
        covered = mesh.parts([f], (-1300., -100., 1300., 100.))
        self.assertTrue(covered)
        by_id = {fid: (xy, z) for fid, _sp, xy, z, _lo in covered}
        for fid, _sp, xy, z, kind in sections:
            if not kind: continue
            mxy, mz = by_id[fid]
            la, lo, _h = geotiles.world_to_geodetic(FRAME, np.c_[mxy, mz])
            datum = FRAME.geodetic_to_enu(la, lo, z + grading.ROAD_LIFT)[2]
            np.testing.assert_allclose(datum, mz, atol=1e-6)
            p = grading.Plan(xy, z, 5.)
            physical = grading.grade_points(xy[:, 0], xy[:, 1], np.zeros(len(xy)), [p], grading.ROAD_LIFT)
            expected = FRAME.geodetic_to_enu(la, lo, physical)[2]
            # The existing local grade_points blend averages adjacent segments near sample boundaries.
            # Check its physical handoff separately from the exact shared profile datum above.
            np.testing.assert_allclose(expected, mz, atol=.02)
            np.testing.assert_allclose(xy, mxy, atol=1e-6)
        mouths = pl._mouth_plans(sections, portals)
        self.assertTrue(mouths)
        self.assertFalse(any(fid.startswith(str(f.ids[1]) + ".0#") for fid, _p in mouths),
                         "source joints must not cut new mouths")

    def test_side_by_side_bores_share_one_floor_eased_to_their_own_portals(self):
        # (BNE_ROADSYS=surface, subsea TWIN_*, earthfast 640) two 14 m bores 13 m apart under a bay, the ground over the
        # second 0.3 m higher on land: each floor solved under its own ground line came apart at their meeting floors
        # (Fort McHenry's 12-14 cm lips, 2026-11-26); held at the lower, each portal at its own height
        lines = [[(-1200., 0.), (1200., 0.)], [(-1200., 13.), (1200., 13.)],
                 [(-1500., 0.), (-1200., 0.)], [(1200., 0.), (1500., 0.)],
                 [(-1500., 13.), (-1200., 13.)], [(1200., 13.), (1500., 13.)]]      # (t1j: their approach roads)
        f = features(lines, ["motorway"] * 6, widths=[(i, 14.0) for i in range(6)],
                     flags=[(0, "is_tunnel"), (1, "is_tunnel")])

        def ground(lat, lon):
            x = (np.asarray(lon) - LON) * M_LON
            y = (np.asarray(lat) - 39.2834) * 111320.0
            return np.where(np.abs(x) < 600., -30., 5. + .3 * (y > 6.5) + .002 * np.abs(x))

        def water(lat, lon):
            x = (np.asarray(lon) - LON) * M_LON
            d = np.where(np.abs(x) < 600., 30., 0.)
            return d, np.where(d > 0, 0., np.nan)

        def floors(box_on):
            with patch.object(roads, "UNDERWATER_BOX", box_on):
                tp = roads.TunnelProfiles(FRAME, lambda key: f, ground)
                tp.raw, tp.wet, tp.water = ground, (lambda la, lo: water(la, lo)[0]), water
                parts = tp.parts([f], (-1300., -100., 1300., 100.))
            out = {}
            for fid, _sp, xy, z, _lo in parts:
                out.setdefault(1 if float(np.mean(xy[:, 1])) > 6.5 else 0, []).append((xy, z))
            ret = []
            for b in (0, 1):
                xy = np.concatenate([p[0] for p in sorted(out[b], key=lambda p: p[0][0, 0])])
                z = np.concatenate([p[1] for p in sorted(out[b], key=lambda p: p[0][0, 0])])
                o = np.argsort(xy[:, 0], kind="stable")
                ret.append((xy[o, 0], z[o]))
            return ret

        (xa, za), (xb, zb) = floors(True)
        # (t1j: solved as one profile through the portals, each bore's approach with it, held at one floor right
        # through the mouths)
        xs = np.linspace(-1200., 1200., 49)
        fa, fb = np.interp(xs, xa, za), np.interp(xs, xb, zb)
        self.assertLess(float(np.abs(fa - fb).max()), 1e-3, "one floor all along")
        self.assertAlmostEqual(float(zb[0] - za[0]), 0.0, delta=1e-3)       # (the solver's tolerance)
        (xa0, za0), (xb0, zb0) = floors(False)
        self.assertGreater(float(np.abs(np.interp(xs, xa0, za0) - np.interp(xs, xb0, zb0)).max()), .05)
        self.assertGreater(float(zb0[0] - za0[0]), .25)                     # (off: each portal at its own ground)

    def test_one_profile_through_the_portal(self):
        # (t1j, subsea.ONE_PROFILE) a motorway tunnel under a bay, its approach roads mapped on from both portals: each
        # approach is solved with the floor as one profile (no pin at the portal: its height is an output, under the
        # road's own surface), the grade continuous through the mouth, back on the road's own height at its outer end
        import subsea
        lines = [[(-1500., 0.), (-1200., 0.)], [(-1200., 0.), (1200., 0.)], [(1200., 0.), (1500., 0.)]]
        f = features(lines, ["motorway"] * 3, widths=[(i, 14.0) for i in range(3)], flags=[(1, "is_tunnel")])

        def ground(lat, lon):
            x = (np.asarray(lon) - LON) * M_LON
            return np.where(np.abs(x) < 600., -30., 5. + .002 * np.abs(x))

        def water(lat, lon):
            x = (np.asarray(lon) - LON) * M_LON
            d = np.where(np.abs(x) < 600., 30., 0.)
            return d, np.where(d > 0, 0., np.nan)

        def solve(on):
            with patch.object(roads, "UNDERWATER_BOX", True), patch.object(subsea, "ONE_PROFILE", on):
                tp = roads.TunnelProfiles(FRAME, lambda key: f, ground)
                tp.raw, tp.wet, tp.water = ground, (lambda la, lo: water(la, lo)[0]), water
                parts = tp.parts([f], (-1600., -100., 1600., 100.))
            xy = np.concatenate([p[2] for p in parts])
            z = np.concatenate([p[3] for p in parts])
            o = np.argsort(xy[:, 0], kind="stable")
            return tp, xy[o, 0], z[o]

        tp, x, z = solve(True)
        self.assertEqual(len(tp.approaches), 1)
        got = next(iter(tp.approaches.values()))
        self.assertEqual(len(got), 2)
        for last, ala, alo, ah, _ag in got:
            ae, an, az = (np.asarray(v, np.float64) for v in FRAME.geodetic_to_enu(ala, alo, ah))
            axy = np.c_[ae, an]
            sign = 1.0 if last else -1.0
            px = float(x[-1] if last else x[0])
            self.assertAlmostEqual(float(axy[0, 0]), px, delta=0.01)                         # (from its portal ...)
            self.assertAlmostEqual(float(abs(axy[-1, 0] - px)), subsea.APPROACH_M, delta=subsea.STEP)    # (... outward)
            g = 5. + .002 * np.abs(axy[:, 0])
            self.assertLessEqual(float((az - g).max()), 1e-3)                                # (never over the road)
            self.assertGreaterEqual(float((az - g).min()), -subsea.APPROACH_CUT_M - 1e-3)    # (the cut bounded)
            self.assertLess(abs(float(az[-1] - g[-1])), 0.25)        # (its outer end: near the road's own; the grading
                                                                     # eases the rest over grading.APPROACH_BLEND_M)
            self.assertLess(float(az[0]), float(g[0]) - 0.5)                                 # (the portal: under the ground)
            fz = z[-1] if last else z[0]
            self.assertAlmostEqual(float(az[0]), float(fz), delta=1e-6)                      # (the floor's height there)
            # (the grade out of the portal against the floor's into it, over 8 m each side: one curve, the solver's K)
            fin = np.interp(px - sign * 8.0, x, z)
            gin = (float(fz) - float(fin)) / 8.0
            gout = (float(az[2]) - float(az[0])) / float(np.hypot(*(axy[2] - axy[0])))
            self.assertLess(abs(gout - gin), 16.0 / (subsea.K * 100.0) + 1e-3)
            self.assertGreater(gout, 0.02)                                                   # (the approach falls to it)
        # (off: the portal pinned to the ground there, nothing solved outside)
        tp0, x0, z0 = solve(False)
        self.assertFalse(tp0.approaches)
        self.assertFalse(tp0.subsea)                    # (... and nothing of the box: built as without it)
        self.assertTrue(tp.subsea)

    def test_side_by_side_bores_take_one_set_of_sections(self):
        # (t1g, UNDERWATER_BOX) two bores 11 m apart under dry ground, the first with 10 m over its floor for its first
        # 100 m, the other 6 m: alone, the first a full tube there, the other a box; together both a box
        x = np.arange(0.0, 400.1, 4.0)
        xy_a, xy_b = np.c_[x, np.zeros_like(x)], np.c_[x, np.full_like(x, 11.0)]
        floor = np.full(len(x), -5.0)
        g_a = np.where(x < 100.0, 5.0, 1.0)
        g_b = np.full(len(x), 1.0)
        spec = SimpleNamespace(width=10.0)
        pool = {"a": (spec, xy_a), "b": (spec, xy_b)}
        gfn = lambda xy: g_a if float(np.mean(xy[:, 1])) < 5.0 else g_b      # noqa: E731
        tp = SimpleNamespace(frame=FRAME, water=lambda la, lo: (np.zeros(np.shape(la)), np.full(np.shape(la), np.nan)))
        alone = roads.TunnelProfiles._underwater_kinds(tp, ["a"], pool, gfn, {"a": floor})
        self.assertEqual(alone, {})                                     # (one part: _solve as before)
        got = roads.TunnelProfiles._underwater_kinds(tp, ["a", "b"], pool, gfn, {"a": floor, "b": floor})
        self.assertTrue((got["a"][1] == got["b"][1]).all())
        self.assertTrue((got["a"][1] == 1).all(), got["a"][1])
        np.testing.assert_array_equal(got["a"][0], g_a)                 # (the ground it read, for _solve)

    def test_missing_surface_datum_keeps_the_safe_exclusion(self):
        tp, f = self.setup_bay()
        water = tp.water
        tp.water = lambda la, lo: (water(la, lo)[0], np.full(np.shape(la), np.nan))
        self.assertEqual(tp.parts([f], (-1300., -100., 1300., 100.)), [])

    def test_solver_failure_does_not_publish_a_flat_road_across_the_bay(self):
        tp, f = self.setup_bay()
        with patch("subsea._profiles", side_effect=RuntimeError("infeasible fixture")):
            self.assertEqual(tp.parts([f], (-1300., -100., 1300., 100.)), [])

    def test_infeasible_cover_and_grade_do_not_publish_an_infeasibility_certificate(self):
        tp, f = self.setup_bay()
        old_ground, old_water = tp.raw, tp.water
        tp.raw = lambda la, lo: np.where(old_ground(la, lo) < 0, -250., 5.)
        tp.water = lambda la, lo: (np.where(old_water(la, lo)[0] > 0, 250., 0.), old_water(la, lo)[1])
        self.assertEqual(tp.parts([f], (-1300., -100., 1300., 100.)), [])

    def test_real_mesh_consumers_and_serialized_protection_cover_the_bore(self):
        tp, f = self.setup_bay()
        chunks = roads._tunnel_chunks(tp, [f], (-128., -128., 128., 128.))
        self.assertTrue(chunks)
        floor = roadmesh.deck(chunks, (0., 0., 0.))
        tube = roadmesh.tunnel(chunks, (0., 0., 0.))
        self.assertIsNotNone(floor, "the drivable deck must be emitted as well as the walls")
        self.assertIsNotNone(tube)
        self.assertLess(float(floor[0][:, 2].max()), -30.)
        with tempfile.TemporaryDirectory() as tmp:
            roads.write_tile(tmp, "/test", 1, 0, 0, chunks)
            data = json.loads((Path(tmp) / "roads_1_0_0.json").read_text())
        self.assertTrue(data["waterguard"])
        for r in data["waterguard"]:
            xy = np.array(r["nodes"])
            self.assertGreaterEqual(r["r"], 5.)
            self.assertGreater(r["h"], 6.)
            self.assertLess(xy[:, 2].max(), -30.)
            # Full sections survive tile clipping: no water can leak in at a tile border.
            self.assertGreater(np.ptp(xy[:, 1]) * M_LON, 700.)

    def test_a_portal_close_to_a_steep_shore_still_builds_its_bores(self):
        # a portal on a level island 100 m from its shore, the bed 7 m down right past it: under the bed's full cover
        # there the floor had to fall 15 m in 100 m, more than the grade allows, and the whole network was left out
        # (the road dead-ended at its other portal's cut). Near its portals the bore's cover yields to what the grade
        # can reach; away from them it keeps its cover.
        f = features([[(-1200., 0.), (1200., 0.)]], ["motorway"], flags=[(0, "is_tunnel")])

        def ground(lat, lon):
            x = (np.asarray(lon) - LON) * M_LON
            return np.where(np.abs(x) < 1100., -2., 5.)

        def water(lat, lon):
            x = (np.asarray(lon) - LON) * M_LON
            d = np.where(np.abs(x) < 1100., 12., 0.)
            return d, np.where(d > 0, 0., np.nan)
        tp = roads.TunnelProfiles(FRAME, lambda key: f, ground)
        tp.raw, tp.wet, tp.water = ground, (lambda la, lo: water(la, lo)[0]), water
        parts = tp.parts([f], (-1300., -100., 1300., 100.))
        self.assertTrue(parts, "a bore whose portal lies near a steep shore is built")
        (_sp, xy, z, _lo), = tp.done.values()
        s = np.r_[0., np.cumsum(np.hypot(*np.diff(xy, axis=0).T))]
        self.assertLessEqual(float(np.abs(np.diff(z) / np.diff(s)).max()), .08001)
        self.assertAlmostEqual(float(z[0]), 5., delta=.2, msg="its portals stay on their ground")
        self.assertAlmostEqual(float(z[-1]), 5., delta=.2)
        mid = np.abs(xy[:, 0]) < 400.
        self.assertLessEqual(float(z[mid].max()), -2. - roads.TUNNEL_COVER + .02, "away from its portals: its cover")
        wet = np.abs(xy[:, 0]) < 1100.
        self.assertLessEqual(float(z[wet].max()), -2. + .02, "never over the bed")

    def test_a_bore_from_an_unmeasured_island_leaves_it_at_the_least_grade(self):
        # (the Chesapeake Bay Bridge-Tunnel's portals, 2026-12-23: pinned at the elevation's 0 m, which nobody measured
        # there, the floor fell at up to 8 % to its cover under the bed; the real tunnels are 4 % at most)
        f = features([[(-900., 0.), (900., 0.)]], ["trunk"], flags=[(0, "is_tunnel")])
        x_of = lambda lon: np.abs((np.asarray(lon) - LON) * M_LON)

        def ground(lat, lon):       # (the bed from the shore, 70 m out of the portal: 2 m down, 12 m at 250 m)
            d = 900. - x_of(lon)
            return np.where(d <= 70., 0., np.maximum(-12., -2. - (d - 70.) * 10. / 180.))

        def water(lat, lon):
            z = ground(lat, lon)
            return np.maximum(0., -z), np.where(z < 0, 0., np.nan)

        def steepest(portal):
            tp = roads.TunnelProfiles(FRAME, lambda key: f, ground)
            tp.raw, tp.wet, tp.water = ground, (lambda la, lo: water(la, lo)[0]), water
            with patch.object(seaislands, "portal_z", lambda w, la, lo: portal):
                self.assertTrue(tp.parts([f], (-1000., -100., 1000., 100.)))
            (_sp, xy, z, _lo), = tp.done.values()
            s = np.r_[0., np.cumsum(np.hypot(*np.diff(xy, axis=0).T))]
            wet = 900. - np.abs(xy[:, 0]) > 71.
            self.assertTrue((z[wet] <= ground(0., LON + xy[wet, 0] / M_LON) + .02).all(), "never over the bed")
            return float(z[0]), float(np.abs(np.diff(z) / np.diff(s)).max())
        z0, g = steepest(-3.)
        self.assertAlmostEqual(z0, -3., delta=.1)      # (the frame: 0.06 m of the earth's curve)
        self.assertLessEqual(g, .0451)
        z0, g = steepest(None)          # (any other portal: on the elevation, its floor to its cover as before)
        self.assertAlmostEqual(z0, 0., delta=.1)
        self.assertGreater(g, .06)

    def test_terrain_painted_surfaces_still_have_an_underground_collision_floor(self):
        for surface in ("grass", "rock"):
            with self.subTest(surface=surface):
                tp, f = self.setup_bay(surface=surface)
                chunks = roads._tunnel_chunks(tp, [f], (-128., -128., 128., 128.), terrain_paint=True)
                self.assertTrue(any(c.get("tunnel") and c.get("deck") for c in chunks))
                self.assertIsNotNone(roadmesh.deck(chunks, (0., 0., 0.)))


class PortalWallPinTest(unittest.TestCase):
    """subsea._wall_at: a portal whose raw elevation climbs a wall at its mouth (grading.portal_wall's rule along the
    tube's line outward) is pinned to the road graded through it, not left on the wall's top."""

    def test_a_wall_at_the_mouth_but_not_a_cut_slope(self):
        import subsea

        def ground(prof):
            return lambda xy: prof(np.asarray(xy, np.float64)[:, 0])
        d = np.array([1.0, 0.0])
        wall = ground(lambda x: 4.0 - 1.5 * x)          # 6 m down to the trench's floor in its first 4 m
        self.assertTrue(subsea._wall_at(np.zeros(2), d, wall))
        cut = ground(lambda x: 4.0 - 0.1 * x)            # the cut's floor falling away from the portal at 10 %
        self.assertFalse(subsea._wall_at(np.zeros(2), d, cut))
        with patch.object(grading, "PORTAL_WALL_ON", False):
            self.assertFalse(subsea._wall_at(np.zeros(2), d, wall))
        face = ground(lambda x: np.where(x < 5.5, 9.7, 3.5))     # (I-395's exit in Washington: mapped short of its face)
        self.assertTrue(subsea._wall_at(np.zeros(2), d, face, "motorway"))
        self.assertFalse(subsea._wall_at(np.zeros(2), d, face, "primary"))
        self.assertFalse(subsea._wall_at(np.zeros(2), d, ground(lambda x: 9.7 - 0.1 * x), "trunk"))


class SagTest(unittest.TestCase):
    """subsea._sag: an immersed tube's floor in one even sag, not following the bed's steps (2026-12-22)."""

    def test_one_even_sag_under_the_floor(self):
        import subsea
        # a solved floor stepping down and up with the bed (the Thimble Shoal tube's every 60 m)
        z = np.array([-8, -12, -14.7, -15.7, -17, -19.6, -23, -25.2, -27, -30.5, -34, -35.8, -35.7, -33.9, -30.5,
                      -27.9, -27.0, -26.4, -24.1, -21.7, -19.3, -16.9, -15.0, -13.4, -11.4])
        v = subsea._sag(z)
        self.assertTrue((v <= z + 1e-9).all(), "never over the floor (its cover)")
        self.assertEqual((v[0], v[-1]), (z[0], z[-1]), "the run's ends kept")
        self.assertAlmostEqual(float(v.min()), float(z.min()), places=9)
        g = np.diff(v)
        self.assertTrue((np.diff(g) >= -1e-9).all(), "its grade only grows")
        self.assertLessEqual(float(np.abs(g).max()), float(np.abs(np.diff(z)).max()) + 1e-9)
        np.testing.assert_allclose(subsea._sag(v), v, atol=1e-9)      # (a sag is its own)
        np.testing.assert_array_equal(subsea._sag(z[:2]), z[:2])


class SubseaHandshakeTest(ServerHarness):
    def test_an_older_mod_still_gets_its_world_and_is_told(self):
        # (a mod without the water guard: told its underwater tunnels may flood, but its world loads: refusing every
        # world job left BeamMP players, whose mod is the server's copy, in an empty world, 2026-11-07)
        self.server.sea = object()
        hello = {"type": "hello", "protocol": 4, "format": self.MOD_FORMAT, "modVersion": "0.4.0", "vegFlat": True}
        self.c.send(hello)
        m, _seen = self.c.until(lambda m: m["type"] == "status" and "older than your app" in m.get("text", ""))
        self.assertIn("older than your app", m["text"])
        poses = []
        self.conn().on_pose = poses.append
        self.c.send({"type": "pose"})
        self.c.send(dict(hello, waterguard=1))  # FIFO acknowledgement: the old client's pose was processed first
        m, _seen = self.c.until(lambda m: m["type"] == "hello" and "waterguard" in m)    # (the older one's reply first)
        self.assertEqual(m["waterguard"], 1)
        self.assertEqual(len(poses), 1, "the older mod's pose was handled")



class CapturedRyfylkeTest(unittest.TestCase):
    def test_long_captured_3d_bore_uses_the_survey_below_an_inferred_bed(self):
        fixture = json.loads((Path(__file__).parent / "fixtures" / "ryfylke_nvdb.json").read_text())
        rows = roadz.parse_nvdb(fixture["objects"])
        bores = [r for r in rows if r[2] < 0]
        self.assertEqual(len(bores), 2)
        # Original survey geometry; the DEM/water here deliberately are a model, not a captured game world.
        f = features([[(0., 0.), (1., 0.)]] * len(bores), ["primary"] * len(bores),
                     flags=[(i, "is_tunnel") for i in range(len(bores))])
        f.lonlat = np.concatenate([r[0] for r in bores])
        f.coord_off = np.r_[0, np.cumsum([len(r[0]) for r in bores])].astype(np.int64)
        frame = geotiles.frame(*geotiles.tile_of(59.038578, 5.932688, geotiles.CHAIN_Z), geotiles.CHAIN_Z)
        portals = np.array([bores[0][0][0], bores[-1][0][-1]])
        pe, pn, _ = frame.geodetic_to_enu(portals[:, 1], portals[:, 0], 0.)
        ports = np.c_[pe, pn]
        ground_datum = {(round(float(la), 8), round(float(lo), 8)): float(z)
                        for ll, zs, lvl, _ref, _name in rows if lvl == 0
                        for (lo, la), z in zip(ll, zs)}
        def water(la, lo):
            e, n, _ = frame.geodetic_to_enu(la, lo, 0.)
            q = np.c_[np.ravel(e), np.ravel(n)]
            inland = np.min(np.linalg.norm(q[:, None] - ports[None], axis=2), axis=1) < 1000.
            d = np.where(inland, 0., 80.).reshape(np.shape(la))
            return d, np.where(d > 0, 0., np.nan)
        def ground(la, lo, *_args):
            d = water(la, lo)[0]
            z = np.where(d > 0, -80., 5.)
            return np.array([ground_datum.get((round(float(a), 8), round(float(b), 8)), float(c))
                             for a, b, c in zip(np.ravel(la), np.ravel(lo), np.ravel(z))]).reshape(np.shape(la))
        provider = roadz.RoadZ(None, object(), SimpleNamespace(dem=SimpleNamespace(sample=ground)))
        provider.enabled = True
        provider.lines = lambda _src, _key: roadz.Lines.build(rows)
        tp = roads.TunnelProfiles(frame, lambda _key: f, ground)
        tp.raw, tp.water, tp.wet = ground, water, lambda la, lo: water(la, lo)[0]
        # The endpoint grader (the road plans alone, grading's roads_only: never a tunnel's plans) is read at the portals
        # (subsea.PIN_ROAD_M); here the roads lie on the ground's datum, so the pins stay the raw ground's.
        tp.ends = lambda la, lo, *_args: ground(la, lo)
        with patch.object(roadz, "PROVIDER", provider):
            parts = tp.parts([f], (-20000., -20000., 20000., 20000.))
        self.assertTrue(parts)
        self.assertEqual(len(tp._subsea), 2)
        h = np.concatenate([geotiles.world_to_geodetic(frame, np.c_[xy, z])[2]
                            for _fid, _spec, xy, z, _lon in parts])
        self.assertLess(float(h.min()), -280., "the survey must not be replaced by an inferred -88 m floor")
        errors = []
        length = 0.
        for _spec, xy, z, _lon in tp.done.values():
            length += float(np.hypot(*np.diff(xy, axis=0).T).sum())
            observed = provider.observed(frame, xy, 5., -1, "")
            self.assertIsNotNone(observed)
            actual = geotiles.world_to_geodetic(frame, np.c_[xy, z])[2]
            errors.extend(np.abs(actual - observed)[np.isfinite(observed)])
        self.assertGreater(length, 14000.)
        self.assertLess(float(np.median(errors)), 1., "the constrained profile should follow the captured survey")


if __name__ == "__main__": unittest.main()
