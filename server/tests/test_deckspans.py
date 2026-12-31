"""The bridges round the car for the mod's deck guard (deckspans.py, deck_spans; mod deckguard.lua)."""
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import deckspans  # noqa: E402
import geotiles  # noqa: E402
import navdecks  # noqa: E402
import revisit  # noqa: E402
from test_navdecks import REGION, _Cs, _St, part  # noqa: E402
from test_roads import FRAME, features  # noqa: E402


def piece(fid, pts):
    return (fid, np.asarray(pts, np.float64))


class ChainsTest(unittest.TestCase):
    def test_pieces_sharing_an_end_are_one_span_from_abutment_to_abutment(self):
        got = deckspans.chains([piece("a", [(0, 0), (50, 0)]), piece("b", [(50, 0), (120, 0)])])
        self.assertEqual(len(got), 1)
        xy, bits = got[0]
        np.testing.assert_allclose(xy, [(0, 0), (50, 0), (120, 0)])
        self.assertEqual(bits, 3)

    def test_a_piece_drawn_the_other_way_is_joined_too(self):
        got = deckspans.chains([piece("a", [(50, 0), (0, 0)]), piece("b", [(50, 0), (120, 0)]),
                                piece("c", [(200, 0), (120, 0)])])
        self.assertEqual(len(got), 1)
        xy, bits = got[0]
        self.assertEqual(len(xy), 4)
        self.assertEqual({tuple(xy[0]), tuple(xy[-1])}, {(0.0, 0.0), (200.0, 0.0)})
        self.assertEqual(bits, 3)

    def test_a_fork_on_a_bridge_ends_the_spans_there_and_is_no_abutment(self):
        got = deckspans.chains([piece("a", [(0, 0), (50, 0)]), piece("b", [(50, 0), (100, 0)]),
                                piece("c", [(50, 0), (100, 30)])])
        self.assertEqual(len(got), 3)
        for xy, bits in got:
            at_fork = 1 if tuple(xy[0]) == (50.0, 0.0) else 2
            self.assertEqual(bits & at_fork, 0)       # (the fork's end: on another deck, not the ground)
            self.assertEqual(bits | at_fork, 3)

    def test_same_pieces_same_chains(self):
        ps = [piece("a", [(0, 0), (50, 0)]), piece("b", [(50, 0), (120, 0)]), piece("x", [(500, 0), (560, 0)])]
        a, b = deckspans.chains(ps), deckspans.chains(list(ps))
        self.assertEqual([(x.tolist(), k) for x, k in a], [(x.tolist(), k) for x, k in b])


class CellPiecesTest(unittest.TestCase):
    def test_tagged_bridges_of_drivable_roads_only(self):
        f = features([[(0, 0), (1000, 0)], [(0, 50), (200, 50)], [(0, 100), (200, 100)], [(0, 150), (200, 150)]],
                     ["primary", "footway", "residential", "primary"],
                     flags=[(0, "is_bridge", 0.4, 0.5), (1, "is_bridge"), (2, "is_tunnel")],
                     subtypes=["road", "road", "road", "rail"])
        got = deckspans.cell_pieces(f, FRAME)
        self.assertEqual([fid for fid, _xy in got], ["id000"])
        xy = got[0][1]
        self.assertAlmostEqual(float(xy[0][0]), 400.0, delta=1.0)     # (the bridge range 0.4-0.5 of the 1 km road)
        self.assertAlmostEqual(float(xy[-1][0]), 500.0, delta=1.0)
        self.assertLess(float(np.max(np.abs(xy[:, 1]))), 1.0)

    def test_tunnels_asked_for_by_kind(self):
        f = features([[(0, 0), (1000, 0)], [(0, 150), (200, 150)]], ["primary", "primary"],
                     flags=[(0, "is_tunnel", 0.4, 0.5), (1, "is_tunnel")], subtypes=["road", "rail"])
        self.assertEqual(deckspans.cell_pieces(f, FRAME), [])
        got = deckspans.cell_pieces(f, FRAME, "tunnel")
        self.assertEqual([fid for fid, _xy in got], ["id000"])
        self.assertAlmostEqual(float(got[0][1][0][0]), 400.0, delta=1.0)

    def test_a_level_rule_alone_is_a_bridge(self):
        f = features([[(0, 0), (300, 0)]], ["secondary"], levels=[(0, 1.0, 0.2, 0.6)])
        got = deckspans.cell_pieces(f, FRAME)
        self.assertEqual(len(got), 1)
        self.assertAlmostEqual(float(got[0][1][0][0]), 60.0, delta=1.0)


