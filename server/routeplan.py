"""Road plans further along the car's way, one map cell at a time (bug 327 part 3, 2026-12-28).

A long bridge's decks are solved over its whole chain, so its first road tile asks for the plans of map cells up to 3 km
off. Server.warm_roads lists the cells to ~1.8 km ahead and one thread makes them: at the I-95 viaducts in Baltimore that
thread was 121 s in one cell while the tile, asked for 970 m ahead, planned three more itself on one interpreter lock (89
of its 95 s), two other road processes waited for the same three, and the car stood 49 s. The block processes had 0.2 to
0.9 jobs for three processes meanwhile.

Here one more process plans, beside warm_roads' thread: the nearest cell not planned yet along the GPS route (ROUTE_M;
known also while the car stands), else along the car's likely way (FREE_M). One job at a time over all players, low
(NeedSlotPool: after every block), and only where the prefetch lane has another process left for the blocks.

Order only: a cell's plans are the same whoever makes them and whenever (plancache's claim: made once). Imported by earthd,
and by the worker that runs plan_cell; outside revisit.source_closure. BNGE_PLAN_ROUTE=off: none."""
import logging
import math
import os
import time

import dmath
import mapcells

log = logging.getLogger("earthd.routeplan")

ON = os.environ.get("BNGE_PLAN_ROUTE", "on").strip().lower() not in ("off", "0", "false", "no")
ROUTE_M = 6000.0        # m along a GPS route
FREE_M = 3000.0         # m along the car's likely way without one (a guess: a turn wastes it)
STEP_M = 400.0          # m between the points looked at
ON_ROUTE_M = 60.0       # m from the route's line the car may be
MIN_V = 8.0             # m/s: slower than this without a route, no way is known
EVERY_S = 1.0           # s between two looks (a look reads lock files)
TRIES = 2               # a cell that failed is left to whoever needs it after this many


def along(xy, x, y, far=ROUTE_M, step=STEP_M, near=ON_ROUTE_M):
    """Points every step m along the polyline xy from the place nearest (x, y) on, far m at most; [] when it is farther
    than near from the line."""
    best = None
    for i in range(len(xy) - 1):
        ax, ay = float(xy[i][0]), float(xy[i][1])
        dx, dy = float(xy[i + 1][0]) - ax, float(xy[i + 1][1]) - ay
        n2 = dx * dx + dy * dy
        t = 0.0 if n2 <= 0.0 else min(1.0, max(0.0, ((x - ax) * dx + (y - ay) * dy) / n2))
        px, py = ax + dx * t, ay + dy * t
        d2 = (px - x) * (px - x) + (py - y) * (py - y)
        if best is None or d2 < best[0]:
            best = (d2, i, px, py)
    if best is None or best[0] > near * near:
        return []
    _d, i, px, py = best
    out, gone, due = [(px, py)], 0.0, step
    for k in range(i + 1, len(xy)):
        qx, qy = float(xy[k][0]), float(xy[k][1])
        n = math.sqrt((qx - px) * (qx - px) + (qy - py) * (qy - py))
        while n > 0.0 and gone + n >= due and due <= far:
            f = (due - gone) / n
            out.append((px + (qx - px) * f, py + (qy - py) * f))
            due += step
        gone += n
        px, py = qx, qy
        if due > far:
            break
    return out


def way(x, y, vx, vy, tree=None):
    """Points along the car's likely way without a route: its time-to-reach tree's, else straight on; [] when slow."""
    v = math.sqrt(vx * vx + vy * vy)
    if v < MIN_V:
        return []
    times = [k * STEP_M / v for k in range(int(FREE_M / STEP_M) + 1)]
    return tree.points_at(times) if tree is not None else [(x + vx * t, y + vy * t) for t in times]


def cells(frame, points, reach):
    """The map cells (z, x, y) within reach m of the points, the first points' first."""
    out = []
    for px, py in points:
        la, lo, _ = frame.enu_to_geodetic(px, py, 0.0)
        la, lo = float(la), float(lo)
        dla = reach / 111320.0
        dlo = reach / (111320.0 * max(0.05, dmath.cos(math.radians(la))))
        for k in mapcells.cells_for_bbox(la - dla, lo - dlo, la + dla, lo + dlo):
            c = (int(k.z), int(k.x), int(k.y))
            if c not in out:
                out.append(c)
    return out


class Planner:
    """One cell being planned ahead at a time. submit(aid, cell) -> future; planned(aid, cell): made or being made.
    Used on the event loop alone."""

    def __init__(self, submit, planned, clock=time.monotonic):
        self.submit, self.planned, self.clock = submit, planned, clock
        self.fut = self.job = None
        self.t0 = 0.0
        self.tried = {}         # (aid, cell) -> times given out
        self.looked = {}        # aid -> clock of its last look

    def due(self, aid):
        """Is it time to look for aid's next cell? (the cheap test, before its cells are listed)"""
        if self.fut is not None and self.fut.done():
            self._end()
        return self.clock() - self.looked.get(aid, -1e9) >= EVERY_S

    def _end(self):
        aid, cell = self.job
        if not self.fut.cancelled():
            e = self.fut.exception()        # (read: a failure is the cell's next asker's to report)
            log.info("cell %d/%d/%d's plans made ahead along the way of anchor %s: %s after %.1f s", *cell, aid,
                     type(e).__name__ if e is not None else "done" if self.fut.result() else "left to another",
                     self.clock() - self.t0)
        self.fut = self.job = None

    def update(self, aid, want):
        """want: aid's cells, nearest first. The cell given out now, or None."""
        self.looked = {a: t for a, t in self.looked.items() if a == aid or self.clock() - t < 60.0}
        self.looked[aid] = self.clock()
        if self.fut is not None:
            if self.job[0] == aid and self.job[1] not in want:
                self.fut.cancel()           # (one that runs goes on: its cell's claim is taken)
            if not self.fut.done():
                return None
            self._end()
        for c in want:
            n = self.tried.get((aid, c), 0)
            if n >= TRIES or self.planned(aid, c):
                continue
            fut = self.submit(aid, c)
            if fut is None:
                return None
            self.tried[(aid, c)] = n + 1
            self.fut, self.job, self.t0 = fut, (aid, c), self.clock()
            return c
        return None


def plan_cell(aid, lat, lon, key, out_dir):
    """(a block process) Map cell key's plans made for whoever asks later. False: made or being made by another. Its own
    look-ahead thread waits meanwhile (blockworker._FIRST: the two would share one interpreter lock). Given up once a
    teleport leaves the anchor (pools.Abandoned)."""
    import blockworker as bw
    with bw._abandon_check(out_dir, aid, cell=key):
        g, _ = bw._s.anchor(aid, lat, lon)
        if g is None or getattr(g, "store", None) is None or g.shared is None:
            return False
        k = mapcells.CellKey(int(key[0]), int(key[1]), int(key[2]))
        if g.planned(k) or g.shared.has(k) or g.shared.busy(k):
            return False
        bw._FIRST[0] += 1
        try:
            g.store.planner_of_cell(k)._cell_plans(k)
        finally:
            bw._FIRST[0] -= 1
        return True
