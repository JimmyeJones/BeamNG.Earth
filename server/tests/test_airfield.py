"""Airfield pavement (surface.airfield_pads) and hangars by the aprons (buildings.apron_rings): the BeamMP test of
2026-12-21, W91 (Smith Mountain Lake): only its OurAirports runway was paved; its 21 taxiways and 5 aprons were grass
and the sheds by the aprons houses."""
import json
import math
import os
import sys
import unittest

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import buildings  # noqa: E402
import mapgeom  # noqa: E402
import surface  # noqa: E402

LAT0, LON0 = 37.1079, -79.5923
KX = 111320.0 * math.cos(math.radians(LAT0))


def ll(xy):
    xy = np.asarray(xy, np.float64)
    return np.column_stack((LON0 + xy[:, 0] / KX, LAT0 + xy[:, 1] / 110574.0))


def box(x, y, w, h):
    return [(x, y), (x + w, y), (x + w, y + h), (x, y + h), (x, y)]


def infra(items):
    """items: (id, kind, xy, class, surface, tags)"""
    f = mapgeom.build("infrastructure", mapgeom.text_column([i[0] for i in items]),
                      [(i[1], [[ll(i[2])]]) for i in items])
    f.attrs = {"class": mapgeom.text_column([i[3] for i in items]),
               "subtype": mapgeom.text_column(["airport"] * len(items)),
               "surface": mapgeom.text_column([i[4] for i in items]),
               "tags": mapgeom.text_column([json.dumps(i[5]) for i in items])}
    return f


def grid(half=100.0, step=1.0):
    g = np.arange(-half, half, step) + step / 2
    la = LAT0 + g[::-1, None] / 110574.0 + 0 * g[None, :]
    lo = LON0 + 0 * g[:, None] + g[None, :] / KX
    return la, lo, g


def at(idx, g, x, y):
    j = int(np.argmin(np.abs(g - x)))
    i = len(g) - 1 - int(np.argmin(np.abs(g - y)))
    return int(idx[i, j])


class AirfieldPadsTest(unittest.TestCase):
    def setUp(self):
        self.f = infra([
            ("apron", mapgeom.POLYGON, box(20, 20, 40, 30), "apron", "", {"aeroway": "apron"}),
            ("taxi", mapgeom.LINE, [(-80, -20), (80, -20)], "taxiway", "", {"aeroway": "taxiway"}),
            ("taxi-wide", mapgeom.LINE, [(-80, -60), (80, -60)], "taxiway", "", {"aeroway": "taxiway", "width": "15"}),
            ("grass-rw", mapgeom.LINE, [(-80, 70), (80, 70)], "runway", "grass", {"aeroway": "runway", "surface": "grass"}),
            ("rw", mapgeom.LINE, [(-80, 0), (80, 0)], "runway", "paved", {"aeroway": "runway", "surface": "paved"}),
            ("dirt-taxi", mapgeom.LINE, [(-80, 85), (80, 85)], "taxiway", "dirt", {"aeroway": "taxiway"}),
        ])

    def test_material_map(self):
        la, lo, g = grid()
        idx = np.full(la.shape, surface.GRASS, np.uint8)
        out = surface.paint_lots(idx, la, lo, [self.f])
        A, G = surface.ASPHALT, surface.GRASS
        self.assertEqual(at(out, g, 40, 35), A)                  # the apron
        self.assertEqual(at(out, g, 0, -20 + 3.5), A)            # a taxiway: 7.5 m wide
        self.assertEqual(at(out, g, 0, -20 + 5.5), G)          # (PIL fills the edge pixel)
        self.assertEqual(at(out, g, 0, -60 + 7.0), A)            # width=15
        self.assertEqual(at(out, g, 0, 8.5), A)                  # the paved runway: 18 m
        self.assertEqual(at(out, g, 0, 70), G)                   # a grass strip stays grass
        self.assertEqual(at(out, g, 0, 85), G)                   # so does a dirt taxiway
        self.assertEqual(at(out, g, -90, -20), G)

    def test_photo_pads_and_no_stall_lines(self):
        pads = surface.lot_pads([self.f])
        self.assertGreaterEqual(len(pads), 4)                    # apron + taxiways + runway, for the photo painters
        self.assertNotIn("apron", surface.PARKING_CLASSES)       # (parking.lot_rings: no stall lines on an apron)