class MeasuredTest(unittest.TestCase):
    """bug 386: a viaduct the map has as ground, found high by the lidar, was in no list: no brake, no strip, an 8 m fall."""

    def feats(self):
        return features([[(0, 0), (1000, 0)], [(1000, 0), (1200, 0)], [(0, 90), (200, 90)]],
                        ["motorway", "motorway", "footway"], flags=[(0, "is_bridge", 0.4, 0.5)],
                        subtypes=["road"] * 3)

    @staticmethod
    def at(x, y=0.0):
        r = np.asarray(features([[(0, 0), (float(x) or 1.0, 0)], [(0, float(y) or 1.0), (float(x) or 1.0, float(y) or 1.0)]],
                                ["motorway"] * 2).parts(1 if y else 0)[0][0])
        return tuple(float(v) for v in (r[-1] if x else r[0]))     # (lon, lat, as features() lays its lines)

    def test_a_stretch_from_a_bridges_end_is_one_span_with_it(self):
        f = self.feats()
        # (from 6 m past the bridge's end, where its deck was lengthened to, on to the next road)
        got = deckspans.measured_pieces(f, FRAME, [("id000", self.at(506), self.at(1000)),
                                                   ("id001", self.at(1000), self.at(1080))])
        self.assertEqual([p[0] for p in got], ["id000", "id001"])
        spans = deckspans.chains(deckspans.cell_pieces(f, FRAME) + got)
        self.assertEqual(len(spans), 1)
        xy, bits = spans[0]
        self.assertEqual(bits, 3)
        ends = sorted((float(xy[0][0]), float(xy[-1][0])))
        self.assertAlmostEqual(ends[0], 400.0, delta=1.0)
        self.assertAlmostEqual(ends[1], 1080.0, delta=2.0)     # (features() lays its lines 0.13 % long)

    def test_tagged_part_left_out_and_others_ignored(self):
        f = self.feats()
        got = deckspans.measured_pieces(f, FRAME, [("id000", self.at(300), self.at(700)),
                                                   ("id002", self.at(0, 90), self.at(200, 90)),
                                                   ("gone", self.at(0), self.at(100))])
        self.assertEqual([p[0] for p in got], ["id000", "id000"])
        runs = sorted(sorted((float(p[1][0][0]), float(p[1][-1][0]))) for p in got)
        np.testing.assert_allclose(runs, [[300, 400], [500, 700]], atol=1.0)
        self.assertEqual(deckspans.measured_pieces(f, FRAME, []), [])

    def test_listed_once_decided_and_not_before(self):
        f = self.feats()
        md = mock.Mock()
        md.has.return_value = True
        md.layer_unkept.return_value = f
        s = deckspans.Spans(md)
        s.keys_near = lambda *a: [(14, 1, 1)]
        with mock.patch.object(deckspans, "DECK_HEIGHTS", False), \
                mock.patch.object(deckspans, "decided_stretches", side_effect=[None, [("id001", self.at(1000),
                                                                                      self.at(1200))]]) as ask:
            self.assertEqual(len(s.make(1, FRAME, 900.0, 0.0)["spans"]), 1)
            self.assertEqual(len(s.make(1, FRAME, 900.0, 0.0)["spans"]), 2)
            s.make(1, FRAME, 900.0, 0.0)
            self.assertEqual(ask.call_count, 2)


