"""Man-made islands the DEM leaves at the sea's level (the user's BeamMP test, 2026-12-21: the Chesapeake Bay
Bridge-Tunnel's four portal islands at 0 m, the buildings on them floating, the tunnels' open cuts dug from the
waterline down below the sea, the trestles falling ~6 % onto them).

A bridge-tunnel's portal island is fill and rock piled several metres over the water. A DEM made from sea-masked
sources has it at the sea's own level: Mapterhorn reads 0.0 m over the whole of the Thimble Shoal Tunnel's two islands
and a flat 0.75 m over the Chesapeake Channel Tunnel's, where the Hampton Roads tunnel's, measured by the lidar, read
2-4.6 m. The map knows the island is land (the sea's polygons leave it out) and that a tunnel's portal stands on it.

The rule: from every end of a mapped tunnel part that lies on land (SeaCarver.water: no water there) with the DEM no
higher than DEM_MAX_M, the land joined to it (4-connected on a global grid of NODE_PX z16 Web-Mercator pixels) is
such an island when it is ringed by the sea alone (no lake or river beside it), spans fewer than TILE_NODES nodes
either way, and holds no DEM height over DEM_MAX_M anywhere: land the DEM did not measure. Low natural coast stays as it
is: a measured marsh or beach holds a height over DEM_MAX_M somewhere, the mainland reaches past TILE_NODES, and only
land carrying a tunnel's end is looked at. The island is lifted to ABOVE_M over the sea, rising from its shore over
EDGE_M (the rock armour's slope): z = max(z, SEA_E + lift).

The road plans' ground (apply's portals=True: blockworker.plan_elev, earthd.Server._plan_elev) comes down from the
island's top to PORTAL_Z_M at every tunnel end on it, at APPROACH_GRADE, in a strip along the approach only (_portal),
and the tunnels' own raw ground has none of the lift (blockworker.ground's islands=False) but their portals at that same
height (portal_z: subsea's pins): the grading cuts the road into the island like the real U-section, the terrain and the
buildings beside it on the island's top. (Until 2026-12-23 the portals were left at the DEM's 0 m, which nobody measured:
half the island's length fell 5 m, and the bore had to get from 0 m under the bed right past the shore: 6.7-8 % at the
Chesapeake Bay Bridge-Tunnel's four portals, whose real grades are 4 % at most.) (The tunnel
solved on the lifted island: its floor had to leave a 5 m portal 60 m from the island's end and get under the bed, no
solve, the Monitor-Merrimac's bores left out whole; with its portal as before, the road plans on the full lift met it
in a 5 m step, the approach not regraded to a subsea portal in the default road mode; the terrain ramped down too, the
Thimble Shoal island's buildings beside its mid-island portal floated again. 2026-12-22.)

The height is not measured (no lidar or DEM covers these islands): ABOVE_M is the clearance the long sea bridges keep
over the surface (roads.WATER_CAUSEWAY_CLEAR, a causeway's deck), so the trestles that reach the island land on it at
grade, and the tunnel's approach is cut down into it from there.

Islands.apply is the shared ground's (blockworker.ground / plan_elev, earthd.Server.ground / _plan_elev): the road
plans, the tunnels' approaches, the decks' abutments, the terrain blocks and the buildings read the same lifted ground.
The grid is global and the island the same whichever of its tunnel ends finds it (earthfast.island_dist: the window
round a seed's tile holds every island it can accept), so every process and cell lifts it alike. A window read short
(revisit faults) is not kept.
"""
import math
import os
import threading
import time
from collections import OrderedDict

import numpy as np
import dmath
import dnp

