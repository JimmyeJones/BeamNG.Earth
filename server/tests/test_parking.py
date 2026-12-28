"""parking: curbside spots along town streets, facing the traffic on their side, clear of corners,
hydrants and driveways; the same spots whichever tile draws them."""
import math
import sys
import unittest
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import furniture  # noqa: E402
import parking  # noqa: E402
import roads  # noqa: E402


def street(fid="s", cls="residential", width=10.0, urban=True, oneway=False):
    pts = np.array([(-300.0, 50.0, 0.0), (600.0, 50.0, 0.0)])
    return (fid, roads.Spec(width, "paved", urban, cls, oneway), pts, 0.0)


def walks(r):
    fid, spec, pts, _ = r
    out = []
    for side in (1, -1):
        line = roads.offset_polyline(pts, side * (spec.width / 2 + 1.25))
        out.append({"fid": fid, "pts": line, "side": side, "w": 2.5, "caps": (False, False)})
    return out


def eligible(cls="residential", width=10.0):
    """A street id the STREET_SHARE hash keeps."""
    for k in range(50):
        if furniture._h01(f"s{k}", "park") < parking.STREET_SHARE:
            return street(f"s{k}", cls, width)
    raise AssertionError


class CurbTest(unittest.TestCase):
    def test_both_sides_of_a_wide_street_facing_the_traffic(self):
        r = eligible()
        spots = parking.curb_spots([r], walks(r), (0, 0, 256, 256))
        north = [s for s in spots if s[1] > 50]
        south = [s for s in spots if s[1] < 50]
        self.assertGreater(len(north), 20)
        self.assertGreater(len(south), 20)
        for s in north:     # 1.25 m in from the curb (y 55): westbound traffic on the north side
            self.assertAlmostEqual(s[1], 55.0 - parking.CURB_OFF_M, places=1)
            self.assertAlmostEqual(s[3], 180.0, places=0)
        for s in south:
            self.assertAlmostEqual(s[1], 45.0 + parking.CURB_OFF_M, places=1)
            self.assertAlmostEqual(min(s[3], 360 - s[3]), 0.0, places=0)
        xs = sorted(s[0] for s in north)
        self.assertTrue(np.allclose(np.diff(xs), parking.SPOT_LEN_M, atol=0.05))

    def test_left_hand_traffic_parks_the_other_way(self):
        r = eligible()
        spots = parking.curb_spots([r], walks(r), (0, 0, 256, 256), left_hand=True)
        for s in spots:
            if s[1] > 50:   # north side: eastbound traffic keeps left there
                self.assertAlmostEqual(min(s[3], 360 - s[3]), 0.0, places=0)
            else:
                self.assertAlmostEqual(s[3], 180.0, places=0)

    def test_one_way_against_its_geometry(self):
        for k in range(50):
            if furniture._h01(f"o{k}", "park") < parking.STREET_SHARE:
                break
        r = (f"o{k}", roads.Spec(9.5, "paved", True, "secondary", True), np.array([(-300.0, 50.0, 0.0), (600.0, 50.0, 0.0)]), 0.0)
        along = parking.curb_spots([r], walks(r), (0, 0, 256, 256))
        against = parking.curb_spots([r], walks(r), (0, 0, 256, 256), directions={f"o{k}": -1})
        self.assertTrue(along and all(min(s[3], 360 - s[3]) < 1 for s in along), "eastbound along the geometry")
        self.assertTrue(all(abs(s[3] - 180) < 1 for s in against), "westbound against it")

    def test_same_spots_from_neighbouring_tiles(self):
        r = eligible()
        a = parking.curb_spots([r], walks(r), (0, 0, 128, 256))
        b = parking.curb_spots([r], walks(r), (128, 0, 256, 256))
        whole = parking.curb_spots([r], walks(r), (0, 0, 256, 256))
        self.assertEqual(sorted(map(tuple, a + b)), sorted(map(tuple, whole)))

    def test_no_parking_on_highways_country_roads_or_narrow_lanes(self):
        for r in (street("t", "trunk"), street("c", urban=False), street("n", width=6.0)):
            self.assertEqual(parking.curb_spots([r], walks(r), (0, 0, 256, 256)), [])

    def test_narrow_street_parks_one_side(self):
        r = eligible(width=8.0)
        spots = parking.curb_spots([r], walks(r), (0, 0, 256, 256))
        self.assertTrue(spots)
        self.assertEqual(len({s[1] > 50 for s in spots}), 1)

    def test_clear_of_hydrants_and_driveways(self):
        r = eligible()
        spots = parking.curb_spots([r], walks(r), (0, 0, 256, 256))
        north = sorted((s for s in spots if s[1] > 50), key=lambda s: s[0])
        h = north[5]
        d = north[10]
        props = [[furniture.G_HYDRANT, h[0], 56.0, 0.0, 0.0, 1.0, 0.9, 0.0]]
        drives = [{"n": [[d[0], 70.0, 0.0], [d[0], 55.1, 0.0]]}]
        kept = parking.clear_of(spots, props, drives)
        self.assertNotIn(h, kept)
        self.assertNotIn(d, kept)
        self.assertGreater(len(kept), len(spots) - 6)
        for s in kept:
            self.assertGreaterEqual(math.hypot(s[0] - h[0], s[1] - 56.0), parking.HYDRANT_CLEAR_M)