class MessageTest(unittest.TestCase):
    def test_the_spans_near_the_car_nearest_first_rounded_once_each(self):
        ps = [piece("far", [(5000, 0), (5100, 0)]), piece("b", [(300.04, 0), (360, 0.06)]),
              piece("a", [(100, 20), (160, 20)]), piece("a", [(100, 20), (160, 20)])]    # (a listed by two cells)
        m = deckspans.message(3, 0.0, 0.0, ps)
        self.assertEqual(m["type"], "deck_spans")
        self.assertEqual(m["anchorId"], 3)
        self.assertEqual(m["spans"], [[100.0, 20.0, 160.0, 20.0], [300.0, 0.0, 360.0, 0.1]])
        self.assertEqual(m["abut"], [3, 3])
        self.assertEqual(m["r"], deckspans.RADIUS_M)

    def test_a_long_span_near_the_car_by_its_line_not_its_points(self):
        m = deckspans.message(1, 0.0, 0.0, [piece("a", [(-3000, 100), (3000, 100)])])
        self.assertEqual(len(m["spans"]), 1)

    def test_a_span_of_many_points_is_thinned_ends_kept(self):
        pts = [(float(i), 0.0) for i in range(500)]
        m = deckspans.message(1, 0.0, 0.0, [piece("a", pts)])
        s = m["spans"][0]
        self.assertLessEqual(len(s) // 2, deckspans.MAX_PTS)
        self.assertEqual(s[:2], [0.0, 0.0])
        self.assertEqual(s[-2:], [499.0, 0.0])


def _deck_at(profiles, x, y):
    """deckspans._decks_at of one point: (z, half width), (None, None) where no deck is."""
    z, hw = (float(v[0]) for v in deckspans._decks_at(profiles, [[x, y]]))
    return (None, None) if z != z else (z, hw)


class DeckHeightsTest(unittest.TestCase):
    """The planned deck z + half width per span point (DECK_HEIGHTS, bug 345 / strip / 339-331)."""

    def _prof(self, pts, zs, halfw):
        return (np.asarray(pts, np.float64), np.asarray(zs, np.float64), float(halfw))

    def test_deck_at_interpolates_z_along_the_nearest_segment(self):
        p = self._prof([(0, 0), (100, 0)], [10.0, 20.0], 5.0)
        z, hw = _deck_at([p], 50.0, 0.0)
        self.assertAlmostEqual(z, 15.0, places=3)
        self.assertEqual(hw, 5.0)
        z2, _ = _deck_at([p], 50.0, 6.0)      # 6 m off: within half width 5 + side 2
        self.assertIsNotNone(z2)
        z3, hw3 = _deck_at([p], 50.0, 20.0)   # well off the deck
        self.assertIsNone(z3)
        self.assertIsNone(hw3)

    def test_message_carries_per_point_deck_z_and_half_width(self):
        pts = [(0, 0), (30, 0), (60, 0)]
        prof = [self._prof([(0, 0), (60, 0)], [8.0, 11.0], 4.0)]
        m = deckspans.message(1, 0.0, 0.0, [piece("a", pts)], profiles=prof)
        self.assertIn("decks", m)
        self.assertEqual(len(m["decks"]), len(m["spans"]))
        dd = m["decks"][0]
        self.assertEqual(len(dd), 6)                    # 3 points -> [z, hw] each
        self.assertAlmostEqual(dd[0], 8.0, places=1)
        self.assertAlmostEqual(dd[2], 9.5, places=1)    # interpolated at the midpoint
        self.assertAlmostEqual(dd[4], 11.0, places=1)
        self.assertEqual([dd[1], dd[3], dd[5]], [4.0, 4.0, 4.0])

    def test_a_point_past_the_deck_is_marked_none(self):
        pts = [(0, 0), (60, 0), (120, 0)]               # the deck covers only 0..60
        prof = [self._prof([(0, 0), (60, 0)], [8.0, 10.0], 4.0)]
        m = deckspans.message(1, 0.0, 0.0, [piece("a", pts)], profiles=prof)
        dd = m["decks"][0]
        self.assertNotEqual(dd[0], deckspans.DECK_NONE)
        self.assertEqual(dd[4], deckspans.DECK_NONE)    # 60 m past the deck end
        self.assertEqual(dd[5], 0.0)

    def test_decks_omitted_when_no_span_has_a_published_deck(self):
        prof = [self._prof([(500, 500), (560, 500)], [8.0, 9.0], 4.0)]   # nowhere near the span
        m = deckspans.message(1, 0.0, 0.0, [piece("a", [(0, 0), (60, 0)])], profiles=prof)
        self.assertNotIn("decks", m)

    def test_without_profiles_no_decks_field_old_behaviour(self):
        m = deckspans.message(1, 0.0, 0.0, [piece("a", [(0, 0), (60, 0)])])
        self.assertNotIn("decks", m)
        spans, abut, decks = deckspans.near_chains(0.0, 0.0, [piece("a", [(0, 0), (60, 0)])])
        self.assertEqual(decks, [[]])


class DecksFromAnotherProcessTest(unittest.TestCase):
    """The deck heights now come from the decks the run's processes drew (navdecks.drawn), read from their files, not
    from anchor.bridges -- which was the main process only and None under the workers, so the heights silently never
    arrived (345's lift and the strip then did nothing in game). No bridges object anywhere here."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        for p in (mock.patch.dict(os.environ, {"BNGE_PLAN_RUN": "1_1"}),
                  mock.patch.object(revisit, "ON", True),
                  mock.patch.object(revisit, "CACHE_DIR", self.tmp.name),
                  mock.patch.object(deckspans, "DECK_HEIGHTS", True)):
            p.start()
            self.addCleanup(p.stop)
        self.fr = geotiles.frame(*REGION, geotiles.CHAIN_Z)

    def _other(self):
        """Read as another process from here on (its own files skipped, the others' read)."""
        p = mock.patch.object(navdecks.os, "getpid", return_value=os.getpid() + 1)
        p.start()
        self.addCleanup(p.stop)

    def test_profiles_reads_a_deck_another_process_drew(self):
        navdecks.save(_Cs(_St({("f", 0): part(z=10.0, x=100.0, width=8.0)})), "d")
        self._other()
        prof = deckspans.Spans(None)._profiles(self.fr, 100.0, 0.0)   # no bridges: the switch reads the files
        self.assertIsNotNone(prof)
        self.assertEqual(len(prof), 1)
        _xy, z, hw = prof[0]
        self.assertEqual(hw, 4.0)                                     # half of the 8 m width
        np.testing.assert_allclose(z, [10.0, 10.1])
        m = deckspans.message(1, 100.0, 0.0, [piece("a", [(100.0, 0.0), (150.0, 0.0)])], profiles=prof)
        self.assertIn("decks", m)                                     # and reaches the mod's message

    def test_make_resends_when_a_deck_appears(self):
        drew = []
        s = deckspans.Spans(None)
        s.aid = 7                                   # already this anchor: make() keeps the cells set here
        s.cells = {"g17_1_2": [piece("a", [(100.0, 0.0), (150.0, 0.0)])]}
        s.keys_near = lambda frame, x, y, r: ["g17_1_2"]
        with mock.patch.object(deckspans, "LANE_ON", False), \
                mock.patch.object(navdecks, "drawn", lambda frame, box: list(drew)):
            m1 = s.make(7, self.fr, 100.0, 0.0)
            self.assertIsNotNone(m1)
            self.assertNotIn("decks", m1)           # no deck drawn yet: the chord stands
            drew.append(("f.0", np.array([[100.0, 0.0], [150.0, 0.0]]), np.array([9.0, 9.0]), 4.0))
            m2 = s.make(7, self.fr, 100.0, 0.0)
            self.assertIsNotNone(m2)                # the deck appeared: re-sent though the spans did not change
            self.assertIn("decks", m2)


class WaitKeysTest(unittest.TestCase):
    def test_keys(self):
        self.assertEqual(deckspans.wait_keys(["g17_10_20", "g15_1_2", 5, "x_1_2"]), {(10, 20)})
        self.assertEqual(deckspans.wait_keys({"1": "g17_3_4"}), {(3, 4)})
        self.assertEqual(deckspans.wait_keys(None), set())
        self.assertEqual(len(deckspans.wait_keys([f"g17_{i}_0" for i in range(50)])), deckspans.WAIT_KEYS)


class FakeMapdata:
    def __init__(self, feats):
        self.feats, self.reads = feats, 0

    def has(self, key, layer):
        return layer == "roads"

    def layer_unkept(self, key, layer, kind="background"):
        self.reads += 1
        return self.feats


class SpansTest(unittest.TestCase):
    def test_made_once_a_place_read_once_a_cell(self):
        f = features([[(0, 0), (1000, 0)]], ["primary"], flags=[(0, "is_bridge", 0.4, 0.5)])
        md = FakeMapdata(f)
        s = deckspans.Spans(md)
        self.assertTrue(s.due(1, 0.0, 0.0, now=0.0))
        m = s.make(1, FRAME, 0.0, 0.0)
        self.assertIsNotNone(m)
        self.assertEqual(len(m["spans"]), 1)        # (every cell lists the same feature: once)
        reads = md.reads
        self.assertGreater(reads, 0)
        self.assertFalse(s.due(1, 10.0, 0.0))       # (not moved far enough, not long enough)
        self.assertTrue(s.due(1, 200.0, 0.0))
        self.assertIsNone(s.make(1, FRAME, 10.0, 0.0))    # (the same spans round the same place: not sent again)
        self.assertEqual(md.reads, reads)           # (its cells kept)
        self.assertTrue(s.due(2, 10.0, 0.0))        # (another anchor)
        self.assertIsNotNone(s.make(2, FRAME, 10.0, 0.0))
        self.assertGreater(md.reads, reads)         # (read again in the new anchor's world)

    def test_tunnels_beside_the_bridges(self):
        f = features([[(0, 0), (1000, 0)]], ["primary"], flags=[(0, "is_bridge", 0.4, 0.5), (0, "is_tunnel", 0.6, 0.8)])
        s = deckspans.Spans(FakeMapdata(f))
        m = s.make(1, FRAME, 0.0, 0.0)
        self.assertEqual((len(m["spans"]), len(m["tunnels"]), m["tunnelAbut"]), (1, 1, [3]))
        self.assertAlmostEqual(m["tunnels"][0][0], 600.0, delta=1.0)
        self.assertIsNone(s.make(1, FRAME, 10.0, 0.0))

    def test_no_map_data_never_due(self):
        self.assertFalse(deckspans.Spans(None).due(1, 0.0, 0.0))


class ConnectionTest(unittest.TestCase):
    """earthd Connection.deck_spans: sent to a mod with the guard (hello.deckGuard) for the active anchor only."""

    def run_poses(self, guard=True, active=1, aid=1):
        import asyncio
        import types
        from concurrent.futures import ThreadPoolExecutor
        import earthd
        f = features([[(0, 0), (1000, 0)]], ["primary"], flags=[(0, "is_bridge", 0.4, 0.5)])
        sent = []

        async def main():
            loop = asyncio.get_running_loop()
            tasks = []
            c = types.SimpleNamespace(
                deck_guard=guard, active=active, following=True, map_view=False, map_open=False, decks=None,
                focus=(0.0, 0.0), loop=loop, send=sent.append, spawn=lambda co: tasks.append(loop.create_task(co)),
                s=types.SimpleNamespace(mapdata=FakeMapdata(f), anchors={1: types.SimpleNamespace(frame=FRAME)},
                                        deck_pool=ThreadPoolExecutor(1)))
            earthd.Connection.deck_spans(c, aid, 0.0, 0.0)
            earthd.Connection.deck_spans(c, aid, 0.0, 0.0)      # (busy: no second job)
            await asyncio.gather(*tasks)
            return len(tasks)

        n = asyncio.run(main())
        return sent, n

    def test_sent_once(self):
        sent, n = self.run_poses()
        self.assertEqual(n, 1)
        self.assertEqual([m["type"] for m in sent], ["deck_spans"])
        self.assertEqual(len(sent[0]["spans"]), 1)

    def test_not_to_a_mod_without_the_guard_nor_for_another_anchor(self):
        self.assertEqual(self.run_poses(guard=False), ([], 0))
        self.assertEqual(self.run_poses(active=2), ([], 0))


class DeckFirstTest(unittest.TestCase):
    """roads.GeoTracker: the tile the mod's deck guard waits on (pose.deckWait) is built first."""

    def test_the_waited_tile_first(self):
        from concurrent.futures import Future
        from types import SimpleNamespace
        import geotiles
        import roads

        class Loop:
            def __init__(self):
                self.jobs = []

            def now(self):
                return 100.0

            def run_in_executor(self, _pool, _build, aid, gx, gy, content, skin, make):
                self.jobs.append((gx, gy))
                return Future()             # (never done: the order alone is looked at)

        far = geotiles.tiles_near(FRAME, 0.0, 550.0, 1.0, exact=True)[0][:2]
        for first in (None, far):
            t = roads.GeoTracker()
            t.pool = object()
            t.deck_first = {far} if first else set()
            loop = Loop()
            t.on_pose(SimpleNamespace(s=None, send=lambda m: None), 1, 0.0, 0.0, loop, None, vel=(0.0, 0.0),
                      frame=FRAME)
            if first:
                self.assertEqual(loop.jobs[0], far, "the bridge's tile first")
            else:
                self.assertNotIn(far, loop.jobs[:1], "else nearest first")

    def test_a_waited_tile_in_its_failure_cooldown_retried_once_at_once(self):
        """A tile whose speculative build failed (its cooldown up to 5 min) is retried at once the first time the deck
        guard waits on it, once (Codex stallfix #10)."""
        from concurrent.futures import Future
        from types import SimpleNamespace
        import geotiles
        import roads

        class Loop:
            def __init__(self):
                self.jobs = []

            def now(self):
                return 100.0

            def run_in_executor(self, _pool, _build, aid, gx, gy, content, skin, make):
                self.jobs.append((gx, gy))
                return Future()

        far = geotiles.tiles_near(FRAME, 0.0, 550.0, 1.0, exact=True)[0][:2]
        conn = SimpleNamespace(s=None, send=lambda m: None)
        t = roads.GeoTracker()
        t.pool = object()
        t.on_pose(conn, 1, 0.0, 0.0, Loop(), None, vel=(0.0, 0.0), frame=FRAME)
        t.building.clear()                      # (the first pose's jobs done)
        t.futs.clear()
        t.retry[far] = 400.0                    # (its speculative build failed: cooling down)
        t.deck_first = {far}
        loop = Loop()
        t.on_pose(conn, 1, 0.0, 0.0, loop, None, vel=(0.0, 0.0), frame=FRAME)
        self.assertEqual(loop.jobs[:1], [far], "retried at once, first")
        t.building.clear()                      # (failed again)
        t.futs.clear()
        t.retry[far] = 400.0
        loop = Loop()
        t.on_pose(conn, 1, 0.0, 0.0, loop, None, vel=(0.0, 0.0), frame=FRAME)
        self.assertNotIn(far, loop.jobs, "only once: its cooldown again")

    def test_the_immediate_retry_comes_back_only_once_whole(self):
        """Round 2 #10: a short result (its deck collision short) keeps the waited tile's immediate retry used up; a
        whole one gives it back."""
        from concurrent.futures import Future
        from types import SimpleNamespace
        import roads
        t, key = roads.GeoTracker(), (2, 3)
        t.aid = 1
        t.deck_retried = {key}
        conn = SimpleNamespace(send=lambda m: None, s=None)

        def finish(exact_short):
            f = Future()
            f.set_result({"skin": ("p", {"h": "p", "complete": True, "names": {"road": "p"}}), "content": None,
                          "exact_short": exact_short})
            t._built(conn, 1, key, f, False, True, None, None)
        finish(True)
        self.assertIn(key, t.deck_retried)
        finish(False)
        self.assertNotIn(key, t.deck_retried)

    def test_the_waited_tile_while_terrain_is_built(self):
        """Terrain work narrows the eligible tiles to the send radius (ground_busy); a bridge the guard waits on
        beyond it is still built, first (codex-speedlod: bridges lagged at 130 mph)."""
        from concurrent.futures import Future
        from types import SimpleNamespace
        import geotiles
        import roads

        class Loop:
            def __init__(self):
                self.jobs = []

            def now(self):
                return 100.0

            def run_in_executor(self, _pool, _build, aid, gx, gy, content, skin, make):
                self.jobs.append((gx, gy))
                return Future()

        far = geotiles.tiles_near(FRAME, 0.0, roads.SEND_M + 400.0, 1.0, exact=True)[0][:2]
        for first in (False, True):
            t = roads.GeoTracker()
            t.pool = object()
            t.deck_first = {far} if first else set()
            loop = Loop()
            t.on_pose(SimpleNamespace(s=None, send=lambda m: None), 1, 0.0, 0.0, loop, None, vel=(0.0, 0.0),
                      frame=FRAME, ground_busy=True)
            if first:
                self.assertEqual(loop.jobs[0], far, "the waited bridge first, beyond the narrowed radius")
            else:
                self.assertNotIn(far, loop.jobs, "nothing else that far while the ground is built")


class DecksAtTest(unittest.TestCase):
    """Bug 368: the heights of a list's points, 4 s a list at a viaduct with each point against each deck."""

    @staticmethod
    def one(profiles, x, y):
        """The rule, a point and a deck at a time (as it was)."""
        best = (None, None, 1e30)
        for xy, z, hw in profiles:
            a, ab = xy[:-1], xy[1:] - xy[:-1]
            t = np.clip(((x - a[:, 0]) * ab[:, 0] + (y - a[:, 1]) * ab[:, 1]) / np.maximum((ab * ab).sum(1), 1e-12), 0, 1)
            d2 = (a[:, 0] + t * ab[:, 0] - x) ** 2 + (a[:, 1] + t * ab[:, 1] - y) ** 2
            j = int(np.argmin(d2))
            d = float(np.sqrt(d2[j]))
            if d <= hw + deckspans.DECK_SIDE_M and d < best[2]:
                best = (float(z[j] + t[j] * (z[j + 1] - z[j])), hw, d)
        return best[:2]

    def decks(self, n, k):
        rng = np.random.default_rng(7)
        out = []
        for _ in range(n):
            xy = np.cumsum(np.r_[rng.uniform(-500, 500, (1, 2)), rng.normal(0, 4, (k - 1, 2)) + rng.normal(0, 6, 2)], 0)
            out.append((xy, 5.0 + np.cumsum(rng.normal(0, 0.1, k)), float(rng.uniform(3, 9))))
        return out

    def test_as_each_point_alone(self):
        decks = self.decks(20, 90)
        rng = np.random.default_rng(3)
        pts = np.concatenate([xy[::7] + rng.normal(0, 5, xy[::7].shape) for xy, _z, _h in decks] + [[[9e4, 9e4]]])
        zs, hws = deckspans._decks_at(decks, pts)
        want = [self.one(decks, float(x), float(y)) for x, y in pts]
        self.assertGreater(sum(z is not None for z, _h in want), 50)
        self.assertGreater(sum(z is None for z, _h in want), 1)
        self.assertEqual([None if z != z else z for z in zs.tolist()], [z for z, _h in want])
        self.assertEqual([None if h != h else h for h in hws.tolist()], [h for _z, h in want])

    def test_one_pass_a_list(self):
        """However many spans: the decks are gone through once."""
        decks = self.decks(12, 40)
        pieces = [(f"w{i}", xy) for i, (xy, _z, _h) in enumerate(decks)]
        calls, was = [], deckspans._decks_at
        with mock.patch.object(deckspans, "_decks_at", lambda p, q: calls.append(len(q)) or was(p, q)):
            spans, _abut, got = deckspans.near_chains(0.0, 0.0, pieces, 1e5, decks)
        self.assertEqual(calls, [sum(len(s) // 2 for s in spans)])
        self.assertEqual([len(d) for d in got], [len(s) for s in spans])


if __name__ == "__main__":
    unittest.main()
