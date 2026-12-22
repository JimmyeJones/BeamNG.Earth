"""A fast player's chain of predicted blocks (earthd.predict_chain): the next requests in order, each one predict_request
from the last, along the path; none standing; no repeats."""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import earthd  # noqa: E402


class PrefetchChainTest(unittest.TestCase):
    def test_chain(self):
        rule = earthd.FOLLOW_RULES[1024.0]                 # the 1 km block (by its width in metres)
        v = 223.0                                   # 500 mph, west
        first = earthd.predict_request(0.0, 0.0, -v, 0.0, 0.0, 0.0, rule)
        chain = earthd.predict_chain(0.0, 0.0, -v, 0.0, 0.0, 0.0, rule, 4)
        self.assertGreaterEqual(len(chain), 3, chain)
        self.assertEqual(chain[0], first, "the first: the mod's next request")
        xs = [c[0] for c in chain]
        self.assertEqual(xs, sorted(xs, reverse=True), "westward, in order")
        self.assertEqual(len(set(chain)), len(chain), "no repeats")
        self.assertTrue(all(abs(c[1]) < 1e-6 for c in chain), "on the path")
        self.assertEqual(earthd.predict_chain(0.0, 0.0, 0.0, 0.0, 0.0, 0.0, rule, 4), [], "standing: none")


    def test_along_the_route(self):
        """On the GPS route the chain follows it round a corner (predict_route_chain); off it, or heading the other
        way, none (the straight chain then)."""
        import numpy as np
        rule = earthd.FOLLOW_RULES[1024.0]
        v = 67.0                                    # 150 mph, east, then the route turns north at x = 600
        route = np.array([[-200.0, 0.0], [600.0, 0.0], [600.0, 2500.0]])
        chain = earthd.predict_route_chain(route, 0.0, 0.0, v, 0.0, 0.0, 0.0, rule, 5)
        self.assertGreaterEqual(len(chain), 3, chain)
        self.assertEqual(chain[0], earthd.predict_request(0.0, 0.0, v, 0.0, 0.0, 0.0, rule), "the first as before")
        self.assertGreater(max(c[1] for c in chain), 500.0, "round the corner, north")
        self.assertEqual(len(set(chain)), len(chain), "no repeats")
        straight = earthd.predict_chain(0.0, 0.0, v, 0.0, 0.0, 0.0, rule, 5)
        self.assertTrue(all(abs(c[1]) < 1e-6 for c in straight), "the straight chain stays east")
        self.assertIsNone(earthd.predict_route_chain(route, 0.0, 300.0, v, 0.0, 0.0, 0.0, rule, 5), "off it")
        self.assertIsNone(earthd.predict_route_chain(route, 0.0, 0.0, -v, 0.0, 0.0, 0.0, rule, 5), "the other way")
        self.assertIsNone(earthd.predict_route_chain(None, 0.0, 0.0, v, 0.0, 0.0, 0.0, rule, 5), "no route")


    def test_route_build_ahead(self):
        """Below the fast chain's speed on the GPS route, with the live world idle: the blocks along the route ahead
        (ROUTE_BUILD_N past the next) round a corner; none while anything is in flight, off the route, too slow or
        fast (the kernel's fast chain then)."""
        import types
        import numpy as np
        rule = earthd.FOLLOW_RULES[1024.0]
        busy = [False]
        layout = types.SimpleNamespace(block_at=lambda cx, cy: types.SimpleNamespace(cx=cx, cy=cy))
        s = types.SimpleNamespace(follow=rule, layout=layout, live_busy=lambda: busy[0])
        route = np.array([[-200.0, 0.0], [150.0, 0.0], [150.0, 4000.0]])    # 45 mph east, north at x = 150

        def conn(v=20.0, at=(0.0, 0.0), predicted=None):
            c = types.SimpleNamespace(s=s, active=1, following=True, vel=(v, 0.0), focus=at, predicted_chain=[],
                                      predicted_block=predicted, predicted_at={}, pending_block=None,
                                      block=types.SimpleNamespace(cx=0.0, cy=0.0))
            c.route_xy = lambda aid: route
            return c
        c = conn()
        self.assertTrue(earthd.Connection.route_build_ahead(c, 1))
        got = [(b.cx, b.cy) for b in c.predicted_chain]
        self.assertEqual(len(got), earthd.ROUTE_BUILD_N + 1, got)
        self.assertEqual(len(set(got)), len(got), "no repeats")
        self.assertGreater(max(y for _, y in got), 200.0, "round the corner, north")
        self.assertEqual(set(c.predicted_at), set(got), "where each is asked (ready_will_do)")
        c = conn(predicted=types.SimpleNamespace(cx=1024.0, cy=0.0))
        self.assertTrue(earthd.Connection.route_build_ahead(c, 1))
        self.assertEqual(len(c.predicted_chain), earthd.ROUTE_BUILD_N, "the next block the route's, then N more")
        busy[0] = True
        c = conn()
        self.assertFalse(earthd.Connection.route_build_ahead(c, 1), "anything in flight: no route blocks")
        self.assertEqual(c.predicted_chain, [])
        busy[0] = False
        self.assertFalse(earthd.Connection.route_build_ahead(conn(at=(0.0, 300.0)), 1), "off the route")
        self.assertFalse(earthd.Connection.route_build_ahead(conn(v=1.0), 1), "standing")
        self.assertFalse(earthd.Connection.route_build_ahead(conn(v=earthd.FAST_BASE_V + 1), 1), "fast: the kernel's chain")
        c = conn()
        c.route_xy = lambda aid: None
        self.assertFalse(earthd.Connection.route_build_ahead(c, 1), "no route")
        c = conn()
        c.active = 2
        self.assertFalse(earthd.Connection.route_build_ahead(c, 1), "another anchor's pose")


if __name__ == "__main__":
    unittest.main()
