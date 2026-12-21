"""earthd.Server.request_unwanted: a requested block the mod has replaced by another request (follow.lua's discard, then
a new prepare_terrain), still queued, is dropped instead of built; every later request waited behind such blocks at
200 km/h (tools/routeprobe.py, I-81 2026-12-20)."""
import os
import sys
import time
import types
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import earthd  # noqa: E402
import pools as poolsmod  # noqa: E402


def blk(cx, cy):
    return types.SimpleNamespace(cx=cx, cy=cy)


def conn(block=(0.0, 0.0), pending=(512.0, 0.0), aid=1, focus=(600.0, 0.0), wanted=None):
    return types.SimpleNamespace(active=aid, focus=focus, block=blk(*block) if block else None,
                                 pending_block=blk(*pending) if pending else None, chain_wanted_at=wanted or {})


def server(*conns):
    return types.SimpleNamespace(connections=list(conns), abandoned=set(),
                                 layout=types.SimpleNamespace(block=1024))


class RequestUnwantedTest(unittest.TestCase):
    def test_a_replaced_request_is_unwanted(self):
        s = server(conn())
        self.assertTrue(earthd.Server.request_unwanted(s, 1, 256.0, 0.0))

    def test_the_block_in_use_and_the_pending_one_are_wanted(self):
        s = server(conn())
        self.assertFalse(earthd.Server.request_unwanted(s, 1, 0.0, 0.0))
        self.assertFalse(earthd.Server.request_unwanted(s, 1, 512.0, 0.0))

    def test_another_players_block_is_wanted(self):
        # (BeamMP: two players on one anchor; the second one's pending block)
        s = server(conn(), conn(block=(-512.0, 0.0), pending=(256.0, 0.0)))
        self.assertFalse(earthd.Server.request_unwanted(s, 1, 256.0, 0.0))

    def test_a_predicted_block_is_wanted(self):
        s = server(conn(wanted={(256.0, 0.0): time.monotonic()}))
        self.assertFalse(earthd.Server.request_unwanted(s, 1, 256.0, 0.0))
        s = server(conn(wanted={(256.0, 0.0): time.monotonic() - 60.0}))
        self.assertTrue(earthd.Server.request_unwanted(s, 1, 256.0, 0.0), "predicted long ago")

    def test_nobody_on_the_anchor_or_place_unknown(self):
        self.assertFalse(earthd.Server.request_unwanted(server(conn(aid=2)), 1, 256.0, 0.0))
        self.assertFalse(earthd.Server.request_unwanted(server(), 1, 256.0, 0.0))
        self.assertFalse(earthd.Server.request_unwanted(server(conn(focus=None)), 1, 256.0, 0.0))

    def test_switch_off(self):
        with mock.patch.object(earthd, "DROP_STALE_REQUESTS", False):
            self.assertFalse(earthd.Server.request_unwanted(server(conn()), 1, 256.0, 0.0))


class MakeHeightmapDropTest(unittest.TestCase):
    """make_heightmap drops a replaced request before any work (nothing written); an anchor's first block (progress)
    and the wanted ones go on."""

    def run_it(self, s, cx, progress=None, lane=earthd.LANE_REQUEST):
        anchor = types.SimpleNamespace(id=1)
        sentinel = RuntimeError("went on to build")
        s.anchor_q = mock.Mock(side_effect=sentinel)          # (the first step after the drop check)
        try:
            earthd.Server.make_heightmap(s, anchor, cx, 0.0, progress, lane)
        except poolsmod.Abandoned:
            return "dropped"
        except RuntimeError as e:
            self.assertIs(e, sentinel)
            return "built"

    def test_replaced_request_dropped(self):
        self.assertEqual(self.run_it(server(conn()), 256.0), "dropped")

    def test_pending_request_built(self):
        self.assertEqual(self.run_it(server(conn()), 512.0), "built")

    def test_first_block_built(self):
        self.assertEqual(self.run_it(server(conn()), 256.0, progress=lambda *a: None), "built")

    def test_switch_off_built(self):
        with mock.patch.object(earthd, "DROP_STALE_REQUESTS", False):
            self.assertEqual(self.run_it(server(conn()), 256.0), "built")


if __name__ == "__main__":
    unittest.main()
