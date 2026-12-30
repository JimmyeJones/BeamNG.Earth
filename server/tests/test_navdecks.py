"""navdecks (bug 354): the bridge decks one process solved, read by the run's other processes for the AI graph and the
bridge list."""
import os
import sys
import tempfile
import threading
import unittest
from collections import OrderedDict
from unittest import mock

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import geotiles  # noqa: E402
import navdecks  # noqa: E402
import revisit  # noqa: E402
import roads  # noqa: E402

REGION = (1175, 1561)


class _St:
    _note_short = roads.BridgeProfiles._note_short

    def __init__(self, done=(), depth=(), short=()):
        self.region, self.lock = REGION, threading.Lock()
        self.done, self.depth, self.short = dict(done), dict(depth), dict(short)


class _Cs:
    def __init__(self, st):
        self.lock, self.stores = threading.Lock(), OrderedDict([(st.region, st)])


def part(z=10.0, x=100.0, width=8.0):
    spec = roads.Spec(width, "paved", True, "primary")
    xy = np.array([[x, 1 / 3], [x + 50.123456789, 7.7]])
    return spec, xy, np.array([z, z + 0.1]), -76.6


class NavDecksTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        for p in (mock.patch.dict(os.environ, {"BNGE_PLAN_RUN": "1_1"}), mock.patch.object(revisit, "ON", True),
                  mock.patch.object(revisit, "CACHE_DIR", self.tmp.name)):
            p.start()
            self.addCleanup(p.stop)

    def other(self):
        """Another process from here on."""
        p = mock.patch.object(navdecks.os, "getpid", return_value=os.getpid() + 1)
        p.start()
        self.addCleanup(p.stop)

    def test_another_process_reads_the_same_decks(self):
        a = _St({("f", 0): part(), ("g", 1): part(20.0)}, {("f", 0): 1.7})
        self.assertEqual(navdecks.save(_Cs(a)), 2)
        self.assertEqual(navdecks.save(_Cs(a)), 0)          # (nothing new)
        self.assertEqual(navdecks.load(_St()), 0)           # (this process's own files)
        self.other()
        b = _St()
        self.assertEqual(navdecks.load(b), 2)
        for k, want in a.done.items():
            got = b.done[k]
            self.assertEqual(got[0], want[0])
            self.assertEqual(got[1].tobytes(), want[1].tobytes())
            self.assertEqual(got[2].tobytes(), want[2].tobytes())
            self.assertEqual(got[3], want[3])
        self.assertEqual(b.depth, a.depth)
        self.assertEqual((navdecks.load(b), navdecks.save(_Cs(b))), (0, 0))     # (nor handed on again)

    def test_a_short_deck_brings_its_note(self):
        a = _St({("f", 0): part(), ("g", 0): part()}, short={("f", 0): (3, 5)})
        navdecks.save(_Cs(a))
        self.other()
        b = _St()
        navdecks.load(b)
        self.assertEqual(b.short, {("f", 0): (3, 5)})

    def test_the_drawn_deck_goes_before_the_graphs_own(self):
        navdecks.save(_Cs(_St({("f", 0): part(12.0)})), "d")
        navdecks.save(_Cs(_St({("f", 0): part(10.0), ("g", 0): part(5.0)})))
        self.other()
        b = _St({("f", 0): part(9.0), ("g", 0): part(4.0)}, {("f", 0): 2.0}, {("f", 0): (1, 0)})
        navdecks.load(b)
        self.assertEqual(b.done[("f", 0)][2][0], 12.0)
        self.assertEqual(b.done[("g", 0)][2][0], 4.0)       # (its own solve before another graph's)
        self.assertEqual((b.depth, b.short), ({}, {}))

    def test_the_deck_drawn_last_counts(self):
        k, fr, box = ("f", 0), geotiles.frame(*REGION, geotiles.CHAIN_Z), (0, -50, 200, 50)
        a, b, graph = _St({k: part(1.0)}), _St({k: part(2.0)}), _St()

        def tile(st, pid, draws=True):
            with mock.patch.object(navdecks.os, "getpid", return_value=pid):
                navdecks.begin(_Cs(st))
                if draws:
                    st._nav_used.add(k)
                n = navdecks.save(_Cs(st), "d")
            navdecks.load(graph)
            return n, graph.done[k][2][0], round(float(navdecks.drawn(fr, box)[0][2][0]), 6)
        self.assertEqual(tile(a, 1), (1, 1.0, 1.0))
        self.assertEqual(tile(b, 2, draws=False), (1, 1.0, 1.0))    # (solved, but in none of its tiles)
        self.assertEqual(tile(b, 2), (1, 2.0, 2.0))
        self.assertEqual(tile(b, 2), (0, 2.0, 2.0))                 # (the same again: no new file)
        self.assertEqual(tile(a, 1), (1, 1.0, 1.0))                 # (the first process draws its own again)
        a.done[k] = part(3.0)
        self.assertEqual(tile(a, 1), (1, 3.0, 3.0))                 # (solved again: a retry)

    def test_the_tile_says_which_decks_it_took(self):
        st = roads.BridgeProfiles.__new__(roads.BridgeProfiles)
        st.lock, st.done, st.CANON_LOAD, st._nav_used = threading.Lock(), {("f", 0): part(), ("g", 0): part()}, False, set()
        st.parts_todo([(("f", 0), None, 0)])
        self.assertEqual(st._nav_used, {("f", 0)})

    def test_a_damaged_file_and_no_run(self):
        navdecks.save(_Cs(_St({("f", 0): part()})))
        d = navdecks._folder()[0]
        with open(os.path.join(d, os.listdir(d)[0]), "w") as f:
            f.write("{")
        self.other()
        self.assertEqual(navdecks.load(_St()), 0)
        with mock.patch.dict(os.environ, {"BNGE_PLAN_RUN": ""}):
            self.assertEqual((navdecks.load(_St()), navdecks.save(_Cs(_St({("f", 0): part()})))), (0, 0))
            self.assertEqual(navdecks.drawn(geotiles.frame(*REGION, geotiles.CHAIN_Z), (0, 0, 1, 1)), [])

    def test_drawn_reads_the_box_and_nothing_twice(self):
        fr = geotiles.frame(*REGION, geotiles.CHAIN_Z)
        self.assertEqual(navdecks.drawn(fr, (0, -50, 200, 50)), [])
        navdecks.save(_Cs(_St({("f", 0): part(), ("far", 0): part(x=5000.0)})), "d")
        navdecks.save(_Cs(_St({("graph", 0): part()})))     # (the graph's own approximate decks: not listed)
        got = navdecks.drawn(fr, (0, -50, 200, 50))
        self.assertEqual([(g[0], g[3]) for g in got], [("f.0", 4.0)])
        np.testing.assert_allclose(got[0][1], part()[1], atol=1e-6)
        np.testing.assert_allclose(got[0][2], part()[2], atol=1e-6)
        with mock.patch.object(navdecks, "_read", side_effect=AssertionError("read again")):
            self.assertIs(navdecks.drawn(fr, (0, -50, 200, 50))[0][1], got[0][1])

    def test_the_tunnels_open_floors(self):
        class T(_St):
            _canon_key = staticmethod(lambda k: ("f", 0) if k == ("f", 1) else k)   # (a merged copy)

            def __init__(self):
                super().__init__(short={("f", 0): (2, 0)})
                self.asked = []

            def parts_todo(self, todo, open_=False):
                self.asked.append([t[0] for t in todo])
                sp, xy, z, lon = part()
                return [("f.0#1", sp, xy, z, lon)] if any(t[0][0] == "f" for t in todo) else []

        class V:
            parts = None

            def __init__(self, st):
                self.st = st

            def _todo(self, feats, box):
                return {REGION: (self.st, [(("f", 0), None, 0), (("f", 1), None, 0), (("g", 0), None, 0)])}

            def _map(self, st, got):
                return got
        a, b = T(), T()
        with revisit.scope() as s:
            one = navdecks.Tunnels(V(a)).open_parts([], None)
        self.assertEqual((len(one), s.n), (1, 2))           # (the copy once; its note said)
        self.other()
        with revisit.scope() as s:
            two = navdecks.Tunnels(V(b)).open_parts([], None)
        self.assertEqual((b.asked, s.n), ([], 2))           # (nothing solved here)
        self.assertEqual([(p[0], p[1], p[2].tobytes(), p[3].tobytes(), p[4]) for p in one],
                         [(p[0], p[1], p[2].tobytes(), p[3].tobytes(), p[4]) for p in two])

    def test_the_view_asks_before_it_solves(self):
        own, asked = _St(), []
        own._nav_drawn = {("f", 0): True}
        other = _St({("f", 0): part()})                             # (this process's own tiles' older solve)
        other._has = lambda k: True
        own.parts_todo = lambda todo, **kw: asked.append("solve") or []
        view = roads.ChainView.__new__(roads.ChainView)
        view.prefer, view.before = mock.Mock(store=lambda r: other), lambda st: asked.append(st)
        other.parts_todo = lambda todo, **kw: asked.append(todo) or []
        view._todo = lambda cells_feats, box, features=None: {0: (own, [(("f", 0), None, 0)])}
        view._map = lambda st, got: list(got)
        own._has = lambda k: True
        view._parts([], None)
        self.assertEqual(asked, [own, [], "solve"])
        self.assertEqual(view.came, {"drawn": 1, "tiles": 0, "kept": 0, "here": 0})

    def test_where_the_parts_came_from(self):
        own, tiles = _St(), _St()
        own._nav_drawn, own._has, own.parts_todo = {("a", 0): True}, lambda k: k[0] in "ab", lambda todo, **kw: []
        tiles._has, tiles.parts_todo = lambda k: k[0] in "ac", lambda todo, **kw: []
        view = roads.ChainView.__new__(roads.ChainView)
        view.prefer, view.before = mock.Mock(store=lambda r: tiles), lambda st: 0
        view._todo = lambda cells_feats, box, features=None: {0: (own, [((k, 0), None, 0) for k in "abcde"])}
        view._map = lambda st, got: list(got)
        view._parts([], None)
        self.assertEqual(view.came, {"drawn": 1, "tiles": 1, "kept": 1, "here": 2})

    def test_the_quick_graph_solves_nothing(self):
        """Bug 354: what nobody has solved is left out of it, bridges and tunnel floors both."""
        own, asked = _St(), []
        own._has, own.parts_todo = lambda k: k[0] == "a", lambda todo, **kw: asked.append(kw) or []
        view = roads.ChainView.__new__(roads.ChainView)
        tiles = mock.Mock(_has=lambda k: False, parts_todo=lambda todo, solved_only=False: [])
        view.prefer, view.before, view.solved_only = mock.Mock(store=lambda r: tiles), lambda st: 0, True
        todo = [((k, 0), None, 0) for k in "ab"]
        view._todo = lambda cells_feats, box, features=None: {0: (own, todo), 1: (own, todo)}      # (two regions)
        view._map = lambda st, got: list(got)
        view._parts([], None)
        self.assertEqual(asked, [{"solved_only": True}] * 2)
        self.assertEqual(view.came, {"drawn": 0, "tiles": 0, "kept": 2, "left out": 2})

        def solve(*a, **kw):
            raise AssertionError("solved")
        st = _St()
        st.parts_todo = solve
        tunnels = mock.Mock(_todo=lambda feats, box: {REGION: (st, [(("t", 0), None, 0)])}, _map=lambda st, got: got)
        self.assertEqual(navdecks.Tunnels(tunnels, solved_only=True).open_parts([], None), [])


if __name__ == "__main__":
    unittest.main()