class LotTest(unittest.TestCase):
    LOT = np.array([(0.0, 0.0), (60.0, 0.0), (60.0, 40.0), (0.0, 40.0)])

    def test_rows_of_stalls_inside_the_lot(self):
        spots = parking.lot_spots([self.LOT], (0, 0, 256, 256), lambda x, y: np.full(len(x), 3.0))
        self.assertGreater(len(spots), 60)
        for x, y, z, h, kind in spots:
            self.assertEqual(kind, 1)
            self.assertEqual(z, 3.0)
            self.assertTrue(1.0 < x < 59.0 and 2.5 < y < 37.5)
            self.assertIn(round(h) % 180, (90,), "stalls across the long side (nose north or south)")
        rows = sorted({round(s[1], 1) for s in spots})
        self.assertEqual(len(rows), len(parking._lot_rows(20.0)))
        xs = sorted(s[0] for s in spots if round(s[1], 1) == rows[0])
        self.assertTrue(np.allclose(np.diff(xs), parking.LOT_SPOT_W_M))

    def test_buildings_block_and_tiles_split(self):
        garage = np.array([(0.0, 0.0), (30.0, 0.0), (30.0, 40.0), (0.0, 40.0)])
        z = lambda x, y: np.zeros(len(x))
        spots = parking.lot_spots([self.LOT], (0, 0, 256, 256), z, [garage])
        self.assertTrue(spots and all(s[0] > 30 for s in spots))
        a = parking.lot_spots([self.LOT], (0, 0, 30, 256), z)
        b = parking.lot_spots([self.LOT], (30, 0, 256, 256), z)
        self.assertEqual(len(a) + len(b), len(parking.lot_spots([self.LOT], (0, 0, 256, 256), z)))


    def test_no_stall_on_a_road_through_the_lot(self):
        # a parking polygon drawn over a road (Montana's I-94 / I-90, 2026-11-05: parked cars across the lanes)
        z = lambda x, y: np.zeros(len(x))
        road = np.array([(-50.0, 20.0), (120.0, 20.0)])
        spots = parking.lot_spots([self.LOT], (0, 0, 256, 256), z, roads_xy=[road])
        self.assertTrue(spots, "the stalls away from it stay")
        self.assertTrue(all(abs(s[1] - 20.0) >= parking.LOT_ROAD_CLEAR_M for s in spots))
        self.assertLess(len(spots), len(parking.lot_spots([self.LOT], (0, 0, 256, 256), z)))


