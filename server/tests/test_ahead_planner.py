"""Commit 2b (B of 163): AheadPlanner routes the warm (ahead) cells to the plan lane as their own jobs, nearest
first and capped, left out when already planned/claimed, dropped (cancelled) when they leave the warm list. No server:
a fake pool records the submit order and hands back futures. The demand-never-waits guarantee is SlotPool.submit_low's
(low jobs take a slot only when one is free of the demand jobs); here we check order, cap, skip, drop and refill."""
import os, sys, unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import earthd


class FakeFuture:
    def __init__(self):
        self._cancelled = False
        self._done = False

    def cancel(self):
        self._cancelled = True
        self._done = True
        return True

    def done(self):
        return self._done

    def finish(self):       # test helper: completed normally (not cancelled)
        self._done = True


class Pool:
    """Stands in for SlotPool.submit_low: records the cells in submit order, hands back a future per cell, and tracks
    which have 'finished' (so planned() reports them planned, as a real grader would once plan_cell made the cell)."""
    def __init__(self):
        self.order = []
        self.futs = {}
        self._done = set()

    def submit(self, cell):
        f = FakeFuture()
        self.order.append(cell)
        self.futs[cell] = f
        return f

    def finish(self, cell):
        self.futs[cell].finish()
        self._done.add(cell)

    def planned(self, cell):
        return cell in self._done


C1, C2, C3, C4, C5 = (14, 1, 1), (14, 1, 2), (14, 1, 3), (14, 1, 4), (14, 1, 5)


class AheadPlannerTest(unittest.TestCase):
    def test_nearest_first_up_to_cap(self):
        p = Pool()
        ap = earthd.AheadPlanner(submit=p.submit, cap=3, planned=p.planned)
        ap.update([C1, C2, C3, C4, C5])
        self.assertEqual(p.order, [C1, C2, C3])     # only cap, and the nearest first
        self.assertEqual(set(ap._inflight), {C1, C2, C3})

    def test_already_planned_or_claimed_left_out(self):
        p = Pool()
        p._done.add(C2)                             # C2 already planned/claimed
        ap = earthd.AheadPlanner(submit=p.submit, cap=3, planned=p.planned)
        ap.update([C1, C2, C3, C4])
        self.assertEqual(p.order, [C1, C3, C4])     # C2 skipped, next-nearest fills its place

    def test_dropped_when_it_leaves_the_warm_list(self):
        p = Pool()
        ap = earthd.AheadPlanner(submit=p.submit, cap=3, planned=p.planned)
        ap.update([C1, C2, C3])
        ap.update([C2, C3])                         # C1 left the list
        self.assertTrue(p.futs[C1]._cancelled)
        self.assertNotIn(C1, ap._inflight)

    def test_refills_from_nearest_as_jobs_finish_and_does_not_resubmit(self):
        p = Pool()
        ap = earthd.AheadPlanner(submit=p.submit, cap=2, planned=p.planned)
        ap.update([C1, C2, C3])
        self.assertEqual(p.order, [C1, C2])         # cap 2
        p.finish(C1)                                # C1 planned now
        ap.update([C1, C2, C3])                     # C1 reaped (done+planned, not resubmitted); C3 fills the slot
        self.assertEqual(p.order, [C1, C2, C3])
        self.assertEqual(set(ap._inflight), {C2, C3})

    def test_never_exceeds_cap_across_poses(self):
        p = Pool()
        ap = earthd.AheadPlanner(submit=p.submit, cap=2, planned=p.planned)
        for _ in range(5):
            ap.update([C1, C2, C3, C4, C5])
            self.assertLessEqual(len(ap._inflight), 2)

    def test_submit_returning_none_is_not_tracked(self):
        ap = earthd.AheadPlanner(submit=lambda c: None, cap=3, planned=lambda c: False)
        ap.update([C1, C2])
        self.assertEqual(ap._inflight, {})

    def test_drop_all_cancels_everything(self):
        p = Pool()
        ap = earthd.AheadPlanner(submit=p.submit, cap=3, planned=p.planned)
        ap.update([C1, C2, C3])
        ap.drop_all()
        self.assertEqual(ap._inflight, {})
        self.assertTrue(all(f._cancelled for f in p.futs.values()))


if __name__ == "__main__":
    unittest.main()
