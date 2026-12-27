"""BNGE_HPMS_ONE_FOLDER (bug 163/175, default on; off = as before the fix). Two parts, needed together:

  * plancache._folder_versions: one server run keeps ONE working plan folder even when the lane service (hpms) is
    found down mid-run, so a cell is planned once instead of once per hpms identity. The folder's claim lock, the
    road-stage claim and the stored files are all under PlanCache.dir, so sharing the folder makes the single-flight
    one. Every KEPT key still reads the full versions (hpms.identity() unchanged), so a complete plan is kept apart by
    whether its lanes were the live service's or an outage's.
  * hpms._absent / _absent_after_fetch (applied unconditionally, NOT behind the switch): once the run has settled the
    outage, a block not in the frozen _have is absent for every process (gap a), also one just fetched; and a process
    looks afresh right after a fetch (gap b). This freezes the run's block answer uniform whether or not a run merges
    its plan folder, which is why merging (the switch) keeps no plan a process could not itself have made -- so the
    switch changes no kept byte (test_env_keys NO_OUTPUT). Gated a+b would make on and off keep different bytes under
    one key, so the gate is gone.

The makes are counted through the real claim/store path (xproc.once): on old code, without _folder_versions, the two
identities still take two folders and the cell is made twice -- the test fails there by what it does, not for a
missing symbol. No network: a fake fetcher that never answers drives the outage."""
import collections
import os
import sys
import tempfile
import time
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import hpms  # noqa: E402
import plancache  # noqa: E402

CELL = (14, 4712, 6372)                 # a plan cell key (z, x, y)
BK = collections.namedtuple("BK", "z x y")
BK1 = BK(12, 1, 1)                      # a block fetched + written before the outage settled: in _have
BK2 = BK(12, 1, 2)                      # a block that never made it onto the disk before the snapshot: not in _have


class _Fetch:
    def get(self, url, **_k):
        raise RuntimeError("the lane service does not answer in this test")


