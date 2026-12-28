"""Commit 1 (B of 163): the ETA a job's queue record carries. eta_seconds is pure; it must never divide by zero
for a standing player and never return infinity for a cell behind the car, and it must take the nearest player."""
import os, sys, unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import earthd


class FakeFrame:
    """lat/lon ARE the ENU metres here, so the geometry is easy to reason about."""
    def geodetic_to_enu(self, la, lo, _h):
        return (float(la), float(lo), 0.0)


FR = FakeFrame()


class EtaSeconds(unittest.TestCase):
    def test_ahead_is_distance_over_speed(self):
        # player at origin doing 10 m/s along +x; a cell 100 m ahead is 10 s away
        eta = earthd.eta_seconds(100.0, 0.0, [(FR, (0.0, 0.0), (10.0, 0.0))])
        self.assertAlmostEqual(eta, 10.0, places=6)

    def test_behind_is_finite_not_infinity(self):
        # a cell 100 m behind the car: ordered after what lies ahead, but a finite ETA (floor speed), never inf
        eta = earthd.eta_seconds(-100.0, 0.0, [(FR, (0.0, 0.0), (10.0, 0.0))])
        self.assertTrue(eta < float("inf"))
        self.assertAlmostEqual(eta, 100.0 / earthd.ETA_MIN_SPEED, places=6)

    def test_standing_player_no_divide_by_zero(self):
        # vel (0, 0): the floor speed is used, not a division by zero
        eta = earthd.eta_seconds(80.0, 0.0, [(FR, (0.0, 0.0), (0.0, 0.0))])
        self.assertAlmostEqual(eta, 80.0 / earthd.ETA_MIN_SPEED, places=6)

    def test_slow_player_uses_the_floor(self):
        # a crawl (1 m/s) must not make a near cell look 1000 s away: the floor speed caps the ETA
        slow = earthd.eta_seconds(100.0, 0.0, [(FR, (0.0, 0.0), (1.0, 0.0))])
        self.assertAlmostEqual(slow, 100.0 / earthd.ETA_MIN_SPEED, places=6)

    def test_nearest_of_two_players(self):
        # two places; the cell belongs to whichever player reaches it first
        near = (FR, (90.0, 0.0), (10.0, 0.0))     # 10 m ahead -> 1 s
        far = (FR, (0.0, 0.0), (10.0, 0.0))       # 100 m ahead -> 10 s
        self.assertAlmostEqual(earthd.eta_seconds(100.0, 0.0, [far, near]), 1.0, places=6)

    def test_no_players_is_none(self):
        self.assertIsNone(earthd.eta_seconds(100.0, 0.0, []))


if __name__ == "__main__":
    unittest.main()