class AisleTest(unittest.TestCase):
    def test_stalls_both_sides_nose_out(self):
        aisle = ("a", roads.Spec(6.0, "paved", True, "service", False), np.array([(0.0, 50.0, 0.0), (80.0, 50.0, 0.0)]), 0.0)
        spots = parking.aisle_spots([aisle], {"a"}, (0, 0, 256, 256))
        north = [s for s in spots if s[1] > 50]
        south = [s for s in spots if s[1] < 50]
        self.assertTrue(len(north) > 20 and len(north) == len(south))
        self.assertTrue(all(abs(s[1] - (53.0 + parking.LOT_SPOT_D_M / 2)) < 0.01 and abs(s[3] - 90) < 0.5 for s in north))
        self.assertTrue(all(parking.AISLE_END_M - 0.01 <= s[0] <= 80 - parking.AISLE_END_M + 0.01 for s in spots))
        # a street crossing it clears its corridor; non-aisles get none
        street = ("s", roads.Spec(8.0, "paved", True, "residential", False), np.array([(40.0, 0.0, 0.0), (40.0, 100.0, 0.0)]), 0.0)
        crossed = parking.aisle_spots([aisle, street], {"a"}, (0, 0, 256, 256))
        self.assertTrue(all(abs(s[0] - 40.0) > 4.0 for s in crossed))
        self.assertEqual(parking.aisle_spots([street], {"a"}, (0, 0, 256, 256)), [])


def _z(*_a, **_k):
    return np.zeros(len(_a[0]))


