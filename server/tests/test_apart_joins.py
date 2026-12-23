"""Dry tunnels that merge underground in one network with an underwater bore solved on its own (subsea._apart): their
floors at one height where they run into each other, as with that bore left out (tubejoins.lowered)."""
import sys
import unittest
from pathlib import Path
from unittest import mock

import numpy as np

sys.path[:0] = [str(Path(__file__).resolve().parents[1]), str(Path(__file__).resolve().parent)]
import roads  # noqa: E402
import subsea  # noqa: E402
import tubejoins  # noqa: E402

A, B, W = ("a", 0), ("b", 0), ("w", 0)


class ApartJoinsTest(unittest.TestCase):
    def step(self, answer):
        """m between the floors of two dry tunnels where they share their lanes (x = 40), subsea answering so."""
        from test_roads import FRAME, features
        spec = roads.road_specs(features([[(0, 0), (50, 0)]], ["motorway"]))[0]
        x = np.arange(-200.0, 201.0, 10.0)
        pool = {A: (spec, np.c_[x, np.zeros(len(x))], None, -1, len(x)),
                B: (spec, np.c_[x, np.where(x < 0, 0.15 * x, 0.0) - 2.0], None, -1, len(x)),
                W: (spec, np.c_[x, np.full(len(x), 60.0)], None, -1, len(x))}

        def ground(la, lo):
            e, n, _ = FRAME.geodetic_to_enu(np.asarray(la), np.asarray(lo), np.zeros(np.shape(la)))
            return 10.0 + np.where(np.abs(e) < 180.0, 40.0, 0.0) + np.where((n < -20.0) & (e < 0), 4.0, 0.0)
        tp = roads.TunnelProfiles(FRAME, lambda key: None, ground)
        tp.water = lambda la, lo: (np.zeros(np.shape(la)), np.full(np.shape(la), np.nan))
        tp._mark_drowned = lambda comp, pool: tp._drowned.update({tp._part_id(k): True for k in comp})
        with mock.patch.object(subsea, "profiles", lambda *a: answer):
            z = dict(zip([A, B, W], tp._solve([A, B, W], pool, {})))
        return abs(float(z[A][x == 40.0][0] - z[B][x == 40.0][0]))

    @unittest.skipUnless(tubejoins.ON, "BNE_TUBE_JOINS=off")
    def test_dry_tunnels_beside_a_bore_solved_alone(self):
        self.assertLess(self.step(subsea.LEFT_OUT), 0.1)
        wet = {W: np.full(41, -20.0)}
        member = {A: False, B: False, W: True}
        self.assertLess(self.step((subsea.Floors(wet, (), True), member)), 0.1)


if __name__ == "__main__":
    unittest.main()
