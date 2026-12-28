"""163 far-work hold (BNGE_FAR_HOLD): while a player waits for near work on a server short of cores, the far-tile pool
is held to FAR_HOLD_N jobs at once (held_far_limit), so the near plans and blocks the player needs get the cores.
Scheduling only; a running far job finishes; far never drops below one (DynGate). No server: fake connections, fake
block pools (inflight) and fake cpu sets drive the real Server.near_waiting / far_cores; held_far_limit is pure; and
DynGate is exercised with threads for the never-zero and hold-new-starts guarantees."""
import os, sys, threading, unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import earthd


class FakeConn:
    def __init__(self, wait_now=-1):
        self.wait_now = wait_now


class FakePool:
    def __init__(self, inflight=0, low=0):
        self.inflight = inflight        # all jobs in flight
        self._low_active = low          # of those, low-priority (ahead/warm) jobs running


class FakeS:
    # the real Server methods, run on a light stand-in (only the attributes they read)
    player_waits = earthd.Server.player_waits
    near_waiting = earthd.Server.near_waiting
    far_cores = earthd.Server.far_cores
    far_limit = earthd.Server.far_limit

    def __init__(self, conns=(), pools=(), wait_cpus=None, lent_cpus=None, server_cpus=None,
                 far_max=10, far_drive=3, boost_on=False):
        self.connections = list(conns)
        # each lane is [pool, ...]; pools[0] is LANE_REQUEST (demand), pools[1] is LANE_PREFETCH (warm/ahead)
        self.block_pools = [[p] for p in pools]
        self.wait_cpus, self.lent_cpus, self.server_cpus = wait_cpus, lent_cpus, server_cpus
        self.far_max, self.far_drive, self.boost_on = far_max, far_drive, boost_on


class HeldFarLimit(unittest.TestCase):
    def test_off_is_always_the_base(self):
        for cores in (1, 4, 64):
            self.assertEqual(earthd.held_far_limit(10, True, cores, on=False, hold_n=2, hold_cores=8), 10)

    def test_no_one_waiting_is_the_base(self):
        self.assertEqual(earthd.held_far_limit(10, False, 4, on=True, hold_n=2, hold_cores=8), 10)

    def test_free_cores_do_not_hold(self):
        # cores above the threshold: a PC with room gets its far field as today (req 4)
        self.assertEqual(earthd.held_far_limit(10, True, 9, on=True, hold_n=2, hold_cores=8), 10)

    def test_waiting_and_scarce_holds_to_n(self):
        self.assertEqual(earthd.held_far_limit(10, True, 4, on=True, hold_n=2, hold_cores=8), 2)
        self.assertEqual(earthd.held_far_limit(10, True, 8, on=True, hold_n=2, hold_cores=8), 2)   # boundary <=

    def test_hold_only_lowers_never_raises(self):
        self.assertEqual(earthd.held_far_limit(2, True, 4, on=True, hold_n=5, hold_cores=8), 2)    # min(5, 2)

    def test_never_below_one(self):
        self.assertEqual(earthd.held_far_limit(1, True, 4, on=True, hold_n=2, hold_cores=8), 1)
        self.assertEqual(earthd.held_far_limit(10, True, 4, on=True, hold_n=0, hold_cores=8), 1)   # misconfig guarded


class NearWaiting(unittest.TestCase):
    def test_quiet_is_false(self):
        self.assertFalse(FakeS(conns=[FakeConn(-1)], pools=[FakePool(0)]).near_waiting())

    def test_a_player_behind_waits(self):
        self.assertTrue(FakeS(conns=[FakeConn(0)]).near_waiting())
        self.assertTrue(FakeS(conns=[FakeConn(3)]).near_waiting())

    def test_a_demand_block_in_the_request_lane_waits(self):
        # a non-low job in flight in LANE_REQUEST (pools[0]) -- the player needs it now
        self.assertTrue(FakeS(conns=[FakeConn(-1)], pools=[FakePool(3)]).near_waiting())

    def test_prefetch_lane_alone_does_not_wait(self):
        # work only in LANE_PREFETCH (pools[1]); the request lane is idle -> not a near wait (a steady drive's warm work)
        self.assertFalse(FakeS(conns=[FakeConn(-1)], pools=[FakePool(0), FakePool(5)]).near_waiting())

    def test_low_only_in_request_lane_does_not_wait(self):
        # a single shared block pool whose only in-flight work is 2b's ahead jobs (submit_low): demand = 3 - 3 = 0
        self.assertFalse(FakeS(conns=[FakeConn(-1)], pools=[FakePool(3, low=3)]).near_waiting())

    def test_mixed_request_lane_waits_on_the_demand_part(self):
        # 3 in flight, 1 of them low ahead work -> 2 demand jobs remain -> near wait
        self.assertTrue(FakeS(conns=[FakeConn(-1)], pools=[FakePool(3, low=1)]).near_waiting())

    def test_two_players_any_waiting(self):
        self.assertTrue(FakeS(conns=[FakeConn(-1), FakeConn(1)]).near_waiting())

    def test_no_connections_no_pools(self):
        self.assertFalse(FakeS().near_waiting())