class OneFolderTest(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.tmp = d.name
        self.cache = os.path.join(self.tmp, "cache")        # the blocks' cache, shared by the run's processes
        self.run = os.path.join(self.tmp, "run")            # the run's session folder (OUT_FILE)
        os.makedirs(self.run)
        self.plans_root = os.path.join(self.tmp, "plans", "run1")
        # The two hpms identities a run reads: live, then an outage's, from the real Source (a throwaway dir, so the
        # down marker does not touch the cache the gap tests use).
        s = hpms.Source(os.path.join(self.tmp, "ident"), _Fetch())
        self.up = s.identity()
        self.assertEqual(self.up, hpms.VERSION, "live: the steady identity")
        s._say_down()
        s._looked = -1e9                # (another process wrote the down marker; look again past LOOK_S)
        self.assertTrue(s.outage(), "the fetcher's failure settles the outage")
        self.out = s.identity()
        self.assertIsInstance(self.out, list, "an outage's identity is [VERSION, 'out', crc]")
        self.assertNotEqual(self.up, self.out)

    # ---- helpers ----
    @staticmethod
    def _on():
        return mock.patch.dict(os.environ, {"BNGE_HPMS_ONE_FOLDER": "on"})

    @staticmethod
    def _off():
        return mock.patch.dict(os.environ, {"BNGE_HPMS_ONE_FOLDER": "off"})

    def _pc(self, hpms_id):
        """A run process's PlanCache, from map-data versions that differ only in the hpms identity it read."""
        return plancache.PlanCache(self.plans_root, "w1s0",
                                   versions={"pipeline": 1, "lanes": "l1", "hpms": hpms_id})

    def _claim_make(self, pc, n):
        """Claim the cell through the real path; if this process plans it (got is None), count the make, store, release."""
        got, mine = pc.claim(CELL)
        if got is None:
            n[0] += 1
            pc.store(CELL, [], [], [], [])
            pc.release(CELL)
        return got, mine

    def _src(self):
        return hpms.Source(self.cache, _Fetch(), session=self.run)

    def _block_on_disk(self, bk):
        root = os.path.join(self.cache, "hpms", str(hpms.YEAR))
        os.makedirs(root, exist_ok=True)
        open(os.path.join(root, f"{bk.z}_{bk.x}_{bk.y}.bin"), "wb").close()

    def _settle(self, src):
        src._say_down()
        src._looked = -1e9
        self.assertTrue(src.outage(), "the outage settles for this process and writes OUT_FILE for the run")

    # ---- the makes, through the real claim/store path ----
    def test_off_plans_the_cell_twice(self):
        """Switch off (= before the fix): the process anchored live and the one anchored in the outage take different
        plan folders, so different claim locks -> the cell is planned twice. This is bug 163/175."""
        with self._off():
            n = [0]
            self._claim_make(self._pc(self.up), n)
            self._claim_make(self._pc(self.out), n)
            self.assertEqual(n[0], 2, "two folders -> two makes")

    def test_on_plans_the_cell_once(self):
        """Switch on: both processes share one plan folder, so one claim lock -> the cell is planned once; the second
        process reads the first's plan. Fails on old code by what it does: there the folders differ and it is made
        twice (not because a symbol is missing)."""
        with self._on():
            n = [0]
            self._claim_make(self._pc(self.up), n)
            got2, mine2 = self._claim_make(self._pc(self.out), n)
            self.assertEqual(n[0], 1, "one folder -> one make")
            self.assertIsNotNone(got2, "the second process reads the first's plan rather than remaking it")
            self.assertFalse(mine2)

    def test_default_is_on(self):
        """Unset (no start sets it): the folder fold is on -- a fix nobody switches on fixes nothing. The switch lives
        only in plancache now; hpms applies a+b unconditionally and reads no switch."""
        clean = {k: v for k, v in os.environ.items() if k != "BNGE_HPMS_ONE_FOLDER"}
        with mock.patch.dict(os.environ, clean, clear=True):
            self.assertTrue(plancache._one_folder_on(), "default on")
            self.assertFalse(hasattr(hpms, "_one_folder"), "the switch does not live in hpms")
            self.assertEqual(self._pc(self.out).dir, self._pc(self.up).dir, "unset -> one folder")

    # ---- the kept keys are the switch's blind spot (NO_OUTPUT) ----
    def test_the_switch_never_changes_a_kept_key(self):
        """The merge is of the WORKING folder only. The kept key reads the full versions, so it is byte-identical on
        and off and still keeps hpms (live and outage kept apart); only the working folder folds, and off it is the
        kept key itself, as before the fix."""
        vo = {"pipeline": 1, "lanes": "l1", "hpms": self.out}
        vu = {"pipeline": 1, "lanes": "l1", "hpms": self.up}
        with self._on():
            key_on = plancache.versions_tag(vo)
            fold_on = plancache.versions_tag(plancache._folder_versions(vo))
        with self._off():
            key_off = plancache.versions_tag(vo)
            fold_off = plancache.versions_tag(plancache._folder_versions(vo))
        self.assertEqual(key_on, key_off, "the kept key is byte-identical on and off")
        self.assertNotEqual(key_on, plancache.versions_tag(vu), "and keeps hpms: live and outage kept apart")
        self.assertNotEqual(fold_on, fold_off, "only the working folder changes")
        self.assertEqual(fold_off, key_off, "off: the working folder is the kept key, as before the fix")

    def test_fold_only_touches_the_outage_identity(self):
        """On: a live (int) or off (False) hpms identity is already steady and is returned unchanged; only the outage
        list folds, and only its hpms key changes."""
        with self._on():
            for h in (self.up, False):
                v = {"pipeline": 1, "lanes": "l1", "hpms": h}
                self.assertEqual(plancache._folder_versions(v), v)
            vo = {"pipeline": 1, "lanes": "l1", "hpms": self.out}
            self.assertEqual(plancache._folder_versions(vo), {"pipeline": 1, "lanes": "l1", "hpms": hpms.VERSION})

    # ---- the run's block answer is frozen uniform (gaps a, b) ----
    def test_a_through_road_has_one_answer_at_the_shared_edge(self):
        """A road crossing two cells, one planned before the outage settled and one after: both see the same answer
        for the road's block (in _have -> present -> same lanes -> same width at the shared edge), because the run's
        block answer is frozen uniform. Width itself is graded elsewhere; this block answer is its only input across
        the seam (regardless of the switch)."""
        self._block_on_disk(BK1)
        before = self._src()
        self._settle(before)                        # the cell planned before settle: settles _have = {BK1}
        after = self._src()
        self.assertTrue(after.outage(), "the neighbour's process adopts the run's settled outage (OUT_FILE)")
        self.assertEqual(before._absent(BK1), after._absent(BK1), "one answer at the shared edge")
        self.assertFalse(before._absent(BK1), "the shared block is present for both -> no lane-width step")

    def test_an_in_flight_block_is_absent_for_every_process(self):
        """Gap a: once settled, a block not in the frozen _have is absent for every process -- the one that settled,
        one that joins later, and one that fetches it after the snapshot. Applied unconditionally: the block stays
        absent with the switch on AND off (this is what lets the folder merge be NO_OUTPUT)."""
        self._block_on_disk(BK1)
        a = self._src()
        self._settle(a)
        self.assertIn(f"{BK1.z}_{BK1.x}_{BK1.y}.bin", a._have)
        b = self._src()
        self.assertTrue(b.outage(), "b adopts the run's settled outage")
        for src in (a, b):
            self.assertFalse(src._absent(BK1), "a block in _have is present for every process")
            self.assertTrue(src._absent(BK2), "a block not in _have is absent for every process (gap a)")
        # even a block written to the disk after the snapshot (fetched late) stays out of this run's answer
        self._block_on_disk(BK2)
        self.assertTrue(a._absent(BK2), "a late .bin does not re-enter the run's answer")
        # a+b are not behind the switch: the block stays absent whether it is on or off
        with self._on():
            self.assertTrue(a._absent(BK2), "absent with the switch on")
        with self._off():
            self.assertTrue(a._absent(BK2), "absent with the switch off too (a+b are unconditional)")

    def test_look_afresh_after_a_fetch_closes_the_window(self):
        """Gap b (unconditional): hpms looks at the run's marker at most every LOOK_S. A process inside that window has
        not yet seen an outage the run settled elsewhere, so a plain check would let it use a block the run does not
        have; the fresh look right after a fetch settles it and drops the block."""
        self._block_on_disk(BK1)
        a = self._src()
        self._settle(a)                             # a settles the run's outage and writes OUT_FILE
        c = self._src()
        now = time.monotonic()
        c._out_looked = c._looked = now             # just looked: throttled, has not noticed the outage
        c._down_until = 0.0
        self.assertFalse(c.outage(), "throttled: c has not yet seen the run's outage")
        self.assertFalse(c._absent(BK2), "so a plain check lets c use a block the run does not have")
        self.assertTrue(c._absent_after_fetch(BK2), "a fresh look after the fetch settles c and drops it (gap b)")

    # ---- completeness is per file, so a shared folder remakes a short cell exactly once ----
    def test_a_short_cell_is_remade_once_then_kept(self):
        """A cell planned short (a block missing before settle) is remade on a late retry -- once -- and once stored
        complete is read, not remade again. Sharing the folder neither doubles nor skips the remake: completeness is
        marked per file (.short / .complete), not by the folder."""
        with self._on():
            a = self._pc(self.out)
            self.assertEqual(a.claim(CELL), (None, True))
            a.store(CELL, [], [], [], [])               # short (persist off)
            a.release(CELL)
            self.assertTrue(self._pc(self.out).is_short(CELL), "read short by the run's other processes")

            retry = self._pc(self.out)
            retry.fresh = True                          # a late retry (blockworker.late_plan) does not read short plans
            got, mine = retry.claim(CELL)
            self.assertEqual((got, mine), (None, True), "the short cell is remade")
            retry.store(CELL, [], [], [], [], persist=True)     # now complete, kept
            retry.release(CELL)

            fresh_view = self._pc(self.out)
            self.assertFalse(fresh_view.is_short(CELL))
            self.assertTrue(fresh_view.known_complete(CELL))

            again = self._pc(self.out)
            again.fresh = True
            got2, mine2 = again.claim(CELL)
            self.assertIsNotNone(got2, "the complete plan is read, not remade again")
            self.assertFalse(mine2)


if __name__ == "__main__":
    unittest.main()
