"""The next AI graph made ahead along the car's way (navgraph.Tracker, next_centre, refill; bug 354): at 90 mph a graph
centred 500 m ahead at most had 20 s of road left when it came, as long as the next one took to make."""
import concurrent.futures
import json
import os
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import earthd  # noqa: E402
import navgraph  # noqa: E402
import routeplan  # noqa: E402

W, IN, STEP = navgraph.WINDOW_M, navgraph.INSIDE_M, navgraph.WAY_STEP_M


def way(line, x, y):
    return routeplan.along(np.asarray(line, np.float64), x, y, far=navgraph.WAY_M, step=STEP)


def off(p, c):
    return max(abs(p[0] - c[0]), abs(p[1] - c[1]))


class NextCentreTest(unittest.TestCase):
    def check(self, line, c=(0.0, 0.0), at=(0.0, 0.0)):
        """The next square holds the way from OVERLAP_M before the exit on, INSIDE_M from its edge, to its centre."""
        pts = way(line, *at)
        centre, left = navgraph.next_centre(c, pts)
        out = next(i for i, p in enumerate(pts) if off(p, c) > W)
        self.assertEqual(left, out * STEP)
        k = min(range(len(pts)), key=lambda i: off(pts[i], centre))
        self.assertGreaterEqual(k, out)
        for p in pts[max(0, out - int(navgraph.OVERLAP_M / STEP)):k + 1]:
            self.assertLessEqual(off(p, centre), W - IN)
        return centre

    def test_straight(self):
        c = self.check([(0, 0), (9000, 0)])
        self.assertEqual(c[1], 0.0)
        self.assertGreaterEqual(c[0], 1650.0)

    def test_exit_ramp(self):
        """The route leaves the motorway 900 m on, by a loop, and goes back beside it, then away to the side."""
        self.check([(0, 0), (900, 0), (1150, -60), (1250, -200), (1150, -330), (900, -350), (850, -2600), (850, -6000)])

    def test_exit_past_the_edge(self):
        self.check([(0, 0), (1300, 0), (1400, -80), (1420, -300), (1420, -5000)])

    def test_stays_inside(self):
        self.assertIsNone(navgraph.next_centre((0.0, 0.0), way([(0, 0), (800, 0), (800, 700)], 0, 0)))
        self.assertIsNone(navgraph.next_centre((0.0, 0.0), []))


