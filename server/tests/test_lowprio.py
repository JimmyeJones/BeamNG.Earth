"""lowprio: on Windows what is far runs in the idle class, never while it holds what another process may wait for, one
far-tile process always in the server's class, one that gets no CPU lifted. A stand-in for the classes: any system."""
import os
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import lowprio  # noqa: E402
from lowprio import BELOW_NORMAL, IDLE  # noqa: E402


class Win:
    def __init__(self, cls=BELOW_NORMAL, lane=False):
        self.cls, self.free, self.freed, self.others = cls, lane, 0, {}

    def get(self, pid=None):
        return self.cls if pid is None else self.others.get(pid, 0)

    def set(self, cls, pid=None):
        if pid is None:
            self.cls = cls
        else:
            self.others[pid] = cls
        return True

    def lane_take(self):
        got, self.free = self.free, False
        return got

    def lane_free(self):
        self.free, self.freed = True, self.freed + 1


class Base(unittest.TestCase):
    def state(self, **kw):
        w = Win(**kw)
        p = mock.patch.object(lowprio, "_STATE", lowprio.State(w))
        p.start()
        self.addCleanup(p.stop)
        return w

    def in_job(self, w, body, **kw):
        """w's class at each step of body (a generator function) run as a low job."""
        seen = []

        @lowprio.job(**kw)
        def run():
            seen.append(w.cls)
            for _ in body():
                seen.append(w.cls)
        run()
        return seen


class Jobs(Base):
    def test_low_while_it_runs_and_back_after(self):
        w = self.state()
        self.assertEqual(self.in_job(w, lambda: iter(())), [IDLE])
        self.assertEqual(w.cls, BELOW_NORMAL)

    def test_back_after_an_error(self):
        w = self.state()

        def bad():
            raise ValueError
            yield
        with self.assertRaises(ValueError):
            self.in_job(w, bad)
        self.assertEqual(w.cls, BELOW_NORMAL)

    def test_one_far_process_keeps_its_class(self):
        w = self.state(lane=True)
        self.assertEqual(self.in_job(w, lambda: iter(()), lane=True), [BELOW_NORMAL])
        self.assertEqual((w.free, w.freed), (True, 1), "the lane given back")

    def test_only_when(self):
        w = self.state()
        seen = []

        @lowprio.job(when=lambda kw: kw.pop("low", False))
        def photo():
            seen.append(w.cls)
        photo()
        photo(low=True)
        self.assertEqual(seen, [BELOW_NORMAL, IDLE])
        with mock.patch.object(lowprio, "_STATE", None):        # (a block process: the keyword is taken out there too)
            photo(low=True)

    def test_a_photo_is_low_only_when_no_car_waits_for_its_block(self):
        import types

        import earthd
        import needfirst
        for need, low in ((needfirst.HELD, False), (needfirst.NEXT, True), (needfirst.UNWANTED, True)):
            sent = []

            def submit(_fn, *_a, **kw):
                sent.append(kw)
                raise RuntimeError("enough")
            s = types.SimpleNamespace(layout=types.SimpleNamespace(block=1024), base_name=lambda k, r: "p.png",
                                      imagery=types.SimpleNamespace(chain=[], leaf_on=False, season_mode="x"), tone=None,
                                      buildings=False, mapdata=None, out_dir=".", user_dir=".", vfs_dir="v", base_px=2048,
                                      block_fuel_pads=lambda *a: None, veg=None)
            with mock.patch.object(earthd.Server, "block_need", lambda *a: need), mock.patch.object(lowprio, "ON", True), \
                    mock.patch.object(earthd.Server, "_record_pack", lambda *a: None), \
                    mock.patch.object(earthd.Server, "_none_ok", lambda *a: True), \
                    mock.patch.object(earthd.bc7, "gpu_ok", lambda: False):
                earthd.Server._base_in(s, types.SimpleNamespace(id=3, lat=0.0, lon=0.0, zooms=[13]), 0.0, 0.0,
                                       types.SimpleNamespace(submit=submit), [], None, snow=None)
            self.assertEqual([kw.get("low", False) for kw in sent], [low])

    def test_a_server_at_another_class_is_left_alone(self):
        w = self.state(cls=0x20)
        self.assertEqual(self.in_job(w, lambda: iter(())), [0x20])
        self.assertEqual(w.cls, 0x20)

    def test_nothing_without_setup(self):
        with mock.patch.object(lowprio, "_STATE", None), mock.patch.object(lowprio, "ON", False):
            lowprio.setup()
            self.assertIsNone(lowprio._STATE)
            self.assertIsNone(lowprio.watch())
            with lowprio.held():
                pass

    def test_what_is_low(self):
        import blockworker
        for n in ("far_tile", "far_global_tile", "far_geometry", "far_geo", "skyline_tile", "veg_geo_many", "base_photo"):
            w = self.state()
            seen = []
            fn = getattr(blockworker, n)
            while hasattr(fn, "__wrapped__") and "lowprio" not in fn.__code__.co_filename:
                fn = fn.__wrapped__
            self.assertIn("lowprio", fn.__code__.co_filename, n)
        for n in ("build", "roads_geo", "plan_cell", "plan_first", "roads_tile", "navgraph", "terrain_patch"):
            fn = getattr(blockworker, n)
            while True:
                self.assertNotIn("lowprio", fn.__code__.co_filename, n)
                if not hasattr(fn, "__wrapped__"):
                    break
                fn = fn.__wrapped__


