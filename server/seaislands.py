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

The road plans' ground (apply's portals=True: blockworker.plan_elev, earthd.Server._plan_elev) has the lift fall to
nothing round every tunnel end on the island over PORTAL_M (smoothstep; the least of the island's edge and its portals'),
and the tunnels' own raw ground none of it (blockworker.ground's islands=False): the bore leaves its portal at the
height the DEM gave it, as before, the approach road comes down to it from the island's top, and the grading cuts that
road into the island like the real U-section, the terrain and the buildings beside it on the island's top. (The tunnel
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
PORTAL_M = 150.0        # m from a tunnel end on it where it reaches ABOVE_M (smoothstep: at most 1.5 * 5 / 150 = 5 %)
DONE_KEPT = 4096        # cells whose seeds were looked at, kept
WINDOWS_KEPT = 4        # seeds' windows kept (3 x TILE_NODES square, ~3 MB each)
SHORT_RETRY_S = 20.0    # s a look that read something short is answered "short" before it is made again (_short_look)
SHORT_KEPT = 4096       # such looks kept
DEM_ZOOM = 16           # the DEM's zoom read for "measured or not"
HIGH_MARGIN_M = 60.0    # m round a road its tunnel ends can lie (roads.PORTAL_EXTEND_MAX_M past a mapped end, a grid node,
                        # the datum shift): _high's tiles
HIGH_TILES = 9          # a road touching more DEM tiles than this is looked at end by end instead (_high)
LOWS_KEPT = 4096        # DEM tiles whose lowest height is kept


def _smooth(x):
    x = np.clip(x, 0.0, 1.0)
    return x * x * (3.0 - 2.0 * x)


def _portal(grid, r0, c0, ni, nj):
    """The padded lift grid of the island at global node (r0, c0) with no more lift round the tunnel end at global
    node (ni, nj) than PORTAL_M's ramp: the least of the two, so the portals' order does not matter."""
    import seacarve
    h, w = grid.shape
    mid_my = (r0 - 1 + (h - 1) / 2.0) * NODE_PX
    mlat, _ = seacarve._lonlat(np.array([0.0]), np.array([mid_my]))
    node_m = NODE_PX * 2 * math.pi * 6378137.0 / (256 << seacarve.PX_ZOOM) * dmath.cos(math.radians(float(mlat[0])))
    jj, ii = np.mgrid[0:h, 0:w]
    d = dnp.hypot((ii + (c0 - 1) - ni).astype(np.float64), (jj + (r0 - 1) - nj).astype(np.float64)) * node_m
    return np.minimum(grid, ABOVE_M * _smooth(d / PORTAL_M))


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
        """z at the points (la, lo) with the islands lifted in: max(z, SEA_E + lift); portals: the lift falling to
        nothing round the tunnels' ends on them (the road plans' ground)."""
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
        cells = sorted({(int(a), int(b)) for a, b in zip(cx.tolist(), cy.tolist())})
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
        for r0, c0, full, ramped in isl:
            grid = ramped if portals else full
            h, w = grid.shape
            # (the padded grid's node (0, 0) is global node (r0 - 1, c0 - 1))
            gx, gy = fx - (c0 - 1), fy - (r0 - 1)
            sel = (gx >= 0) & (gy >= 0) & (gx <= w - 1) & (gy <= h - 1)
            if not sel.any():
                continue
            x, y = gx[sel], gy[sel]
            i0 = np.minimum(np.floor(x).astype(np.int64), w - 2)
            j0 = np.minimum(np.floor(y).astype(np.int64), h - 2)
            tx, ty = x - i0, y - j0
            v = ((grid[j0, i0] * (1 - tx) + grid[j0, i0 + 1] * tx) * (1 - ty)
                 + (grid[j0 + 1, i0] * (1 - tx) + grid[j0 + 1, i0 + 1] * tx) * ty)
            lift[sel] = np.maximum(lift[sel], v)
        if not (lift > 0).any():
            return z
        top = np.where(lift > 0, seacarve.SEA_E + lift, -np.inf).reshape(la.shape)    # (off the islands: as it was)
        return np.maximum(np.asarray(z, np.float64), top)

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
        for lat, lon in seeds:
            ok &= self._seed(lat, lon)
        if ok:
            with self._lock:
                self._done[key] = True
                while len(self._done) > DONE_KEPT:
                    self._done.popitem(last=False)
        elif revisit.thread_faults() != f0:
            self._was_short(("cell", key))

    def _seeds(self, key):
        """[(lat, lon)] of the ends of the tunnel parts in z14 cell key (x, y), or None when its roads failed."""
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
        out = []
        for i in range(len(feats)):
            if not any(kd == "tunnel" for _a, _b, kd in roadsmod.tag_level_ranges(feats, i)):
                continue
            if self._high(feats, i):
                continue                    # (no end of it can be on such an island: its parts not asked for)
            for part in roadsmod.tunnel_parts(feats, i):
                if len(part) >= 2:
                    out.append((float(part[0][1]), float(part[0][0])))
                    out.append((float(part[-1][1]), float(part[-1][0])))
        return sorted(set(out))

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
        keys = set()
        n = 1 << DEM_ZOOM
        for part in feats.parts(i):
            for ring in part:
                p = np.asarray(ring, np.float64)
                if not len(p) or not np.isfinite(p).all() or np.abs(p[:, 1]).max() > 80.0:
                    return False            # (the polar DEM's: end by end)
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
                    return False
                for (x0, y0), (x1, y1) in zip(lo.tolist(), hi.tolist()):
                    keys.update((u % n, v) for u in range(x0, x1 + 1) for v in range(y0, y1 + 1))
                if len(keys) > HIGH_TILES:
                    return False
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
            if not low > DEM_MAX_M + 1e-3:      # (the bilinear's own rounding)
                return False
        return bool(keys)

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

    def _seed(self, lat, lon):
        """Look for the island under one tunnel end; False when what it read was short (not kept)."""
        import seacarve
        import revisit
        mx, my = seacarve._merc(np.array([lat]), np.array([lon]))
        ni, nj = int(math.floor(float(mx[0]) / NODE_PX + 0.5)), int(math.floor(float(my[0]) / NODE_PX + 0.5))
        with self._lock:
            for key, (r0, c0, grid, ramped) in list(self.islands.items()):
                h, w = grid.shape
                # (on the island itself, not only in its box: an end under the water beside it, or on a second island
                # inside its box, counted or not by which end was looked at first)
                if r0 <= nj <= r0 + h - 3 and c0 <= ni <= c0 + w - 3 and grid[nj - r0 + 1, ni - c0 + 1] > 0:
                    self.islands[key] = (r0, c0, grid, _portal(ramped, r0, c0, ni, nj))
                    return True             # (on one found already: its portal here too)
        f0 = revisit.thread_faults()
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
            got = self.islands.setdefault(key, (key[0], key[1], grid, grid))
            self.islands[key] = (key[0], key[1], got[2], _portal(got[3], key[0], key[1], ni, nj))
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