class DriveTest(unittest.TestCase):
    """A Tracker, a car on a line, graphs that take their time: the time without a graph round the car."""

    def drive(self, line, v, takes, ahead=True, length=12000.0, stop=None, turn=None, quick=None):
        """The s the car would be off its graph (it drives on). takes: s a graph takes, or a function of its number.
        quick: s until a quick graph comes, where the whole one takes longer. stop: (m, s) it stands there; turn: (m, line) its route from there on. -> (s off, sent, tracker, refreshed)"""
        xy = np.asarray(line, np.float64)
        now, sent, fresh, jobs = [1000.0], [], [], []

        class Conn:
            def send(self, m):
                sent.append(dict(m, t=now[0]))

        class Fut:
            def __init__(self, value):
                self.value, self.cbs = value, []

            def add_done_callback(self, f):
                self.cbs.append(f)

            def result(self):
                return self.value

            def exception(self):
                return None

            def cancelled(self):
                return False

        class Loop:
            def run_in_executor(self, _pool, fn, *a):
                f = Fut(None)
                if getattr(fn, "func", fn) is build:
                    f.value = fn(*a)
                    jobs.append((now[0] + (takes(a[-1] if quick is None else a[-1] // 2) if callable(takes) else takes), f))
                else:
                    f.value = fn(*a)
                    jobs.append((now[0] + 0.1, f))
                return f

            def call_soon_threadsafe(self, fn, *a):     # (the quick one, quick s from now)
                f = Fut(None)
                f.add_done_callback(lambda _f: fn(*a))
                jobs.append((now[0] + quick, f))

        def build(aid, x, y, serial, early=None):
            if early is not None and takes(serial // 2) > quick:
                early((f"/temp/x/navgraph_{aid}_{serial - 1}.json", 5, 4))
            return f"/temp/x/navgraph_{aid}_{serial}.json", 5, 4

        t, conn, loop, s, bad, stood, going = navgraph.Tracker(), Conn(), Loop(), 0.0, 0.0, 0.0, 0.0
        t.pool = object()
        dt = 0.25
        while s < length:
            pts = routeplan.along(xy, *self.at(xy, s), far=60.0, step=30.0)
            x, y = pts[0]
            d = np.subtract(pts[1], pts[0])
            u = d / max(1e-9, float(np.hypot(*d)))
            hold = stop is not None and s >= stop[0] and stood < stop[1]
            still = hold or not sent            # (its first graph: waited for)
            speed = going = 0.0 if still else min(v, going + 3.0 * dt)      # (3 m/s2: a hard start)
            lead = min(earthd.NAV_LEAD_S * speed, earthd.NAV_LEAD_MAX_M)
            t.on_pose(conn, 1, x + u[0] * lead, y + u[1] * lead, loop, build, car=(x, y), speed=speed,
                      way=(lambda: way(xy, x, y)) if ahead else None, refresh=lambda aid, p: fresh.append(p), now=now[0],
                      **({} if quick is None else {"quick": True}))
            for j in [j for j in jobs if j[0] <= now[0]]:
                jobs.remove(j)
                for f in j[1].cbs:
                    with mock.patch("time.monotonic", lambda: now[0]):
                        f(j[1])
            if sent and off((x, y), (sent[-1]["cx"], sent[-1]["cy"])) > W:
                bad += dt
            now[0] += dt
            stood += dt if hold else 0.0
            s += speed * dt
            if turn is not None and s >= turn[0]:
                xy, turn = np.asarray(turn[1], np.float64), None
        return bad, sent, t, fresh

    @staticmethod
    def at(xy, s):
        seg = np.hypot(*np.diff(xy, axis=0).T)
        cum = np.r_[0.0, np.cumsum(seg)]
        return float(np.interp(s, cum, xy[:, 0])), float(np.interp(s, cum, xy[:, 1]))

    STRAIGHT = [(0, 0), (20000, 0)]

    def test_fast_and_slow_graphs(self):
        for mph, takes in ((90, 30.0), (120, 30.0), (60, 45.0)):
            with self.subTest(mph=mph, takes=takes):
                v = mph * 0.44704
                off_, sent, t, fresh = self.drive(self.STRAIGHT, v, takes, stop=(0.0, 80.0))   # (parked first)
                self.assertEqual(off_, 0.0)
                self.assertEqual(t.dropped, 0)
                self.assertEqual([m["serial"] for m in sent], sorted(m["serial"] for m in sent))
                self.assertEqual(len(fresh), len(sent) - 1)     # (its heights read again, each but the first)
        self.assertGreater(self.drive(self.STRAIGHT, 120 * 0.44704, 30.0, ahead=False, stop=(0.0, 80.0))[0], 5.0, "as it was")

    def test_one_slow_graph(self):
        """The one in reserve covers a single slow one."""
        self.assertEqual(self.drive(self.STRAIGHT, 90 * 0.44704, lambda n: 40.0 if n == 4 else 15.0)[0], 0.0)

    def test_fewer_graphs(self):
        new = self.drive(self.STRAIGHT, 40.0, 10.0)[1]
        old = self.drive(self.STRAIGHT, 40.0, 10.0, ahead=False)[1]
        self.assertLess(len(new), len(old))

    def test_exit_ramp(self):
        line = [(0, 0), (2300, 0), (2550, -60), (2650, -200), (2550, -330), (2300, -350), (2250, -2600), (2250, -20000)]
        off_, _sent, t, _f = self.drive(line, 30.0, 25.0)
        self.assertEqual((off_, t.dropped), (0.0, 0))

    def test_another_way(self):
        """The route changes while a graph waits: it is dropped, the next one lies on the new way."""
        new = [(0, 0), (400, 0), (400, 9000)]
        _off, sent, t, _f = self.drive(self.STRAIGHT, 20.0, 5.0, length=4000.0, turn=(300.0, new))
        self.assertEqual(t.dropped, 1)
        self.assertGreater(sent[-1]["cy"], 1500.0)
        self.assertTrue(all(m["cx"] <= 400.0 for m in sent))

    def test_standing_near_the_edge(self):
        """Held 400 m before its graph ends, no graph ready: the next comes as soon as it is made."""
        _off, sent, _t, _f = self.drive(self.STRAIGHT, 30.0, lambda n: 5.0 if n == 1 else 60.0, length=1500.0,
                                        stop=(700.0, 90.0))
        self.assertLess(sent[1]["t"], 1000.0 + 5.25 + 60.0 + 4.0)     # (asked for as the car gets going)

    def test_slow_car(self):
        """Its next graph waits AHEAD_REST_S, the road tiles' time, then one is made, not one after the other."""
        t0 = 1005.25 + navgraph.AHEAD_REST_S
        made = []
        _off, sent, t, _f = self.drive(self.STRAIGHT, 3.0, lambda n: made.append(n) or 5.0, length=400.0)
        self.assertEqual((made, len(sent), t.ahead is not None), ([1, 2], 1, True))
        self.assertGreater(t.sent_at + navgraph.AHEAD_REST_S, t0 - 1.0)

    def test_catches_up(self):
        """A car that left its graph (one took 60 s) has one round it again when the next is there."""
        off_, sent, _t, _f = self.drive(self.STRAIGHT, 40.0, lambda n: 60.0 if n == 3 else 12.0, length=16000.0)
        self.assertLess(off_, 40.0)
        self.assertGreater(sent[-1]["cx"], 14000.0)

    def test_a_quick_one_until_the_whole_one(self):
        """Bug 354: graphs of 75 s on a first visit, the car out of road; a quick one after 20 s, then the whole one of
        the same place in its stead."""
        v, slow = 60 * 0.44704, lambda n: 5.0 if n == 1 else 75.0
        one = lambda n: 75.0 if n == 2 else 15.0        # noqa: E731
        self.assertGreater(self.drive(self.STRAIGHT, v, one, length=9000.0)[0], 5.0)
        self.assertEqual(self.drive(self.STRAIGHT, v, one, length=9000.0, quick=20.0)[0], 0.0)
        without = self.drive(self.STRAIGHT, v, slow, length=9000.0)[0]
        off_, sent, t, _f = self.drive(self.STRAIGHT, v, slow, length=9000.0, quick=20.0)
        self.assertLess(off_, 0.5 * without, "each one slow")
        serials = [m["serial"] for m in sent]
        self.assertEqual(serials, sorted(set(serials)))
        self.assertEqual(serials[0], 2)                 # (the first came in 5 s: no quick one)
        for q in [m for m in sent if m["serial"] % 2]:
            whole = [m for m in sent if m["serial"] == q["serial"] + 1]
            if whole:
                self.assertEqual((whole[0]["cx"], whole[0]["cy"]), (q["cx"], q["cy"]))
        self.assertTrue(any(s % 2 for s in serials) and any(s % 2 == 0 for s in serials[1:]))

    def test_a_quick_one_whose_whole_one_fails_is_not_the_last(self):
        """Review of 354, 2026-12-30: the quick graph had moved the centre, so nothing was asked for again."""
        for fail in ("raises", "none"):
            for ahead in (False, True):
                sent = []
                conn, t = types.SimpleNamespace(send=sent.append), navgraph.Tracker()
                t.aid, t.centre = 1, (0.0, 0.0)
                t.building, t.serial = True, 4
                t._quick(conn, 1, (900.0, 0.0), 4, ("p", 1, 1), ahead)
                self.assertEqual(len(sent), 0 if ahead else 1)
                f = concurrent.futures.Future()
                if fail == "raises":
                    f.set_exception(OSError("no map"))
                else:
                    f.set_result(None)
                t._built(conn, 1, (900.0, 0.0), 4, f, ahead)
                self.assertFalse(t.building)
                self.assertIsNone(t.ahead)
                self.assertEqual(t.centre, (0.0, 0.0) if ahead else None)      # (None: the next pose asks)
        t = navgraph.Tracker()      # (one with no quick one: as before)
        t.aid, t.centre, t.building, t.serial = 1, (0.0, 0.0), True, 4
        f = concurrent.futures.Future()
        f.set_result(None)
        t._built(None, 1, (0.0, 0.0), 4, f)
        self.assertEqual(t.centre, (0.0, 0.0))

    def test_a_late_quick_one_is_dropped(self):
        sent = []
        t = navgraph.Tracker()
        t.aid, t.centre, t.serial, t.building = 1, (0.0, 0.0), 4, False
        t._quick(types.SimpleNamespace(send=sent.append), 1, (900.0, 0.0), 4, ("p", 1, 1), True)   # (the whole one came)
        t.building, t.stale = True, 4
        t._quick(types.SimpleNamespace(send=sent.append), 1, (900.0, 0.0), 4, ("p", 1, 1), True)   # (a setting changed)
        self.assertEqual((sent, t.ahead), ([], None))

    def test_a_setting_changed_drops_the_waiting_one(self):
        t = navgraph.Tracker()
        t.aid, t.centre = 1, (0.0, 0.0)
        t.ahead = a = {"aid": 1, "centre": (1500.0, 0.0), "res": ("p", 1, 1), "serial": 2, "sending": True}
        t.refresh()
        fut = concurrent.futures.Future()
        fut.set_result(0)
        t._send_ahead(None, a, fut)             # (not sent: conn None would fail)
        self.assertIsNone(t.ahead)


class WayTest(unittest.TestCase):
    """earthd.Connection.nav_way and _pose_nav's call."""

    def conn(self, route, vel=(0.0, 0.0), tree=None):
        c = types.SimpleNamespace(focus=(100.0, 0.0), vel=vel, route_xy=lambda aid: route, reach_tree=lambda aid: tree)
        c.nav_way = lambda aid: earthd.Connection.nav_way(c, aid)
        return c

    def test_the_route_first(self):
        pts = self.conn(np.array([[0.0, 10.0], [9000.0, 10.0]]), vel=(0.0, 30.0)).nav_way(1)
        self.assertEqual(pts[0], (100.0, 10.0))
        self.assertEqual(pts[-1], (100.0 + navgraph.WAY_M, 10.0))
        self.assertEqual(self.conn(np.array([[0.0, 0.0], [9000.0, 0.0]])).nav_way(1)[1], (150.0, 0.0), "standing too")

    def test_off_the_route_the_likely_way(self):
        far = np.array([[0.0, 5000.0], [9000.0, 5000.0]])
        pts = self.conn(far, vel=(0.0, 30.0)).nav_way(1)
        self.assertEqual(pts[:2], [(100.0, 0.0), (100.0, 50.0)])
        self.assertGreater(pts[-1][1], 2500.0)
        self.assertEqual(self.conn(None).nav_way(1), [], "standing without a route: none known")

    def test_pose(self):
        """The tracker is given the car, its speed and way; off (BNGE_NAV_AHEAD=0): no way."""
        for on in (True, False):
            got = {}
            c = self.conn(np.array([[0.0, 0.0], [9000.0, 0.0]]), vel=(3.0, 4.0))
            c.s = types.SimpleNamespace(traffic=True, build_navgraph=print, refill_navgraph="refill")
            c.active, c.map_view, c.nav_may_start, c.nav_first = 1, False, lambda aid: True, lambda aid: True
            c.nav = types.SimpleNamespace(aid=1, on_pose=lambda *a, **k: got.update(k))
            with mock.patch.object(earthd.asyncio, "get_running_loop", lambda: None), \
                    mock.patch.object(navgraph, "AHEAD_ON", on):
                earthd.Connection._pose_nav(c, 1)
            self.assertEqual((got["car"], got["speed"], got["refresh"]), ((100.0, 0.0), 5.0, "refill"))
            self.assertEqual(got["way"] is not None, on)
            if on:
                self.assertEqual(got["way"]()[0], (100.0, 0.0))


class RefillTest(unittest.TestCase):
    def test_deck_heights_as_drawn(self):
        graph = {"nodes": {"c1": [0.0, 0.0, 5.0, 4.0], "s1_2": [50.0, 0.0, 5.5, 4.0], "g": [90.0, 0.0, 1.0, 4.0]},
                 "edges": [["c1", "s1_2", 0, 1, 1, 20.0, 1.0, 4.0], ["s1_2", "g", 0, 1, 1, 20.0, 1.0, 4.0]],
                 "signals": [{"j": "c1", "kind": "signal", "app": [["s1_2", 1.0, 2.0, 5.0, 1.0, 0.0, 0, None]]}],
                 "deckNodes": {"nodes": {"c1": ["f", 0.0, 0.0], "s1_2": ["other", 50.0, 0.0]}, "shifts": {}}}
        with tempfile.TemporaryDirectory() as d:
            vfs = navgraph.write(d, "/temp/x", 1, 7, graph)
            path = os.path.join(d, os.path.basename(vfs))
            was = Path(path).read_bytes()
            self.assertNotIn(b"deckNodes", was)
            line = np.array([[-10.0, 0.0], [10.0, 0.0]])
            self.assertEqual(navgraph.refill(path, {"f": [(line, np.array([5.0, 5.0]))]}), 0)
            self.assertEqual(Path(path).read_bytes(), was)
            self.assertEqual(navgraph.refill(path, {"f": [(line, np.array([7.0, 9.0]))]}), 1)
            got = json.loads(Path(path).read_text())
            sid = got["signals"][0]["j"]
            self.assertEqual(got["nodes"][sid], [0.0, 0.0, 8.0, 4.0])
            self.assertEqual(got["signals"][0]["app"][0][3], 8.0)
            self.assertEqual(sorted(v[2] for v in got["nodes"].values()), [1.0, 5.5, 8.0])

    def test_a_deck_without_a_height(self):
        xy = np.array([[0.0, 0.0], [10.0, 0.0]])
        self.assertAlmostEqual(navgraph._deck_z({"f": [(xy, np.array([5.0, 7.0]), 1.0)]}, "f", 5.0, 0.0), 6.0)
        self.assertIsNone(navgraph._deck_z({"f": [(xy, np.array([5.0, np.nan]), 1.0)]}, "f", 5.0, 0.0))

    def test_files_kept(self):
        kept = [n for n in range(1, 10) if earthd.nav_kept(f"x/navgraph_12_{n}.json", 9)]
        self.assertEqual(kept, list(range(10 - earthd.NAV_FILES_KEPT, 10)))
        self.assertTrue(earthd.nav_kept("x/navgraph_12_8.decks.json", 9))


if __name__ == "__main__":
    unittest.main()
