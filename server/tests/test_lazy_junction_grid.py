"""Bugs 344 / 345 (2026-12-28): a bridge arm's surface (roadmesh._SideArm) makes each lattice node once and only where
its deck lies. It made its whole bounding rectangle again at every growth: 60 CPU-s of one road tile at Keith Avenue,
Baltimore. The surface is the same to the last bit."""
import os
import sys
import unittest
from unittest import mock

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import dnp  # noqa: E402
import roadmesh  # noqa: E402


def arm(n=200, joins=1):
    """A 400 m arm bending through a right angle; (the arm, its ribbons (points, uv, triangles))."""
    a = np.linspace(0.0, 1.5, n)
    r = 260.0
    p = np.c_[r * dnp.sin(a), r * (1.0 - dnp.cos(a)), 8.0 + 2.0 * dnp.sin(3.0 * a)]
    through = np.c_[np.zeros(9), np.linspace(-40, 40, 9), np.linspace(7.5, 8.5, 9)]
    s = roadmesh._SideArm("arm", p, 8.0, [(through, 5.0)] * joins)
    d = np.gradient(p[:, :2], axis=0)
    side = np.c_[-d[:, 1], d[:, 0]] / dnp.hypot(d[:, 0], d[:, 1])[:, None]
    out = []
    for k in range(0, n - 1, 8):
        m = slice(k, min(k + 9, n))
        c = len(p[m])
        P = np.concatenate([np.c_[p[m, :2] + side[m] * w, p[m, 2]] for w in (-4.0, 4.0)])
        i = np.arange(c - 1)
        T = np.concatenate([np.c_[i, i + 1, i + c], np.c_[i + 1, i + c + 1, i + c]])
        out.append((P, np.zeros((len(P), 2)), T))
    return s, out


class LazyGrid(unittest.TestCase):
    def run_all(self, lazy, joins=1):
        made = [0]
        h = roadmesh._SideArm._height

        def height(self_, xy):
            made[0] += len(xy)
            return h(self_, xy)
        with mock.patch.object(roadmesh, "LAZY_GRID_ON", lazy), mock.patch.object(roadmesh._SideArm, "_height", height):
            s, ribbons = arm(joins=joins)
            got = [s.top(*r) for r in ribbons] + [s.top(*r) for r in ribbons[::3]]
            got.append((s.at(ribbons[5][0][:, :2]), s.at(ribbons[-1][0][:1, :2] + 3.0)))
        return got, made[0]

    def test_the_same_surface_with_a_fraction_of_the_work(self):
        old, whole = self.run_all(False)
        new, few = self.run_all(True)
        for a, b in zip(old, new):
            for x, y in zip(a, b):
                self.assertTrue(np.isfinite(y).all())
                self.assertEqual(x.tobytes(), y.tobytes())
        self.assertLess(few * 20, whole)

    def test_a_shared_field_with_pins(self):
        p = [np.c_[np.linspace(0, 30, 16) * x, np.linspace(0, 30, 16) * y, np.linspace(5, 6, 16)]
             for x, y in ((1, 0), (0, 1), (-1, 0))]
        pins = np.array([[30.0, 0.0, 6.1], [0.0, 30.0, 5.9]])
        far = np.array([[60.0, 7.0], [-45.0, 80.0], [61.0, 7.0]])
        got = []
        for lazy in (False, True):
            with mock.patch.object(roadmesh, "LAZY_GRID_ON", lazy):
                f = roadmesh._JunctionSurface([({"w": 8.0, "fid": str(i)}, q) for i, q in enumerate(p)],
                                              np.array([0.0, 0.0, 5.0]), pins=pins)
                got.append(np.concatenate([f.at(far), f.at(far[:1] * 1.5)]))
        self.assertTrue(np.isfinite(got[1]).all())
        self.assertEqual(got[0].tobytes(), got[1].tobytes())


if __name__ == "__main__":
    unittest.main()