ON = os.environ.get("BNE_SEA_ISLANDS", "on") != "off"
NATIVE = 770            # earthfast.VERSION of island_dist
NODE_PX = 2             # z16 Web-Mercator pixels between the grid's nodes (~3.8 m at 37 deg)
TILE_NODES = 192        # nodes per tile edge (a seed's window: its tile and the eight round it); the widest island
DEM_MAX_M = 1.0         # m: land whose DEM is no higher than this everywhere was not measured (over the sea's level)
SEA_TOL_M = 0.01        # m: water at this level of SEA_E is the sea
ABOVE_M = 5.0           # m over the sea the island stands (roads.WATER_CAUSEWAY_CLEAR: its bridges land at grade)
EDGE_M = 10.0           # m in from the shore where it reaches ABOVE_M (smoothstep: the armour's slope)
PORTAL_Z_M = -3.0       # m over the sea a tunnel's road lies at its portal on such an island: an estimate as ABOVE_M is.
                        # From the island's top at the steepest grade the real one has (4 %) the approach reaches it in
                        # ~220 m, about the room the islands have, and the bore gets under the bed at 4-4.5 %
APPROACH_GRADE = .04    # the approach's grade from there up to the island's top ...
APPROACH_CURVE_M = 40.0 # ... easing out over its last m (a crest curve, K 10 m per %)
APPROACH_HALF_M = 8.0   # m either side of the line out of the portal the approach's strip reaches ...
APPROACH_SPREAD = 0.03  # ... and as much more per m out (a road that bends a little)
APPROACH_IN_M = 6.0     # m inside the portal the strip starts (the road's end between two nodes): a road crossing over
                        # the tunnel further in stays on the island's top
DONE_KEPT = 4096        # cells whose seeds were looked at, kept
WINDOWS_KEPT = 4        # seeds' windows kept (3 x TILE_NODES square, ~3 MB each)
SHORT_RETRY_S = 20.0    # s a look that read something short is answered "short" before it is made again (_short_look)
SHORT_KEPT = 4096       # such looks kept
DEM_ZOOM = 16           # the DEM's zoom read for "measured or not"
HIGH_MARGIN_M = 60.0    # m round a road its tunnel ends can lie (roads.PORTAL_EXTEND_MAX_M past a mapped end, a grid node,
                        # the datum shift): _high's tiles
NEAR_ONLY = os.environ.get("BNE_ISLES_NEAR", "on").strip().lower() not in ("0", "off", "false", "no")    # (_low_near)
HIGH_TILES = 9          # a road touching more DEM tiles than this is looked at end by end instead (_high)
LOWS_KEPT = 4096        # DEM tiles whose lowest height is kept
BATCH = os.environ.get("BNE_ISLES_BATCH", "on").lower() not in ("off", "0", "false", "no")   # (_fetch; off: one by one)
BATCH_TILES = 64        # ... at once at most (they stay in the DEM's memory until looked at)


def _smooth(x):
    x = np.clip(x, 0.0, 1.0)
    return x * x * (3.0 - 2.0 * x)


def _approach(d):
    """The road's height over the sea d m out of a portal: PORTAL_Z_M, up at APPROACH_GRADE, easing onto ABOVE_M."""
    d = np.maximum(np.asarray(d, np.float64), 0.0)
    z = PORTAL_Z_M + APPROACH_GRADE * d
    top = (ABOVE_M - PORTAL_Z_M) / APPROACH_GRADE + APPROACH_CURVE_M / 2.0      # (where it lies on ABOVE_M)
    x = np.clip(top - d, 0.0, APPROACH_CURVE_M)
    return np.where(d > top - APPROACH_CURVE_M, ABOVE_M - APPROACH_GRADE * x * x / (2.0 * APPROACH_CURVE_M), z)


