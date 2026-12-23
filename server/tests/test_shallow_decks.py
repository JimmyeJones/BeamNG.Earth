"""roadmesh._shallow_over: a deck over another deck is drawn shallower where its girders leave no room for a lorry (the
Fort Pitt Bridge's two levels, 4.9 m apart by the south fork: 2.7 m clear under 2.2 m of slab and girders)."""
import os
import sys
import unittest
from unittest import mock

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import roadmesh  # noqa: E402


def ribbon(y, z, x=(0.0, 60.0), half=7.0, **k):
    xs = np.linspace(x[0], x[1], 16)
    left, right = np.c_[xs, np.full(16, y + half)], np.c_[xs, np.full(16, y - half)]
    return (left, right, xs, "m", "base", np.full(16, float(z))), dict(dict(deck=True, dd=2.2, fid="d%g%g" % (y, z)), **k)


def depths(rb, context=()):
    return [c["dd"] for _r, c in roadmesh._shallow_over(rb, context)]


class ShallowDeckTest(unittest.TestCase):
    def test_over_another_deck(self):
        self.assertEqual(depths([ribbon(0, 10.0), ribbon(2, 15.7)]), [2.2, 1.2])
        self.assertEqual(depths([ribbon(0, 10.0), ribbon(2, 14.9)]), [2.2, roadmesh.SHALLOW_MIN_M])

    def test_a_deck_of_the_next_tile_under_it(self):
        self.assertEqual(depths([ribbon(2, 15.7)], [ribbon(0, 10.0)]), [1.2])

    def test_over_a_street(self):
        street = [ribbon(0, 10.0, half=3.0)]
        got = lambda z: [c["dd"] for _r, c in roadmesh._shallow_over([ribbon(2, z)], (), street)]
        self.assertEqual([got(15.7), got(14.9), got(17.0), got(11.5)], [[1.2], [roadmesh.SHALLOW_MIN_M], [2.2], [2.2]])
        with mock.patch.object(roadmesh, "SHALLOW_STREETS_ON", False):
            self.assertEqual(got(15.7), [2.2])

    def test_room_enough_beside_it_or_a_fork(self):
        self.assertEqual(depths([ribbon(0, 10.0), ribbon(2, 17.0)]), [2.2, 2.2])
        self.assertEqual(depths([ribbon(0, 10.0), ribbon(30, 15.0)]), [2.2, 2.2])
        self.assertEqual(depths([ribbon(0, 10.0), ribbon(2, 12.0)]), [2.2, 2.2])
        self.assertEqual(depths([ribbon(0, 10.0), ribbon(0, 15.0, x=(70.0, 120.0))]), [2.2, 2.2])

    def test_only_the_underside(self):
        rb = [ribbon(0, 10.0), ribbon(2, 15.7)]
        for (r, _c), (r2, _c2) in zip(rb, roadmesh._shallow_over(rb)):
            self.assertIs(r, r2)
        self.assertEqual(rb[1][1]["dd"], 2.2, "the chunk given is not changed")

    def test_off(self):
        with mock.patch.object(roadmesh, "SHALLOW_ON", False):
            self.assertEqual(depths([ribbon(0, 10.0), ribbon(2, 15.7)]), [2.2, 2.2])


if __name__ == "__main__":
    unittest.main()