class MarkTest(unittest.TestCase):
    LOT = np.array([(0.0, 0.0), (60.0, 0.0), (60.0, 40.0), (0.0, 40.0)])

    def _dividers(self, chunks):
        return [c for c in chunks if abs(c["n"][0][0] - c["n"][1][0]) < 0.05]

    def test_stall_lines_follow_the_rows(self):
        chunks = parking.lot_markings([self.LOT], (0, 0, 256, 256), _z)
        self.assertGreater(len(chunks), 40)
        self.assertTrue(all(c["m"] == "line_white" and c["w"] == 0.1 for c in chunks))
        divs = self._dividers(chunks)
        self.assertGreater(len(divs), 20)
        for c in divs:
            self.assertAlmostEqual(abs(c["n"][0][1] - c["n"][1][1]), parking.LOT_SPOT_D_M, delta=0.05)
            self.assertTrue(0.5 < c["n"][0][1] < 39.5 and 0.5 < c["n"][1][1] < 39.5)
        xs = sorted({round(c["n"][0][0], 2) for c in divs})
        self.assertTrue(np.all(np.abs(np.diff(xs) - parking.LOT_SPOT_W_M) < 0.05))
        keys = []
        for c in chunks:
            a = (round(c["n"][0][0], 2), round(c["n"][0][1], 2))
            b = (round(c["n"][1][0], 2), round(c["n"][1][1], 2))
            keys.append(tuple(sorted((a, b))))
        self.assertEqual(len(keys), len(set(keys)), "a shared head line drawn once")

    def test_a_building_takes_its_half(self):
        garage = np.array([(0.0, 0.0), (30.0, 0.0), (30.0, 40.0), (0.0, 40.0)])
        chunks = parking.lot_markings([self.LOT], (0, 0, 256, 256), _z, [garage])
        self.assertTrue(chunks)
        for c in chunks:
            mx = (c["n"][0][0] + c["n"][1][0]) / 2
            self.assertGreater(mx, 29.0)

    def test_neighbouring_tiles_share_no_divider(self):
        a = parking.lot_markings([self.LOT], (0, 0, 30, 256), _z)
        b = parking.lot_markings([self.LOT], (30, 0, 256, 256), _z)
        whole = parking.lot_markings([self.LOT], (0, 0, 256, 256), _z)

        def key(c):
            p, q = c["n"]
            return (round(p[0], 2), round(p[1], 2), round(q[0], 2), round(q[1], 2))

        da, db, dw = self._dividers(a), self._dividers(b), self._dividers(whole)
        self.assertFalse(set(map(key, da)) & set(map(key, db)))
        self.assertEqual(sorted(map(key, da + db)), sorted(map(key, dw)))

    def test_aisle_lines_both_sides_and_off_a_crossing_street(self):
        aisle = ("a", roads.Spec(6.0, "paved", True, "service", False),
                 np.array([(0.0, 50.0, 1.0), (80.0, 50.0, 1.0)]), 0.0)
        chunks = parking.aisle_markings([aisle], {"a"}, (0, 0, 256, 256))
        north = [c for c in self._dividers(chunks) if min(c["n"][0][1], c["n"][1][1]) > 50]
        south = [c for c in self._dividers(chunks) if max(c["n"][0][1], c["n"][1][1]) < 50]
        self.assertTrue(len(north) > 10 and len(south) > 10)
        for c in north:
            y0, y1 = sorted((c["n"][0][1], c["n"][1][1]))
            self.assertAlmostEqual(y0, 53.0, delta=0.05)
            self.assertAlmostEqual(y1, 53.0 + parking.LOT_SPOT_D_M, delta=0.05)
        street = ("s", roads.Spec(8.0, "paved", True, "residential", False),
                  np.array([(40.0, 0.0, 0.0), (40.0, 100.0, 0.0)]), 0.0)
        crossed = parking.aisle_markings([aisle, street], {"a"}, (0, 0, 256, 256))
        for c in crossed:
            for x, y, _z in c["n"]:
                self.assertGreater(abs(x - 40.0), 4.0)
        self.assertEqual(parking.aisle_markings([street], {"a"}, (0, 0, 256, 256)), [])

    def test_a_mapped_lot_hides_the_aisle_lines_on_it(self):
        line = {"m": "line_white", "w": 0.1, "tl": 6.4, "p": 2, "n": [[10.0, 10.0, 0.0], [12.0, 10.0, 0.0]]}
        out = {"m": "line_white", "w": 0.1, "tl": 6.4, "p": 2, "n": [[80.0, 80.0, 0.0], [82.0, 80.0, 0.0]]}
        kept = parking.drop_covered([line, out], [self.LOT])
        self.assertEqual(kept, [out])

    def test_tile_collects_aisle_lines_only_when_asked(self):
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        from test_roads import FRAME, features, flat, rules
        f = features([[(0, 50), (80, 50)]], ["service"], ids=["a"])
        f.rules["subclass"] = rules([(0, "parking_aisle")])
        marks = []
        chunks = roads.build_tile(FRAME, 0, 0, [f], flat, marks=marks)
        self.assertTrue(marks)
        self.assertTrue(all(c["m"] == "line_white" for c in marks))
        self.assertFalse([c for c in chunks if c.get("m") == "line_white" and c.get("w") == 0.1])
        bare = roads.build_tile(FRAME, 0, 0, [f], flat)
        self.assertEqual([c.get("m") for c in bare], [c.get("m") for c in chunks])

    def test_a_parking_aisle_has_no_gravel_edge(self):
        # (it runs through a paved lot: a dirt strip stood on the asphalt between the stall rows)
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        from test_roads import FRAME, features, flat, rules
        f = features([[(0, 50), (80, 50)]], ["service"], ids=["a"])
        plain = roads.build_tile(FRAME, 0, 0, [f], flat)
        f.rules["subclass"] = rules([(0, "parking_aisle")])
        aisle = roads.build_tile(FRAME, 0, 0, [f], flat)
        edge = roads.EDGE_DECAL["m"]
        self.assertTrue([c for c in plain if c.get("m") == edge])
        self.assertFalse([c for c in aisle if c.get("m") == edge])



