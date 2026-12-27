"""seacarve._in_reach: the roads and buildings a lake's shore can meet, by their longitudes and latitudes alone (never one
too few). No engine or network required."""
import sys
import types
import unittest
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import mapcells  # noqa: E402
import seacarve  # noqa: E402


def layer(lines):
    """A layer of one line a feature ([]: a feature without points)."""
    n = [len(p) for p in lines]
    has = [int(k > 0) for k in n]
    return types.SimpleNamespace(
        kind=np.full(len(lines), 2), part_off=np.r_[0, np.cumsum(has)], ring_off=np.arange(sum(has) + 1),
        coord_off=np.r_[0, np.cumsum([k for k in n if k])], lonlat=np.concatenate([p for p in lines if len(p)]))


class InReach(unittest.TestCase):
    def test_never_one_too_few(self):
        rng = np.random.default_rng(3)
        for lat0, lon0 in ((38.9, -77.03), (-36.8, 174.7), (64.1, -21.9), (0.001, 0.001)):
            key = mapcells.cell_of(lat0, lon0, mapcells.ZOOM)
            ox, oy = key.x * seacarve.CELL_PX - seacarve.PAD_PX, key.y * seacarve.CELL_PX - seacarve.PAD_PX
            lines = []
            for _ in range(400):
                k = int(rng.integers(0, 6))
                at = rng.uniform(-900, 1900, 2)
                la, lo = seacarve._lonlat(ox + at[0] + rng.uniform(-60, 60, k), oy + at[1] + rng.uniform(-60, 60, k))
                lines.append(np.column_stack([lo, la]))
            f = layer(lines)
            box, pad = (100, 220, 640, 500), 8
            got = seacarve._in_reach(f, ox, oy, box, pad)
            out = 0
            for i, p in enumerate(lines):
                if not len(p):
                    self.assertTrue(got[i])
                    continue
                mx, my = seacarve._merc(p[:, 1], p[:, 0])
                x, y = mx - ox, my - oy
                near = not (x.max() < box[0] - pad or x.min() > box[2] + pad or y.max() < box[1] - pad
                            or y.min() > box[3] + pad)
                wide = not (x.max() < box[0] - pad - 3 or x.min() > box[2] + pad + 3 or y.max() < box[1] - pad - 3
                            or y.min() > box[3] + pad + 3)
                self.assertTrue(got[i] or not near, (lat0, i))
                self.assertTrue(wide or not got[i], (lat0, i))
                out += not got[i]
            self.assertGreater(out, 100)

    def test_a_layer_without_points(self):
        f = types.SimpleNamespace(kind=np.zeros(3), part_off=np.zeros(4, int), ring_off=np.zeros(1, int),
                                  coord_off=np.zeros(1, int), lonlat=np.zeros((0, 2)))
        self.assertTrue(seacarve._in_reach(f, 0, 0, (0, 0, 1, 1), 0).all())


if __name__ == "__main__":
    unittest.main()
