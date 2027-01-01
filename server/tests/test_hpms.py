"""hpms: US lane counts and limits joined where the map has none (no network)."""
import json
import os
import sys
import tempfile
import threading
import time
import types
import math
import unittest
from unittest import mock

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import hpms  # noqa: E402
import mapcells  # noqa: E402
import mapgeom as mg  # noqa: E402
import netfetch  # noqa: E402
import revisit  # noqa: E402

LAT, LON = 37.0, -79.88         # Rocky Mount VA
K = np.array([111320.0 * np.cos(np.radians(LAT)), 111320.0])


def ll(*xy):
    return np.array(xy, float) / K + [LON, LAT]


def row(line, lanes, facility=2, mph=None):
    return {"attributes": {"through_lanes": lanes, "facility_type": facility, "speed_limit": mph},
            "geometry": {"paths": [line.tolist()]}}


class Fetch:
    def __init__(self, rows, err=None):
        self.rows, self.err, self.urls = rows, err, []

    def get(self, url, **_k):
        self.urls.append(url)
        if self.err:
            raise self.err
        return types.SimpleNamespace(body=json.dumps({"features": self.rows}).encode())


def roads(lines, classes=None, oneway=(), attrs=None):
    n = len(lines)
    f = mg.build("roads", mg.text_column([f"r{i}" for i in range(n)]), [(mg.LINE, [[x]]) for x in lines])
    f.attrs = {"class": mg.text_column(classes or ["primary"] * n), "subclass": mg.text_column([""] * n),
               "src_record": mg.text_column([f"w{i + 1}@1" for i in range(n)]), **(attrs or {})}
    f.rules = {"oneway": mg.rule_table([(i, 1.0, None) for i in oneway], "float")} if oneway else {}
    return f