class HitsTest(unittest.TestCase):
    """_hits: per point, in any polygon, the same as testing each point against each polygon."""

    def test_matches_point_by_point(self):
        from polygon import Path
        rng = np.random.default_rng(3)
        rings = [np.array([[0, 0], [10, 0], [10, 10], [0, 10]], float),
                 np.array([[20, 5], [30, 5], [25, 15]], float),
                 np.array([[200, 200], [210, 200], [210, 210]], float)]     # (far: skipped by its box)
        paths = [Path(r) for r in rings]
        pts = rng.uniform(-5, 35, (400, 2))
        want = [any(bool(p.contains_points(q[None])[0]) for p in paths) for q in pts]
        self.assertEqual(parking._hits(paths, pts).tolist(), want)
        self.assertTrue(any(want) and not all(want))

    def test_empty(self):
        self.assertEqual(parking._hits([], np.zeros((3, 2))).tolist(), [False] * 3)
        self.assertEqual(len(parking._hits([], [])), 0)



class FinishMarkingsTest(unittest.TestCase):
    """The aisles' stall lines (marks) by the mapped lot they lie in (finish_markings)."""
    LOT = [(20.0, 20.0), (80.0, 20.0), (80.0, 60.0), (20.0, 60.0)]
    IN, OUT = (50.0, 40.0), (150.0, 40.0)

    def run_with(self, surface):
        import geodesy
        import mapcells
        import mapgeom
        frame = geodesy.EnuFrame(37.0177, -79.8854)
        la, lo, _ = frame.enu_to_geodetic(np.array([p[0] for p in self.LOT]), np.array([p[1] for p in self.LOT]), 0.0)
        f = mapgeom.build("infrastructure", mapgeom.text_column(["lot"]),
                          [(mapgeom.POLYGON, [[np.column_stack((lo, la))]])])
        f.attrs = {"class": mapgeom.text_column(["parking"]), "surface": mapgeom.text_column([surface])}
        home = mapcells.cell_of(37.0177, -79.8854)

        class Cell:
            def __init__(self, layers):
                self.layers = layers

        class MD:
            def cell(self, key, layers=(), kind="demand"):
                return Cell({"infrastructure": f if key == home else None})
        marks = [{"n": [[x - 2.0, y, 0.0], [x + 2.0, y, 0.0]], "w": 0.1, "aisle": k}
                 for k, (x, y) in (("in", self.IN), ("out", self.OUT))]
        got = parking.finish_markings(frame, 0, 0, MD(), lambda la, lo: np.zeros(len(np.atleast_1d(la))), marks=marks)
        return {c["aisle"] for c in got if "aisle" in c}, [c for c in got if "aisle" not in c]

    def test_an_unpaved_lot_gets_no_stall_lines(self):
        for surface in ("gravel", "grass", "dirt"):
            aisles, lot = self.run_with(surface)
            self.assertEqual(aisles, {"out"}, surface)          # (only the aisle outside the lot keeps its lines)
            self.assertEqual(lot, [], surface)

    def test_a_paved_lot_has_its_own_lines_instead(self):
        aisles, lot = self.run_with("asphalt")
        self.assertEqual(aisles, {"out"})
        self.assertTrue(lot)


class HelipadTest(unittest.TestCase):
    """aeroway=helipad: an H and an outline (the BeamMP test 2026-12-21: "no helipad" at the Rocky Mount hospital)."""

    def test_h_and_outline(self):
        ring = np.array([(0.0, 0.0), (14.0, 0.0), (14.0, 14.0), (0.0, 14.0)])
        ch = parking.helipad_markings([ring], (-50.0, -50.0, 50.0, 50.0), lambda x, y: np.full(np.shape(x), 2.0))
        self.assertEqual(len(ch), 7)                    # two legs, the bar, four sides
        h = parking.HELIPAD_H_FRAC * 14.0
        legs = sorted(math.dist(c["n"][0][:2], c["n"][1][:2]) for c in ch[:2])
        self.assertAlmostEqual(legs[0], h, places=2)
        self.assertTrue(all(c["m"] == "line_white" and c["n"][0][2] == 2.0 for c in ch))
        for c in ch:                                    # all on the pad
            for x, y, _ in c["n"]:
                self.assertTrue(0.0 <= x <= 14.0 and 0.0 <= y <= 14.0)

    def test_small_pad_and_other_tile(self):
        dot = np.array([(0.0, 0.0), (3.0, 0.0), (3.0, 3.0), (0.0, 3.0)])
        self.assertEqual(parking.helipad_markings([dot], (-50.0, -50.0, 50.0, 50.0), lambda x, y: np.zeros(np.shape(x))), [])
        ring = np.array([(0.0, 0.0), (14.0, 0.0), (14.0, 14.0), (0.0, 14.0)])
        self.assertEqual(parking.helipad_markings([ring], (100.0, 100.0, 200.0, 200.0),
                                                  lambda x, y: np.zeros(np.shape(x))), [])