class DoubledRunwayTest(unittest.TestCase):
    """A runway both in the runway table and on the map: one strip of asphalt, the markings' axis its middle."""

    @staticmethod
    def pad(x0, x1, y, half=9.0):
        q = ll([(x0, y - half), (x1, y - half), (x1, y + half), (x0, y + half)])
        return q[:, 1], q[:, 0]

    def surface(self, feats, pads):
        class MD:
            def has(self, key, layer):
                return True

            def cell(self, key, layers=(), kind=None):
                class C:
                    pass
                c = C()
                c.layers = {"infrastructure": feats}
                return c
        s = surface.Surface.__new__(surface.Surface)
        s.md, s.extra_pads = MD(), pads
        return s

    def test_the_asphalt_is_centred_on_the_tables_axis(self):
        f = infra([("rw", mapgeom.LINE, [(-60, 3.9), (80, 1.4)], "runway", "paved", {"aeroway": "runway"}),
                   ("other", mapgeom.LINE, [(-80, 60), (80, 60)], "runway", "paved", {"aeroway": "runway"}),
                   ("taxi", mapgeom.LINE, [(-80, -40), (80, -40)], "taxiway", "", {"aeroway": "taxiway"})])
        la, lo, g = grid()
        pads = [self.pad(-90, 90, 0)]
        s = self.surface(f, lambda la_, lo_: pads)
        lots = s.lots(la[::50, ::50], lo[::50, ::50])
        out = surface.paint_lots(np.full(la.shape, surface.GRASS, np.uint8), la, lo, lots)
        out = surface.paint_pads(out, la, lo, pads)
        for x in (-40, 0, 40):
            j = int(np.argmin(np.abs(g - x)))
            ys = g[::-1][(out[:, j] == surface.ASPHALT) & (np.abs(g[::-1]) < 25)]
            self.assertAlmostEqual(float(ys.min() + ys.max()) / 2, 0.0, delta=0.6, msg=f"x = {x}")
        self.assertEqual(at(out, g, 0, 60), surface.ASPHALT, "a runway the table lacks stays paved")
        self.assertEqual(at(out, g, 0, -40), surface.ASPHALT, "the taxiway")
        self.assertIs(s.lots(la[::50, ::50], lo[::50, ::50])[0], lots[0], "kept on the cell's features")

    def test_without_the_table_the_maps_line_stays(self):
        f = infra([("rw", mapgeom.LINE, [(-60, 3.9), (80, 1.4)], "runway", "paved", {"aeroway": "runway"})])
        la, lo, _ = grid()

        def broken(la_, lo_):
            raise OSError("no table")
        for pads in (None, lambda a, b: [], lambda a, b: [self.pad(-90, -30, 0)], broken):
            self.assertIs(self.surface(f, pads).lots(la[::50, ::50], lo[::50, ::50])[0], f)


class HangarTest(unittest.TestCase):
    def test_unclassed_footprints_by_an_apron_are_hangars(self):
        import geodesy
        frame = geodesy.EnuFrame(LAT0, LON0)
        f = infra([("apron", mapgeom.POLYGON, box(20, 20, 40, 30), "apron", "", {})])
        rings = buildings.apron_rings(frame, [f], -128.0, -128.0)
        self.assertEqual(len(rings), 1)
        r = rings[0] - 128.0                                     # (back to the frame's metres)
        self.assertLess(abs(r[:, 0].min() - 20.0), 0.5)
        near = np.array(box(25, 52, 12, 10), np.float64)         # 2 m north of the apron
        far = np.array(box(25, 80, 12, 10), np.float64)
        self.assertLessEqual(buildings._ring_gap(near, r), buildings.HANGAR_NEAR_M)
        self.assertGreater(buildings._ring_gap(far, r), buildings.HANGAR_NEAR_M)
        self.assertEqual(buildings._ring_gap(np.array(box(30, 30, 5, 5), np.float64), r), 0.0)


if __name__ == "__main__":
    unittest.main()
