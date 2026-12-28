"""A guessed sidewalk keeps off the buildings behind its curb (streetfront.walls_clear; bug 66, South Main Street in
Rocky Mount: a brick building's corner stood in the sidewalk at the kerb)."""
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import sidewalks
import streetfront


def rectangle(x0, y0, x1, y1):
    return np.array([[x0, y0], [x1, y0], [x1, y1], [x0, y1], [x0, y0]], np.float64)


def walk(w=2.5):
    """A guessed run on the left of a street along +x: its curb at y = 3, its back at 3 + w."""
    pts = np.array([[x, 3. + w / 2., 0.] for x in np.arange(0., 60.5, 2.)])
    return {"pts": pts, "side": 1, "w": w, "caps": (False, False), "ramps": [(0., 1.8)], "fid": "street"}


def slabs(walks):
    """(curb, back) per run."""
    return [sidewalks._slab_edges(wk) for wk in walks]


def in_ring(points, ring):
    return streetfront.polygon.contains_points(ring, points)


def overlaps(walks, ring):
    """Whether any run's slab reaches into ring (its quads' corners and middles sampled)."""
    for curb, back in slabs(walks):
        for t in np.linspace(0., 1., 9):
            pts = curb + (back - curb) * t
            mids = (pts[:-1] + pts[1:]) / 2.
            if in_ring(np.vstack([pts, mids]), ring).any():
                return True
    return False


class WallsClearTest(unittest.TestCase):

    def test_the_guessed_run_overlapped_the_building(self):
        corner = rectangle(20., 4.4, 32., 15.)      # (1.4 m behind the curb, the run 2.5 m wide)
        self.assertTrue(overlaps([walk()], corner), "the reproduction: the slab runs through the building")

    def test_it_narrows_beside_a_wall_and_keeps_its_curb(self):
        building = rectangle(20., 4.4, 32., 15.)
        walks = [walk()]
        self.assertEqual(streetfront.walls_clear(walks, [building]), 1)
        self.assertFalse(overlaps(walks, building))
        self.assertGreater(len(walks), 1)
        for curb, _back in slabs(walks):
            self.assertTrue(np.allclose(curb[:, 1], 3.), "the curb stays where it was")
        narrow = [wk for wk in walks if wk["w"] < 2.5]
        self.assertTrue(narrow, "a narrower piece beside the building, not a gap")
        self.assertTrue(all(streetfront.WALL_WALK_MIN <= wk["w"] <= 1.3 for wk in narrow))
        self.assertTrue(all(wk["pts"][0, 0] >= 19. and wk["pts"][-1, 0] <= 33. for wk in narrow))
        full = [wk for wk in walks if wk["w"] == 2.5]
        self.assertAlmostEqual(min(wk["pts"][0, 0] for wk in full), 0.)
        self.assertAlmostEqual(max(wk["pts"][-1, 0] for wk in full), 60.)
        span = sum(float(wk["pts"][-1, 0] - wk["pts"][0, 0]) for wk in walks)
        self.assertGreater(span, 58., "the run goes on past the building")
        self.assertEqual(walks[0]["ramps"], [(0., 1.8)], "the run's own end keeps its ramp")
        self.assertFalse(walks[0]["caps"][0])
        self.assertTrue(walks[0]["caps"][1], "a piece's end at the wall is capped")

    def test_it_stops_at_a_building_on_the_kerb(self):
        building = rectangle(25., 2.6, 31., 12.)    # (its corner past the curb: the bug's brick building)
        walks = [walk()]
        streetfront.walls_clear(walks, [building])
        self.assertFalse(overlaps(walks, building))
        self.assertTrue(all(wk["w"] == 2.5 for wk in walks), "no sliver of sidewalk at the kerb")
        self.assertEqual(len(walks), 2)
        self.assertLessEqual(walks[0]["pts"][-1, 0], 25.)
        self.assertGreaterEqual(walks[1]["pts"][0, 0], 31.)

    def test_runs_clear_of_buildings_and_mapped_ones_are_kept(self):
        behind = rectangle(10., 5.7, 40., 20.)      # (0.2 m behind the slab's back)
        clear = walk()
        walks = [clear]
        self.assertEqual(streetfront.walls_clear(walks, [behind]), 0)
        self.assertIs(walks[0], clear, "untouched")
        mapped = dict(walk(), mapped=True)
        walks = [mapped]
        self.assertEqual(streetfront.walls_clear(walks, [rectangle(20., 4., 30., 15.)]), 0)
        self.assertIs(walks[0], mapped, "a mapped sidewalk stands as mapped")

    def test_wall_rings_take_the_tiles_own_buildings_as_drawn(self):
        box = (100., 200., 356., 456.)
        spec = SimpleNamespace(ring=rectangle(0., 0., 5., 5.)[:-1], roof="flat", hf=False, min_h=0., cls="retail",
                               deck=None, portal=False, ship=False)
        canopy = SimpleNamespace(ring=rectangle(0., 0., 5., 5.)[:-1], roof="flat", hf=False, min_h=3., cls="roof",
                                 deck=None, portal=False, ship=False)
        own_raw = rectangle(100., 200., 105., 205.)     # (the map's outline of the tile's own building: items have it)
        neighbour = rectangle(90., 300., 99., 310.)
        got = streetfront.wall_rings([(spec, 0., 0.), (canopy, 0., 0.)], [own_raw, neighbour], box)
        self.assertEqual(len(got), 2)
        self.assertTrue(np.allclose(got[0].min(axis=0), [100., 200.]), "the drawn ring in the tile's frame")
        self.assertTrue(np.allclose(got[1], neighbour[:, :2]))


if __name__ == "__main__":
    unittest.main()