def _portal(grid, r0, c0, ni, nj, way=None):
    """The padded lift grid of the island at global node (r0, c0) with no more lift than the approach (_approach) to the
    tunnel end at global node (ni, nj): along way, the unit vector (columns, rows) out of the tunnel there (None: all
    round it). The least of the two, so the portals' order does not matter; under the sea near the portal (< 0)."""
    import seacarve
    h, w = grid.shape
    mid_my = (r0 - 1 + (h - 1) / 2.0) * NODE_PX
    mlat, _ = seacarve._lonlat(np.array([0.0]), np.array([mid_my]))
    node_m = NODE_PX * 2 * math.pi * 6378137.0 / (256 << seacarve.PX_ZOOM) * dmath.cos(math.radians(float(mlat[0])))
    jj, ii = np.mgrid[0:h, 0:w]
    x = (ii + (c0 - 1) - ni).astype(np.float64) * node_m
    y = (jj + (r0 - 1) - nj).astype(np.float64) * node_m
    if way is None:
        on, d = grid > 0, dnp.hypot(x, y)
    else:
        d = x * way[0] + y * way[1]
        on = (grid > 0) & (d >= -APPROACH_IN_M) & (np.abs(x * way[1] - y * way[0])
                                                   <= APPROACH_HALF_M + APPROACH_SPREAD * np.maximum(d, 0.0))
    return np.where(on, np.minimum(grid, _approach(d)), grid)