class AisleLedLots(unittest.TestCase):
    """#114 (Kroger, Westlake): a mapped lot with its aisles mapped inside it is marked along those aisles, not with
    its own box pattern across them."""
    lot = np.array([(0.0, 0.0), (80.0, 0.0), (80.0, 60.0), (0.0, 60.0)])

    def test_lot_with_aisles_inside(self):
        aisles = [np.array([(x, 5.0), (x + 3.0, 55.0)]) for x in (15.0, 40.0, 65.0)]
        self.assertEqual(parking.aisle_led([self.lot], aisles), [True])

    def test_lot_without_aisles_or_a_stub(self):
        far = [np.array([(200.0, 0.0), (200.0, 50.0)])]
        stub = [np.array([(78.0, 30.0), (90.0, 30.0)])]        # 2 m of it inside: below AISLE_LED_MIN_M
        self.assertEqual(parking.aisle_led([self.lot], far), [False])
        self.assertEqual(parking.aisle_led([self.lot], stub), [False])
        self.assertEqual(parking.aisle_led([self.lot], []), [False])

    def test_each_lot_on_its_own(self):
        other = self.lot + np.array([100.0, 0.0])
        aisles = [np.array([(20.0, 5.0), (20.0, 55.0)])]
        self.assertEqual(parking.aisle_led([self.lot, other], aisles), [True, False])


def aisle(fid, pts, width=6.0):
    pts = np.asarray(pts, np.float64)
    return (fid, roads.Spec(width, "paved", True, "service", False), np.hstack([pts, np.zeros((len(pts), 1))]), 0.0)


def overlapping(spots):
    """Pairs of aisle_spots rows whose footprints overlap."""
    u = [(math.cos(math.radians(r[3] + 90.0)), math.sin(math.radians(r[3] + 90.0))) for r in spots]
    return [(i, j) for i in range(len(spots)) for j in range(i + 1, len(spots))
            if math.dist(spots[i][:2], spots[j][:2]) < 6.5 and parking._overlap(spots[i][:2], u[i], spots[j][:2], u[j])]


