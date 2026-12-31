"""A tunnel network solved by one process of the server run is read by the others (roads.BridgeProfiles.share): the
same published results as solving it, and never one that was incomplete or made from anything else (bug 360)."""
import glob
import os
import shutil
import sys
import tempfile
import threading
import unittest
from unittest import mock

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import revisit  # noqa: E402
import roads  # noqa: E402
import test_subsea_tunnels as subsea  # noqa: E402  (the module: its tests are not run again here)

BOX = (-1300., -100., 1300., 100.)
STATE = ("sections", "heights", "ups", "caps", "lids", "mouths", "open", "_drowned", "_subsea", "_boxed", "last_resort",
         "approaches", "_pins", "piers", "trusses")


def plain(v):
    if isinstance(v, np.ndarray):
        return (v.dtype.str, v.shape, v.tobytes())
    if isinstance(v, dict):
        return sorted((repr(k), plain(x)) for k, x in v.items())
    if isinstance(v, (list, tuple)):
        return [type(v).__name__] + [plain(x) for x in v]
    return repr(sorted(v, key=repr)) if isinstance(v, (set, frozenset)) else repr(v)


class ChainShare(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir, True)
        p = mock.patch.object(roads, "CHAIN_SHARE_MIN", 2)
        p.start()
        self.addCleanup(p.stop)
        self.tp, self.f = subsea.SubseaProfileTest.setup_bay(subsea.SubseaProfileTest())
        self.solves = []

    def store(self, share=True, raw=None):
        """A process's own chain store, its solves counted."""
        raw = raw or self.tp.raw

        def setup(st):
            st.raw, st.water, st.wet = raw, self.tp.water, self.tp.wet
            st.share = (lambda: self.dir) if share else None
            solve = st._solve

            def counted(comp, *a, **k):
                self.solves.append(len(comp))
                return solve(comp, *a, **k)
            st._solve = counted
        return roads.ChainStore(roads.TunnelProfiles, lambda _key: self.f, raw, setup)

    def read(self, cs):
        """({region: its published state}, its parts as a tile takes them)."""
        FRAME = subsea.FRAME
        parts = roads.ChainView(cs, FRAME).parts([self.f], BOX)
        state = {}
        for region, st in cs.stores.items():
            state[region] = {n: plain(getattr(st, n)) for n in STATE}
            state[region]["done"] = plain({k: tuple(v) for k, v in st.done.items()})
        return state, plain([tuple(p) for p in parts])

    def test_read_as_solved(self):
        want = self.read(self.store(share=False))
        one = len(self.solves)
        self.assertGreater(one, 0)
        self.assertEqual(self.read(self.store()), want)
        self.assertEqual(len(self.solves), 2 * one)
        self.assertTrue(glob.glob(os.path.join(self.dir, "*.chain")), "not kept for the others")
        self.assertEqual(self.read(self.store()), want)
        self.assertEqual(len(self.solves), 2 * one, "solved again")
        self.assertEqual(glob.glob(os.path.join(self.dir, "*.lock")), [], "a claim left behind")

    def test_a_damaged_file_is_solved_again(self):
        want = self.read(self.store())
        n = len(self.solves)
        for p in glob.glob(os.path.join(self.dir, "*.chain")):
            with open(p, "r+b") as fh:
                fh.truncate(40)
        self.assertEqual(self.read(self.store()), want)
        self.assertGreater(len(self.solves), n)

    def test_an_incomplete_solve_is_not_shared(self):
        real = self.tp.raw

        def short(la, lo):
            revisit.fault(here=True)
            return real(la, lo)
        self.read(self.store(raw=short))
        self.assertEqual(glob.glob(os.path.join(self.dir, "*.chain")), [])

    def test_other_roads_are_another_chain(self):
        self.read(self.store())
        n, kept = len(self.solves), len(glob.glob(os.path.join(self.dir, "*.chain")))
        self.f = subsea.SubseaProfileTest.setup_bay(subsea.SubseaProfileTest(), reverse=True)[1]
        self.read(self.store())
        self.assertGreater(len(self.solves), n)
        self.assertGreater(len(glob.glob(os.path.join(self.dir, "*.chain"))), kept)

    def test_two_at_once_solve_it_once(self):
        stores, got = [self.store(), self.store()], [None, None]
        ts = [threading.Thread(target=lambda i=i: got.__setitem__(i, self.read(stores[i]))) for i in (0, 1)]
        [t.start() for t in ts]
        [t.join(120) for t in ts]
        self.assertEqual(got[0], got[1])
        n = len(self.solves)
        self.read(self.store(share=False))
        self.assertEqual(n, len(self.solves) - n, "both solved it")

    def test_a_failed_solve_gives_its_claim_back(self):
        cs = self.store()
        with mock.patch.object(roads, "_tie_beside", side_effect=RuntimeError("no")):
            try:
                self.read(cs)
            except RuntimeError:
                pass
        self.assertEqual(glob.glob(os.path.join(self.dir, "*.lock")), [])


if __name__ == "__main__":
    unittest.main()
