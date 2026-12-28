"""The slip-lane box prune (roads._slip_keep) must never hide a real crossing or a real ramp within SLIP_RAMP_CLEAR_M:
whatever it drops, the geometry test it stands in for (_lines_cross / _near_any) would have rejected anyway. So the
pruned loop gives the same answer as the old full sweep. These cases cover touching boxes, a ramp exactly at the
clearance, empty coordinates, and the usual near/far mix. (roads.py profile 2026-12-27: the prune replaced a
per-candidate walk of every context feature, ~90% of _slip_lanes.)"""
import math
import os
import sys
import unittest

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
SERVER = os.path.dirname(HERE)
sys.path.insert(0, SERVER)

import dmath  # noqa: E402
import roads  # noqa: E402

LAT = 38.9                      # near the White House: 1 deg lon ~ 86.6 km, 1 deg lat ~ 110.54 km
R = roads.SLIP_RAMP_CLEAR_M     # 30 m


def _box(line):
    """(lon0, lat0, lon1, lat1) of a polyline, as roads._feature_boxes makes it (nan for an empty line)."""
    if len(line) == 0:
        return np.array([np.nan, np.nan, np.nan, np.nan])
    a = np.asarray(line, np.float64)
    return np.array([a[:, 0].min(), a[:, 1].min(), a[:, 0].max(), a[:, 1].max()])


def _widen(a):
    """(dlo, dla) as _slip_lanes computes them for slip lane `a`: metres->degrees outwards, smallest cos(lat) in box."""
    ay0, ay1 = float(a[:, 1].min()), float(a[:, 1].max())
    cl = min(dmath.cos(math.radians(ay0)), dmath.cos(math.radians(ay1)))
    return R / (111320.0 * max(cl, 1e-6)) + 1e-9, R / 110540.0 + 1e-9


def _metres(a):
    return np.array([111320.0 * dmath.cos(math.radians(float(np.mean(a[:, 1])))), 110540.0])


def _pts(a, m):
    p = (a - a[0]) * m
    return np.vstack([p, 0.5 * (p[:-1] + p[1:])]) if len(p) > 1 else p


class SlipKeepCrossing(unittest.TestCase):
    def setUp(self):
        # a west-east slip lane ~43 m long
        self.a = np.array([[-77.0, LAT], [-77.0 + 0.0005, LAT]])
        self.ax = (float(self.a[:, 0].min()), float(self.a[:, 1].min()),
                   float(self.a[:, 0].max()), float(self.a[:, 1].max()))

    def _keep(self, b):
        return bool(roads._slip_keep(*self.ax, _box(b).reshape(1, 4))[0])

    def test_pruned_crossing_equals_full_sweep(self):
        crossing = np.array([[-77.0 + 0.00025, LAT - 0.0003], [-77.0 + 0.00025, LAT + 0.0003]])  # cuts through a
        far = np.array([[-76.5, 39.5], [-76.4, 39.6]])                                            # nowhere near
        touch = np.array([[-77.0 + 0.0005, LAT], [-77.0 + 0.0010, LAT + 0.0003]])                 # box touches a's east edge
        empty = np.zeros((0, 2))
        bs = [crossing, far, touch, empty]
        full = any(roads._lines_cross(self.a, b) for b in bs)
        pruned = any(roads._lines_cross(self.a, b) for b in bs if self._keep(b))
        self.assertTrue(full)                              # the crossing road does cross
        self.assertEqual(pruned, full)                     # prune changed nothing
        # anything the prune drops could not have crossed
        for b in bs:
            if not self._keep(b):
                self.assertFalse(roads._lines_cross(self.a, b))

    def test_touching_box_is_kept(self):
        touch = np.array([[-77.0 + 0.0005, LAT], [-77.0 + 0.0010, LAT]])   # shares a's east edge exactly
        self.assertTrue(self._keep(touch))

    def test_empty_and_far_behaviour(self):
        self.assertTrue(self._keep(np.zeros((0, 2))))                      # nan box -> kept, as the old sweep saw it
        self.assertFalse(self._keep(np.array([[-76.0, 40.0], [-76.0, 40.1]])))


class SlipKeepRamp(unittest.TestCase):
    def setUp(self):
        self.a = np.array([[-77.0, LAT], [-77.0 + 0.0005, LAT]])
        self.ax = (float(self.a[:, 0].min()), float(self.a[:, 1].min()),
                   float(self.a[:, 0].max()), float(self.a[:, 1].max()))
        self.dlo, self.dla = _widen(self.a)
        self.m = _metres(self.a)
        self.pts = _pts(self.a, self.m)

    def _keepw(self, b):
        return bool(roads._slip_keep(*self.ax, _box(b).reshape(1, 4), self.dlo, self.dla)[0])

    def _ramp_north(self, metres):
        d = metres / 110540.0                                              # a west-east ramp `metres` north of a
        return np.array([[-77.0, LAT + d], [-77.0 + 0.0005, LAT + d]])

    def test_pruned_ramp_equals_full_sweep(self):
        for metres in (5.0, 29.0, R, 31.0, 60.0, 500.0):
            ramp = self._ramp_north(metres)
            big = (ramp - self.a[0]) * self.m
            full = roads._near_any(self.pts, [big], R)
            pruned = roads._near_any(self.pts, [big] if self._keepw(ramp) else [], R)
            self.assertEqual(pruned, full, f"near mismatch at {metres} m")
            if not self._keepw(ramp):                                      # whatever is pruned is truly clear of R
                self.assertFalse(full, f"dropped a ramp that was within {R} m at {metres} m")

    def test_ramp_just_inside_clearance_is_kept_and_near(self):
        ramp = self._ramp_north(R - 0.01)                                  # a hair inside 30 m
        self.assertTrue(self._keepw(ramp))
        self.assertTrue(roads._near_any(self.pts, [(ramp - self.a[0]) * self.m], R))

    def test_ramp_exactly_at_clearance_is_kept(self):
        ramp = self._ramp_north(R)                                         # the prune must not drop it; _near_any decides
        self.assertTrue(self._keepw(ramp))


if __name__ == "__main__":
    unittest.main()