class AisleRowsOverlap(unittest.TestCase):
    """#67, #107: the stall rows of close aisles, of a bend's inside and of a junction never overlap."""
    box = (-100.0, -100.0, 300.0, 300.0)

    def test_close_parallel_aisles(self):
        rs = [aisle("a", [(0.0, 0.0), (0.0, 120.0)]), aisle("b", [(12.0, 0.0), (12.0, 120.0)])]
        spots = parking.aisle_spots(rs, {"a", "b"}, self.box)
        self.assertGreater(len(spots), 60)
        self.assertEqual(overlapping(spots), [])

    def test_bend_and_tee(self):
        rs = [aisle("a", [(0.0, 0.0), (0.0, 80.0), (60.0, 80.0)]), aisle("b", [(30.0, 0.0), (30.0, 80.0)])]
        spots = parking.aisle_spots(rs, {"a", "b"}, self.box)
        self.assertGreater(len(spots), 40)
        self.assertEqual(overlapping(spots), [])

    def test_same_stalls_whatever_the_order(self):
        rs = [aisle("a", [(0.0, 0.0), (0.0, 120.0)]), aisle("b", [(12.0, 0.0), (12.0, 120.0)])]
        self.assertEqual(parking.aisle_spots(rs, {"a", "b"}, self.box),
                         parking.aisle_spots(rs[::-1], {"a", "b"}, self.box))

    def test_cap_shared_by_every_aisle(self):
        xs = [k * 20.0 for k in range(12)]
        rs = [aisle(f"a{k:02d}", [(x, 0.0), (x, 240.0)]) for k, x in enumerate(xs)]
        marks = parking.aisle_markings(rs, {r[0] for r in rs}, (-20.0, -20.0, 250.0, 260.0))
        for x in xs:            # (before: the first aisles took all 500, the last ones had no lines)
            self.assertTrue(any(abs(n[0] - x) < 10.0 for c in marks for n in c["n"]), x)

    def test_cars_follow_the_lines_over_the_cap(self):
        xs = [k * 20.0 for k in range(12)]
        rs = [aisle(f"a{k:02d}", [(x, 0.0), (x, 240.0)]) for k, x in enumerate(xs)]
        box = (-20.0, -20.0, 250.0, 260.0)
        wider = (box[0] - 2.0, box[1] - 2.0, box[2] + 2.0, box[3] + 2.0)    # (the lines' box: a skin margin wider)
        spots = parking.aisle_spots(rs, {r[0] for r in rs}, box)
        marks = parking.aisle_markings(rs, {r[0] for r in rs}, wider)
        self.assertLessEqual(len(spots), parking.LOT_MAX_PER_TILE)
        pts = np.array([n[:2] for c in marks for n in c["n"]])
        for s in spots:         # (a stall's corners are painted: one within its half diagonal)
            self.assertLess(np.hypot(*(pts - np.array(s[:2])).T).min(), 3.1, s)


class HelipadZones(unittest.TestCase):
    """#68 (a hospital's pad between two aisles, Rocky Mount: cars parked on it): a clear zone round every pad."""
    LAT0, LON0 = 36.99, -79.89

    def infra(self, geoms):
        import mapgeom
        kx = 111320.0 * math.cos(math.radians(self.LAT0))
        ll = lambda xy: np.column_stack((self.LON0 + np.asarray(xy, float)[:, 0] / kx,
                                         self.LAT0 + np.asarray(xy, float)[:, 1] / 110574.0))
        f = mapgeom.build("infrastructure", mapgeom.text_column([f"p{i}" for i in range(len(geoms))]),
                          [(k, [[ll(xy)]]) for k, xy in geoms])
        f.attrs = {"class": mapgeom.text_column(["helipad"] * len(geoms))}
        return f

    def test_zones_of_a_pad_and_a_point(self):
        import geodesy
        import mapgeom
        frame = geodesy.EnuFrame(self.LAT0, self.LON0)
        pad = [(0, 0), (20, 0), (20, 20), (0, 20), (0, 0)]
        zones = parking.helipad_zones(frame, [self.infra([(mapgeom.POLYGON, pad), (mapgeom.POINT, [(100, 100)])])])
        self.assertEqual(len(zones), 2)
        lo, hi = zones[0].min(0), zones[0].max(0)
        self.assertTrue(np.allclose(lo, -parking.HELIPAD_CLEAR_M, atol=0.3) and np.allclose(hi, 20 + parking.HELIPAD_CLEAR_M, atol=0.3))
        side = 2 * (parking.HELIPAD_POINT_HALF_M + parking.HELIPAD_CLEAR_M)
        self.assertTrue(np.allclose(zones[1].max(0) - zones[1].min(0), side, atol=0.3))

    def test_no_guessed_lamp_in_a_zone(self):
        import furniture
        import geodesy
        import mapgeom
        frame = geodesy.EnuFrame(self.LAT0, self.LON0)
        pad = [(0, 0), (20, 0), (20, 20), (0, 20), (0, 0)]
        feats = [None, self.infra([(mapgeom.POLYGON, pad), (mapgeom.POINT, [(100, 100)])])]
        obs = parking.helipad_obstacles(frame, feats)
        self.assertEqual(len(obs), 2)
        rows = [("lamp", 10.0, 10.0), ("lamp", 24.0, 10.0), ("lamp", 100.0, 108.0), ("lamp", 60.0, 10.0)]
        self.assertEqual(furniture.off_rail_beds(rows, obs), [rows[3]])
        self.assertEqual(parking.helipad_obstacles(frame, [None]), [])

    def test_no_aisle_stall_in_a_zone(self):
        zone = np.array([(10.0, 30.0), (30.0, 30.0), (30.0, 50.0), (10.0, 50.0)])
        rs = [aisle("a", [(0.0, 0.0), (0.0, 120.0)]), aisle("b", [(40.0, 0.0), (40.0, 120.0)])]
        spots = parking.aisle_spots(rs, {"a", "b"}, (-50.0, -50.0, 150.0, 150.0), blockers=[zone])
        self.assertGreater(len(spots), 40)
        self.assertFalse(parking._hits([parking.Path(zone)], np.array([s[:2] for s in spots])).any())