class Holds(Base):
    def test_up_from_before_a_lock_is_taken_until_it_is_released(self):
        import xproc
        w = self.state()
        real, at = xproc._take_, []
        with tempfile.TemporaryDirectory() as d, \
                mock.patch.object(xproc, "_take_", lambda *a: at.append(w.cls) or real(*a)):
            a, b = os.path.join(d, "a.lock"), os.path.join(d, "b.lock")

            def body():
                self.assertTrue(xproc.take(a))
                yield
                self.assertTrue(xproc.take(b))
                xproc.release(a)
                yield
                self.assertFalse(xproc.take(b))         # (not had: b still held)
                yield
                xproc.release(b)
                yield
                self.assertEqual(xproc.once(a, lambda: None, 1.0), (None, True))    # (the plans', the map cells' way)
                yield
                xproc.release(a)
                yield
            self.assertEqual(self.in_job(w, body), [IDLE, BELOW_NORMAL, BELOW_NORMAL, BELOW_NORMAL, IDLE,
                                                    BELOW_NORMAL, IDLE])
        self.assertEqual(set(at), {BELOW_NORMAL})

    def test_a_release_put_off_keeps_it_up(self):
        import xproc
        w = self.state()
        with tempfile.TemporaryDirectory() as d:
            a = os.path.join(d, "a.lock")

            def body():
                self.assertTrue(xproc.take(a))
                with mock.patch.object(xproc, "_remove", lambda *_a, **_k: False), \
                        mock.patch.object(xproc, "_WAKE", mock.Mock()):
                    xproc.release(a)
                yield
                end = time.monotonic() + 20.0
                while w.cls != IDLE and time.monotonic() < end:     # (the heartbeat thread may be at it too)
                    xproc._retry_pending()
                    time.sleep(0.01)
                yield
            self.assertEqual(self.in_job(w, body), [IDLE, BELOW_NORMAL, IDLE])

    def test_the_request_gate(self):
        import netfetch
        w = self.state()
        at = []

        class Slot:
            def release(self):
                at.append(("release", w.cls))

        class Gate:
            def blocked(self, _c):
                at.append(("bucket", w.cls))
                return 0.0

            def take(self, _c, _w):
                at.append(("bucket", w.cls))
                return "go", 0.0

            def slot(self):
                at.append(("slot", w.cls))
                return Slot()
        g = netfetch.SharedGate.__new__(netfetch.SharedGate)
        g._gate, g.clock, g.sleep = Gate(), lambda: 0.0, lambda s: None

        def body():
            fd, _ = g.acquire("demand", 1.0)
            yield
            g.release(fd)
            yield
        self.assertEqual(self.in_job(w, body), [IDLE, BELOW_NORMAL, IDLE])
        self.assertEqual({c for _n, c in at}, {BELOW_NORMAL})

    def test_the_elevation_mirror_and_paint_markers(self):
        import dem
        import paintlist
        w = self.state()
        with tempfile.TemporaryDirectory() as d:
            def body():
                with mock.patch.object(paintlist, "_marker_path", lambda k: os.path.join(d, k)):
                    m = paintlist._claim("k")
                    yield
                    self.assertIsNone(paintlist._claim("k"))    # (another's: the first one stays held)
                    paintlist._release(m)
                    yield
            self.assertEqual(self.in_job(w, body), [IDLE, BELOW_NORMAL, IDLE])
        import inspect
        src = inspect.getsource(dem)
        self.assertEqual(src.count("lowprio.hold("), 2)
        self.assertGreaterEqual(src.count("lowprio.unhold("), 4)

    def test_a_road_stage(self):
        import plancache
        w = self.state()
        pc = plancache.PlanCache.__new__(plancache.PlanCache)
        pc._stage_claim = lambda key, wait_s, hold: (None, key[1] == 1)
        pc._stage_release = lambda key: None

        def body():
            pc.stage_claim((14, 1, 2))
            yield
            pc.stage_claim((14, 5, 2))
            pc.stage_release((14, 1, 2))
            yield
        self.assertEqual(self.in_job(w, body), [IDLE, BELOW_NORMAL, IDLE])


class Lifted(Base):
    def test_only_one_that_gets_nothing_one_a_look(self):
        w, cpu = Win(), {1: 0.0, 2: 0.0, 3: 0.0, 4: 0.0}
        w.others = {1: IDLE, 2: IDLE, 3: IDLE, 4: BELOW_NORMAL}
        r = lowprio.Rescue(w, lambda: [1, 2, 3, 4], cpu.get)
        got = []
        for i in range(5):
            cpu[3] += 1.0                       # (3 works)
            got.append(r.look(3.0 * i))
        self.assertEqual(got[:2], [None, None])
        self.assertEqual(sorted(got[2:4]), [1, 2])
        self.assertIsNone(got[4])
        self.assertEqual(w.others[3], IDLE)

    def test_a_lifted_one_stays_up_until_its_job_ends(self):
        w = self.state()

        def body():
            w.cls = BELOW_NORMAL                # (the server's lift)
            with lowprio.held():
                yield
            yield
        self.assertEqual(self.in_job(w, body), [IDLE, BELOW_NORMAL, BELOW_NORMAL])
        self.assertEqual(self.in_job(w, lambda: iter(())), [IDLE], "the next job low again")


@unittest.skipUnless(sys.platform == "win32", "Windows's own classes")
class Real(unittest.TestCase):
    def test_a_process_of_its_own(self):
        code = ("import sys; sys.path.insert(0, %r); import lowprio as l; w = l._Win(); w.set(l.BELOW_NORMAL); l.setup()\n"
                "f = l.job()(lambda: w.get()); g = l.job(lane=True)(lambda: w.get())\n"
                "print(f(), g(), w.get())" % os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=100,
                             env={k: v for k, v in os.environ.items() if k != "BNGE_LOW_FAR"})
        self.assertEqual(out.stdout.split(), [str(IDLE), str(BELOW_NORMAL), str(BELOW_NORMAL)], out.stderr)


if __name__ == "__main__":
    unittest.main()