class FarCores(unittest.TestCase):
    def test_wait_cpus_first(self):
        self.assertEqual(FakeS(wait_cpus={0, 1, 2, 3}, lent_cpus={0, 1}, server_cpus={0}).far_cores(), 4)

    def test_lent_then_server(self):
        self.assertEqual(FakeS(lent_cpus={0, 1}).far_cores(), 2)
        self.assertEqual(FakeS(server_cpus={0, 1, 2, 3, 4, 5}).far_cores(), 6)

    def test_empty_sets_fall_through_to_machine(self):
        self.assertEqual(FakeS(wait_cpus=set(), server_cpus=set()).far_cores(), earthd.server_threads())

    def test_unpinned_is_machine_threads(self):
        self.assertEqual(FakeS().far_cores(), earthd.server_threads())


class DynGateGuarantees(unittest.TestCase):
    def test_allows_one_even_when_limit_is_zero(self):
        # req 2: far work keeps at least one job running, whatever the limit says
        g = earthd.DynGate(lambda: 0)
        got = threading.Event()

        def worker():
            with g:
                got.set()
        th = threading.Thread(target=worker, daemon=True); th.start()
        self.assertTrue(got.wait(1.0), "far work fully starved at limit 0; DynGate must keep one running")
        th.join(1.0)

    def test_holds_new_start_while_full_then_lets_it_in(self):
        # the hold stops the START of a new far job while the limit is reached; a running job is never evicted
        g = earthd.DynGate(lambda: 1)
        second_in = threading.Event()

        def worker():
            with g:
                second_in.set()
        g.__enter__()                       # one far job running (busy == 1 == limit)
        th = threading.Thread(target=worker, daemon=True); th.start()
        try:
            self.assertFalse(second_in.wait(0.3), "a new far job started while the gate was full")
        finally:
            g.__exit__()                    # the running far job finishes, freeing the slot
        self.assertTrue(second_in.wait(1.0), "the held far job never started after the running one finished")
        th.join(1.0)


class FarLimitWiring(unittest.TestCase):
    """far_limit end to end: off it is exactly the old base; on it applies the hold through near_waiting / far_cores."""

    def _hold(self, on=True, n=2, cores=8):
        for name, val in (("FAR_HOLD", on), ("FAR_HOLD_N", n), ("FAR_HOLD_CORES", cores),
                          ("NEAR_FIRST", False)):      # (its own switch, test_near_first.py)
            old = getattr(earthd, name)
            setattr(earthd, name, val)
            self.addCleanup(setattr, earthd, name, old)

    def test_off_is_the_old_base(self):
        self._hold(on=False)
        driving = FakeS(conns=[FakeConn(5)], pools=[FakePool(9)], wait_cpus={0, 1, 2, 3})   # would hold if on
        self.assertEqual(driving.far_limit(), 3)                                             # untouched: far_drive
        boost = FakeS(conns=[FakeConn(5)], boost_on=True, wait_cpus={0, 1, 2, 3})
        self.assertEqual(boost.far_limit(), 10)                                              # untouched: far_max burst

    def test_on_holds_the_teleport_burst(self):
        self._hold(on=True, n=2, cores=8)
        boost = FakeS(conns=[FakeConn(5)], boost_on=True, wait_cpus={0, 1, 2, 3})            # player waits, 4 cores
        self.assertEqual(boost.far_limit(), 2)                                               # 10 -> 2: no burst

    def test_on_but_quiet_is_the_base(self):
        self._hold(on=True, n=2, cores=8)
        quiet = FakeS(conns=[FakeConn(-1)], boost_on=True, pools=[FakePool(0)], wait_cpus={0, 1, 2, 3})
        self.assertEqual(quiet.far_limit(), 10)                                              # no one waits -> as today

    def test_on_but_free_cores_is_the_base(self):
        self._hold(on=True, n=2, cores=8)
        roomy = FakeS(conns=[FakeConn(5)], boost_on=True, wait_cpus=set(range(16)))          # 16 cores > 8
        self.assertEqual(roomy.far_limit(), 10)


if __name__ == "__main__":
    unittest.main()