class AisleIslandTest(unittest.TestCase):
    """#114: a curbed island at both ends of each long stall row (Kroger, Westlake: the aerial photo shows them, the
    map has none); no car and no stall line on one."""
    AISLE = ("a", roads.Spec(6.0, "paved", True, "service", False),
             np.array([(0.0, 50.0, 1.0), (80.0, 50.0, 1.0)]), 0.0)
    BOX = (0, 0, 256, 256)

    def test_islands_at_both_ends_of_each_row(self):
        isl = parking.aisle_islands([self.AISLE], {"a"}, self.BOX)
        self.assertEqual(len(isl), 4, "two rows, two ends each")
        for w in isl:
            self.assertEqual(w["fid"], "lotisland")
            self.assertEqual(w["caps"], (True, True))
            self.assertAlmostEqual(w["w"], parking.LOT_SPOT_W_M - 2 * parking.ISLAND_INSET_M)
            p = np.asarray(w["pts"])
            self.assertTrue(np.allclose(p[:, 2], 1.0), "at the aisle's height")
            self.assertAlmostEqual(abs(p[0, 0] - p[1, 0]), 0.0, places=6)       # (across the stall's depth)
            self.assertAlmostEqual(abs(p[1, 1] - p[0, 1]), parking.LOT_SPOT_D_M - 2 * parking.ISLAND_INSET_M, places=6)
            self.assertGreaterEqual(min(abs(p[:, 1] - 50.0)), 3.0, "off the aisle's lanes")

    def test_no_stall_or_car_on_an_island(self):
        spots = parking.aisle_spots([self.AISLE], {"a"}, self.BOX)
        for w in parking.aisle_islands([self.AISLE], {"a"}, self.BOX):
            c = np.asarray(w["pts"])[:, :2].mean(0)
            self.assertTrue(all(abs(s[0] - c[0]) >= parking.LOT_SPOT_W_M - 0.01 or abs(s[1] - c[1]) > 3.0
                                for s in spots), "a parked car on an island")
        rows = parking.aisle_rows([self.AISLE], {"a"})
        full = sum(int(r[7].sum()) for r in rows)
        self.assertEqual(len(spots), full - 4, "the four end stalls became islands")

    def test_short_rows_have_none(self):
        short = ("b", self.AISLE[1], np.array([(0.0, 50.0, 0.0), (12.0 + 2 * parking.AISLE_END_M, 50.0, 0.0)]), 0.0)
        self.assertEqual(parking.aisle_islands([short], {"b"}, self.BOX), [])

    def test_one_tile_owns_each(self):
        a = parking.aisle_islands([self.AISLE], {"a"}, (0, 0, 40, 256))
        b = parking.aisle_islands([self.AISLE], {"a"}, (40, 0, 256, 256))
        self.assertEqual(len(a) + len(b), 4)


if __name__ == "__main__":
    unittest.main()
