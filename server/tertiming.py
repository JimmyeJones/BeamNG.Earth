"""BNGE_TER_TIMING (bug 123): wrap the terrain stage's suspect road functions with (count, seconds) timers and log a
breakdown per block build. Off unless BNGE_TER_TIMING is set; blockworker.init installs it, and nothing reads the
timers but this module's log, so no output changes.

Why: the I-64 Hampton Roads tunnel block's ter stage ran 113 -> 481 s, and no part of that path is timed. The suspects:
  - roads._join_holes: for a block with tunnels it loops over the tunnel approaches x the tubes, and again over the
    tubes x the tubes (O(tubes^2)), calling tubejoins.curtain per pair and, through _cut_banks -> _no_roads_ground,
    tubejoins._onto. Its own code already says "minutes in a place with many tubes: Hampton Roads, 2026-12-26".
  - roads.TunnelProfiles._chain_pins: its wet loop calls tubejoins._onto once per wet key (an underwater network).
tubejoins._onto is the shared kernel both reach. These timers say where the stage's wall-time actually goes, and how
many times each is called, before any fix. No fix before the numbers.

The whole-function timers NEST (roads._join_holes includes _cut_banks, tubejoins.curtain, _no_roads_ground and their
_onto), so read the breakdown as a tree, not a sum: _join_holes is the region total; curtain / _no_roads_ground /
_onto are where inside it the time goes.
"""
import collections
import logging
import os
import time

_acc = collections.defaultdict(lambda: [0, 0.0])        # label -> [call count, seconds]
_installed = False


def _timed(fn, label):
    def wrapper(*a, **k):
        t0 = time.perf_counter()
        try:
            return fn(*a, **k)
        finally:
            e = _acc[label]
            e[0] += 1
            e[1] += time.perf_counter() - t0
    wrapper.__wrapped__ = fn
    wrapper.__name__ = getattr(fn, "__name__", label)
    return wrapper


def report_and_reset():
    """{label: (count, seconds)} since the last reset, then clear."""
    out = {k: (v[0], round(v[1], 3)) for k, v in _acc.items()}
    _acc.clear()
    return out


def _build_logged(fn):
    """blockworker._build wrapped: reset the timers before each build and log the breakdown after it (BNGE_TER_TIMING),
    tagged with the block so the I-64 tunnel block is easy to find in the log."""
    log = logging.getLogger("earthd.worker")

    def wrapper(aid, lat, lon, *a, **k):
        report_and_reset()
        t0 = time.perf_counter()
        try:
            return fn(aid, lat, lon, *a, **k)
        finally:
            got = report_and_reset()
            if got:
                ordered = sorted(got.items(), key=lambda kv: -kv[1][1])
                log.info("tertiming pid %d block %.5f,%.5f built in %.1f s: %s", os.getpid(), lat, lon,
                         time.perf_counter() - t0,
                         "; ".join(f"{label} {c}x {s:.2f}s" for label, (c, s) in ordered))
    wrapper.__wrapped__ = fn
    return wrapper


def install():
    """Wrap the suspect functions and blockworker._build (idempotent). Each target is referenced by its module-global
    or class-attribute name at call time, so patching the attribute is enough -- the callers pick up the wrapper."""
    global _installed
    if _installed:
        return
    import roads
    import tubejoins
    import blockworker
    tubejoins._onto = _timed(tubejoins._onto, "tubejoins._onto")
    tubejoins.curtain = _timed(tubejoins.curtain, "tubejoins.curtain")
    roads._join_holes = _timed(roads._join_holes, "roads._join_holes")
    roads._cut_banks = _timed(roads._cut_banks, "roads._cut_banks")
    roads._no_roads_ground = _timed(roads._no_roads_ground, "roads._no_roads_ground")
    roads.TunnelProfiles._chain_pins = _timed(roads.TunnelProfiles._chain_pins, "TunnelProfiles._chain_pins(wet)")
    blockworker._build = _build_logged(blockworker._build)
    _installed = True
