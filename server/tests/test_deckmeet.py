"""deckmeet: a tile's decks start where the shown tiles beside it end (I-64 in Hampton Roads, 2026-12-27: steps of 0.7-1.9 m
between two tiles of one bridge, built before and after its lidar came, hit at 60-90 mph)."""
import concurrent.futures
import os
import sys
import tempfile
import unittest
from types import SimpleNamespace
from unittest import mock

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import blockworker  # noqa: E402
import deckmeet  # noqa: E402
import earthd  # noqa: E402
import geodesy  # noqa: E402
import geotiles  # noqa: E402
import roads  # noqa: E402

QUAD = np.array([[0.0, 0.0], [240.0, 0.0], [240.0, 240.0], [0.0, 240.0]])


def line(x0, x1, y=100.0, z=10.0, step=4.0):
    x = np.linspace(x0, x1, int(round(abs(x1 - x0) / step)) + 1)
    return np.c_[x, np.full(len(x), y)], np.full(len(x), z)


class OffsetsTest(unittest.TestCase):
    def test_it_starts_at_the_neighbour_and_eases_to_its_own(self):
        xy, z = line(-200.0, 500.0)
        (dz,), edges, met = deckmeet.offsets(QUAD, [(xy, z)], [(0.0, 100.0, 11.9)])
        self.assertTrue(met)
        x = xy[:, 0]
        np.testing.assert_allclose(dz[x <= 0], 1.9, atol=1e-9)          # (the neighbour's side: as it drew it)
        self.assertTrue((np.diff(dz) <= 1e-9).all(), "no hump")
        L = deckmeet.ease_m(1.9)
        self.assertLess(L, 200.0)
        np.testing.assert_allclose(dz[x >= L], 0.0, atol=1e-9)
        self.assertLess(np.abs(np.diff(dz) / 4.0).max(), 0.03, "a gentle grade")
        self.assertLess(np.abs(np.diff(dz, 2) / 16.0).max() * 45.0 ** 2, 2.0, "m/s^2 felt at 100 mph")
        self.assertEqual([round(e[2], 6) for e in sorted(edges)], [11.9, 10.0])

    def test_between_two_shown_tiles_it_meets_both(self):
        lines = [line(-200.0, 500.0)]
        (dz,), edges, _ = deckmeet.offsets(QUAD, lines, [(0.0, 100.0, 12.0), (240.0, 100.0, 9.0)])
        self.assertEqual([round(e[2], 6) for e in sorted(edges)], [12.0, 9.0])
        (dz,), edges, _ = deckmeet.offsets(QUAD, lines, [(0.0, 100.0, 20.0), (240.0, 100.0, 10.0)])
        self.assertEqual([round(e[2], 6) for e in sorted(edges)], [20.0, 10.0], "the far one stays met")

    def test_an_end_on_the_ground_stays(self):
        xy, z = line(-200.0, 60.0)
        (dz,), _e, met = deckmeet.offsets(QUAD, [(xy, z)], [(0.0, 100.0, 11.9)])
        self.assertTrue(met)
        self.assertAlmostEqual(dz[-1], 0.0)
        self.assertAlmostEqual(dz[xy[:, 0] == 0.0][0], 1.9)

    def test_it_runs_on_through_a_joint_but_not_into_another_deck(self):
        a, b, other = line(-200.0, 40.0), line(40.0, 400.0), line(-200.0, 400.0, y=130.0)
        (da, db, do), edges, _ = deckmeet.offsets(QUAD, [a, b, other], [(0.0, 100.0, 11.0), (0.0, 130.0, 10.0)])
        self.assertAlmostEqual(da[-1], db[0])
        self.assertGreater(db[0], 0.3)
        self.assertAlmostEqual(db[-1], 0.0)
        self.assertFalse(do.any(), "the other carriageway meets already")
        # (a line drawn the other way round)
        (db2,), _e, _m = deckmeet.offsets(QUAD, [(a[0][::-1], a[1])], [(0.0, 100.0, 11.0)])
        self.assertAlmostEqual(db2[-1], 1.0)

    def test_what_meets_already_is_left(self):
        for meets in ([], [(0.0, 100.0, 10.02)], [(0.0, 150.0, 12.0)], [(0.0, 100.0, 60.0)]):
            (dz,), edges, met = deckmeet.offsets(QUAD, [line(-200.0, 500.0)], meets)
            self.assertFalse(met, meets)
            self.assertFalse(dz.any())
            self.assertEqual(len(edges), 2)