class HpmsTest(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.dir = d.name

    def src(self, rows, err=None):
        return hpms.Source(self.dir, Fetch(rows, err))

    def test_fills_what_the_map_leaves_out(self):
        street, east = ll((0, 0), (300, 0)), ll((0, 400), (300, 400))
        rows = [row(ll((-50, 4), (350, 4)), 4, mph=35), row(ll((-50, 404), (350, 404)), 4, mph=35),
                row(ll((150, -200), (150, 600)), 2, mph=25)]           # (a street across both)
        f = roads([street, east], attrs={"osm_lanes": np.array([np.nan, 2.0]), "osm_maxspeed": np.array([np.nan, 72.4])})
        self.assertTrue(hpms.apply(self.src(rows), f, {2: {"lanes": 2.0, "maxspeed": 72.4}}))
        self.assertEqual(f.attrs["osm_lanes"].tolist(), [4.0, 2.0])     # (the map's own count stays)
        self.assertAlmostEqual(f.attrs["osm_maxspeed"][0], 56.3, delta=0.1)
        self.assertEqual(f.attrs["osm_maxspeed"][1], 72.4)

    def test_a_guess_from_a_same_named_way_gives_way(self):
        f = roads([ll((0, 0), (300, 0))], attrs={"osm_lanes": np.array([2.0]), "lane_count": np.array([2.0])})
        self.assertTrue(hpms.apply(self.src([row(ll((-50, 0), (350, 0)), 4)]), f, {1: {"name": "Pell Avenue"}}))
        self.assertEqual((f.attrs["osm_lanes"][0], f.attrs["lane_count"][0]), (4.0, 4.0))

    def test_lanes_of_a_row(self):
        self.assertEqual(hpms.lanes_of(4, 2, True), 2)          # (half of a divided road)
        self.assertEqual(hpms.lanes_of(3, 1, True), 3)
        self.assertIsNone(hpms.lanes_of(3, 2, True))
        self.assertIsNone(hpms.lanes_of(3, 2, False))           # (which side has two?)
        self.assertIsNone(hpms.lanes_of(4, 1, False))
        self.assertEqual(hpms.lanes_of(4, 2, False), 4)

    def test_not_a_road_beside_or_across(self):
        rows = [row(ll((-50, 20), (350, 20)), 4), row(ll((150, -50), (150, 50)), 6)]
        f = roads([ll((0, 0), (300, 0))])
        self.assertTrue(hpms.apply(self.src(rows), f, {}))
        self.assertNotIn("osm_lanes", f.attrs)
        one = roads([ll((0, 0), (300, 0))], oneway=(0,))        # (a divided road's half finds the line 20 m off)
        self.assertTrue(hpms.apply(self.src(rows), one, {}))
        self.assertEqual(one.attrs["osm_lanes"].tolist(), [2.0])

    def test_small_streets_and_other_countries_are_not_asked(self):
        s = self.src([])
        self.assertTrue(hpms.apply(s, roads([ll((0, 0), (300, 0))], ["residential"]), {}))
        self.assertTrue(hpms.apply(s, roads([ll((0, 0), (300, 0)) + [85.0, 12.0]]), {}))
        self.assertEqual(s.fetcher.urls, [])

    def test_kept_on_disk_and_read_again_when_damaged(self):
        line = ll((0, 0), (300, 0))
        s = self.src([row(line, 4)])
        key = mapcells.cell_of(LAT, LON + 0.001, hpms.ZOOM)
        got = s.tile(key)
        again = self.src([])
        self.assertEqual(again.tile(key).val.tolist(), got.val.tolist())
        np.testing.assert_array_equal(again.tile(key).seg, got.seg)
        self.assertEqual(again.fetcher.urls, [])
        with open(s.path(key), "r+b") as h:
            h.truncate(30)
        self.assertEqual(len(self.src([row(line, 4)]).tile(key).seg), 1)

    def test_an_outage_costs_three_tries(self):
        s = self.src([], netfetch.FetchFailed("503"))
        f = lambda: roads([ll((0, 0), (300, 0))])
        self.assertEqual(s.identity(), hpms.VERSION)
        for _ in range(3):
            self.assertFalse(hpms.apply(s, f(), {}))            # (found down by the third: made again)
        for _ in range(3):
            with revisit.scope() as b:
                self.assertTrue(hpms.apply(s, f(), {}))         # (down: the map alone, whole under keys of its own)
            self.assertTrue(b.complete, "what is made of it is kept")
        self.assertNotEqual(s.identity(), hpms.VERSION)
        self.assertEqual(len(s.fetcher.urls), 3)
        other = self.src([])                                    # (another process: does not ask)
        self.assertTrue(other.down())
        with revisit.scope() as b:
            hpms.apply(other, roads([ll((0, 0), (300, 0))], ["service"]), {})
        self.assertIsNone(b.until)                              # (no road that needs it: kept for good)
        self.assertEqual(other.fetcher.urls, [])
        os.remove(os.path.join(s.root, hpms.DOWN_FILE))
        s._looked = -1e9
        out = s.identity()
        s.fetcher.err, s.fetcher.rows = None, [row(ll((-50, 0), (350, 0)), 4)]
        g = f()
        self.assertTrue(hpms.apply(s, g, {}))
        self.assertNotIn("osm_lanes", g.attrs, "one process's roads: all made alike, back or not")
        self.assertEqual((s.identity(), len(s.fetcher.urls)), (out, 3))
        new = self.src([row(ll((-50, 0), (350, 0)), 4)])        # (the next start)
        g = f()
        self.assertTrue(hpms.apply(new, g, {}))
        self.assertEqual(g.attrs["osm_lanes"].tolist(), [4.0])
        self.assertEqual(new.identity(), hpms.VERSION, "none of the outage's items is read")

    def test_one_run_settles_an_outage_once(self):
        with tempfile.TemporaryDirectory() as run:
            a, b, late = (self.src([]) for _ in range(3))
            a.session = b.session = late.session = run
            self.assertEqual(b.identity(), hpms.VERSION)
            a._say_down()
            out = a.identity()
            self.assertNotEqual(out, hpms.VERSION)
            open(os.path.join(a.root, "12_1_1.bin"), "wb").close()      # (a block that came between)
            b._out_looked = -1e9
            self.assertEqual(b.identity(), out)
            os.remove(os.path.join(a.root, hpms.DOWN_FILE))             # (the service is back)
            self.assertEqual(late.identity(), out, "a worker started later makes them alike")
            self.assertEqual(os.listdir(run), [hpms.OUT_FILE])
            self.assertEqual(self.src([]).identity(), hpms.VERSION, "another run")

    def test_an_outage_uses_the_blocks_on_the_disk(self):
        line = ll((-50, 0), (350, 0))
        self.assertTrue(hpms.apply(self.src([row(line, 4)]), roads([ll((0, 0), (300, 0))]), {}))
        s = self.src([], netfetch.FetchFailed("503"))
        s._say_down()
        g = roads([ll((0, 0), (300, 0))])
        with revisit.scope() as b:
            self.assertTrue(hpms.apply(s, g, {}))
        self.assertTrue(b.complete)
        self.assertEqual(g.attrs["osm_lanes"].tolist(), [4.0])
        bare = self.src([])
        bare.root = os.path.join(bare.root, "empty")
        bare._say_down()
        self.assertNotEqual(bare.identity(), s.identity(), "other blocks, other keys")

    def test_one_asks_after_an_outage(self):
        line = ll((-50, 0), (350, 0))
        go, err = threading.Event(), netfetch.FetchFailed("503")
        key = mapcells.cell_of(LAT, LON, hpms.ZOOM)
        several = [self.src([row(line, 4)], err) for _ in range(3)]     # (the server's processes)
        path = os.path.join(several[0].root, hpms.DOWN_FILE)

        def later(age):                                                 # (the file as old as that; all look again)
            t = time.time() - age
            os.utime(path, (t, t))
            for s in several:
                s._looked = -1e9

        def asked():
            for th in threading.enumerate():
                if th.name == "hpms-probe":
                    th.join(10)
            return sum(len(s.fetcher.urls) for s in several)
        several[0]._say_down()
        later(hpms.DOWN_S - 60)
        self.assertEqual([s.tile(key) for s in several], [None] * 3)
        self.assertEqual(asked(), 0, "left alone")
        later(hpms.DOWN_S + 1)
        self.assertEqual([s.tile(key) for s in several], [None] * 3, "nobody waits for the probe")
        self.assertEqual(asked(), 1, "one of them asks")
        for s in several:
            s._looked = -1e9
        self.assertTrue(all(s.down() for s in several))
        self.assertEqual([s.tile(key) for s in several] + [asked()], [None] * 3 + [1], "no answer: DOWN_S anew")
        for s in several:                                               # (it is back, slowly)
            s.fetcher.err = None
            get = s.fetcher.get
            s.fetcher.get = lambda url, get=get, **k: (go.wait(10), get(url))[1]
        later(hpms.DOWN_S + 1)
        t0 = time.monotonic()
        self.assertEqual([s.tile(key) for s in several], [None] * 3)
        self.assertLess(time.monotonic() - t0, 5.0)
        self.assertTrue(all(s.down() for s in several), "not back before it answered")
        go.set()
        self.assertEqual(asked(), 2)
        self.assertFalse(os.path.exists(path))
        for s in several:
            s._looked = -1e9
            self.assertFalse(s.down(), "back for all of them")
            self.assertIsNone(s.tile(key), "a process that found it out makes its roads alike to its end")
        self.assertEqual(asked(), 2)
        self.assertEqual(len(self.src([]).tile(key).seg), 1, "the next start reads the probe's block")

    def test_an_old_outage_is_forgotten(self):
        s = self.src([])
        s._say_down()
        t = time.time() - hpms.DOWN_OLD_S - 1
        os.utime(os.path.join(s.root, hpms.DOWN_FILE), (t, t))
        self.assertFalse(s.down())

    def test_a_slow_answer_is_not_waited_for(self):
        go, s = threading.Event(), self.src([row(ll((-50, 0), (350, 0)), 4)])
        get = s.fetcher.get
        s.fetcher.get = lambda url, **k: (go.wait(10), get(url))[1]
        f = roads([ll((0, 0), (300, 0))])
        with mock.patch.object(hpms.Source.tiles, "__defaults__", ("demand", 0.05)):
            self.assertFalse(hpms.apply(s, f, {}))              # (as the map has it, and not kept)
        self.assertNotIn("osm_lanes", f.attrs)
        go.set()
        s._pool.shutdown()
        s._pool = None
        self.assertTrue(hpms.apply(s, f, {}))
        self.assertEqual(f.attrs["osm_lanes"].tolist(), [4.0])
        self.assertEqual(len(s.fetcher.urls), 1)

    def first_contact(self, answer_s):
        """A source of a run of its own whose service answers after answer_s, asked once by a layer (WAIT_S 0.2)."""
        run = tempfile.TemporaryDirectory()
        self.addCleanup(run.cleanup)
        s = self.src([row(ll((0, 0), (200, 0)), 4)])
        s.session, real = run.name, s.fetcher.get

        def slow(url, **k):
            time.sleep(answer_s)
            return real(url, **k)
        s.fetcher.get = slow
        key = mapcells.cell_of(LAT, LON, hpms.ZOOM)
        t0 = time.monotonic()
        s.ready(key, wait=0.2)
        return s, key, time.monotonic() - t0

    def test_first_contact_in_time_is_used(self):
        s, key, _t = self.first_contact(0.0)
        self.assertEqual(s.identity(), hpms.VERSION)
        got, ok = s.tiles([key])
        self.assertTrue(ok and len(got[key].seg))

    def test_first_contact_late_settles_the_run_and_serves_the_next(self):
        s, key, took = self.first_contact(1.0)
        self.assertLess(took, 0.8)
        out = s.identity()
        self.assertNotEqual(out, hpms.VERSION)
        t0 = time.monotonic()
        for _ in range(3):                      # (a layer and its neighbours: none waits, none is a stand-in)
            self.assertEqual(s.tiles([key], wait=5.0), ({key: None}, True))
        self.assertLess(time.monotonic() - t0, 0.5)
        end = time.monotonic() + 10
        while not os.path.exists(s.path(key)) and time.monotonic() < end:
            time.sleep(0.02)
        self.assertEqual(s.tiles([key])[0], {key: None}, "one road, one width for the whole run")
        other = self.src([])
        other.session = s.session
        self.assertEqual((other.identity(), other.tiles([key])[0]), (out, {key: None}), "nor in another process")
        after = self.src([], ValueError("not asked"))
        self.assertEqual(after.identity(), hpms.VERSION)
        self.assertTrue(len(after.tiles([key])[0][key].seg), "the next run has it")

    def test_a_quick_refusal_starts_the_time_anew(self):
        s = self.src([], ValueError("busy"))
        key = mapcells.cell_of(LAT, LON, hpms.ZOOM)
        s.ready(key, wait=0.2)
        time.sleep(0.3)
        s.fetcher.err, s.fetcher.rows = None, [row(ll((0, 0), (200, 0)), 4)]
        s.ready(key, wait=0.2)
        self.assertEqual(s.identity(), hpms.VERSION)

    def test_a_service_that_answered_lately_is_not_given_up(self):
        a, _k, _t = self.first_contact(0.0)
        s, key, _t = self.first_contact(0.0)
        os.remove(s.path(key))
        with open(os.path.join(s.root, "12_1_1.bin"), "wb"):
            pass                                # (another process's block, just in)
        s._answered = False
        s._mem.clear()
        s.fetcher.get = lambda url, **k: time.sleep(1.0) or a.fetcher.get(url)
        s._asked = None
        s.ready(key, wait=0.1)
        self.assertEqual(s.identity(), hpms.VERSION)

    def test_offline_is_no_fault(self):
        s = self.src([], netfetch.Offline("offline"))
        for _ in range(5):
            self.assertTrue(hpms.apply(s, roads([ll((0, 0), (300, 0))]), {}))

    def test_an_error_answer_is_not_kept(self):
        s = self.src([])
        s.fetcher.get = lambda url, **k: types.SimpleNamespace(body=b'{"error": {"code": 500}}')
        key = mapcells.cell_of(LAT, LON, hpms.ZOOM)
        with self.assertRaises(ValueError):
            s.tile(key)
        self.assertFalse(os.path.exists(s.path(key)))

    def test_the_lane_tags_joined_later_win(self):
        f = roads([ll((0, 0), (300, 0)), ll((0, 400), (300, 400))])
        self.assertTrue(hpms.apply(self.src([row(ll((-50, y), (350, y)), 4) for y in (0, 400)]), f, {}))
        f.attrs["osm_lanes_forward"] = mg.text_column(["2", ""])
        hpms.yield_to(f, f.__dict__["_hpms_lanes"])
        self.assertTrue(np.isnan(f.attrs["osm_lanes"][0]))
        self.assertEqual(f.attrs["osm_lanes"][1], 4.0)

    def test_a_short_piece_between_junctions(self):
        rows = [row(ll((-50, 0), (350, 0)), 4), row(ll((5, -200), (5, 200)), 2)]
        f = roads([ll((0, 0), (10, 0))])
        self.assertTrue(hpms.apply(self.src(rows), f, {}))
        self.assertEqual(f.attrs["osm_lanes"].tolist(), [4.0])

    def test_off(self):
        s = self.src([row(ll((-50, 0), (350, 0)), 4)])
        with mock.patch.object(hpms, "ON", False):
            self.assertTrue(hpms.apply(s, roads([ll((0, 0), (300, 0))]), {}))
        self.assertEqual(s.fetcher.urls, [])

class NearRowsTest(unittest.TestCase):
    def test_the_rows_near_a_road_give_the_answer_all_of_them_give(self):
        """Rows.near only leaves out segments that cannot count: match says the same with every segment measured. Ties
        (a segment twice, with other values), long segments, blocks west, east and at high latitudes, points beside
        the grid's lines."""
        import random
        import numpy as np
        r = random.Random(79)
        answers = 0
        for la0, lo0 in ((33.76, -84.38), (0.0, 0.0), (61.2, -149.9), (21.3, -157.86), (-14.3, 170.7)):
            segs, vals = [], []
            for _ in range(400):
                x, y = lo0 + r.uniform(-.006, .006), la0 + r.uniform(-.006, .006)
                far = 0.2 if r.random() < .03 else 0.0015
                s = [x, y, x + r.uniform(-far, far), y + r.uniform(-far, far)]
                for _twice in range(r.choice((1, 1, 2))):
                    segs.append(s)
                    vals.append([r.choice((1, 2, 3, 4, 6)), r.choice((1, 2, 4)), r.choice((0, 25, 45, 55))])
            segs.append([lo0, la0, lo0, la0])       # (a point)
            vals.append([2, 1, 45])
            rows = hpms.Rows(np.array(segs, np.float64), np.array(vals, np.int64))
            whole = hpms.Rows(rows.seg, rows.val)
            whole.near = lambda *a: None
            self.assertIsNotNone(rows.near(lo0, la0, 1e-4, 1e-4))
            for n in range(500):
                s = segs[r.randrange(len(segs))]
                u = r.random()
                e, m = (s[2] - s[0]) * math.cos(math.radians(la0)), s[3] - s[1]
                ln = math.hypot(e, m) or 1.0
                px, py = s[0] + (s[2] - s[0]) * u + r.gauss(0, 1e-4), s[1] + (s[3] - s[1]) * u + r.gauss(0, 1e-4)
                if n % 5 == 0:
                    px, py = round(px, 3), round(py, 3)
                pts = [(px + r.gauss(0, 1e-5), py, e / ln, m / ln) for _ in range(3)]
                for oneway in (True, False):
                    want = hpms.match(pts, oneway, lambda *_: whole)
                    self.assertEqual(hpms.match(pts, oneway, lambda *_: rows), want)
                    answers += want != (None, None)
        self.assertGreater(answers, 500)


class AtOnceTest(unittest.TestCase):
    """matches: every road's samples of a block in one pass, match's answers to the bit."""

    def test_the_same_as_a_road_at_a_time(self):
        rng = np.random.default_rng(7)
        a = np.c_[rng.uniform(-80.0, -79.97, 900), rng.uniform(37.0, 37.03, 900)]
        seg = np.c_[a, a + rng.normal(0.0, 8e-4, (900, 2))]
        val = np.c_[rng.integers(1, 8, 900), rng.integers(1, 5, 900), rng.integers(3, 15, 900) * 5]
        seg = np.r_[seg, seg[:50]]                          # (equals: the first one counts)
        val = np.r_[val, val[50:100]]
        blocks = {0: hpms.Rows(seg, val), 1: hpms.Rows(seg[:20], val[:20]), 2: None, 3: hpms.Rows(np.zeros((0, 4)), np.zeros((0, 3)))}
        asked = []
        for _ in range(400):
            s, pts = seg[rng.integers(len(seg))], []
            for u in hpms.SAMPLES:
                p, d = s[:2] + (s[2:] - s[:2]) * u + rng.normal(0.0, 5e-5, 2), (s[2:] - s[:2]) * (0.8, 1.0)
                pts.append((*p.tolist(), *(d / np.sqrt((d * d).sum())).tolist()))
            asked.append((pts, bool(rng.integers(2))))

        def key(lon, lat):
            return 0 if lon > -79.997 else 1 + int(lat * 1e4) % 3
        want = [hpms.match(p, o, lambda lon, lat: blocks[key(lon, lat)]) for p, o in asked]
        self.assertEqual(hpms.matches(asked, lambda lon, lat: (key(lon, lat), blocks[key(lon, lat)])), want)
        self.assertGreater(sum(w[0] is not None for w in want), 100)


class SamplesTest(unittest.TestCase):
    """samples in plain floats: the arrays' answers to the bit."""

    def test_the_same_as_with_arrays(self):
        rng = np.random.default_rng(11)
        n = 0
        for _ in range(500):
            line = np.cumsum(np.r_[[[-84.38, 33.76]], rng.normal(0.0, 2e-4, (int(rng.integers(0, 9)), 2))], axis=0)
            if len(line) > 3:
                line[2] = line[1]                           # (a point twice: a segment of no length)
            want = []
            if len(line) >= 2:
                d = np.diff(line, axis=0) * hpms._metres(float(line[0, 1]))
                seg = np.sqrt((d * d).sum(1))
                cum = np.concatenate([[0.0], np.cumsum(seg)])
                for u in hpms.SAMPLES if cum[-1] >= hpms.MIN_LEN_M else ():
                    s = u * float(cum[-1])
                    j = min(max(int(np.searchsorted(cum, s)) - 1, 0), len(seg) - 1)
                    if seg[j] > 0:
                        p = line[j] + (line[j + 1] - line[j]) * ((s - cum[j]) / seg[j])
                        want.append((float(p[0]), float(p[1]), float(d[j, 0] / seg[j]), float(d[j, 1] / seg[j])))
            self.assertEqual(hpms.samples(line), want)
            n += len(want)
        self.assertGreater(n, 500)


if __name__ == "__main__":
    unittest.main()
