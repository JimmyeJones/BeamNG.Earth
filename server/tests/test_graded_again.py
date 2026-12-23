"""Connection.graded_block: a graded block whose worker process dies is built again (its provisional stand-in stayed for
the session, 2026-12-23), a few times at most, never for a place left. The workers are real processes, killed hard."""
import asyncio
import multiprocessing
import os
import signal
import sys
import tempfile
import time
import types
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import earthd  # noqa: E402
import pools  # noqa: E402

KEY = (1, 0.0, 0.0)


def build(directory, deaths):
    """A worker's job: its process is killed (no crash report, nothing said) in the first `deaths` runs."""
    n = len(os.listdir(directory))
    open(os.path.join(directory, str(n)), "wb").close()
    if n < deaths:
        os.kill(os.getpid(), signal.SIGTERM if os.name == "nt" else signal.SIGKILL)     # (Windows: TerminateProcess)
        time.sleep(30)
    return {"ter": "graded.ter"}


class GradedAgainTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = tmp.name
        self.pool = pools.RespawningPool("block", 1, mp_context=multiprocessing.get_context("spawn"))
        self.addCleanup(self.pool.shutdown, wait=True)
        self.anchor = types.SimpleNamespace(id=1)
        self.sent, self.said, self.retired = [], [], []
        s = types.SimpleNamespace(anchors={1: self.anchor}, abandoned=set(), hm_sent=[], prov_info={},
                                  retire_terrain=lambda files: None)

        async def terrain(anchor, cx, cy):
            return await asyncio.get_running_loop().run_in_executor(
                None, lambda: self.pool.submit(build, self.dir, self.deaths).result(60))
        s.terrain = terrain
        self.s = s
        self.conn = types.SimpleNamespace(s=s, closing=False, refining=set(), send=self.sent.append,
                                          status=self.said.append, terrain_msg=lambda key, info: {"ter": info["ter"]},
                                          retire_provisional=lambda key, prov, info=None: self.retired.append(info))
        if hasattr(earthd.Connection, "graded_block"):
            self.conn.graded_block = earthd.Connection.graded_block.__get__(self.conn)

    def first(self, deaths):
        self.deaths = deaths
        asyncio.run(earthd.Connection.refine_first(self.conn, self.anchor, 0.0, 0.0, {"ter": "p.ter"}, 0.0))

    def runs(self):
        return len(os.listdir(self.dir))

    def test_the_first_block_comes_after_its_worker_died(self):
        self.first(1)
        self.assertEqual([m["ter"] for m in self.sent], ["graded.ter"])
        self.assertEqual((self.runs(), self.said, self.retired), (2, [], [{"ter": "graded.ter"}]))

    def test_a_follow_block_comes_after_its_worker_died(self):
        self.deaths = 1
        prov = self.s.prov_info[KEY] = {"ter": "p.ter"}

        async def go():
            job = asyncio.ensure_future(self.s.terrain(self.anchor, 0.0, 0.0))
            await earthd.Connection.refine_follow(self.conn, self.anchor, 0.0, 0.0, job, prov)
        asyncio.run(go())
        self.assertEqual([m["ter"] for m in self.sent], ["graded.ter"])
        self.assertEqual((self.runs(), self.s.prov_info), (2, {}))

    def test_a_block_that_kills_its_worker_every_time_is_given_up_on(self):
        with self.assertLogs("earthd", "WARNING") as got:
            self.first(99)
        self.assertEqual((self.sent, self.runs()), ([], 1 + len(earthd.GRADED_AGAIN_S)))
        self.assertEqual(sum("the provisional one stays" in m for m in got.output), 1)
        self.assertEqual(len(self.said), 1, "the player told")
        self.assertEqual(self.retired, [None], "its provisional files retired once")
        with mock.patch.object(earthd, "GRADED_AGAIN_S", ()), self.assertLogs("earthd", "ERROR"):
            self.first(99)
        self.assertEqual(len(self.said), 1, "... once a session")

    def test_nothing_for_a_place_left(self):
        for leave in (lambda: self.s.abandoned.add(1), self.s.anchors.clear):
            with self.subTest(leave=leave):
                self.s.anchors[1] = self.anchor
                self.s.abandoned.clear()
                before = self.runs()

                async def go():
                    asyncio.get_running_loop().call_later(0, leave)
                    await earthd.Connection.refine_first(self.conn, self.anchor, 0.0, 0.0, {"ter": "p.ter"}, 0.0)
                self.deaths = 99
                asyncio.run(go())
                self.assertEqual((self.sent, self.said), ([], []))
                self.assertLessEqual(self.runs() - before, 1)

    def test_another_failure_is_not_tried_again(self):
        calls = []

        async def terrain(*a):
            calls.append(a)
            raise ValueError("a bug")
        self.s.terrain = terrain
        with self.assertLogs("earthd", "ERROR"):
            self.first(0)
        self.assertEqual((len(calls), self.sent), (1, []))


if __name__ == "__main__":
    unittest.main()