class Islands:
    """The islands round the points asked, found once per process (carver: seacarve.SeaCarver, its md and dem)."""

    def __init__(self, carver):
        self.carver = carver
        self._lock = threading.Lock()
        self._tile_locks = {}
        self._done = OrderedDict()      # (cell x, y) z14 -> True: its tunnel ends looked at
        self._tiles = set()             # (tile i, j, seed row, col) looked at
        self._wins = OrderedDict()      # (tile i, j) -> its window's (kind, DEM) (_window)
        self._shorts = OrderedDict()    # a look that read something short -> when it ended (_short_look)
        self._lows = OrderedDict()      # (tile x, y) z16 -> its lowest height (_high)
        self.islands = {}               # (r0, c0) global node -> (r0, c0, lift (rows, cols) m over SEA_E, padded by 1,
                                        # the lift with its portals' ramps: _portal)

    def apply(self, la, lo, z, portals=False):
        """z at the points (la, lo) with the islands lifted in: max(z, SEA_E + lift); portals: with the approaches down
        to the tunnels' ends on them (the road plans' ground; there the approach's own height, over or under z)."""
        if not ON or self.carver is None or getattr(self.carver, "md", None) is None \
                or getattr(self.carver, "dem", None) is None:
            return z
        la = np.asarray(la, np.float64)
        lo = np.asarray(lo, np.float64)
        if la.size == 0:
            return z
        import seacarve
        mx, my = seacarve._merc(la.reshape(-1), lo.reshape(-1))
        cx = np.floor(mx / seacarve.CELL_PX).astype(np.int64)
        cy = np.floor(my / seacarve.CELL_PX).astype(np.int64)
        if len(cx) > 1:         # (a run of points in one cell once: a loop over each of a pad's million points before)
            new = np.r_[True, (cx[1:] != cx[:-1]) | (cy[1:] != cy[:-1])]
            cx, cy = cx[new], cy[new]
        cells = sorted(set(zip(cx.tolist(), cy.tolist())))
        for c in cells:
            for dx in (-1, 0, 1):
                for dy in (-1, 0, 1):
                    self._cell((c[0] + dx, c[1] + dy))
        with self._lock:
            isl = list(self.islands.values())
        if not isl:
            return z
        fx, fy = mx / NODE_PX, my / NODE_PX
        lift = np.zeros(fx.shape, np.float64)
        down = np.full(fx.shape, np.nan)        # (portals: the approach's height, where one lies under the island's top)
        for r0, c0, full, ramped in isl:
            h, w = full.shape
            # (the padded grid's node (0, 0) is global node (r0 - 1, c0 - 1))
            gx, gy = fx - (c0 - 1), fy - (r0 - 1)
            sel = (gx >= 0) & (gy >= 0) & (gx <= w - 1) & (gy <= h - 1)
            if not sel.any():
                continue
            x, y = gx[sel], gy[sel]
            i0 = np.minimum(np.floor(x).astype(np.int64), w - 2)
            j0 = np.minimum(np.floor(y).astype(np.int64), h - 2)
            tx, ty = x - i0, y - j0

            def at(grid):
                return ((grid[j0, i0] * (1 - tx) + grid[j0, i0 + 1] * tx) * (1 - ty)
                        + (grid[j0 + 1, i0] * (1 - tx) + grid[j0 + 1, i0 + 1] * tx) * ty)
            v = at(full)
            lift[sel] = np.maximum(lift[sel], v)
            if portals:
                low = at(ramped)
                down[sel] = np.where(low < v - 1e-9, low, down[sel])
        if not (lift > 0).any():
            return z
        top = np.where(lift > 0, seacarve.SEA_E + lift, -np.inf).reshape(la.shape)    # (off the islands: as it was)
        out = np.maximum(np.asarray(z, np.float64), top)
        if portals:
            down = down.reshape(la.shape)
            out = np.where(np.isfinite(down), seacarve.SEA_E + down, out)
        return out

    def portal_z(self, lat, lon):
        """The height a tunnel's road lies at its portal (lat, lon) on one of the islands, None off them: the DEM's
        height there is no measurement (subsea's pins)."""
        import seacarve
        la, lo = np.array([lat], np.float64), np.array([lon], np.float64)
        self.apply(la, lo, np.zeros(1))         # (the cells round it looked at)
        mx, my = seacarve._merc(la, lo)
        ni, nj = int(math.floor(float(mx[0]) / NODE_PX + 0.5)), int(math.floor(float(my[0]) / NODE_PX + 0.5))
        with self._lock:
            for r0, c0, full, _ramped in self.islands.values():
                h, w = full.shape
                if 0 <= nj - r0 + 1 < h and 0 <= ni - c0 + 1 < w and full[nj - r0 + 1, ni - c0 + 1] > 0:
                    return seacarve.SEA_E + PORTAL_Z_M
        return None

    # --- finding them ---------------------------------------------------------------------------------------------
    def _cell(self, key):
        with self._lock:
            if key in self._done:
                self._done.move_to_end(key)
                return
        if self._short_look(("cell", key)):
            return
        import revisit
        f0 = revisit.thread_faults()
        seeds = self._seeds(key)
        if seeds is None:                   # (its roads not at hand: asked again next time)
            if revisit.thread_faults() != f0:
                self._was_short(("cell", key))
            return
        ok = True
        for seed in seeds:
            ok &= self._seed(*seed)
        if ok:
            with self._lock:
                self._done[key] = True
                while len(self._done) > DONE_KEPT:
                    self._done.popitem(last=False)
        elif revisit.thread_faults() != f0:
            self._was_short(("cell", key))

    def _seeds(self, key):
        """[(lat, lon, lat, lon of the part's next point, built() -> is it a road tunnel that is built)] of the ends of the tunnel
        parts in z14 cell key (x, y), or None when its roads failed."""
        import mapcells
        import roads as roadsmod
        import revisit
        f0 = revisit.thread_faults()
        try:
            feats = self.carver.md.cell(mapcells.CellKey(mapcells.ZOOM, key[0], key[1]), layers=("roads",),
                                        kind="demand").layers.get("roads")
        except Exception:
            return None
        if revisit.thread_faults() != f0:
            return None
        if feats is None or not len(feats):
            return []
        out, specs = [], []

        def built(i):
            """Is feature i a road tunnel that is built? Asked only once an end of it lies on an island: the specs are
            made from every road of the cell and of the cells round it."""
            if not specs:
                specs.append(roadsmod.tunnel_specs(feats))
            return specs[0][i] is not None
        under = [i for i in range(len(feats))
                 if any(kd == "tunnel" for _a, _b, kd in roadsmod.tag_level_ranges(feats, i))]
        if BATCH and len(under) > 1:
            self._fetch_round(feats, under)
        for i in under:
            if self._high(feats, i):
                continue                    # (no end of it can be on such an island: its parts not asked for)
            for part in roadsmod.tunnel_parts(feats, i):
                if len(part) >= 2:
                    for a, b in ((part[0], part[1]), (part[-1], part[-2])):
                        out.append((float(a[1]), float(a[0]), float(b[1]), float(b[0]), i))
        return [(*e[:4], lambda i=e[4]: built(i)) for e in sorted(set(out))]

    @staticmethod
    def _tiles_round(feats, i):
        """(the DEM tiles (x, y) feature i's tunnel ends can lie in, its lines [(ends, ends, reach)] in tiles), or None:
        too many, or the polar DEM's (end by end)."""
        keys, segs = set(), []
        n = 1 << DEM_ZOOM
        for part in feats.parts(i):
            for ring in part:
                p = np.asarray(ring, np.float64)
                if not len(p) or not np.isfinite(p).all() or np.abs(p[:, 1]).max() > 80.0:
                    return None            # (the polar DEM's: end by end)
                x = (p[:, 0] + 180.0) / 360.0 * n
                y = (1.0 - dnp.arcsinh(dnp.tan(np.radians(p[:, 1]))) / math.pi) / 2.0 * n
                pad = HIGH_MARGIN_M * n / (2 * math.pi * 6378137.0 * dmath.cos(math.radians(float(np.abs(p[:, 1]).max()))))
                p0 = np.column_stack([x, y])
                a, b = p0[:-1], p0[1:]
                if not len(a):
                    a = b = p0
                lo = np.floor(np.minimum(a, b) - pad).astype(np.int64)
                hi = np.floor(np.maximum(a, b) + pad).astype(np.int64)
                if ((hi - lo + 1).prod(axis=1) > HIGH_TILES).any():
                    return None
                segs.append((a, b, pad))
                for (x0, y0), (x1, y1) in zip(lo.tolist(), hi.tolist()):
                    keys.update((u % n, v) for u in range(x0, x1 + 1) for v in range(y0, y1 + 1))
                if len(keys) > HIGH_TILES:
                    return None
        return keys, segs

    def _fetch_round(self, feats, under):
        """The DEM tiles round every tunnel road of a cell (features under), asked for at once."""
        keys = set()
        for i in under:
            got = self._tiles_round(feats, i)
            if got is not None:
                keys |= got[0]
        self._fetch(keys)

    def _fetch(self, keys):
        """DEM tiles keys not looked at yet read side by side, for _high's own reads to find them in memory: asked one
        after another a first visit's plan stood 80 s on them (2026-12-27). Whatever cannot be had _high says itself."""
        tiles = getattr(self.carver.dem, "tiles", None)
        if tiles is None:
            return
        import revisit
        with self._lock:
            want = [(DEM_ZOOM, *k) for k in sorted(keys) if k not in self._lows]
        for at in range(0, len(want), BATCH_TILES):
            part = want[at:at + BATCH_TILES]
            if len(part) < 2:
                return
            try:
                revisit.unsaid(lambda part=part: tiles(part))
            except Exception as e:
                if type(e).__name__ == "Abandoned":
                    raise
                return

    def _high(self, feats, i):
        """Is the DEM over DEM_MAX_M everywhere feature i's tunnel ends can lie? Then none of them is on such an island
        (_seed's own test: a bilinear height is never under its tile's lowest pixel), and its tunnel parts need not be
        made. They need every level of the roads of the cell and of the cells round it (gradesep's spans, the lidar's
        gaps, the road specs): a city's first tiles made them for ~40 cells where 6 were planned, and fetched those
        cells' map data, for street tunnels tens of metres over the sea (Richmond, Baltimore, 2026-12-22)."""

        import revisit
        dem = self.carver.dem
        tiles = getattr(dem, "tiles", None)
        if tiles is None:
            return False
        got = self._tiles_round(feats, i)
        if got is None:
            return False
        keys, segs = got
        n = 1 << DEM_ZOOM
        if BATCH:
            self._fetch(keys)
        for k in sorted(keys):
            with self._lock:
                low = self._lows.get(k)
            if low is None:
                # (a tile the ends themselves may never read: one not to be had is no fault of the build round this)
                try:
                    a, whole = revisit.unsaid(lambda k=k: tiles([(DEM_ZOOM, *k)])[(DEM_ZOOM, *k)])
                except Exception as e:
                    if type(e).__name__ == "Abandoned":
                        raise
                    return False            # (not to be had: end by end, which says what it misses itself)
                if not whole:
                    return False
                low = float(np.min(np.asarray(a, np.float32)))
                with self._lock:
                    self._lows[k] = low
                    while len(self._lows) > LOWS_KEPT:
                        self._lows.popitem(last=False)
            if not low > DEM_MAX_M + 1e-3 and (not NEAR_ONLY or self._low_near(tiles, k, segs, n)):
                return False                    # (1e-3: the bilinear's own rounding)
        return bool(keys)

    @staticmethod
    def _low_near(tiles, k, segs, n):
        """Has DEM tile k a pixel no higher than DEM_MAX_M within reach of a road's lines segs ([(ends, ends, reach)], z16
        tiles)? The tile's lowest pixel says nothing of the road's own ground: half a kilometre of a river's bank kept
        every street tunnel of Washington's middle, and their cells' roads and those of the cells round them were made
        for each plan, by the White House at 5-18 m over the sea. BNE_ISLES_NEAR=off: the whole tile's lowest."""
        import revisit
        try:
            a, whole = revisit.unsaid(lambda: tiles([(DEM_ZOOM, *k)])[(DEM_ZOOM, *k)])
        except Exception as e:
            if type(e).__name__ == "Abandoned":
                raise
            return True
        a = np.asarray(a, np.float32)
        if not whole or a.ndim != 2:
            return True
        h, w = a.shape
        r, c = np.nonzero(~(a > DEM_MAX_M + 1e-3))      # (a hole in the data counts as low)
        px, py = k[0] + (c + 0.5) / w, k[1] + (r + 0.5) / h
        for p, q, pad in segs:
            reach = pad + 2.0 / min(h, w)               # (a bilinear height's own pixels, either pixel convention)
            for (ax, ay), (bx, by) in zip(p.tolist(), q.tolist()):
                # (the road's x is not wrapped, a tile's is: the turn that brings it nearest)
                x = px + n * round((ax - k[0]) / n)
                near = (x >= min(ax, bx) - reach) & (x <= max(ax, bx) + reach) \
                    & (py >= min(ay, by) - reach) & (py <= max(ay, by) + reach)
                if not near.any():
                    continue
                x, y = x[near] - ax, py[near] - ay
                dx, dy = bx - ax, by - ay
                ll = dx * dx + dy * dy
                t = np.clip((x * dx + y * dy) / ll, 0.0, 1.0) if ll > 0 else 0.0
                x, y = x - t * dx, y - t * dy
                if (x * x + y * y <= reach * reach).any():
                    return True
        return False

    def _surface(self, la, lo):
        """(wet, level) at the points, without the sea's bathymetry (SeaCarver.surface): asked with it, every read of
        heights near a tunnel end by the sea was short until NOAA's server had answered for its cell, so nothing planned
        there was kept, and all of it was made again and again (Norfolk, 2026-12-22)."""
        f = getattr(self.carver, "surface", None)
        if f is not None:
            return f(la, lo)
        d, lv = self.carver.water(la, lo)
        return np.asarray(d) > 0, lv

    def _short_look(self, key):
        """Did look key (a cell's ends, a window) read something short less than SHORT_RETRY_S ago? Then its fault is
        said again to this reader (whose build is short, as if it had looked itself) and nothing is made: every read of
        heights near an end whose window was short made the whole window again, 385 times for 2 windows in one road
        tile's build (Norfolk, 2026-12-22: 74 of its 143 CPU-s)."""
        import revisit
        with self._lock:
            t = self._shorts.get(key)
        if t is None or time.monotonic() - t >= SHORT_RETRY_S:
            return False
        revisit.fault(here=True)
        return True

    def _was_short(self, key):
        """Look key read something short just now (_short_look)."""
        with self._lock:
            self._shorts[key] = time.monotonic()
            self._shorts.move_to_end(key)
            while len(self._shorts) > SHORT_KEPT:
                self._shorts.popitem(last=False)

    def _seed(self, lat, lon, lat_in=None, lon_in=None, built=True):
        """Look for the island under one tunnel end ((lat_in, lon_in): a point of the tunnel just inside it, for the
        way out of it); False when what it read was short (not kept). built=False: a tunnel nothing is built of (one
        not open yet: the second Thimble Shoal tunnel beside the first): it finds the island, no road comes down to it."""
        import seacarve
        import revisit
        way = None
        if lat_in is not None:
            ex, ey = seacarve._merc(np.array([lat, lat_in]), np.array([lon, lon_in]))
            dx, dy = float(ex[0] - ex[1]), float(ey[0] - ey[1])
            n_ = math.sqrt(dx * dx + dy * dy)
            way = (dx / n_, dy / n_) if n_ > 0 else None
        mx, my = seacarve._merc(np.array([lat]), np.array([lon]))
        ni, nj = int(math.floor(float(mx[0]) / NODE_PX + 0.5)), int(math.floor(float(my[0]) / NODE_PX + 0.5))
        found = None
        with self._lock:
            for key, (r0, c0, grid, ramped) in list(self.islands.items()):
                h, w = grid.shape
                # (on the island itself, not only in its box: an end under the water beside it, or on a second island
                # inside its box, counted or not by which end was looked at first)
                if r0 <= nj <= r0 + h - 3 and c0 <= ni <= c0 + w - 3 and grid[nj - r0 + 1, ni - c0 + 1] > 0:
                    found = key
                    break
        f0 = revisit.thread_faults()
        if found is not None:               # (on one found already: its portal here too)
            return self._ramp(found, ni, nj, way, built, f0)
        # (a cheap look first: the end on low land at all)
        la1, lo1 = seacarve._lonlat(np.array([ni * NODE_PX], np.float64), np.array([nj * NODE_PX], np.float64))
        # (the DEM before the water: an end over DEM_MAX_M is on no such island whatever the water there, and the water
        # may have to build a whole cell's raster, read short where a cell beside it is missing: a city's many street
        # tunnels were looked at again at every read of their cells, 2026-12-22)
        z1 = np.asarray(self.carver.dem.sample(la1, lo1, DEM_ZOOM), np.float64)
        if revisit.thread_faults() != f0:
            return False
        if not (float(z1[0]) <= DEM_MAX_M):
            return True
        wet1, _lv1 = self._surface(la1, lo1)
        if revisit.thread_faults() != f0:
            return False
        if wet1[0]:
            return True
        ti, tj = ni // TILE_NODES, nj // TILE_NODES
        tk = (ti, tj, nj, ni)
        with self._lock:
            if tk in self._tiles:
                return True
        c0, r0 = (ti - 1) * TILE_NODES, (tj - 1) * TILE_NODES
        n = 3 * TILE_NODES
        win = self._window(ti, tj, c0, r0, n)
        if win is None:
            return False
        kind, dem = win
        import fast
        fast.require(NATIVE, "island_dist")
        dist, box = fast._ef.island_dist(kind, dem, n, n,
                                         nj - r0, ni - c0, TILE_NODES, float(DEM_MAX_M))
        with self._lock:
            self._tiles.add(tk)
        if len(box) != 4:
            return True
        b0, b1, b2, b3 = (int(v) for v in box)
        dd = np.asarray(dist, np.float64).reshape(n, n)[b0 - 1:b2 + 2, b1 - 1:b3 + 2]
        # (metres per node at the island's own middle: the same whichever end found it)
        mid_my = (r0 + (b0 + b2) / 2.0) * NODE_PX
        mlat, _ = seacarve._lonlat(np.array([0.0]), np.array([mid_my]))
        node_m = NODE_PX * 2 * math.pi * 6378137.0 / (256 << seacarve.PX_ZOOM) * dmath.cos(math.radians(float(mlat[0])))
        grid = np.where(dd > 0, ABOVE_M * _smooth(dd * node_m / EDGE_M), 0.0)
        key = (r0 + b0, c0 + b1)
        with self._lock:
            self.islands.setdefault(key, (key[0], key[1], grid, grid))
        return self._ramp(key, ni, nj, way, built, f0)

    def _ramp(self, key, ni, nj, way, built, f0):
        """The approach to the tunnel end at node (ni, nj) on island key, where the tunnel is built (a bool, or asked for
        it: _seeds). False when that was read short."""
        import revisit
        if callable(built):
            built = built()                 # (not under the lock: it makes the cell's roads)
            if revisit.thread_faults() != f0:
                return False
        if built:
            with self._lock:
                r0, c0, grid, ramped = self.islands[key]
                self.islands[key] = (r0, c0, grid, _portal(ramped, r0, c0, ni, nj, way))
        return True


    def _window(self, ti, tj, c0, r0, n):
        """(kind (n * n,) uint8: 1 land, 0 the sea, 2 other water; DEM (n * n,)) of the window round tile (ti, tj), or
        None when read short; the last WINDOWS_KEPT kept."""
        import seacarve
        import revisit
        with self._lock:
            got = self._wins.get((ti, tj))
            if got is not None:
                return got
        if self._short_look(("window", ti, tj)):
            return None
        f0 = revisit.thread_faults()
        cols = (c0 + np.arange(n, dtype=np.float64)) * NODE_PX
        rows = (r0 + np.arange(n, dtype=np.float64)) * NODE_PX
        MX, MY = np.meshgrid(cols, rows)
        la, lo = seacarve._lonlat(MX.reshape(-1), MY.reshape(-1))
        wet, lv = self._surface(la, lo)
        dem = np.ascontiguousarray(np.asarray(self.carver.dem.sample(la, lo, DEM_ZOOM), np.float64).reshape(-1))
        if revisit.thread_faults() != f0:
            self._was_short(("window", ti, tj))
            return None
        wet = np.asarray(wet, bool).reshape(-1)
        lv = np.asarray(lv, np.float64).reshape(-1)
        kind = np.ascontiguousarray(np.where(wet, np.where(np.abs(lv - seacarve.SEA_E) < SEA_TOL_M, 0, 2), 1)
                                    .astype(np.uint8))
        with self._lock:
            self._wins[(ti, tj)] = (kind, dem)
            while len(self._wins) > WINDOWS_KEPT:
                self._wins.popitem(last=False)
        return kind, dem


def of(carver):
    """carver's Islands (one per SeaCarver), or None."""
    if carver is None or not ON:
        return None
    got = carver.__dict__.get("_islands")
    if got is None:
        got = carver.__dict__.setdefault("_islands", Islands(carver))
    return got


def apply(carver, la, lo, z, portals=False):
    """z with carver's islands lifted in (Islands.apply; portals: the road plans' ground); z when there are none."""
    isl = of(carver)
    return z if isl is None else isl.apply(la, lo, z, portals)


def _of_water(water):
    """The Islands of the carver whose water test (SeaCarver.water) this is, or None."""
    carver = getattr(water, "__self__", None)
    return of(carver) if hasattr(carver, "md") else None


def portal_z(water, lat, lon):
    """Islands.portal_z of the carver whose water test this is; None for any other."""
    isl = _of_water(water)
    return None if isl is None else isl.portal_z(lat, lon)


def lift(water, la, lo, z):
    """z with the islands of the carver whose water test this is lifted in (Islands.apply); z for any other."""
    isl = _of_water(water)
    return z if isl is None else isl.apply(la, lo, z)