class ViewTest(unittest.TestCase):
    def view(self):
        xy, z = line(-200.0, 500.0)
        v = object.__new__(roads.ChainView)
        v.__dict__.update(part=("w1", "spec", xy, z.view(roads._SurfaceHeights), None))
        return v

    def test_every_reader_gets_the_eased_decks(self):
        pier, beam = (2.0, 100.0, 1.0, 0.0, 9.0, -5.0, 1.5), (np.array([0.0, 97.0, 12.0]), np.array([4.0, 97.0, 12.0]), .3, .3)
        with mock.patch.object(roads.ChainView, "_map", lambda s, st, got: [s.part]), \
                mock.patch.object(roads.ChainView, "parts", lambda s, c, b, features=None: s._map(None, None)), \
                mock.patch.object(roads.ChainView, "piers_in", lambda s, b: [pier]), \
                mock.patch.object(roads.ChainView, "beams_in", lambda s, b: [beam]):
            v = self.view()
            got, edges, met = deckmeet.view_of(v, QUAD, [], [(0.0, 100.0, 11.9)])
            self.assertTrue(met)
            z = got.parts([], None)[0][3]
            self.assertIsInstance(z, roads._SurfaceHeights)
            self.assertAlmostEqual(float(z[50]), 11.9)
            self.assertAlmostEqual(float(v.parts([], None)[0][3][50]), 10.0, msg="the plan itself is not touched")
            self.assertAlmostEqual(got.piers_in(None)[0][4], 10.9, places=2)
            self.assertEqual(got.piers_in(None)[0][5:], pier[5:], "its foot stays")
            self.assertAlmostEqual(float(got.beams_in(None)[0][0][2]), 13.9, places=2)
            same, _e, met = deckmeet.view_of(v, QUAD, [], [])
            self.assertIs(same, v)
            self.assertFalse(met)


class TileTest(unittest.TestCase):
    KEY = (37755, 51026)

    def edges(self, dz=0.0):
        """One deck's crossing of KEY's south border, in KEY's own frame."""
        q = geotiles.quad(geotiles.frame(*self.KEY), *self.KEY)
        x, y = (np.asarray(q[0]) + np.asarray(q[1])) / 2
        return [[float(x), float(y), 5.0 + dz]]

    def test_a_kept_tile_that_does_not_meet_is_built_again(self):
        meet = blockworker._edges_ll(*self.KEY, self.edges())

        class Built(Exception):
            pass
        for off, built in ((0.0, False), (0.02, False), (0.7, True)):
            kept = ({}, {"n": 3, "info": {"h": "x", "edges": self.edges(off)}})
            with tempfile.TemporaryDirectory() as d, \
                    mock.patch.object(blockworker, "_s", SimpleNamespace(cache_dir=d), create=True), \
                    mock.patch.object(blockworker, "_geo_content_key", return_value="k"), \
                    mock.patch.object(blockworker, "_frame_grader", return_value=None), \
                    mock.patch.object(blockworker, "_tile_parts", side_effect=Built), \
                    mock.patch("revisit.load", return_value=kept):
                out = os.path.join(d, "out")
                os.makedirs(out)
                note = os.path.join(out, blockworker.geo_names(geotiles.key(*self.KEY))["inputs"] + ".met")
                open(note, "w").close()

                def go(meet):
                    return blockworker._geo_content(*self.KEY, 16, out, "/x", True, False, True, True, 0.0, None, None,
                                                    meet=meet)
                if built:
                    with self.assertRaises(Built):
                        go(meet)
                else:
                    self.assertEqual(go(meet)[1], 3)
                    self.assertFalse(os.path.exists(note), "its skin may be kept again")
                self.assertEqual(go(None)[1], 3, "beside nothing: the kept one")

    def server(self, shown):
        s = SimpleNamespace(connections=[SimpleNamespace(roads=SimpleNamespace(info={k: {} for k in shown}))])
        for name in ("meets_shown", "meets_beside"):
            setattr(s, name, getattr(earthd.Server, name).__get__(s))
        return s

    def test_only_tiles_a_game_has_are_met(self):
        south = (self.KEY[0], self.KEY[1] + 1)
        s = self.server([south])
        self.assertEqual(s.meets_beside(self.KEY), [])
        ll = blockworker._edges_ll(*self.KEY, self.edges())
        s.meets_shown(south, ll)
        s.meets_shown((self.KEY[0] + 1, self.KEY[1]), ll)       # (sent once, dropped since)
        self.assertEqual(s.meets_beside(self.KEY), ll)
        s.meets_shown(south, None)
        self.assertEqual(s.meets_beside(self.KEY), [])

    def test_a_tile_made_meanwhile_is_built_again_before_it_is_shown(self):
        south = (self.KEY[0], self.KEY[1] + 1)
        s = self.server([south])
        s.meets_shown(south, blockworker._edges_ll(*self.KEY, self.edges()))
        tr = roads.GeoTracker()
        res = {"content": ("/v", 1, {}, []), "deck_meets": blockworker._edges_ll(*self.KEY, self.edges(0.7))}
        for _ in range(roads.MEET_TRIES):
            self.assertTrue(tr._meets_late(s, self.KEY, res))
        self.assertFalse(tr._meets_late(s, self.KEY, res), "shown at last whatever happens")
        self.assertFalse(tr._meets_late(s, self.KEY, dict(res, deck_meets=s.meets_beside(self.KEY))))
        tr.info[self.KEY] = {}
        self.assertFalse(tr._meets_late(s, self.KEY, res), "in the game already: the seam's repair, not this")
        # (through the delivery itself: nothing goes to the game, and nothing waits)
        tr = roads.GeoTracker()
        tr.aid, tr.frame = 1, geodesy.EnuFrame(36.98, -76.30)
        fut = concurrent.futures.Future()
        fut.set_result(dict(res, skin=None, exact={}))
        conn = SimpleNamespace(send=mock.Mock(), s=s)
        tr._built(conn, 1, self.KEY, fut, True, True, None)
        conn.send.assert_not_called()
        self.assertNotIn(self.KEY, tr.retry)
        self.assertNotIn(self.KEY, tr.sent)


if __name__ == "__main__":
    unittest.main()
